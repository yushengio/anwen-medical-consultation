from __future__ import annotations

from neo4j import AsyncDriver

from src.agents.inquiry.neo4j_queries import (
    enrich_candidate_details,
    query_candidate_diseases,
)
from src.agents.inquiry.state import CandidateDisease


class Neo4jGraphRepo:
    def __init__(self, driver: AsyncDriver):
        self.driver = driver

    async def match_symptoms(self, names: list[str]) -> tuple[list[str], list[str]]:
        if not names:
            return [], []
        async with self.driver.session() as session:
            result = await session.run(
                "MATCH (s:Symptom) WHERE s.name IN $names RETURN s.name AS name",
                names=names,
            )
            matches = {record["name"] for record in await result.data()}
        return [name for name in names if name in matches], [name for name in names if name not in matches]

    async def query_candidates(
        self, confirmed: list[str], top_k: int = 10
    ) -> list[CandidateDisease]:
        candidates = await query_candidate_diseases(confirmed, self.driver, top_k)
        return await enrich_candidate_details(candidates, self.driver)
