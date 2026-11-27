import json

from fastapi import FastAPI
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

from src.agents.context import UserContext
from src.agents.inquiry.service import InquiryTurnResult
from src.agents.inquiry.state import InquiryPhase, InquiryState
from src.api.routers import chat as chat_module
from src.api.routers.chat import get_inquiry_service, get_supervisor_agent_factory, router
from src.core.config import Settings


class StubService:
    def __init__(self, active=True, fail=False):
        self.active = active
        self.fail = fail
        self.calls = []
        self.state = InquiryState(phase=InquiryPhase.SYMPTOM_CONFIRM, round=1, confirmed_symptoms=["头痛"])

    async def is_active(self, context):
        return self.active

    async def handle_turn(self, context, message, *, start=False):
        self.calls.append((context, message, start))
        if self.fail:
            raise RuntimeError("Traceback SELECT internal/path")
        return InquiryTurnResult("请确认症状", self.state.phase, self.state.round, False, self.state)

    async def get_state(self, context):
        return self.state if self.active else None


class StubAgent:
    def __init__(self, fail=False, start_inquiry=None):
        self.calls = []
        self.fail = fail
        self.start_inquiry = start_inquiry

    async def ainvoke(self, messages, *, config, context):
        self.calls.append((messages, config, context))
        if self.fail:
            raise RuntimeError("Traceback secret SQL SELECT internal/path")
        if self.start_inquiry is not None:
            self.start_inquiry.active = True
        return {"messages": [AIMessage(content="普通回答") ]}

    async def astream(self, messages, *, config, context, stream_mode):
        self.calls.append((messages, config, context, stream_mode))
        yield AIMessage(content="流式回复"), {"langgraph_node": "model"}


def client_with(service, agent, *, debug=True):
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_inquiry_service] = lambda: service
    async def agent_factory():
        return agent

    app.dependency_overrides[get_supervisor_agent_factory] = lambda: agent_factory
    chat_module.get_settings = lambda: Settings(APP_DEBUG=debug)
    return TestClient(app)


def test_active_inquiry_bypasses_supervisor():
    service = StubService(active=True)
    agent = StubAgent()
    response = client_with(service, agent).post(
        "/api/v1/chat", json={"user_id": "u-001", "session_id": "s-001", "message": "头痛"}
    )

    assert response.status_code == 200
    body = response.json()
    assert body["mode"] == "inquiry"
    assert body["inquiry"]["phase"] == "SYMPTOM_CONFIRM"
    assert body["inquiry"]["confirmed_symptoms"] == ["头痛"]
    assert "debug" in body["inquiry"]
    assert not agent.calls


def test_active_inquiry_hides_debug_when_debug_is_disabled():
    response = client_with(StubService(active=True), StubAgent(), debug=False).post(
        "/api/v1/chat", json={"user_id": "u-001", "session_id": "s-001", "message": "头痛"}
    )

    assert response.status_code == 200
    assert response.json()["inquiry"]["phase"] == "SYMPTOM_CONFIRM"
    assert "debug" not in response.json()["inquiry"]


def test_inactive_turn_calls_supervisor_with_context():
    service = StubService(active=False)
    agent = StubAgent()
    response = client_with(service, agent, debug=False).post(
        "/api/v1/chat", json={"user_id": "u_1", "session_id": "s_1", "message": "你好"}
    )

    assert response.status_code == 200
    assert response.json()["mode"] == "supervisor"
    assert response.json()["inquiry"] is None
    assert len(agent.calls) == 1
    assert agent.calls[0][2] == UserContext(user_id="u_1", session_id="s_1")
    assert "debug" not in response.json()


def test_supervisor_starting_an_inquiry_returns_inquiry_mode():
    service = StubService(active=False)
    response = client_with(service, StubAgent(start_inquiry=service)).post(
        "/api/v1/chat", json={"user_id": "u-1", "session_id": "s-1", "message": "我不舒服"}
    )

    assert response.status_code == 200
    assert response.json()["mode"] == "inquiry"
    assert response.json()["inquiry"]["phase"] == "SYMPTOM_CONFIRM"


def test_internal_error_is_sanitized():
    response = client_with(StubService(active=True, fail=True), StubAgent()).post(
        "/api/v1/chat", json={"user_id": "u-1", "session_id": "s-1", "message": "头痛"}
    )

    assert response.status_code == 500
    assert response.json() == {"detail": "服务暂时不可用，请稍后再试"}
    assert "Traceback" not in response.text
    assert "SELECT" not in response.text


def test_invalid_request_fields_return_422():
    client = client_with(StubService(), StubAgent())
    for session_id in ("a:b", "", "x" * 65):
        response = client.post(
            "/api/v1/chat", json={"user_id": "u-1", "session_id": session_id, "message": "问诊"}
        )
        assert response.status_code == 422
    response = client.post(
        "/api/v1/chat", json={"user_id": "u:1", "session_id": "s-1", "message": "问诊"}
    )
    assert response.status_code == 422
    response = client.post(
        "/api/v1/chat", json={"user_id": "u-1", "session_id": "s-1", "message": ""}
    )
    assert response.status_code == 422
    response = client.post(
        "/api/v1/chat", json={"user_id": "u" * 65, "session_id": "s-1", "message": "问诊"}
    )
    assert response.status_code == 422
    response = client.post(
        "/api/v1/chat", json={"user_id": "u-1", "session_id": "s-1", "message": "x" * 2001}
    )
    assert response.status_code == 422


def test_stream_done_contains_mode_and_inquiry_fields():
    service = StubService(active=True)
    response = client_with(service, StubAgent()).post(
        "/api/v1/chat/stream", json={"user_id": "u-1", "session_id": "s-1", "message": "有点咳嗽"}
    )

    assert response.status_code == 200
    events = [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]
    assert events[0] == {"type": "token", "content": "请确认症状"}
    assert events[-1]["type"] == "done"
    assert events[-1]["mode"] == "inquiry"
    assert events[-1]["inquiry"]["phase"] == "SYMPTOM_CONFIRM"


def test_supervisor_stream_receives_context_and_done_mode():
    agent = StubAgent()
    response = client_with(StubService(active=False), agent, debug=False).post(
        "/api/v1/chat/stream", json={"user_id": "u-1", "session_id": "s-1", "message": "你好"}
    )

    events = [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]
    assert agent.calls[0][2] == UserContext(user_id="u-1", session_id="s-1")
    assert events[-1] == {"type": "done", "session_id": "s-1", "mode": "supervisor", "inquiry": None}


def test_worker_inquiry_tool_is_return_direct():
    from src.agents.tools.worker_tools import call_inquiry_agent

    assert call_inquiry_agent.return_direct is True
