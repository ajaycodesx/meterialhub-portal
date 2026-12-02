"""WebSocket endpoint for MaterialHub.

Handles real-time bidirectional communication for live updates.

The login token is sent as the first message after connecting, never in the URL,
because URLs are written to server and proxy access logs.
"""

import asyncio
import logging
from typing import Optional

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.core.security import decode_token
from app.core.websocket import manager
from app.models.user import User, UserRole

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/ws", tags=["WebSocket"])

AUTH_TIMEOUT_SECONDS = 10


async def _authenticate(websocket: WebSocket) -> Optional[str]:
    """Wait for the initial authentication message and return its token."""
    try:
        message = await asyncio.wait_for(websocket.receive_json(), timeout=AUTH_TIMEOUT_SECONDS)
    except asyncio.TimeoutError:
        return None
    except ValueError:
        return None

    if not isinstance(message, dict) or message.get("event") != "auth":
        return None
    data = message.get("data")
    token = data.get("token") if isinstance(data, dict) else None
    if not isinstance(token, str) or not token:
        return None
    return token


async def _session_user(token: str) -> str | None:
    payload = decode_token(token)
    user_id = payload.get("sub") if payload else None
    if not user_id:
        return None

    async with AsyncSessionLocal() as db:
        user = await db.get(User, user_id)

    # Same checks as a normal request: the account must be active and the token not retired by sign-out.
    if not user or not user.is_active:
        return None
    if user.role in (UserRole.VENDOR, UserRole.DRIVER) and not user.is_verified:
        return None
    if int(payload.get("ver", 0)) != (user.token_version or 0):
        return None
    return user.id


@router.websocket("/connect")
async def websocket_endpoint(websocket: WebSocket):
    """WebSocket endpoint for real-time updates.

    Connect to ws://localhost:8000/api/v1/ws/connect, then send
    {"event": "auth", "data": {"token": "<jwt_token>"}} within 10 seconds.
    The server answers {"event": "authenticated"} or closes with code 4001.

    Supported events:
    - order_status_update: Order status changes
    - driver_location_update: Driver GPS location updates
    - trip_status_update: Trip status changes
    - new_order: New order notifications for vendors
    - notification: General notifications
    - delivery_verification: Delivery OTP verification
    - payment_status: Payment status updates
    - system_alert: System-wide alerts
    - dispatch_offer: A trip offered to a driver
    """
    origin = websocket.headers.get("origin")
    allowed = settings.WEBSOCKET_CORS_ORIGINS
    if allowed == ["*"]:
        allowed = settings.BACKEND_CORS_ORIGINS
    if not settings.WEBSOCKET_ENABLED or (origin and origin not in allowed):
        await websocket.close(code=1008)
        return
    await websocket.accept()

    user_id: Optional[str] = None
    try:
        token = await _authenticate(websocket)
        user_id = await _session_user(token) if token else None
        if not user_id:
            await websocket.close(code=4001, reason="Invalid or expired token")
            return

        await manager.connect(websocket, user_id, accept=False)
        await websocket.send_json({"event": "authenticated", "data": {"userId": user_id}})

        while True:
            try:
                data = await asyncio.wait_for(websocket.receive_json(), timeout=10)
            except asyncio.TimeoutError:
                data = None

            if not await _session_user(token):
                await websocket.close(code=4001, reason="Session ended")
                return
            if not isinstance(data, dict):
                continue

            event_type = data.get("event")
            payload = data.get("data", {})

            if event_type == "ping":
                await websocket.send_json({"event": "pong", "data": {"timestamp": payload.get("timestamp")}})

            elif event_type == "subscribe":
                logger.info("User %s subscribed to topics: %s", user_id, payload.get("topics", []))

            elif event_type == "unsubscribe":
                logger.info("User %s unsubscribed from topics: %s", user_id, payload.get("topics", []))

            else:
                logger.warning("Unknown event type: %s", event_type)

    except WebSocketDisconnect:
        logger.info("WebSocket disconnected for user_id=%s", user_id)
    except Exception:
        logger.exception("WebSocket error for user_id=%s", user_id)
        try:
            await websocket.close(code=4000, reason="Internal server error")
        except RuntimeError:
            pass
    finally:
        manager.disconnect(websocket)
