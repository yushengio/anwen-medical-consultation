from __future__ import annotations

import json
from typing import Any

from langchain_core.messages import messages_from_dict, messages_to_dict
from redis.asyncio import Redis

from src.agents.context import UserContext
from src.agents.inquiry.state import InquiryState
from src.core.config import get_settings


class InquirySessionStore:
    def __init__(self, redis: Redis, ttl: int | None = None):
        self.redis = redis
        self.ttl = ttl or get_settings().INQUIRY_SESSION_TTL

    @staticmethod
    def key(ctx: UserContext) -> str:
        return f"inquiry:state:{ctx.user_id}:{ctx.session_id}"

    async def load(self, ctx: UserContext) -> InquiryState | None:
        raw = await self.redis.get(self.key(ctx))
        if raw is None:
            return None
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8")
        payload = json.loads(raw)
        payload["messages"] = messages_from_dict(payload.get("messages", []))
        return InquiryState.model_validate(payload)

    async def save(self, ctx: UserContext, state: InquiryState) -> None:
        payload: dict[str, Any] = state.model_dump(mode="json")
        payload["messages"] = messages_to_dict(state.messages)
        if payload.get("handoff_payload") is not None:
            payload["handoff_payload"] = state.handoff_payload.model_dump(mode="json")
        await self.redis.set(self.key(ctx), json.dumps(payload, ensure_ascii=False), ex=self.ttl)

    async def clear(self, ctx: UserContext) -> None:
        await self.redis.delete(self.key(ctx))

    async def is_active(self, ctx: UserContext) -> bool:
        return bool(await self.redis.exists(self.key(ctx)))
