import asyncio
import io
import json
import uuid
from pathlib import Path

import pytest
from PIL import Image
from pypdf import PdfWriter
from sqlalchemy import select

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.core.rate_limit import limiter
from app.core.security import create_access_token
from app.models.audit_log import AuditLog
from app.models.onboarding import OnboardingDocument
from app.models.user import User
from app.services.onboarding_documents import MAX_FILE_SIZE

pytestmark = pytest.mark.asyncio
API = settings.API_V1_STR


def auth(token):
    return {"Authorization": f"Bearer {token}"}


def application(role):
    ref = uuid.uuid4()
    details = {"email": f"{ref.hex}@example.com", "phone": str(ref.int)[:10], "password": "Example123456"}
    if role == "vendor":
        return dict(details, owner_name="Test Vendor", store_name="Test Depot", address="Test Road", pincode="682030", gstin="32ABCDE1234F1Z1")
    return dict(details, name="Test Driver", vehicle_type="3 ton truck", vehicle_reg_number="KL01AB1234", driver_license="TEST123")


def pdf_bytes():
    buffer = io.BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=72, height=72)
    writer.write(buffer)
    return buffer.getvalue()


@pytest.mark.parametrize(("role", "kind"), [("vendor", "gstCertificate"), ("driver", "licenseDoc")])
async def test_application_stores_private_proof(async_client, admin_token, buyer_token, role, kind):
    content = pdf_bytes()
    submission = await async_client.post(
        f"{API}/auth/onboard/{role}",
        data={"application": json.dumps(application(role))},
        files={kind: ("personal-name.pdf", content, "application/pdf")},
    )
    assert submission.status_code == 200, submission.text
    applicant_id = submission.json()["data"]["user_id"]
    queue = await async_client.get(f"{API}/admin/verifications?role={role}", headers=auth(admin_token))
    item = next(item for item in queue.json()["data"]["items"] if item["userId"] == applicant_id)
    assert item["proofKinds"] == [kind]
    assert "proofDocuments" not in item
    assert "bankAccount" not in item

    path = f"{API}/admin/verifications/{applicant_id}/proofs/{kind}"
    assert (await async_client.get(path)).status_code == 401
    assert (await async_client.get(path, headers=auth(buyer_token))).status_code == 403
    response = await async_client.get(path, headers=auth(admin_token))
    assert response.status_code == 200
    assert response.content == content
    assert response.headers["cache-control"] == "private, no-store"
    assert response.headers["content-disposition"] == f'attachment; filename="{kind}.pdf"'
    assert (await async_client.get(f"{API}/auth/me/proofs/{kind}", headers=auth(buyer_token))).status_code == 404
    applicant_headers = auth(create_access_token(applicant_id))
    assert (await async_client.get(f"{API}/auth/me/proofs/{kind}", headers=applicant_headers)).status_code == 403
    async with AsyncSessionLocal() as db:
        applicant = await db.get(User, applicant_id)
        applicant.is_verified = True
        await db.commit()
    assert (await async_client.get(f"{API}/auth/me/proofs/{kind}", headers=applicant_headers)).content == content

    if role == "vendor":
        merchant_path = f"{API}/admin/merchants/{item['merchantId']}"
        merchant = await async_client.get(merchant_path, headers=auth(admin_token))
        assert merchant.json()["data"]["proofKinds"] == [kind]
        assert (await async_client.get(f"{merchant_path}/proofs/{kind}", headers=auth(admin_token))).content == content

    async with AsyncSessionLocal() as db:
        log = await db.scalar(select(AuditLog).where(AuditLog.target_id == applicant_id, AuditLog.action == "admin_action"))
        assert log.actor_id == "u_admin_1"
        assert log.context["action_description"] == f"Downloaded {kind} proof"


