import pytest
from fakeredis.aioredis import FakeRedis

from test.fakes import FakeChatModel


@pytest.fixture
def fake_llm():
    """返回用于创建响应队列聊天模型的工厂。"""
    return FakeChatModel


@pytest.fixture
def fake_redis():
    """返回异步内存 Redis 替身。"""
    return FakeRedis()
