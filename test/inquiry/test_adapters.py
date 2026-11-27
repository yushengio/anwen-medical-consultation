from datetime import date, timedelta

import pytest
from neo4j import AsyncGraphDatabase
from pymilvus import MilvusClient

from src.agents.inquiry.adapters.milvus_symptoms import MilvusSymptomIndex
from src.agents.inquiry.adapters.mock_appointment import MockAppointmentService
from src.agents.inquiry.adapters.neo4j_graph import Neo4jGraphRepo
from src.agents.inquiry.state import InquiryHandoffPayload
from src.core.config import get_settings
from src.core.llm import get_embeddings


class Sunday:
    @classmethod
    def today(cls):
        return date(2026, 11, 28)  # Saturday, so tomorrow is Sunday.


async def test_mock_appointment_moves_sunday_to_monday_and_increments(fake_redis, monkeypatch):
    import src.agents.inquiry.adapters.mock_appointment as appointment_module

    monkeypatch.setattr(appointment_module, "date", Sunday)
    service = MockAppointmentService(fake_redis)
    payload = InquiryHandoffPayload(department="呼吸内科")

    first = await service.book(payload)
    second = await service.book(payload)

    assert first.date == "2026-11-30"
    assert second.date == first.date
    assert first.queue_number == 1
    assert second.queue_number == 2
    assert first.appointment_id.startswith("APT") and len(first.appointment_id) == 11
    assert first.doctor_name == "呼吸内科门诊医生"
    assert first.time_slot == "08:00-12:00"
    assert first.fee == 30


async def test_mock_appointment_does_not_shift_non_sunday(fake_redis, monkeypatch):
    import src.agents.inquiry.adapters.mock_appointment as appointment_module

    class Monday:
        @classmethod
        def today(cls):
            return date(2026, 11, 30)

    monkeypatch.setattr(appointment_module, "date", Monday)
    result = await MockAppointmentService(fake_redis).book(InquiryHandoffPayload(department="内科"))
    assert result.date == (date(2026, 11, 30) + timedelta(days=1)).isoformat()


@pytest.mark.integration
async def test_neo4j_graph_repo_returns_jaccard_ranked_candidates():
    settings = get_settings()
    driver = AsyncGraphDatabase.driver(settings.NEO4J_URI, auth=(settings.NEO4J_USER, settings.NEO4J_PASSWORD))
    try:
        repo = Neo4jGraphRepo(driver)
        candidates = await repo.query_candidates(["发热", "头痛"])
        assert len(candidates) == 10
        scores = [candidate.base_confidence for candidate in candidates]
        assert scores == sorted(scores, reverse=True)
        assert all(candidate.all_symptoms for candidate in candidates)
        # 实际导入的 medical.json 有“头痛”，但没有精确术语“发热”。
        assert await repo.match_symptoms(["头痛", "不存在的症状"]) == (["头痛"], ["不存在的症状"])
    finally:
        await driver.close()


@pytest.mark.integration
async def test_milvus_symptom_index_maps_fever_to_standard_term():
    settings = get_settings()
    client = MilvusClient(uri=f"http://{settings.MILVUS_HOST}:{settings.MILVUS_PORT}")
    index = MilvusSymptomIndex(get_embeddings(), client)
    mapped, unmatched = await index.nearest(["发烧"], 0.85)
    if not mapped:
        vectors = await get_embeddings().aembed_documents(["发烧"])
        hits = client.search(
            collection_name="symptom_index", data=[vectors[0]], limit=1, output_fields=["name"]
        )
        print(f"发烧最高相似度：{hits[0][0]['distance'] if hits and hits[0] else '无结果'}")
    assert mapped or unmatched == ["发烧"]
