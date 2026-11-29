from __future__ import annotations

from collections.abc import Iterable
from functools import partial
from typing import Literal

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langgraph.graph import END, StateGraph
from loguru import logger
from pydantic import BaseModel, Field

from src.agents.inquiry import prompts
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
from src.agents.inquiry.state import CandidateDisease, InquiryPhase, InquiryResult, InquiryState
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


SAFE_SYMPTOM_WORDING = {
    "头痛": "头疼",
    "发热": "发烧",
    "发热伴寒战": "发烧并发冷",
    "流涕": "流鼻涕",
    "咽痛": "嗓子疼",
    "咽喉干燥及灼热感": "嗓子干、发烫",
    "乏力": "没力气",
    "肌肉酸痛": "肌肉疼",
    "腹痛": "肚子疼",
    "腹泻": "拉肚子",
    "恶心": "想吐",
    "畏光": "怕光",
}

# 这些泛化描述缺少部位、性质等具体症状，模型返回它们时仍应继续澄清。
NON_SPECIFIC_SYMPTOMS = {"不适", "不舒服", "身体不适", "全身不适", "难受"}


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
    candidates = [candidate.model_copy(deep=True) for candidate in candidates]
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


class InquiryGraphState(InquiryState):
    """仅本轮内部使用的路由字段，不写入持久化状态。"""

    unmatched_only: bool = False
    conclude_now: bool = False


async def exit_check(state: InquiryGraphState, deps) -> dict:
    logger.info("节点① 退出检查 | session={} round={}", state.session_id, state.round)
    if not contains_exit_word(_last_user_message(state.messages)):
        return {"phase": state.phase}
    if state.phase is InquiryPhase.AWAIT_BOOKING and state.consultation_id is not None:
        await deps.consultation_repo.update_status(state.consultation_id, "declined")
    return {"phase": InquiryPhase.END, "messages": [AIMessage(content=EXIT_MESSAGE)]}


def route_after_exit(state: InquiryGraphState) -> str:
    return END if state.phase is InquiryPhase.END else "emergency_check"


async def emergency_check(state: InquiryGraphState, deps) -> dict:
    logger.info("节点② 急症检查 | session={} round={}", state.session_id, state.round)
    message, _ = split_long_term_memory(_last_user_message(state.messages))
    emergency = bool(find_emergency_keyword(message))
    if not emergency and state.phase is InquiryPhase.NEW:
        try:
            response = await deps.llm_fast.with_structured_output(EmergencyCheck).ainvoke(
                [SystemMessage(content=prompts.emergency_prompt(message))]
            )
            emergency = response.is_emergency
        except Exception as exc:
            logger.info("首轮结构化急症判断失败，继续按规则和问诊流程处理：{}", exc)
    if not emergency:
        return {"phase": state.phase}
    result = InquiryResult(
        patient_id=state.patient_context.patient_id,
        patient_context=state.patient_context.model_dump(mode="json"),
        confirmed_symptoms=state.confirmed_symptoms,
        denied_symptoms=state.denied_symptoms,
        unmatched_symptoms=state.unmatched_symptoms,
        total_rounds=state.round,
        session_id=state.session_id,
        urgency_level="emergency",
    )
    consultation_id = state.consultation_id
    if state.phase is InquiryPhase.AWAIT_BOOKING:
        if consultation_id is not None:
            await deps.consultation_repo.update_status(consultation_id, "emergency", urgency_level="emergency")
    else:
        consultation_id = await _save_terminal_record(
            state.model_copy(update={"result": result}), deps, status="emergency", urgency="emergency"
        )
    return {"result": result, "consultation_id": consultation_id, "phase": InquiryPhase.END,
            "messages": [AIMessage(content=EMERGENCY_MESSAGE)]}


def route_after_emergency(state: InquiryGraphState) -> str:
    return END if state.phase is InquiryPhase.END else "dispatch"


async def dispatch(state: InquiryGraphState) -> dict:
    logger.info("节点③ 阶段分发 | session={} round={}", state.session_id, state.round)
    return {"phase": state.phase}


def route_phase(state: InquiryGraphState) -> str:
    return {
        InquiryPhase.NEW: "load_context",
        InquiryPhase.CLARIFY: "extract_symptoms",
        InquiryPhase.SYMPTOM_CONFIRM: "parse_answer",
        InquiryPhase.AWAIT_BOOKING: "booking",
    }[state.phase]


