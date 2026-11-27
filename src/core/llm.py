from functools import lru_cache
from typing import Literal

from langchain_community.embeddings import DashScopeEmbeddings
from langchain_core.embeddings import Embeddings
from langchain_core.language_models import BaseChatModel
from langchain_deepseek import ChatDeepSeek
from langchain_openai import ChatOpenAI

from src.core.config import ConfigError, get_settings


@lru_cache(maxsize=None)
def get_chat_model(
    tier: Literal["fast", "strong"] = "fast", temperature: float = 0.3
) -> BaseChatModel:
    """按统一配置构造并缓存聊天模型。"""
    settings = get_settings()
    if settings.LLM_PROVIDER == "dashscope":
        if not settings.DASHSCOPE_API_KEY:
            raise ConfigError("缺少环境变量 DASHSCOPE_API_KEY")
        model = settings.DASHSCOPE_MODEL_FLASH if tier == "fast" else settings.DASHSCOPE_MODEL_MAX
        return ChatOpenAI(
            model=model,
            api_key=settings.DASHSCOPE_API_KEY,
            base_url=settings.DASHSCOPE_BASE_URL_CHAT,
            temperature=temperature,
        )

    if not settings.DEEPSEEK_API_KEY:
        raise ConfigError("缺少环境变量 DEEPSEEK_API_KEY")
    model = settings.DEEPSEEK_MODEL_FLASH if tier == "fast" else settings.DEEPSEEK_MODEL_PRO
    return ChatDeepSeek(
        model=model,
        api_key=settings.DEEPSEEK_API_KEY,
        temperature=temperature,
    )


@lru_cache(maxsize=1)
def get_embeddings() -> Embeddings:
    """构造并缓存 DashScope Embedding；缺少密钥时立即失败。"""
    settings = get_settings()
    if not settings.DASHSCOPE_API_KEY:
        raise ConfigError("缺少环境变量 DASHSCOPE_API_KEY")
    return DashScopeEmbeddings(
        model=settings.DASHSCOPE_EMBEDDINGS,
        dashscope_api_key=settings.DASHSCOPE_API_KEY,
    )
