import io
import json
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from pypdf import PdfWriter
from sqlalchemy import select, update

from app.core.database import AsyncSessionLocal
from app.models.user import User, UserRole
from app.models.boq_quote import BoqBid
from tests.helpers import API, auth

pytestmark = pytest.mark.asyncio


async def make_buyer(client):
    unique = uuid.uuid4()
    result = await client.post(f"{API}/auth/register", json={
        "email": f"buyer-{unique.hex}@example.com", "phone": str(unique.int)[:10],
        "name": "Test contractor", "password": "Example123456",
    })
    assert result.status_code == 200, result.text
    return {"Authorization": f"Bearer {result.json()['data']['access_token']}"}


async def test_buyer_profile_and_site_crud(async_client):
    buyer = await make_buyer(async_client)
    profile = f"{API}/auth/me"
    updated = await async_client.patch(profile, json={"name": "Updated contractor"}, headers=buyer)
    assert updated.json()["data"]["name"] == "Updated contractor"
    assert (await async_client.patch(profile, json={"name": "Name", "email": "other@example.com"}, headers=buyer)).status_code == 422
    site = {"label": "Test yard", "address": "Site test road", "pincode": "682030"}
    for _ in range(2):
        added = await async_client.post(f"{profile}/sites", json=site, headers=buyer)
        assert added.status_code == 200, added.text
        assert len(added.json()["data"]["saved_addresses"]) == 1
    site_id = added.json()["data"]["saved_addresses"][0]["id"]
    path = f"{profile}/sites/{site_id}"
    assert (await async_client.put(path, json=site, headers=auth("u_buyer_1"))).status_code == 404
    assert (await async_client.delete(path, headers=auth("u_vendor_1"))).status_code == 403
    assert (await async_client.put(path, json={**site, "pincode": "700001"}, headers=buyer)).status_code == 200
    persisted = await async_client.get(profile, headers=buyer)
    assert persisted.json()["data"]["saved_addresses"][0]["pincode"] == "700001"
    removed = await async_client.delete(path, headers=buyer)
    assert removed.json()["data"]["saved_addresses"] == []


async def test_catalog_search_handles_words_and_literal_wildcards(async_client):
    path = f"{API}/buyer/catalog"
    matching = await async_client.get(path, params={"query": "53 Grade Cement"})
    assert matching.status_code == 200 and matching.json()["data"]["products"]
    empty = await async_client.get(path, params={"query": "nowhere-material-test"})
    assert empty.json()["data"]["products"] == []
    wildcard = await async_client.get(path, params={"query": "%_%"})
    assert wildcard.json()["data"]["products"] == []