async def load_context(state: InquiryGraphState, deps) -> dict:
    logger.info("节点④ 加载患者上下文 | session={} round={}", state.session_id, state.round)
    context = await deps.consultation_repo.load_patient_context(state.patient_context.patient_id)
    return {"patient_context": context.model_copy(update={
        "patient_id": state.patient_context.patient_id,
        "long_term_memories": list(state.patient_context.long_term_memories),
    })}


async def extract_symptoms(state: InquiryGraphState, deps) -> dict:
    logger.info("节点⑤ 提取症状 | session={} round={}", state.session_id, state.round)
    message, memories = split_long_term_memory(_last_user_message(state.messages))
    try:
        response = await deps.llm_fast.with_structured_output(SymptomsOutput).ainvoke(
            [SystemMessage(content=prompts.extraction_prompt(message))]
        )
        names = [name.strip() for name in response.symptoms
                 if name.strip() and name.strip() not in NON_SPECIFIC_SYMPTOMS]
    except Exception:
        names = []
    normalized, unmatched = await _normalize_new_symptoms(state, names, deps)
    return {
        "confirmed_symptoms": list(dict.fromkeys([*state.confirmed_symptoms, *normalized])),
        "unmatched_symptoms": list(dict.fromkeys([*state.unmatched_symptoms, *unmatched])),
        "patient_context": state.patient_context.model_copy(update={
            "long_term_memories": [*state.patient_context.long_term_memories, *memories],
        }),
        "unmatched_only": bool(names and not normalized and unmatched),
    }


def route_after_extraction(state: InquiryGraphState) -> str:
    if state.confirmed_symptoms:
        return "query_candidates"
    return "no_match" if state.unmatched_only else "clarify"


async def clarify(state: InquiryGraphState) -> dict:
    logger.info("节点⑥ 澄清症状 | session={} round={}", state.session_id, state.round)
    if state.clarify_streak >= 3:
        return {"phase": InquiryPhase.END, "messages": [AIMessage(content=CLARIFY_EXHAUSTED_MESSAGE)]}
    return {"phase": InquiryPhase.CLARIFY, "clarify_streak": state.clarify_streak + 1,
            "round": state.round + 1,
            "messages": [AIMessage(content="请您再描述一下具体不舒服的部位、感觉和持续时间。")]}


async def parse_answer(state: InquiryGraphState, deps) -> dict:
    logger.info("节点⑦ 解析症状回答 | session={} round={}", state.session_id, state.round)
    message = _last_user_message(state.messages)
    try:
        parsed = await deps.llm_fast.with_structured_output(AnswerParse).ainvoke(
            [SystemMessage(content=prompts.answer_prompt(state.pending_ask_symptoms, message))]
        )
        allowed = set(state.pending_ask_symptoms)
        confirmed = [name for name in parsed.confirmed if name in allowed]
        unsure = [name for name in parsed.unsure if name in allowed]
        denied = [name for name in parsed.denied if name in allowed]
        denied.extend(sorted(allowed - set(confirmed) - set(unsure) - set(denied)))
        new_symptoms = parsed.new_symptoms
    except Exception:
        confirmed, denied, new_symptoms = [], [], []
        unsure = list(state.pending_ask_symptoms)
    normalized, unmatched = (await _normalize_new_symptoms(state, new_symptoms, deps)
                             if new_symptoms else ([], []))
    return {
        "confirmed_symptoms": list(dict.fromkeys([*state.confirmed_symptoms, *confirmed, *normalized])),
        "denied_symptoms": list(dict.fromkeys([*state.denied_symptoms, *denied])),
        "unsure_symptoms": list(dict.fromkeys([*state.unsure_symptoms, *unsure])),
        "unmatched_symptoms": list(dict.fromkeys([*state.unmatched_symptoms, *unmatched])),
        "pending_ask_symptoms": [],
    }


