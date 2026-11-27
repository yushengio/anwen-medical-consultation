from __future__ import annotations

from collections.abc import Iterable
from typing import Literal

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langgraph.graph import END, StateGraph
from loguru import logger
from pydantic import BaseModel, Field

from src.agents.inquiry.messages import (
    BOOKING_DECLINED,
    BOOKING_REASK,
    CLARIFY_EXHAUSTED_MESSAGE,
    EMERGENCY_MESSAGE,
    EXIT_MESSAGE,
    NO_MATCH_MESSAGE,
    confidence_level,
    render_conclusion,
    render_symptom_questions,
    resolve_department,
)
from src.agents.inquiry.ports import Appointment, ConsultationCreate
from src.agents.inquiry.rules import (
    BookingIntent,
    Candidate,
    booking_intent,
    check_convergence,
    contains_exit_word,
    find_emergency_keyword,
    select_question_symptoms,
    split_long_term_memory,
    weighted_confidence,
)
from src.agents.inquiry.state import CandidateDisease, InquiryPhase, InquiryResult, InquiryState, PatientContext
from src.agents.inquiry.symptom_normalizer import SymptomsOutput


class AnswerParse(BaseModel):
    confirmed: list[str] = Field(default_factory=list)
    denied: list[str] = Field(default_factory=list)
    unsure: list[str] = Field(default_factory=list)
    new_symptoms: list[str] = Field(default_factory=list)


class BookingDecision(BaseModel):
    intent: Literal["yes", "no", "unclear"]


class EmergencyCheck(BaseModel):
    is_emergency: bool
    reason: str = ""


class HumanizedSymptoms(BaseModel):
    symptoms: list[str]


class BriefExplanation(BaseModel):
    explanation: str


def _last_user_message(messages: Iterable[BaseMessage]) -> str:
    return next((str(message.content) for message in reversed(list(messages)) if isinstance(message, HumanMessage)), "")


def _rule_candidate(candidate: CandidateDisease) -> Candidate:
    return Candidate(
        candidate.name,
        tuple(candidate.all_symptoms),
        candidate.confidence,
        candidate.easy_get,
    )


def _weight_candidates(state: InquiryState, candidates: list[CandidateDisease]) -> list[CandidateDisease]:
    rules_candidates = [_rule_candidate(candidate) for candidate in candidates]
    context = state.patient_context
    for candidate in candidates:
        candidate.confidence = weighted_confidence(
            candidate.base_confidence,
            candidate.name,
            rules_candidates,
            state.denied_symptoms,
            medical_history=context.medical_history,
            long_term_memories=context.long_term_memories,
            age=context.age,
            gender=context.gender,
            easy_get=candidate.easy_get,
        )
    return sorted(candidates, key=lambda candidate: (-candidate.confidence, candidate.name))


async def _normalize_new_symptoms(state: InquiryState, names: list[str], deps) -> tuple[list[str], list[str]]:
    matched, unmatched = await deps.graph_repo.match_symptoms(names)
    if not unmatched:
        return matched, []
    mapped, still_unmatched = await deps.symptom_index.nearest(
        unmatched, deps.settings.SYMPTOM_SIMILARITY_THRESHOLD
    )
    return matched + list(mapped.values()), still_unmatched


async def _save_terminal_record(state: InquiryState, deps, *, status: str, urgency: str = "normal") -> int | None:
    return await deps.consultation_repo.create(
        ConsultationCreate(
            patient_id=state.patient_context.patient_id,
            session_id=state.session_id,
            chief_complaint="、".join(state.confirmed_symptoms[:5]) or _last_user_message(state.messages),
            diagnosis=state.result.primary_disease if state.result else None,
            department=state.result.department if state.result else None,
            urgency_level=urgency,
            status=status,
            inquiry_result=state.result.model_dump(mode="json") if state.result else None,
        )
    )