async def test_onboarding_rejects_bad_or_client_supplied_proofs(async_client):
    details = application("driver")
    path = f"{API}/auth/onboard/driver"
    posted_details = {"application": json.dumps(details)}

    assert (await async_client.post(f"{API}/auth/upload-proof", files={"file": ("old.pdf", b"x")})).status_code == 404
    assert (await async_client.post(path, json=dict(details, proof_documents={"licenseDoc": "/uploads/old.pdf"}))).status_code == 415
    assert (await async_client.post(path, files={"application": (None, json.dumps(details))})).status_code == 422

    fake = await async_client.post(path, data=posted_details, files={"licenseDoc": ("fake.pdf", b"%PDF-1.7\n%%EOF")})
    assert fake.status_code == 422
    limiter.reset()
    large = await async_client.post(path, data=posted_details, files={"licenseDoc": ("large.pdf", b"a" * (MAX_FILE_SIZE + 1))})
    assert large.status_code == 413
    invalid = await async_client.post(
        path, data={"application": json.dumps(dict(details, email="PII@example.invalid", password="secret"))},
        files={"licenseDoc": ("valid.pdf", pdf_bytes())},
    )
    assert invalid.status_code == 422
    assert "PII@example.invalid" not in invalid.text and '"input"' not in invalid.text
    mixed = await async_client.post(
        path, data=posted_details,
        files={"licenseDoc": ("valid.pdf", pdf_bytes()), "vehicleRc": ("fake.png", b"not an image")},
    )
    assert mixed.status_code == 422
    async with AsyncSessionLocal() as db:
        assert await db.scalar(select(User.id).where(User.email == details["email"])) is None

    limiter.reset()
    safe = await async_client.post(path, data=posted_details, files={"licenseDoc": ("valid.pdf", pdf_bytes())})
    assert safe.status_code == 200
    async with AsyncSessionLocal() as db:
        applicant = await db.scalar(select(User).where(User.email == details["email"]))
        docs = list(await db.scalars(select(OnboardingDocument).where(OnboardingDocument.user_id == applicant.id)))
        assert len(docs) == 1


async def test_legacy_proof_is_blocked_publicly_and_reviewable(async_client, admin_token, vendor_token, tmp_path, monkeypatch):
    content = io.BytesIO()
    Image.new("RGB", (10, 10)).save(content, format="PNG")
    docs = tmp_path / "uploads"
    docs.mkdir()
    filename = "proof_private_1234abcd.png"
    (docs / filename).write_bytes(content.getvalue())
    monkeypatch.chdir(tmp_path)

    async with AsyncSessionLocal() as db:
        applicant = await db.get(User, "u_vendor_1")
        previous_proofs = applicant.proof_documents
        applicant.proof_documents = {"gstCertificate": f"/uploads/{filename}", "tradeLicense": "https://example.com/private.pdf"}
        await db.commit()

    try:
        assert (await async_client.get(f"/uploads/{filename}")).status_code == 404
        assert (await async_client.get(f"/uploads/{filename.upper()}")).status_code == 404
        assert (await async_client.get(f"{API}/auth/me/proofs/gstCertificate", headers=auth(vendor_token))).status_code == 404
        admin_path = f"{API}/admin/verifications/u_vendor_1/proofs"
        assert (await async_client.get(f"{admin_path}/gstCertificate", headers=auth(admin_token))).content == content.getvalue()
        assert (await async_client.get(f"{admin_path}/tradeLicense", headers=auth(admin_token))).status_code == 404

        catalog = await async_client.post(f"{API}/upload", headers=auth(vendor_token), files={"file": ("proof.png", content.getvalue())})
        assert catalog.status_code == 200
        url = catalog.json()["data"]["url"]
        assert Path(url).name.startswith("image_proof_")
        assert (await async_client.get(url)).content == content.getvalue()
    finally:
        async with AsyncSessionLocal() as db:
            applicant = await db.get(User, "u_vendor_1")
            applicant.proof_documents = previous_proofs
            await db.commit()


async def test_production_rejects_upload_when_scanner_is_unavailable_or_flags_file(async_client, monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "ONBOARDING_CLAMAV_HOST", None)
    path = f"{API}/auth/onboard/driver"
    data = {"application": json.dumps(application("driver"))}
    files = {"licenseDoc": ("example.pdf", pdf_bytes())}
    assert (await async_client.post(path, data=data, files=files)).status_code == 503

    async def reject(reader, writer):
        assert await reader.readuntil(b"\0") == b"zINSTREAM\0"
        size = int.from_bytes(await reader.readexactly(4), "big")
        assert await reader.readexactly(size) == files["licenseDoc"][1]
        assert await reader.readexactly(4) == b"\0\0\0\0"
        writer.write(b"stream: Test-Signature FOUND\0")
        await writer.drain()
        writer.close()

    async with await asyncio.start_server(reject, "127.0.0.1", 0) as server:
        monkeypatch.setattr(settings, "ONBOARDING_CLAMAV_HOST", "127.0.0.1")
        monkeypatch.setattr(settings, "ONBOARDING_CLAMAV_PORT", server.sockets[0].getsockname()[1])
        assert (await async_client.post(path, data=data, files=files)).status_code == 422
