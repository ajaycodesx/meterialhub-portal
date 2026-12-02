import pytest

from app.services.notification_service import notification_service
from tests.helpers import API, auth


@pytest.mark.asyncio
async def test_unconfigured_notifications_do_not_claim_delivery_or_log_otp(monkeypatch, caplog):
    monkeypatch.setattr(notification_service, 'sendgrid_client', None)
    monkeypatch.setattr(notification_service, 'twilio_client', None)
    phone, otp = '+919876543210', '573821'
    assert await notification_service.send_otp(phone, otp, 'delivery_verification') is False
    assert await notification_service.send_email('buyer@example.com', 'Order', '<p>Order</p>') is False
    assert otp not in caplog.text
    assert phone not in caplog.text


@pytest.mark.asyncio
async def test_otp_sms_returns_actual_provider_result(monkeypatch):
    async def rejected_sms(*, to_phone, message):
        assert '573821' in message
        return False

    monkeypatch.setattr(notification_service, 'send_sms', rejected_sms)
    assert await notification_service.send_otp('+919876543210', '573821') is False


@pytest.mark.asyncio
async def test_partner_decision_reports_email_failure_without_undoing_approval(async_client, monkeypatch):
    monkeypatch.setattr(notification_service, 'sendgrid_client', None)
    response = await async_client.post(
        f'{API}/admin/verifications/u_vendor_1/decision',
        json={'approve': True}, headers=auth('u_admin_1'),
    )
    assert response.status_code == 200, response.text
    assert response.json()['data']['approved'] is True
    assert response.json()['data']['emailSent'] is False