async def _finish_with_candidates(state: InquiryState, deps, candidates: list[CandidateDisease]) -> dict:
    candidates = _weight_candidates(state, candidates)
    should_conclude, force_conclude, low_discrimination = check_convergence(
        [_rule_candidate(candidate) for candidate in candidates],
        state.confirmed_symptoms,
        bool(state.asked_symptoms),
        state.round,
        deps.settings.INQUIRY_MAX_ROUNDS,
    )
    if not candidates:
        state.phase = InquiryPhase.END
        state.candidate_diseases = []
        state.result = InquiryResult(
            patient_id=state.patient_context.patient_id,
            confirmed_symptoms=state.confirmed_symptoms,
            denied_symptoms=state.denied_symptoms,
            unmatched_symptoms=state.unmatched_symptoms,
            total_rounds=state.round,
            session_id=state.session_id,
        )
        state.consultation_id = await _save_terminal_record(state, deps, status="no_match")
        state.messages.append(AIMessage(content=NO_MATCH_MESSAGE))
        return state.model_dump()

    state.candidate_diseases = candidates
    if should_conclude:
        state.force_conclude = force_conclude
        state.low_discrimination = low_discrimination
        return await _conclude(state, deps)

    questions = select_question_symptoms(
        [_rule_candidate(candidate) for candidate in candidates],
        state.confirmed_symptoms,
        state.denied_symptoms,
        state.asked_symptoms,
        deps.settings.INQUIRY_MAX_ASK_PER_ROUND,
    )
    if questions and state.round < deps.settings.INQUIRY_MAX_ROUNDS:
        try:
            rendered = await deps.llm_fast.with_structured_output(HumanizedSymptoms).ainvoke(
                [SystemMessage(content=f"把这些症状改成患者容易理解的简短说法，保持一一对应：{questions}")]
            )
            humanized = rendered.symptoms
            if len(humanized) != len(questions):
                humanized = questions
        except Exception:
            humanized = questions
        state.pending_ask_symptoms = questions
        state.asked_symptoms = list(dict.fromkeys([*state.asked_symptoms, *questions]))
        state.round += 1
        state.phase = InquiryPhase.SYMPTOM_CONFIRM
        state.messages.append(AIMessage(content=render_symptom_questions(humanized)))
        return state.model_dump()

    state.force_conclude = True
    state.low_discrimination = False
    return await _conclude(state, deps)


async def _conclude(state: InquiryState, deps) -> dict:
    candidates = _weight_candidates(state, state.candidate_diseases)
    if not candidates:
        return await _finish_with_candidates(state, deps, candidates)
    top = candidates[0]
    suspected = [candidate.name for candidate in candidates[1:5]]
    department = resolve_department(top.department, candidates)
    explanation = ""
    try:
        response = await deps.llm_strong.with_structured_output(BriefExplanation).ainvoke(
            [SystemMessage(content=(
                f"用不超过150字解释症状为何建议就诊{department}。不给用药建议，不用确诊或就是等确定措辞。"
                f"症状={state.confirmed_symptoms}，候选疾病={top.name}"
            ))]
        )
        explanation = response.explanation[:150]
    except Exception as exc:
        logger.info("问诊结论简要说明生成失败，省略该段：{}", exc)

    result = InquiryResult(
        patient_id=state.patient_context.patient_id,
        patient_context=state.patient_context.model_dump(mode="json"),
        confirmed_symptoms=state.confirmed_symptoms,
        denied_symptoms=state.denied_symptoms,
        unmatched_symptoms=state.unmatched_symptoms,
        primary_disease=top.name,
        primary_confidence=top.confidence,
        suspected_diseases=suspected,
        department=department,
        recommended_checks=top.checks[:5],
        total_rounds=state.round,
        session_id=state.session_id,
        force_conclude=state.force_conclude,
        low_discrimination=state.low_discrimination,
    )
    state.result = result
    state.consultation_id = await deps.consultation_repo.create(
        ConsultationCreate(
            patient_id=result.patient_id,
            session_id=result.session_id,
            chief_complaint="、".join(result.confirmed_symptoms[:5]),
            diagnosis=result.primary_disease,
            department=result.department,
            urgency_level=result.urgency_level,
            status="pending_booking",
            inquiry_result=result.model_dump(mode="json"),
        )
    )
    state.phase = InquiryPhase.AWAIT_BOOKING
    state.messages.append(AIMessage(content=render_conclusion(
        result.confirmed_symptoms,
        result.primary_disease,
        confidence_level(result.primary_confidence),
        result.suspected_diseases,
        result.department,
        result.recommended_checks,
        explanation,
        result.unmatched_symptoms,
        result.force_conclude,
        result.low_discrimination,
    )))
    return state.model_dump()


