from types import SimpleNamespace

from langgraph.store.memory import InMemoryStore

from src.agents.tools.store_tools import save_memory, search_memory


def runtime(store, user="memory-test"):
    return SimpleNamespace(
        store=store, config={"configurable": {"thread_id": f"{user}:session"}}
    )


class DuplicateHistoryStore:
    async def asearch(self, namespace, *, query, limit):
        # 模拟真实排序：复合查询的前几十条全部是重复过敏记录。
        content = "张三有新冠病史" if "既往病史" in query else "张三对樱桃过敏"
        return [SimpleNamespace(value={"content": content}) for _ in range(limit)]


async def test_composite_query_recalls_both_topics_despite_old_duplicates():
    result = await search_memory.coroutine("我有什么病史和过敏史？", runtime(DuplicateHistoryStore()))
    assert "新冠" in result
    assert result.count("樱桃过敏") == 1
    assert result.count("新冠病史") == 1


async def test_repeated_write_is_idempotent_and_same_second_facts_survive(monkeypatch):
    monkeypatch.setattr("time.time", lambda: 1700000000.0)
    store = InMemoryStore()
    ctx = runtime(store)
    await save_memory.coroutine("张三有新冠病史", ctx)
    await save_memory.coroutine("张三对樱桃过敏", ctx)
    monkeypatch.setattr("time.time", lambda: 1700000002.0)
    await save_memory.coroutine("  张三有新冠病史  ", ctx)
    items = await store.asearch(("users", "memory-test", "memories"))
    assert len(items) == 2
    assert {i.value["content"] for i in items} == {"张三有新冠病史", "张三对樱桃过敏"}


async def test_distinct_and_contradicting_facts_are_preserved_and_users_isolated():
    store = InMemoryStore()
    ctx = runtime(store)
    await save_memory.coroutine("曾怀疑樱桃过敏", ctx)
    await save_memory.coroutine("后来已排除樱桃过敏", ctx)
    items = await store.asearch(("users", "memory-test", "memories"))
    assert len(items) == 2
    result = await search_memory.coroutine("过敏史", runtime(store, "another-user"))
    assert "未检索到" in result
