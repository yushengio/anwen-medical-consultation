from functools import lru_cache
from typing import Literal

from langchain_community.embeddings import DashScopeEmbeddings
from langchain_core.embeddings import Embeddings
from langchain_core.language_models import BaseChatModel
from langchain_deepseek import ChatDeepSeek
from langchain_openai import ChatOpenAI

from src.core.config import ConfigError, get_settings


@lru_cache(maxsize=None)
def _create_chat_model(
    tier: Literal["fast", "strong"], temperature: float, provider: str,
    api_key: str, dashscope_base_url: str, dashscope_flash: str,
    dashscope_strong: str, deepseek_flash: str, deepseek_strong: str,
) -> BaseChatModel:
    """按统一配置构造并缓存聊天模型。"""
    if provider == "dashscope":
        if not api_key:
            raise ConfigError("缺少环境变量 DASHSCOPE_API_KEY")
        model = dashscope_flash if tier == "fast" else dashscope_strong
        return ChatOpenAI(
            model=model,
            api_key=api_key,
            base_url=dashscope_base_url,
            temperature=temperature,
        )

    if not api_key:
        raise ConfigError("缺少环境变量 DEEPSEEK_API_KEY")
    model = deepseek_flash if tier == "fast" else deepseek_strong
    return ChatDeepSeek(
        model=model,
        api_key=api_key,
        temperature=temperature,
        extra_body={"thinking": {"type": "disabled"}},
    )


@lru_cache(maxsize=1)
def _create_embeddings(api_key: str, model: str) -> Embeddings:
    if not api_key:
        raise ConfigError("缺少环境变量 DASHSCOPE_API_KEY")
    return DashScopeEmbeddings(
        model=model,
        dashscope_api_key=api_key,
    )


def get_chat_model(
    tier: Literal["fast", "strong"] = "fast", temperature: float = 0.3
) -> BaseChatModel:
    """按配置获取聊天模型，同配置与参数共享缓存实例。"""
    settings = get_settings()
    key = settings.DASHSCOPE_API_KEY if settings.LLM_PROVIDER == "dashscope" else settings.DEEPSEEK_API_KEY
    return _create_chat_model(
        tier,
        temperature,
        settings.LLM_PROVIDER,
        key,
        settings.DASHSCOPE_BASE_URL_CHAT,
        settings.DASHSCOPE_MODEL_FLASH,
        settings.DASHSCOPE_MODEL_MAX,
        settings.DEEPSEEK_MODEL_FLASH,
        settings.DEEPSEEK_MODEL_PRO,
    )


def get_embeddings() -> Embeddings:
    """构造并缓存 DashScope Embedding；缺少密钥时立即失败。"""
    settings = get_settings()
    return _create_embeddings(settings.DASHSCOPE_API_KEY, settings.DASHSCOPE_EMBEDDINGS)