async def _handle_booking(state: InquiryState, message: str, deps) -> dict:
    intent = booking_intent(message)
    if intent is BookingIntent.UNCLEAR:
        try:
            parsed = await deps.llm_fast.with_structured_output(BookingDecision).ainvoke(
                [SystemMessage(content=f"判断用户是否同意挂号，只返回 yes/no/unclear：{message}")]
            )
            intent = BookingIntent(parsed.intent)
        except Exception:
            intent = BookingIntent.UNCLEAR
    if intent is BookingIntent.YES and state.result:
        appointment: Appointment = await deps.appointment_service.book(state.result)
        appointment_data = appointment.__dict__
        await deps.consultation_repo.update_status(
            state.consultation_id or 0, "booked", appointment_data
        )
        reply = (
            f"已为您成功预约挂号！\n预约号：{appointment.appointment_id}\n"
            f"就诊科室：{appointment.department}\n就诊医生：{appointment.doctor_name}\n"
            f"就诊时间：{appointment.date} {appointment.time_slot}\n"
            f"就诊序号：第 {appointment.queue_number} 号\n挂号费：{appointment.fee:g} 元\n"
            "请提前 15 分钟到诊室门口等候，祝您早日康复。（演示系统，模拟挂号）"
        )
        state.phase = InquiryPhase.END
    elif intent is BookingIntent.NO or state.booking_reask >= 1:
        await deps.consultation_repo.update_status(state.consultation_id or 0, "declined")
        reply = BOOKING_DECLINED
        state.phase = InquiryPhase.END
    else:
        state.booking_reask += 1
        reply = BOOKING_REASK
    state.messages.append(AIMessage(content=reply))
    return state.model_dump()


async def _process_turn(state: InquiryState, deps) -> dict:
    message = _last_user_message(state.messages)
    if contains_exit_word(message):
        state.phase = InquiryPhase.END
        state.messages.append(AIMessage(content=EXIT_MESSAGE))
        return state.model_dump()
    clean_message, long_term_memories = split_long_term_memory(message)
    emergency = find_emergency_keyword(clean_message)
    if emergency:
        state.result = InquiryResult(
            patient_id=state.patient_context.patient_id,
            patient_context=state.patient_context.model_dump(mode="json"),
            confirmed_symptoms=state.confirmed_symptoms,
            denied_symptoms=state.denied_symptoms,
            unmatched_symptoms=state.unmatched_symptoms,
            total_rounds=state.round,
            session_id=state.session_id,
            urgency_level="emergency",
        )
        state.consultation_id = await _save_terminal_record(state, deps, status="emergency", urgency="emergency")
        state.phase = InquiryPhase.END
        state.messages.append(AIMessage(content=EMERGENCY_MESSAGE))
        return state.model_dump()
    if state.phase is InquiryPhase.NEW:
        try:
            emergency_result = await deps.llm_fast.with_structured_output(EmergencyCheck).ainvoke(
                [SystemMessage(content=f"判断以下症状描述是否属于急症。只判断是否需立即急诊，不做诊断：{clean_message}")]
            )
            if emergency_result.is_emergency:
                state.result = InquiryResult(
                    patient_id=state.patient_context.patient_id,
                    patient_context=state.patient_context.model_dump(mode="json"),
                    session_id=state.session_id,
                    urgency_level="emergency",
                )
                state.consultation_id = await _save_terminal_record(
                    state, deps, status="emergency", urgency="emergency"
                )
                state.phase = InquiryPhase.END
                state.messages.append(AIMessage(content=EMERGENCY_MESSAGE))
                return state.model_dump()
        except Exception as exc:
            logger.info("首轮结构化急症判断失败，继续按规则和问诊流程处理：{}", exc)
    if state.phase is InquiryPhase.AWAIT_BOOKING:
        return await _handle_booking(state, message, deps)

    if state.phase is InquiryPhase.SYMPTOM_CONFIRM:
        unmatched_only = False
        try:
            parsed = await deps.llm_fast.with_structured_output(AnswerParse).ainvoke(
                [SystemMessage(content=f"本轮询问症状={state.pending_ask_symptoms}。解析用户回答：{message}")]
            )
            allowed = set(state.pending_ask_symptoms)
            confirmed = [name for name in parsed.confirmed if name in allowed]
            unsure = [name for name in parsed.unsure if name in allowed]
            denied = [name for name in parsed.denied if name in allowed]
            unspecified = allowed - set(confirmed) - set(unsure) - set(denied)
            denied.extend(sorted(unspecified))
            new_symptoms = parsed.new_symptoms
        except Exception:
            confirmed, denied, new_symptoms = [], [], []
            unsure = list(state.pending_ask_symptoms)
        state.confirmed_symptoms = list(dict.fromkeys([*state.confirmed_symptoms, *confirmed]))
        state.denied_symptoms = list(dict.fromkeys([*state.denied_symptoms, *denied]))
        state.unsure_symptoms = list(dict.fromkeys([*state.unsure_symptoms, *unsure]))
        if new_symptoms:
            normalized, unmatched = await _normalize_new_symptoms(state, new_symptoms, deps)
            state.confirmed_symptoms = list(dict.fromkeys([*state.confirmed_symptoms, *normalized]))
            state.unmatched_symptoms = list(dict.fromkeys([*state.unmatched_symptoms, *unmatched]))
        state.pending_ask_symptoms = []
    else:
        unmatched_only = False
        if state.phase is InquiryPhase.NEW:
            context = await deps.consultation_repo.load_patient_context(state.patient_context.patient_id)
            state.patient_context = context.model_copy(update={
                "long_term_memories": state.patient_context.long_term_memories,
                "patient_id": state.patient_context.patient_id,
            })
        state.patient_context.long_term_memories.extend(long_term_memories)
        if state.clarify_streak >= 3:
            state.phase = InquiryPhase.END
            state.messages.append(AIMessage(content=CLARIFY_EXHAUSTED_MESSAGE))
            return state.model_dump()
        try:
            extracted = await deps.llm_fast.with_structured_output(SymptomsOutput).ainvoke(
                [SystemMessage(content=f"从用户消息提取并标准化医学症状，无症状返回空列表：{clean_message}")]
            )
            symptom_names = [name.strip() for name in extracted.symptoms if name.strip()]
        except Exception:
            symptom_names = []
        normalized, unmatched = await _normalize_new_symptoms(state, symptom_names, deps)
        state.confirmed_symptoms = list(dict.fromkeys([*state.confirmed_symptoms, *normalized]))
        state.unmatched_symptoms = list(dict.fromkeys([*state.unmatched_symptoms, *unmatched]))
        unmatched_only = bool(symptom_names and not normalized and unmatched)

    if not state.confirmed_symptoms:
        if unmatched_only:
            state.phase = InquiryPhase.NEW
            return await _finish_with_candidates(state, deps, [])
        state.clarify_streak += 1
        state.phase = InquiryPhase.CLARIFY
        state.round += 1
        state.messages.append(AIMessage(content="请您再描述一下具体不舒服的部位、感觉和持续时间。"))
        return state.model_dump()

    state.clarify_streak = 0
    candidates = await deps.graph_repo.query_candidates(state.confirmed_symptoms, top_k=10)
    state.phase = InquiryPhase.NEW
    return await _finish_with_candidates(state, deps, candidates)


