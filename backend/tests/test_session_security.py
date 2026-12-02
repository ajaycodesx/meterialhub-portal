import uuid
from datetime import timedelta

import pytest
from httpx import AsyncClient
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.core.config import settings
from app.core.security import create_access_token
from app.main import app

pytestmark = pytest.mark.asyncio

API = settings.API_V1_STR
WS_URL = f"{API}/ws/connect"


def _connect_and_auth(token: str):
    """Opens the socket and sends the auth message; returns the first server reply or the close code."""
    client = TestClient(app)
    with client.websocket_connect(WS_URL) as ws:
        ws.send_json({"event": "auth", "data": {"token": token}})
        try:
            return ws.receive_json()
        except WebSocketDisconnect as exc:
            return {"closed": exc.code}


async def test_socket_accepts_valid_token_sent_as_first_message(buyer_token: str):
    reply = _connect_and_auth(buyer_token)
    assert reply["event"] == "authenticated"


async def test_socket_rejects_expired_token():
    expired = create_access_token("u_buyer_1", expires_delta=timedelta(seconds=-60))
    assert _connect_and_auth(expired) == {"closed": 4001}


async def test_socket_rejects_unsigned_user_id_token():
    assert _connect_and_auth("u_admin_1") == {"closed": 4001}


async def test_socket_rejects_an_unapproved_browser_origin():
    with pytest.raises(WebSocketDisconnect) as closed:
        with TestClient(app).websocket_connect(WS_URL, headers={"Origin": "https://unrelated.example"}):
            pass
    assert closed.value.code == 1008


async def test_token_in_url_is_not_a_way_in(buyer_token: str):
    client = TestClient(app)
    with client.websocket_connect(f"{WS_URL}?token={buyer_token}") as ws:
        ws.send_json({"event": "ping", "data": {"timestamp": 1}})
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_json()
        assert closed.value.code == 4001


async def test_sign_out_retires_the_token_for_rest_and_socket(async_client: AsyncClient):
    # A throwaway buyer, so signing out does not retire the seeded buyer's tokens used by other tests.
    email = f"signout-{uuid.uuid4().hex[:8]}@example.com"
    registered = await async_client.post(
        f"{API}/auth/register",
        json={"name": "Sign Out", "email": email, "phone": "9000000099", "password": "LongEnough123"},
    )
    assert registered.status_code == 200
    token = registered.json()["data"]["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    assert (await async_client.get(f"{API}/auth/me", headers=headers)).status_code == 200
    assert _connect_and_auth(token)["event"] == "authenticated"

    assert (await async_client.post(f"{API}/auth/logout", headers=headers)).status_code == 200

    assert (await async_client.get(f"{API}/auth/me", headers=headers)).status_code == 401
    assert _connect_and_auth(token) == {"closed": 4001}

    # Signing in again issues a token that works.
    relogin = await async_client.post(
        f"{API}/auth/login", json={"phone_or_email": email, "password": "LongEnough123"}
    )
    fresh = {"Authorization": f"Bearer {relogin.json()['data']['access_token']}"}
    assert (await async_client.get(f"{API}/auth/me", headers=fresh)).status_code == 200