async def test_boq_files_and_bids_are_scoped_to_invited_suppliers(async_client, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "ONBOARDING_CLAMAV_HOST", None)
    quote_path = f"{API}/buyer/boq-quotes"
    buyer = auth("u_buyer_1")
    async with AsyncSessionLocal() as db:
        ids = await db.scalars(select(User.id).where(User.role == UserRole.VENDOR, User.merchant_id == "m2"))
        vendor2_id = next(iter(ids), None)
        if not vendor2_id:
            vendor2_id = f"u_{uuid.uuid4().hex}"
            db.add(User(id=vendor2_id, name="BOQ test vendor", email=f"{vendor2_id}@example.com",
                        phone=str(uuid.uuid4().int)[:10], role=UserRole.VENDOR, merchant_id="m2",
                        is_active=True, is_verified=True, hashed_password="fixture"))
            await db.commit()
    details = {"projectName": "Bulk materials", "siteAddress": "Site test road", "deliveryPincode": "682030",
               "merchantIds": ["m1", "m2"]}
    buf = io.BytesIO()
    pdf = PdfWriter()
    pdf.add_blank_page(width=100, height=100)
    pdf.write(buf)
    attachment = buf.getvalue()

    malformed = await async_client.post(quote_path, headers=buyer, data={"application": json.dumps(details)},
                                        files={"attachment": ("schedule.pdf", b"Not a PDF", "application/pdf")})
    assert malformed.status_code == 422
    created = await async_client.post(quote_path, headers=buyer, data={"application": json.dumps(details)},
                                      files={"attachment": ("schedule.pdf", attachment, "application/pdf")})
    assert created.status_code == 200, created.text
    quote_id = created.json()["data"]["id"]
    assert created.json()["data"]["hasAttachment"]
    doc = f"{quote_path}/{quote_id}/attachment"
    assert (await async_client.get(doc)).status_code == 401
    assert (await async_client.get(doc, headers=auth("u_driver_1"))).status_code == 404
    assert (await async_client.get(doc, headers=auth("u_vendor_1"))).content == attachment

    private_request = await async_client.post(quote_path, headers=buyer, json={
        **details, "merchantIds": [], "rawMaterialsText": "Operations only",
    })
    private_id = private_request.json()["data"]["id"]
    private_post = await async_client.post(f"{API}/vendor/boq-quotes/{private_id}/quote", headers=auth("u_vendor_1"),
                                           json={"quoteId": private_id, "estimatedTotal": 40000, "validForDays": 7})
    assert private_post.status_code == 404

    for vendor, amount in [("u_vendor_1", 40000), (vendor2_id, 45000), ("u_vendor_1", 39000)]:
        response = await async_client.post(f"{API}/vendor/boq-quotes/{quote_id}/quote", headers=auth(vendor),
                                           json={"quoteId": quote_id, "estimatedTotal": amount, "validForDays": 7})
        assert response.status_code == 200, response.text
    found = await async_client.get(quote_path, headers=buyer)
    listed = next(row for row in found.json()["data"]["quotes"] if row["id"] == quote_id)
    assert {bid["estimatedTotal"] for bid in listed["bids"]} == {39000, 40000, 45000}
    vendor_view = await async_client.get(f"{API}/vendor/boq-quotes", headers=auth("u_vendor_1"))
    assert private_id not in {request["id"] for request in vendor_view.json()["data"]}
    assert next(row for row in vendor_view.json()["data"] if row["id"] == quote_id)["estimatedTotal"] == 39000

    ids = {bid["estimatedTotal"]: bid["id"] for bid in listed["bids"]}
    assert (await async_client.post(f"{quote_path}/{quote_id}/bids/{ids[40000]}/accept", headers=buyer)).status_code == 409
    accepted = await async_client.post(f"{quote_path}/{quote_id}/bids/{ids[39000]}/accept", headers=buyer)
    assert accepted.status_code == 200, accepted.text
    assert (await async_client.post(f"{quote_path}/{quote_id}/bids/{ids[45000]}/accept", headers=buyer)).status_code == 409


async def test_quote_validity_expiry_legacy_and_accepted_retry(async_client):
    quote_path = f'{API}/buyer/boq-quotes'
    buyer = auth('u_buyer_1')
    created = await async_client.post(quote_path, headers=buyer, json={
        'projectName': 'Validity test', 'siteAddress': 'Site road', 'deliveryPincode': '682030',
        'merchantIds': ['m1'], 'rawMaterialsText': '10 bags of cement',
    })
    assert created.status_code == 200, created.text
    quote_id = created.json()['data']['id']
    vendor_path = f'{API}/vendor/boq-quotes/{quote_id}/quote'
    body = {'quoteId': quote_id, 'estimatedTotal': 40000}
    assert (await async_client.post(vendor_path, headers=auth('u_vendor_1'), json=body)).status_code == 422
    for invalid in (0, 31, True):
        result = await async_client.post(vendor_path, headers=auth('u_vendor_1'), json={**body, 'validForDays': invalid})
        assert result.status_code == 422
    result = await async_client.post(vendor_path, headers=auth('u_vendor_1'), json={**body, 'validForDays': 3})
    assert result.status_code == 200, result.text
    response = await async_client.get(quote_path, headers=buyer)
    quote = next(row for row in response.json()['data']['quotes'] if row['id'] == quote_id)
    bid = quote['bids'][0]
    assert bid['validityStatus'] == 'valid' and bid['validUntil']
    vendor_view = await async_client.get(f'{API}/vendor/boq-quotes', headers=auth('u_vendor_1'))
    assert next(row for row in vendor_view.json()['data'] if row['id'] == quote_id)['validityStatus'] == 'valid'
    accept_path = f"{quote_path}/{quote_id}/bids/{bid['id']}/accept"
    async with AsyncSessionLocal() as db:
        await db.execute(update(BoqBid).where(BoqBid.id == bid['id']).values(valid_until=datetime.now(timezone.utc) - timedelta(seconds=1)))
        await db.commit()
    assert (await async_client.post(accept_path, headers=buyer)).status_code == 409
    async with AsyncSessionLocal() as db:
        await db.execute(update(BoqBid).where(BoqBid.id == bid['id']).values(valid_until=None))
        await db.commit()
    assert (await async_client.post(accept_path, headers=buyer)).status_code == 409
    assert (await async_client.post(vendor_path, headers=auth('u_vendor_1'), json={**body, 'validForDays': 7})).status_code == 200
    response = await async_client.get(quote_path, headers=buyer)
    quote = next(row for row in response.json()['data']['quotes'] if row['id'] == quote_id)
    new_bid = quote['bids'][0]
    assert new_bid['id'] != bid['id'] and new_bid['validityStatus'] == 'valid'
    async with AsyncSessionLocal() as db:
        assert await db.scalar(select(BoqBid.detailed_terms.is_(None)).where(BoqBid.id == new_bid['id']))
    new_path = f"{quote_path}/{quote_id}/bids/{new_bid['id']}/accept"
    assert (await async_client.post(new_path, headers=buyer)).status_code == 200
    async with AsyncSessionLocal() as db:
        await db.execute(update(BoqBid).where(BoqBid.id == new_bid['id']).values(valid_until=datetime.now(timezone.utc) - timedelta(seconds=1)))
        await db.commit()
    assert (await async_client.post(new_path, headers=buyer)).status_code == 200


