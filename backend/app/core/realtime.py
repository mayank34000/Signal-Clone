"""Realtime provider boundary: local WebSockets in development, Ably in production."""
from __future__ import annotations

import asyncio
import base64
import json
import logging
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

import jwt
from fastapi import HTTPException

logger = logging.getLogger(__name__)


def provider_name() -> str:
    configured = os.getenv("REALTIME_PROVIDER", "local").strip().lower()
    if os.getenv("VERCEL") and configured != "ably":
        return "unconfigured"
    return configured


def ably_key_parts() -> tuple[str, bytes]:
    key = os.getenv("ABLY_API_KEY", "")
    if "." not in key or ":" not in key:
        raise HTTPException(status_code=503, detail="Realtime provider is not configured")
    name, encoded_secret = key.split(":", 1)
    try:
        return name, base64.b64decode(encoded_secret, validate=True)
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=503, detail="Realtime provider is not configured") from exc


def issue_channel_token(user_id: int, conversation_id: int) -> str:
    return issue_channels_token(user_id, [conversation_id])


def issue_channels_token(user_id: int, conversation_ids: list[int]) -> str:
    key_name, secret = ably_key_parts()
    now = int(time.time())
    capability = {
        channel: ["subscribe"]
        for conversation_id in sorted(set(conversation_ids))
        for channel in (f"conversation:{conversation_id}", f"conversation:{conversation_id}:activity")
    }
    return jwt.encode(
        {
            "iat": now,
            "exp": now + 3600,
            "x-ably-capability": json.dumps(capability, separators=(",", ":")),
            "x-ably-clientId": str(user_id),
        },
        secret,
        algorithm="HS256",
        headers={"kid": key_name, "typ": "JWT"},
    )


def _ably_publish(channel: str, event: dict[str, Any], *, ephemeral: bool = False) -> None:
    key = os.getenv("ABLY_API_KEY", "")
    if not key or "." not in key or ":" not in key:
        raise RuntimeError("Realtime provider is not configured")
    encoded = urllib.parse.quote(channel, safe="")
    # Ably has no per-message persist=false REST switch. Activity uses a
    # separate conversation-scoped channel and must not have a persistence rule.
    request = urllib.request.Request(
        f"https://rest.ably.io/channels/{encoded}/messages",
        data=json.dumps([{"name": event["type"], "data": event.get("data")}]).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    credentials = base64.b64encode(key.encode()).decode()
    request.add_header("Authorization", f"Basic {credentials}")
    try:
        with urllib.request.urlopen(request, timeout=3) as response:
            if response.status >= 300:
                raise RuntimeError("Realtime publication failed")
    except (urllib.error.URLError, TimeoutError) as exc:
        raise RuntimeError("Realtime publication failed") from exc


async def publish_event(conversation_id: int, event: dict[str, Any], *, ephemeral: bool = False) -> None:
    provider = provider_name()
    if provider == "ably":
        channel = f"conversation:{conversation_id}:activity" if ephemeral else f"conversation:{conversation_id}"
        try:
            await asyncio.to_thread(_ably_publish, channel, event, ephemeral=ephemeral)
        except (RuntimeError, urllib.error.URLError, TimeoutError):
            # SQL is authoritative; clients repair missed events from history on reconnect.
            logger.warning("Realtime publication failed; persisted state remains available for sync")
        return
    if provider != "local":
        return
    # Imported lazily to avoid a module cycle with the legacy socket route.
    from app.api.messages import manager

    await manager.broadcast(conversation_id, event)

