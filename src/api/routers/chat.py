from __future__ import annotations

import json
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from langchain_core.messages import BaseMessage
from loguru import logger
from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.agents.context import UserContext
from src.agents.inquiry.service import InquiryService, InquiryTurnResult
from src.agents.inquiry.service import get_inquiry_service as _get_inquiry_service
from src.agents.inquiry.state import InquiryPhase, InquiryState
from src.agents.supervisor_agent import get_supervisor_agent as _get_supervisor_agent
from src.core.config import get_settings

router = APIRouter(prefix="/api/v1/chat", tags=["chat"])


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    session_id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    message: str = Field(min_length=1, max_length=2000)
    patient_id: int | None = None

    @field_validator("message")
    @classmethod
    def message_must_not_be_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("message 不能为空")
        return value


class InquiryResponse(BaseModel):
    phase: str
    round: int
    max_rounds: int
    confirmed_symptoms: list[str]
    finished: bool
    debug: dict[str, Any] | None = None


class ChatResponse(BaseModel):
    reply: str
    session_id: str
    mode: Literal["inquiry", "supervisor"]
    inquiry: InquiryResponse | None = None


def get_inquiry_service() -> InquiryService:
    return _get_inquiry_service()


async def get_supervisor_agent_factory():
    """延迟取得 Supervisor，活跃问诊不会初始化该 Agent。"""
    return _get_supervisor_agent


def _context(req: ChatRequest) -> UserContext:
    return UserContext(user_id=req.user_id, session_id=req.session_id, patient_id=req.patient_id)


def _phase_value(phase: InquiryPhase | str) -> str:
    return phase.value if isinstance(phase, InquiryPhase) else str(phase)


def _inquiry_info(
    state: InquiryState,
    *,
    finished: bool,
    debug: bool,
) -> dict[str, Any]:
    details: dict[str, Any] = {
        "phase": _phase_value(state.phase),
        "round": state.round,
        "max_rounds": get_settings().INQUIRY_MAX_ROUNDS,
        "confirmed_symptoms": state.confirmed_symptoms,
        "finished": finished,
    }
    if debug:
        details["debug"] = {
            "candidates": [
                {"name": candidate.name, "confidence": candidate.confidence, "department": candidate.department}
                for candidate in state.candidate_diseases[:5]
            ]
        }
    return details


def _response_for_turn(turn: InquiryTurnResult, session_id: str, *, debug: bool) -> ChatResponse:
    return ChatResponse(
        reply=turn.reply,
        session_id=session_id,
        mode="inquiry",
        inquiry=InquiryResponse.model_validate(
            _inquiry_info(turn.state, finished=turn.finished, debug=debug)
        ),
    )


async def _invoke_supervisor(agent, req: ChatRequest):
    ctx = _context(req)
    config = {"configurable": {"thread_id": f"{req.user_id}:{req.session_id}"}}
    return await agent.ainvoke(
        {"messages": [{"role": "user", "content": req.message}]},
        config=config,
        context=ctx,
    )


@router.post("", response_model=ChatResponse, response_model_exclude_unset=True)
async def chat(
    req: ChatRequest,
    inquiry_service: InquiryService = Depends(get_inquiry_service),
    supervisor_agent_factory=Depends(get_supervisor_agent_factory),
):
    try:
        ctx = _context(req)
        debug = get_settings().APP_DEBUG
        if await inquiry_service.is_active(ctx):
            turn = await inquiry_service.handle_turn(ctx, req.message)
            return _response_for_turn(turn, req.session_id, debug=debug)

        supervisor_agent = await supervisor_agent_factory()
        result = await _invoke_supervisor(supervisor_agent, req)
        reply = str(result["messages"][-1].content)
        if await inquiry_service.is_active(ctx):
            state = await inquiry_service.get_state(ctx)
            if state:
                return ChatResponse(
                    reply=reply,
                    session_id=req.session_id,
                    mode="inquiry",
                    inquiry=InquiryResponse.model_validate(
                        _inquiry_info(state, finished=False, debug=debug)
                    ),
                )
        return ChatResponse(reply=reply, session_id=req.session_id, mode="supervisor", inquiry=None)
    except Exception as exc:
        logger.exception("chat 接口异常：{}", exc)
        raise HTTPException(status_code=500, detail="服务暂时不可用，请稍后再试") from exc


def _event(payload: dict[str, Any]) -> str:
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


@router.post("/stream")
async def chat_stream(
    req: ChatRequest,
    inquiry_service: InquiryService = Depends(get_inquiry_service),
    supervisor_agent_factory=Depends(get_supervisor_agent_factory),
):
    async def event_generator():
        ctx = _context(req)
        debug = get_settings().APP_DEBUG
        try:
            if await inquiry_service.is_active(ctx):
                turn = await inquiry_service.handle_turn(ctx, req.message)
                yield _event({"type": "token", "content": turn.reply})
                mode = "inquiry"
                inquiry = _inquiry_info(turn.state, finished=turn.finished, debug=debug)
            else:
                config = {"configurable": {"thread_id": f"{req.user_id}:{req.session_id}"}}
                supervisor_agent = await supervisor_agent_factory()
                async for chunk in supervisor_agent.astream(
                    {"messages": [{"role": "user", "content": req.message}]},
                    config=config,
                    context=ctx,
                    stream_mode="messages",
                ):
                    message: BaseMessage | None = chunk[0] if isinstance(chunk, tuple) else chunk
                    content = getattr(message, "content", None)
                    if content:
                        yield _event({"type": "token", "content": content})
                if await inquiry_service.is_active(ctx):
                    state = await inquiry_service.get_state(ctx)
                    mode = "inquiry"
                    inquiry = _inquiry_info(state, finished=False, debug=debug) if state else None
                else:
                    mode = "supervisor"
                    inquiry = None
            done: dict[str, Any] = {
                "type": "done",
                "session_id": req.session_id,
                "mode": mode,
                "inquiry": inquiry,
            }
            yield _event(done)
        except Exception as exc:
            logger.exception("chat/stream 接口异常：{}", exc)
            yield _event({"type": "error", "message": "服务暂时不可用，请稍后再试"})

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
