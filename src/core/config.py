# 读取环境变量
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings

BASE_DIR = Path(__file__).resolve().parents[2]


class ConfigError(RuntimeError):
    """应用运行配置缺失或无效。"""


class Settings(BaseSettings):
    APP_NAME: str = "tiangong-agent"
    APP_ENV: str = "dev"
    APP_DEBUG: bool = True

    DB_HOST: str = "localhost"
    DB_PORT: int = 5432
    DB_USER: str = "medical"
    DB_PASSWORD: str = "medical123"
    DB_NAME: str = "medical_db"

    # Redis
    REDIS_HOST: str = "localhost"
    REDIS_PORT: int = 6379
    REDIS_PASSWORD: str = ""
    REDIS_DB: int = 0

    # MinIO
    MINIO_ENDPOINT: str = "localhost:9000"
    MINIO_ACCESS_KEY: str = "minioadmin"
    MINIO_SECRET_KEY: str = "minioadmin"
    MINIO_BUCKET: str = "knowledge-docs"
    MINIO_SECURE: bool = False

    # Milvus
    MILVUS_HOST: str = "localhost"
    MILVUS_PORT: int = 19530

    # Neo4j
    NEO4J_URI: str = "bolt://localhost:7687"
    NEO4J_USER: str = "neo4j"
    NEO4J_PASSWORD: str = "medical123"

    # 模型服务配置
    LLM_PROVIDER: Literal["dashscope", "deepseek"] = "dashscope"
    DASHSCOPE_API_KEY: str = ""
    DASHSCOPE_MODEL_FLASH: str = "qwen3.7-flash"
    DASHSCOPE_MODEL_MAX: str = "qwen3.7-max-2026-06-08"
    DASHSCOPE_EMBEDDINGS: str = "qwen3.7-text-embedding"
    DASHSCOPE_BASE_URL_CHAT: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    EMBEDDING_DIM: int = 1024

    DEEPSEEK_API_KEY: str = ""
    DEEPSEEK_MODEL_FLASH: str = "deepseek-v4-flash"
    DEEPSEEK_MODEL_PRO: str = "deepseek-v4-pro"

    MINERU_API_URL: str = "http://localhost:8000"
    MINERU_TIMEOUT: int = 300
    MINERU_BACKEND: str = "pipeline"

    INQUIRY_MAX_ROUNDS: int = 10
    INQUIRY_MAX_ASK_PER_ROUND: int = 3
    INQUIRY_SESSION_TTL: int = 3600
    SYMPTOM_SIMILARITY_THRESHOLD: float = 0.85

    # 多模态
    VL_MODEL: str = ""

    LOG_LEVEL: str = "DEBUG"
    LOG_DIR: str = "logs"

    @property
    def DATABASE_URL(self) -> str:
        return (
            f"postgresql+asyncpg://{self.DB_USER}:{self.DB_PASSWORD}"
            f"@{self.DB_HOST}:{self.DB_PORT}/{self.DB_NAME}"
        )

    # 指定环境变量文件
    model_config = {"env_file": BASE_DIR / ".env", "env_file_encoding": "utf-8"}

# 保存到内存缓存中。以后直接获取。
@lru_cache  # lru 把对象实例保存到内存中。这是一种单例的实现
def get_settings() -> Settings:
    return Settings()
