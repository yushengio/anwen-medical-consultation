from langchain_core.messages import HumanMessage

from src.agents.inquiry import graph as graph_module
from src.agents.inquiry.graph import build_inquiry_graph
from test.inquiry.test_graph_scenarios import (
    AnswerParse,
    BriefExplanation,
    HumanizedSymptoms,
    SymptomsOutput,
    make_deps,
    new_state,
)


async def steps(compiled, state, message):
    return [update async for update in compiled.astream(
        {**state.model_dump(mode="python"), "messages": [*state.messages, HumanMessage(content=message)]},
        stream_mode="updates",
    )]


async def test_graph_executes_separate_nodes_for_questions_and_partial_updates():
    deps = make_deps([
        SymptomsOutput(symptoms=["头痛", "发热"]),
        HumanizedSymptoms(symptoms=["乏力", "咽痛", "流涕"]),
    ])
    state = new_state()
    before = state.model_dump()
    updates = await steps(build_inquiry_graph(deps), state, "头疼发烧")
    assert [next(iter(item)) for item in updates] == [
        "exit_check", "emergency_check", "dispatch", "load_context", "extract_symptoms", "query_candidates", "ask",
    ]
    assert state.model_dump() == before
    for update in updates:
        delta = next(iter(update.values()))
        assert "user_id" not in delta and "session_id" not in delta
        if "messages" in delta:
            assert len(delta["messages"]) == 1
    deps.llm_fast.assert_exhausted()


async def test_emergency_and_exit_short_circuit_graph_nodes():
    deps = make_deps()
    compiled = build_inquiry_graph(deps)
    emergency = await steps(compiled, new_state(), "胸口剧痛")
    assert [next(iter(item)) for item in emergency] == ["exit_check", "emergency_check"]
    exit_updates = await steps(compiled, new_state(), "不问了")
    assert [next(iter(item)) for item in exit_updates] == ["exit_check"]
    assert deps.llm_fast.inputs == []


async def test_answer_routes_to_conclusion_and_cached_graph_is_reused(monkeypatch):
    deps = make_deps([
        SymptomsOutput(symptoms=["头痛", "发热"]),
        HumanizedSymptoms(symptoms=["乏力", "咽痛", "流涕"]),
        AnswerParse(confirmed=["咽痛", "流涕"]),
    ], strong_responses=[BriefExplanation(explanation="")])
    deps.compiled_graph = build_inquiry_graph(deps)
    state = await graph_module.run_inquiry_turn(new_state(), "头疼发烧", deps)
    monkeypatch.setattr(graph_module, "build_inquiry_graph", lambda *args: (_ for _ in ()).throw(AssertionError("不能重新编译")))
    updates = await steps(deps.compiled_graph, state, "咽痛流涕都有")
    assert [next(iter(item)) for item in updates] == [
        "exit_check", "emergency_check", "dispatch", "parse_answer", "query_candidates", "conclude",
    ]
    final = await graph_module.run_inquiry_turn(
        state.model_copy(update={"phase": graph_module.InquiryPhase.AWAIT_BOOKING,
                                 "consultation_id": 1}), "不用", deps
    )
    assert final.phase is graph_module.InquiryPhase.END
    deps.llm_fast.assert_exhausted()
    deps.llm_strong.assert_exhausted()
