"""真实模型可能把模糊描述提取成泛化词，仍应澄清而非无匹配结束。"""

import pytest

from src.agents.inquiry.graph import run_inquiry_turn
from src.agents.inquiry.state import InquiryPhase
from test.inquiry.test_graph_scenarios import (
    HumanizedSymptoms,
    SymptomsOutput,
    make_deps,
    new_state,
)


@pytest.mark.parametrize("term", ["不适", "不舒服", "身体不适", "全身不适", "难受"])
async def test_non_specific_extracted_terms_clarify_and_fourth_message_is_processed(term):
    deps = make_deps([
        *[SymptomsOutput(symptoms=[term])] * 3,
        SymptomsOutput(symptoms=["头痛", "发热"]),
        HumanizedSymptoms(symptoms=["乏力", "咽痛", "流涕"]),
    ])
    state = new_state()
    for index in range(3):
        state = await run_inquiry_turn(state, "不舒服", deps)
        assert state.phase is InquiryPhase.CLARIFY
        assert state.round == index + 1
        assert deps.consultation_repo.records == {}
    state = await run_inquiry_turn(state, "哦对了我头疼发烧", deps)
    assert state.phase is InquiryPhase.SYMPTOM_CONFIRM
    assert state.confirmed_symptoms == ["头痛", "发热"]
    assert state.unmatched_symptoms == []
    deps.llm_fast.assert_exhausted()
    deps.llm_strong.assert_exhausted()
