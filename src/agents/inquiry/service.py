from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

from langchain_core.messages import AIMessage

from src.agents.context import UserContext
from src.agents.inquiry.deps import InquiryDeps, get_inquiry_deps
from src.agents.inquiry.graph import run_inquiry_turn
from src.agents.inquiry.state import InquiryPhase, InquiryState, PatientContext


@dataclass
class InquiryTurnResult:
    reply: str
    phase: InquiryPhase
    round: int
    finished: bool
    state: InquiryState


class InquiryService:
    def __init__(self, deps: InquiryDeps):
        self.deps = deps
        self.store = deps.session_store

    async def is_active(self, ctx: UserContext) -> bool:
        return await self.store.is_active(ctx)

    async def get_state(self, ctx: UserContext) -> InquiryState | None:
        return await self.store.load(ctx)

    async def handle_turn(
        self, ctx: UserContext, message: str, *, start: bool = False
    ) -> InquiryTurnResult:
        token = await self.store.acquire_lock(ctx)
        if token is None:
            state = await self.store.load(ctx)
            if state is None:
                state = InquiryState(user_id=ctx.user_id, session_id=ctx.session_id,
                                     patient_context=PatientContext(patient_id=ctx.patient_id))
            return InquiryTurnResult(
                "上一条消息还在处理中，请稍后再发送。", state.phase, state.round,
                state.phase is InquiryPhase.END, state,
            )
        try:
            return await self._handle_locked_turn(ctx, message, start=start)
        finally:
            await self.store.release_lock(ctx, token)

    async def _handle_locked_turn(
        self, ctx: UserContext, message: str, *, start: bool = False
    ) -> InquiryTurnResult:
        if start:
            await self.store.clear(ctx)
            state = InquiryState(
                user_id=ctx.user_id,
                session_id=ctx.session_id,
                phase=InquiryPhase.NEW,
                patient_context=PatientContext(patient_id=ctx.patient_id),
            )
        else:
            state = await self.store.load(ctx)
            if state is None:
                state = InquiryState(
                    user_id=ctx.user_id,
                    session_id=ctx.session_id,
                    phase=InquiryPhase.NEW,
                    patient_context=PatientContext(patient_id=ctx.patient_id),
                )
        new_state = await run_inquiry_turn(state, message, self.deps)
        finished = new_state.phase is InquiryPhase.END
        if finished:
            await self.store.clear(ctx)
        else:
            await self.store.save(ctx, new_state)
        reply = next(
            (str(item.content) for item in reversed(new_state.messages) if isinstance(item, AIMessage)),
            "",
        )
        return InquiryTurnResult(reply, new_state.phase, new_state.round, finished, new_state)


@lru_cache(maxsize=1)
def get_inquiry_service() -> InquiryService:
    return InquiryService(get_inquiry_deps())