async def test_quote_breakdown_is_validated_and_shared_with_the_buyer(async_client):
    buyer = auth('u_buyer_1')
    quote_path = f'{API}/buyer/boq-quotes'
    created = await async_client.post(quote_path, headers=buyer, json={
        'projectName': 'Itemised quote', 'siteAddress': 'Site road', 'deliveryPincode': '682030',
        'merchantIds': ['m1'], 'rawMaterialsText': 'Cement and sand',
    })
    assert created.status_code == 200, created.text
    quote_id = created.json()['data']['id']
    vendor_path = f'{API}/vendor/boq-quotes/{quote_id}/quote'
    details = {'items': [
        {'description': 'Cement', 'quantity': '20', 'unit': 'bag', 'lineAmountPaise': 700000},
        {'description': 'Alternative sand', 'quantity': '1.500', 'unit': 'tonne', 'lineAmountPaise': 200000,
         'substituteFor': 'River sand'},
    ], 'deliveryChargePaise': 50000, 'taxPaise': 100000, 'deliveryDays': 3}
    body = {'quoteId': quote_id, 'estimatedTotal': 10500, 'validForDays': 7, 'detailedTerms': details}
    mismatched = await async_client.post(vendor_path, headers=auth('u_vendor_1'), json={**body, 'estimatedTotal': 10499})
    assert mismatched.status_code == 422
    fractional_paise = await async_client.post(vendor_path, headers=auth('u_vendor_1'), json={**body, 'estimatedTotal': 10500.001})
    assert fractional_paise.status_code == 422
    bad_quantity = {**details, 'items': [{**details['items'][0], 'quantity': '-1'}]}
    assert (await async_client.post(vendor_path, headers=auth('u_vendor_1'), json={**body, 'detailedTerms': bad_quantity})).status_code == 422
    async with AsyncSessionLocal() as db:
        assert not (await db.scalars(select(BoqBid).where(BoqBid.quote_id == quote_id))).all()
    posted = await async_client.post(vendor_path, headers=auth('u_vendor_1'), json=body)
    assert posted.status_code == 200, posted.text
    listing = await async_client.get(quote_path, headers=buyer)
    quote = next(row for row in listing.json()['data']['quotes'] if row['id'] == quote_id)
    terms = quote['bids'][0]['detailedTerms']
    assert terms['deliveryDays'] == 3 and terms['deliveryChargePaise'] == 50000
    assert terms['items'][1]['quantity'] == '1.500' and terms['items'][1]['substituteFor'] == 'River sand'
    vendor_view = await async_client.get(f'{API}/vendor/boq-quotes', headers=auth('u_vendor_1'))
    assert next(row for row in vendor_view.json()['data'] if row['id'] == quote_id)['detailedTerms'] == terms
