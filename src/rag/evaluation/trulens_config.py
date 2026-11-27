from trulens.core import TruSession
from trulens.providers.litellm import LiteLLM

from src.core.config import get_settings

settings = get_settings()


def get_trulens_session() -> TruSession:
    """
    初始化 TruLens 会话。
    评估结果存入 PostgreSQL，与业务数据隔离。
    """
    session = TruSession(
        database_url=f"postgresql://{settings.DB_USER}:{settings.DB_PASSWORD}"
        f"@{settings.DB_HOST}:{settings.DB_PORT}/trulens_eval"
    )
    return session


def get_llm_provider() -> LiteLLM:
    """
    评估用 LLM Provider。
    通过 LiteLLM 对接 DeepSeek (OpenAI 兼容 API)。
    """
    if settings.LLM_PROVIDER == "dashscope":
        model_engine = f"openai/{settings.DASHSCOPE_MODEL_FLASH}"
        api_key = settings.DASHSCOPE_API_KEY
        api_base = settings.DASHSCOPE_BASE_URL_CHAT
    else:
        model_engine = f"deepseek/{settings.DEEPSEEK_MODEL_FLASH}"
        api_key = settings.DEEPSEEK_API_KEY
        api_base = "https://api.deepseek.com"
    return LiteLLM(
        model_engine=model_engine,
        completion_kwargs={"api_key": api_key, "api_base": api_base},
    )


def launch_dashboard(session: TruSession | None = None, port: int = 8501):
    """启动 TruLens Dashboard（Streamlit 界面）。"""
    from trulens.dashboard import run_dashboard
    s = session or get_trulens_session()
    run_dashboard(session=s, port=port)