async def query_candidates(state: InquiryGraphState, deps) -> dict:
    logger.info("节点⑧ 查询候选疾病 | session={} round={}", state.session_id, state.round)
    candidates = _weight_candidates(state, await deps.graph_repo.query_candidates(state.confirmed_symptoms, top_k=10))
    should_conclude, force_conclude, low_discrimination = check_convergence(
        [_rule_candidate(candidate) for candidate in candidates], state.confirmed_symptoms,
        bool(state.asked_symptoms), state.round, deps.settings.INQUIRY_MAX_ROUNDS,
    )
    questions = []
    if candidates and not should_conclude:
        questions = select_question_symptoms(
            [_rule_candidate(candidate) for candidate in candidates], state.confirmed_symptoms,
            state.denied_symptoms, state.asked_symptoms, deps.settings.INQUIRY_MAX_ASK_PER_ROUND,
        )
        if not questions or state.round >= deps.settings.INQUIRY_MAX_ROUNDS:
            should_conclude, force_conclude, low_discrimination = True, True, False
    return {"candidate_diseases": candidates, "clarify_streak": 0, "phase": InquiryPhase.NEW,
            "pending_ask_symptoms": questions, "conclude_now": should_conclude,
            "force_conclude": force_conclude, "low_discrimination": low_discrimination}


def route_after_query(state: InquiryGraphState) -> str:
    if not state.candidate_diseases:
        return "no_match"
    return "conclude" if state.conclude_now else "ask"


async def ask(state: InquiryGraphState, deps) -> dict:
    logger.info("节点⑨ 发出症状追问 | session={} round={}", state.session_id, state.round)
    questions = state.pending_ask_symptoms
    try:
        response = await deps.llm_fast.with_structured_output(HumanizedSymptoms).ainvoke(
            [SystemMessage(content=prompts.humanization_prompt(questions))]
        )
        humanized = response.symptoms if len(response.symptoms) == len(questions) else questions
        humanized = [SAFE_SYMPTOM_WORDING.get(term)
                     or (wording if term in wording or wording in term else term)
                     for term, wording in zip(questions, humanized)]
    except Exception:
        humanized = questions
    return {"phase": InquiryPhase.SYMPTOM_CONFIRM, "round": state.round + 1,
            "asked_symptoms": list(dict.fromkeys([*state.asked_symptoms, *questions])),
            "messages": [AIMessage(content=render_symptom_questions(humanized))]}


async def conclude(state: InquiryGraphState, deps) -> dict:
    logger.info("节点⑩ 生成分诊结论 | session={} round={}", state.session_id, state.round)
    candidates = _weight_candidates(state, state.candidate_diseases)
    top = candidates[0]
    suspected = [candidate.name for candidate in candidates[1:5]]
    department = resolve_department(top.department, candidates)
    explanation = ""
    try:
        response = await deps.llm_strong.with_structured_output(BriefExplanation).ainvoke(
            [SystemMessage(content=prompts.explanation_prompt(department, state.confirmed_symptoms, top.name))]
        )
        explanation = response.explanation[:150]
    except Exception as exc:
        logger.info("问诊结论简要说明生成失败，省略该段：{}", exc)
    result = InquiryResult(
        patient_id=state.patient_context.patient_id,
        patient_context=state.patient_context.model_dump(mode="json"),
        confirmed_symptoms=state.confirmed_symptoms, denied_symptoms=state.denied_symptoms,
        unmatched_symptoms=state.unmatched_symptoms, primary_disease=top.name,
        primary_confidence=top.confidence, suspected_diseases=suspected, department=department,
        recommended_checks=top.checks[:5], total_rounds=state.round, session_id=state.session_id,
        force_conclude=state.force_conclude, low_discrimination=state.low_discrimination,
    )
    consultation_id = await _save_terminal_record(state.model_copy(update={"result": result}), deps, status="pending_booking")
    reply = render_conclusion(
        result.confirmed_symptoms, result.primary_disease, confidence_level(result.primary_confidence),
        result.suspected_diseases, result.department, result.recommended_checks, explanation,
        result.unmatched_symptoms, result.force_conclude, result.low_discrimination,
    )
    return {"result": result, "consultation_id": consultation_id, "phase": InquiryPhase.AWAIT_BOOKING,
            "messages": [AIMessage(content=reply)]}


async def no_match(state: InquiryGraphState, deps) -> dict:
    logger.info("节点⑪ 处理无匹配 | session={} round={}", state.session_id, state.round)
    result = InquiryResult(
        patient_id=state.patient_context.patient_id, confirmed_symptoms=state.confirmed_symptoms,
        denied_symptoms=state.denied_symptoms, unmatched_symptoms=state.unmatched_symptoms,
        total_rounds=state.round, session_id=state.session_id,
    )
    consultation_id = await _save_terminal_record(state.model_copy(update={"result": result}), deps, status="no_match")
    return {"result": result, "consultation_id": consultation_id, "candidate_diseases": [],
            "phase": InquiryPhase.END, "messages": [AIMessage(content=NO_MATCH_MESSAGE)]}