def build_inquiry_graph(deps):
    graph = StateGraph(InquiryState)

    async def process(state: InquiryState):
        return await _process_turn(state, deps)

    graph.add_node("process_turn", process)
    graph.set_entry_point("process_turn")
    graph.add_edge("process_turn", END)
    return graph.compile()


async def run_inquiry_turn(
    state: InquiryState, message: str, deps
) -> InquiryState:
    compiled = getattr(deps, "compiled_graph", None) or build_inquiry_graph(deps)
    updated = await compiled.ainvoke({
        **state.model_dump(mode="python"),
        "messages": [*state.messages, HumanMessage(content=message)],
    })
    return InquiryState.model_validate(updated)


def build_inquiry_deps(db_session=None):
    """旧 Supervisor 工具入口的过渡工厂；P2-5 会统一到 service。"""
    from src.agents.inquiry.deps import get_inquiry_deps

    return get_inquiry_deps()


async def run_inquiry(
    user_message: str,
    thread_id: str,
    deps,
    existing_state: InquiryState | None = None,
    user_id: str | None = None,
    long_term_memories: list[str] | None = None,
) -> tuple[str, InquiryState]:
    state = existing_state or InquiryState(
        phase=InquiryPhase.NEW,
        user_id=user_id or "anonymous",
        session_id=thread_id,
        patient_context=PatientContext(
            patient_id=int(user_id) if user_id and user_id.isdigit() else None,
            long_term_memories=long_term_memories or [],
        ),
    )
    state = await run_inquiry_turn(state, user_message, deps)
    reply = next((str(message.content) for message in reversed(state.messages) if isinstance(message, AIMessage)), "")
    return reply, state
