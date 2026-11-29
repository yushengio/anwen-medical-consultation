"""用真实依赖验证空症状索引，仅创建和清理本次唯一临时集合。"""

import asyncio
import hashlib
import json
import time
import uuid
from pathlib import Path

import psycopg2
from neo4j import AsyncGraphDatabase
from pymilvus import Collection, MilvusClient, connections, utility

from scripts import init_symptom_index as initializer
from src.agents.inquiry.adapters.milvus_symptoms import MilvusSymptomIndex
from src.core.config import get_settings
from src.core.llm import get_embeddings

REPORT = Path(__file__).with_suffix(".json")


def snapshot(collection):
    iterator = collection.query_iterator(
        batch_size=500, expr="", output_fields=["id", "name", "embedding"],
        consistency_level="Strong",
    )
    hashes = []
    names = set()
    try:
        while rows := iterator.next():
            for row in rows:
                names.add(row["id"])
                hashes.append(hashlib.sha256(
                    json.dumps(dict(row), sort_keys=True, ensure_ascii=False).encode()
                ).hexdigest())
    finally:
        iterator.close()
    return {
        "count": len(hashes),
        "data_sha256": hashlib.sha256("\n".join(sorted(hashes)).encode()).hexdigest(),
        "indexes": [index.params for index in collection.indexes],
    }, names


class TracedEmbeddings:
    def __init__(self, model, stats, dimension):
        self.model = model
        self.stats = stats
        self.dimension = dimension

    async def aembed_documents(self, texts):
        vectors = await self.model.aembed_documents(texts)
        assert len(vectors) == len(texts), "真实 Embedding 返回数量不一致"
        assert all(len(vector) == self.dimension for vector in vectors), "向量维度不符"
        self.stats["batches"] += 1
        self.stats["texts"] += len(texts)
        return vectors


async def main():
    settings = get_settings()
    assert settings.DB_NAME == "tiangong_v2", "验证仅允许读取 tiangong_v2"
    target = "verify_symptom_empty_" + uuid.uuid4().hex
    monitor_alias = "verify_symptom_monitor_" + uuid.uuid4().hex
    original_name = initializer.COLLECTION_NAME
    original_alias = initializer.MILVUS_ALIAS
    original_factory = initializer.get_embedding_model
    report = {"target": target, "source_commit": "8aa5985", "status": "running"}
    created = False
    before = None
    client = None
    connections.connect(
        alias=monitor_alias, host=settings.MILVUS_HOST, port=settings.MILVUS_PORT,
    )
    try:
        original = Collection(original_name, using=monitor_alias)
        before, original_names = await asyncio.to_thread(snapshot, original)
        report["original_before"] = before
        assert not utility.has_collection(target, using=monitor_alias)

        driver = AsyncGraphDatabase.driver(
            settings.NEO4J_URI, auth=(settings.NEO4J_USER, settings.NEO4J_PASSWORD),
        )
        try:
            names = await initializer.fetch_all_symptoms(driver)
        finally:
            await driver.close()
        expected = set(names)
        assert len(names) == len(expected) == before["count"] == 5998
        assert original_names == expected
        with psycopg2.connect(
            host=settings.DB_HOST, port=settings.DB_PORT, user=settings.DB_USER,
            password=settings.DB_PASSWORD, dbname=settings.DB_NAME,
        ) as pg:
            with pg.cursor() as cursor:
                cursor.execute("SELECT name FROM symptoms")
                pg_names = {row[0] for row in cursor.fetchall()}
        assert pg_names == expected
        report["source_symptoms"] = len(expected)
        report["embedding_model"] = settings.DASHSCOPE_EMBEDDINGS
        report["dimension"] = settings.EMBEDDING_DIM
        print("临时集合", target, "原集合", before["count"], flush=True)

        # 仅更改本验证进程的目标，不修改源码、配置文件或真实依赖。
        initializer.COLLECTION_NAME = target
        initializer.MILVUS_ALIAS = "verify_symptom_builder_" + uuid.uuid4().hex
        stats = {"factory_calls": 0, "batches": 0, "texts": 0}

        def traced_factory():
            stats["factory_calls"] += 1
            return TracedEmbeddings(original_factory(), stats, settings.EMBEDDING_DIM)

        initializer.get_embedding_model = traced_factory
        # 名称已确认不存在，后续 finally 仅对本次唯一名称执行清理。
        created = True
        started = time.monotonic()
        await initializer.build_symptom_index()
        report["first_seconds"] = round(time.monotonic() - started, 2)
        report["first_embedding"] = dict(stats)
        assert stats == {"factory_calls": 1, "batches": 300, "texts": 5998}
        fresh = Collection(target, using=monitor_alias)
        first, fresh_names = await asyncio.to_thread(snapshot, fresh)
        assert fresh_names == expected and first["count"] == len(expected)
        report["first_snapshot"] = first

        started = time.monotonic()
        await initializer.build_symptom_index()
        report["second_seconds"] = round(time.monotonic() - started, 2)
        assert stats == report["first_embedding"], "重复初始化不应再次调用 Embedding"
        second, _ = await asyncio.to_thread(snapshot, fresh)
        assert second == first, "重复运行改变了数据或索引"
        report["second_snapshot"] = second
        report["second_embedding_texts"] = 0

        client = MilvusClient(uri=f"http://{settings.MILVUS_HOST}:{settings.MILVUS_PORT}")
        adapter = MilvusSymptomIndex(get_embeddings(), client, collection=target)
        mapped, unmatched = await adapter.nearest(["头痛", "发烧"], 0.85)
        assert mapped.get("头痛") == "头痛" and "发烧" in mapped
        report["retrieval"] = {"mapped": mapped, "unmatched": unmatched}
        report["status"] = "passed"
        print("空集合全量构建、重复运行、真实适配器检索均通过", flush=True)
    except BaseException as exc:
        report["status"] = "failed"
        report["error_type"] = type(exc).__name__
        raise
    finally:
        initializer.COLLECTION_NAME = original_name
        initializer.MILVUS_ALIAS = original_alias
        initializer.get_embedding_model = original_factory
        if client is not None:
            client.close()
        try:
            if created and utility.has_collection(target, using=monitor_alias):
                utility.drop_collection(target, using=monitor_alias)
            report["temporary_collection_removed"] = not utility.has_collection(target, using=monitor_alias)
            if before is not None:
                after, _ = await asyncio.to_thread(snapshot, Collection(original_name, using=monitor_alias))
                report["original_after"] = after
                report["original_unchanged"] = after == before
                assert after == before, "原集合数据发生变化"
            print("清理及原集合核对", report.get("temporary_collection_removed"), report.get("original_unchanged"), flush=True)
        finally:
            REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            connections.disconnect(monitor_alias)


if __name__ == "__main__":
    asyncio.run(main())