async def booking(state: InquiryGraphState, deps) -> dict:
    logger.info("节点⑫ 确认模拟挂号 | session={} round={}", state.session_id, state.round)
    message = _last_user_message(state.messages)
    intent = booking_intent(message)
    if intent is BookingIntent.UNCLEAR:
        try:
            parsed = await deps.llm_fast.with_structured_output(BookingDecision).ainvoke(
                [SystemMessage(content=prompts.booking_prompt(message))]
            )
            intent = BookingIntent(parsed.intent)
        except Exception:
            intent = BookingIntent.UNCLEAR
    consultation_id = state.consultation_id
    if (intent in (BookingIntent.YES, BookingIntent.NO) or state.booking_reask >= 1) and consultation_id is None:
        if state.result:
            consultation_id = await _save_terminal_record(state, deps, status="pending_booking", urgency=state.result.urgency_level)
        if consultation_id is None:
            logger.warning("挂号确认无法补建问诊记录 | session={}", state.session_id)
    if intent is BookingIntent.YES and state.result:
        appointment: Appointment = await deps.appointment_service.book(state.result)
        if consultation_id is not None:
            await deps.consultation_repo.update_status(consultation_id, "booked", appointment.__dict__)
        reply = (
            f"已为您成功预约挂号！\n预约号：{appointment.appointment_id}\n"
            f"就诊科室：{appointment.department}\n就诊医生：{appointment.doctor_name}\n"
            f"就诊时间：{appointment.date} {appointment.time_slot}\n"
            f"就诊序号：第 {appointment.queue_number} 号\n挂号费：{appointment.fee:g} 元\n"
            "请提前 15 分钟到诊室门口等候，祝您早日康复。（演示系统，模拟挂号）"
        )
        return {"consultation_id": consultation_id, "phase": InquiryPhase.END, "messages": [AIMessage(content=reply)]}
    if intent is BookingIntent.NO or state.booking_reask >= 1:
        if consultation_id is not None:
            await deps.consultation_repo.update_status(consultation_id, "declined")
        return {"consultation_id": consultation_id, "phase": InquiryPhase.END,
                "messages": [AIMessage(content=BOOKING_DECLINED)]}
    return {"booking_reask": state.booking_reask + 1, "messages": [AIMessage(content=BOOKING_REASK)]}


def build_inquiry_graph(deps):
    graph = StateGraph(InquiryGraphState)
    for node in (exit_check, emergency_check, load_context, extract_symptoms, parse_answer,
                 query_candidates, ask, conclude, no_match, booking):
        graph.add_node(node.__name__, partial(node, deps=deps))
    graph.add_node("dispatch", dispatch)
    graph.add_node("clarify", clarify)
    graph.set_entry_point("exit_check")
    graph.add_conditional_edges("exit_check", route_after_exit, {"emergency_check": "emergency_check", END: END})
    graph.add_conditional_edges("emergency_check", route_after_emergency, {"dispatch": "dispatch", END: END})
    graph.add_conditional_edges("dispatch", route_phase, {name: name for name in
                                ("load_context", "extract_symptoms", "parse_answer", "booking")})
    graph.add_edge("load_context", "extract_symptoms")
    graph.add_conditional_edges("extract_symptoms", route_after_extraction,
                                {name: name for name in ("query_candidates", "clarify", "no_match")})
    graph.add_edge("parse_answer", "query_candidates")
    graph.add_conditional_edges("query_candidates", route_after_query,
                                {name: name for name in ("ask", "conclude", "no_match")})
    for name in ("clarify", "no_match", "booking", "ask", "conclude"):
        graph.add_edge(name, END)
    return graph.compile()


async def run_inquiry_turn(state: InquiryState, message: str, deps) -> InquiryState:
    compiled = getattr(deps, "compiled_graph", None) or build_inquiry_graph(deps)
    updated = await compiled.ainvoke({
        **state.model_dump(mode="python"),
        "messages": [*state.messages, HumanMessage(content=message)],
    })
    return InquiryState.model_validate(updated)
