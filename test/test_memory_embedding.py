import json
from unittest.mock import AsyncMock

from src.infra.milvus_store import MilvusStore


class MemoryCollection:
    def __init__(self):
        self.rows = {}

    def delete(self, expr):
        pass

    def insert(self, rows):
        self.rows.update({row["id"]: row for row in rows})

    upsert = insert

    def flush(self):
        pass


async def test_memory_embedding_uses_content_and_preserves_metadata():
    store = MilvusStore.__new__(MilvusStore)
    store._collection = MemoryCollection()
    store._aembed_text = AsyncMock(return_value=[0.1, 0.2])
    value = {"content": "有新冠病史", "timestamp": 123.0}
    await store._aput(("users", "test", "memories"), "history", value)
    store._aembed_text.assert_awaited_once_with("有新冠病史")
    row = store._collection.rows["users/test/memories::history"]
    assert json.loads(row["value_json"]) == value
