import re
import asyncio
import uuid
from datetime import datetime, timedelta, timezone

import pytest

from app.core.database import AsyncSessionLocal
from app.models.platform import OtpCode
from app.services.notification_service import notification_service
from tests.helpers import API

pytestmark = pytest.mark.asyncio


async def _buyer(client):
    suffix = uuid.uuid4().hex[:8]
    email = f'recovery-{suffix}@example.com'
    response = await client.post(f'{API}/auth/register', json={
        'name': 'Recovery Test', 'email': email, 'phone': f'8{int(suffix, 16) % 1000000000:09}',
        'password': 'InitialPass123',
    })
    assert response.status_code == 200, response.text
    return email, response.json()['data']


async def test_recovery_code_is_single_use_and_revokes_old_session(async_client, monkeypatch, caplog):
    email, user = await _buyer(async_client)
    messages = []

    async def send_email(**kwargs):
        messages.append(kwargs)
        return True

    monkeypatch.setattr(notification_service, 'send_email', send_email)
    request = await async_client.post(f'{API}/auth/password-recovery/request', json={'email': email})
    assert request.status_code == 200
    assert len(messages) == 1
    code = re.search(r'\b\d{6}\b', messages[0]['plain_text_content']).group()
    async with AsyncSessionLocal() as db:
        stored = await db.get(OtpCode, f'password_recovery_{user["user_id"]}')
        assert stored.otp != code and len(stored.otp) == 10
    assert code not in caplog.text
    payload = {'email': email, 'code': code, 'new_password': 'DifferentPass456'}
    assert (await async_client.post(f'{API}/auth/password-recovery/confirm', json=payload)).status_code == 200
    assert (await async_client.post(f'{API}/auth/password-recovery/confirm', json=payload)).status_code == 400
    old = {'Authorization': f'Bearer {user["access_token"]}'}
    assert (await async_client.get(f'{API}/auth/me', headers=old)).status_code == 401
    login = await async_client.post(f'{API}/auth/login', json={'phone_or_email': email, 'password': 'DifferentPass456'})
    assert login.status_code == 200


async def test_wrong_codes_expiry_cooldown_and_non_enumerating_response(async_client, monkeypatch):
    email, user = await _buyer(async_client)
    messages = []
    async def send_email(**kwargs):
        messages.append(kwargs)
        return True
    monkeypatch.setattr(notification_service, 'send_email', send_email)
    endpoint = f'{API}/auth/password-recovery/request'
    existing = await async_client.post(endpoint, json={'email': email})
    missing = await async_client.post(endpoint, json={'email': 'missing@example.com'})
    again = await async_client.post(endpoint, json={'email': email})
    assert existing.json() == missing.json() == again.json()
    assert len(messages) == 1
    code = re.search(r'\b\d{6}\b', messages[0]['plain_text_content']).group()
    incorrect = '000000' if code != '000000' else '111111'
    for _ in range(3):
        result = await async_client.post(f'{API}/auth/password-recovery/confirm', json={
            'email': email, 'code': incorrect, 'new_password': 'DifferentPass456',
        })
        assert result.status_code == 400
    correct = await async_client.post(f'{API}/auth/password-recovery/confirm', json={
        'email': email, 'code': code, 'new_password': 'DifferentPass456',
    })
    assert correct.status_code == 400
    async with AsyncSessionLocal() as db:
        row = await db.get(OtpCode, f'password_recovery_{user["user_id"]}')
        row.attempts = 0
        row.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        await db.commit()
    expired = await async_client.post(f'{API}/auth/password-recovery/confirm', json={
        'email': email, 'code': code, 'new_password': 'DifferentPass456',
    })
    assert expired.status_code == 400


async def test_admin_account_cannot_use_email_only_recovery(async_client, monkeypatch):
    from app.models.user import User, UserRole
    from sqlalchemy import select
    messages = []
    async def send_email(**kwargs):
        messages.append(kwargs)
        return True
    monkeypatch.setattr(notification_service, 'send_email', send_email)
    async with AsyncSessionLocal() as db:
        admin = await db.scalar(select(User).where(User.role == UserRole.ADMIN))
        email = admin.email
    response = await async_client.post(f'{API}/auth/password-recovery/request', json={'email': email})
    assert response.status_code == 200
    assert messages == []


async def test_recovery_code_cannot_be_used_twice_concurrently(async_client, monkeypatch):
    email, _ = await _buyer(async_client)
    messages = []
    async def send_email(**kwargs):
        messages.append(kwargs)
        return True
    monkeypatch.setattr(notification_service, 'send_email', send_email)
    assert (await async_client.post(f'{API}/auth/password-recovery/request', json={'email': email})).status_code == 200
    code = re.search(r'\b\d{6}\b', messages[0]['plain_text_content']).group()
    payload = {'email': email, 'code': code, 'new_password': 'DifferentPass456'}
    responses = await asyncio.gather(*[
        async_client.post(f'{API}/auth/password-recovery/confirm', json=payload) for _ in range(2)
    ])
    assert sorted(response.status_code for response in responses) == [200, 400]


async def test_validation_response_does_not_echo_password_or_code(async_client):
    response = await async_client.post(f'{API}/auth/password-recovery/confirm', json={
        'email': 'buyer@example.com', 'code': 'secret-code', 'new_password': 'x9!',
    })
    assert response.status_code == 422
    assert 'secret-code' not in response.text
    assert 'x9!' not in response.text
