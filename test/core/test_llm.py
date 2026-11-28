import pytest

from src.core import llm as llm_module
from src.core.config import ConfigError, get_settings


class FakeOpenAI:
    def __init__(self, **kwargs):
        self.kwargs = kwargs


class FakeDeepSeek:
    def __init__(self, **kwargs):
        self.kwargs = kwargs


class FakeEmbeddings:
    def __init__(self, **kwargs):
        self.kwargs = kwargs


@pytest.fixture(autouse=True)
def clear_model_caches():
    get_settings.cache_clear()
    llm_module._create_chat_model.cache_clear()
    llm_module._create_embeddings.cache_clear()
    yield
    llm_module._create_chat_model.cache_clear()
    llm_module._create_embeddings.cache_clear()
    get_settings.cache_clear()


def test_dashscope_provider_uses_tier_model_and_caches(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "dashscope")
    monkeypatch.setenv("DASHSCOPE_API_KEY", "test-dashscope-key")
    monkeypatch.setattr(llm_module, "ChatOpenAI", FakeOpenAI)

    fast = llm_module.get_chat_model("fast")
    strong = llm_module.get_chat_model("strong")

    assert isinstance(fast, FakeOpenAI)
    assert fast.kwargs["model"] == "qwen3.7-flash"
    assert fast is llm_module.get_chat_model("fast")
    assert isinstance(strong, FakeOpenAI)
    assert strong.kwargs["model"] == "qwen3.7-max-2026-06-08"


def test_deepseek_provider_uses_tier_model_and_caches(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "deepseek")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-deepseek-key")
    monkeypatch.setattr(llm_module, "ChatDeepSeek", FakeDeepSeek)

    fast = llm_module.get_chat_model("fast")
    strong = llm_module.get_chat_model("strong")

    assert isinstance(fast, FakeDeepSeek)
    assert fast.kwargs["model"] == "deepseek-v4-flash"
    assert fast.kwargs["extra_body"] == {"thinking": {"type": "disabled"}}
    assert fast is llm_module.get_chat_model("fast")
    assert isinstance(strong, FakeDeepSeek)
    assert strong.kwargs["model"] == "deepseek-v4-pro"


@pytest.mark.parametrize(
    ("provider", "key_name"),
    [("dashscope", "DASHSCOPE_API_KEY"), ("deepseek", "DEEPSEEK_API_KEY")],
)
def test_chat_model_requires_selected_provider_key(monkeypatch, provider, key_name):
    monkeypatch.setenv("LLM_PROVIDER", provider)
    monkeypatch.setenv(key_name, "")

    with pytest.raises(ConfigError, match=key_name):
        llm_module.get_chat_model()


def test_embeddings_require_dashscope_key(monkeypatch):
    monkeypatch.setenv("DASHSCOPE_API_KEY", "")

    with pytest.raises(ConfigError, match="DASHSCOPE_API_KEY"):
        llm_module.get_embeddings()


def test_embeddings_use_dashscope_model_and_cache(monkeypatch):
    monkeypatch.setenv("DASHSCOPE_API_KEY", "test-dashscope-key")
    monkeypatch.setattr(llm_module, "DashScopeEmbeddings", FakeEmbeddings)

    embeddings = llm_module.get_embeddings()

    assert embeddings.kwargs["model"] == "qwen3.7-text-embedding"
    assert embeddings is llm_module.get_embeddings()
