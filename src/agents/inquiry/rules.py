"""问诊纯规则逻辑，不依赖模型、数据库或网络。"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from enum import Enum
from typing import Iterable


@dataclass(frozen=True)
class Candidate:
    name: str
    all_symptoms: tuple[str, ...]
    confidence: float = 0.0
    easy_get: str = ""


class BookingIntent(str, Enum):
    YES = "yes"
    NO = "no"
    UNCLEAR = "unclear"


REFUSAL_WORDS = (
    "不用", "不需要", "不要", "不想", "不太想", "不挂", "不约", "不了", "算了",
    "先不", "暂不", "没必要", "无需", "别", "不太好",
)
ACCEPTANCE_WORDS = (
    "需要", "要", "好", "可以", "行", "是", "挂", "挂号", "预约", "约",
    "帮我挂", "帮我挂号", "帮我预约", "需要预约", "现在就挂",
)
EXIT_WORDS = ("不问了", "结束问诊", "退出问诊", "结束本次问诊", "停止问诊")
EMERGENCY_KEYWORDS = (
    "胸痛剧烈", "胸口剧痛", "喘不上气", "呼吸困难", "意识不清", "昏迷", "抽搐",
    "大出血", "吐血", "便血不止", "口角歪斜", "半边身子麻", "想自杀", "轻生",
)


def jaccard_confidence(
    matched_symptoms: Iterable[str], all_symptoms: Iterable[str], confirmed_symptoms: Iterable[str]
) -> float:
    matched = set(matched_symptoms)
    disease = set(all_symptoms)
    confirmed = set(confirmed_symptoms)
    intersection = len(matched & disease & confirmed)
    union = len(disease | confirmed)
    return intersection / union if union else 0.0


def is_core_symptom(symptom: str, candidates: Iterable[Candidate]) -> bool:
    owners = sum(symptom in candidate.all_symptoms for candidate in candidates)
    return owners == 1


def matches_easy_get(easy_get: str, age: int | None, gender: str | None) -> bool:
    text = easy_get or ""
    if age is not None:
        if age < 14 and any(word in text for word in ("儿童", "小儿", "婴幼儿", "婴儿")):
            return True
        if age >= 60 and any(word in text for word in ("老年", "中老年")):
            return True
    if gender == "女" and any(word in text for word in ("女性", "妇女", "孕妇")):
        return True
    return gender == "男" and "男性" in text


def weighted_confidence(
    base: float,
    disease_name: str,
    candidates: Iterable[Candidate],
    denied_symptoms: Iterable[str],
    medical_history: Iterable[str] = (),
    long_term_memories: Iterable[str] = (),
    age: int | None = None,
    gender: str | None = None,
    easy_get: str = "",
) -> float:
    candidates = list(candidates)
    score = base
    if any(disease_name in history for history in medical_history):
        score += 0.15
    if any(disease_name in memory for memory in long_term_memories):
        score += 0.10
    if matches_easy_get(easy_get, age, gender):
        score += 0.05
    target = next((candidate for candidate in candidates if candidate.name == disease_name), None)
    if target and any(
        symptom in target.all_symptoms and is_core_symptom(symptom, candidates)
        for symptom in denied_symptoms
    ):
        score -= 0.20
    return round(max(0.0, min(1.0, score)), 4)


def rank_candidates(candidates: Iterable[Candidate]) -> list[Candidate]:
    return sorted(candidates, key=lambda candidate: (-candidate.confidence, candidate.name))


def check_convergence(
    candidates: list[Candidate],
    confirmed_symptoms: Iterable[str],
    ask_issued: bool,
    current_round: int,
    max_rounds: int = 10,
) -> tuple[bool, bool, bool]:
    """返回 (收敛/结论, force_conclude, low_discrimination)。"""
    if not candidates:
        return False, False, False
    if current_round >= max_rounds:
        return True, True, False
    if len(set(confirmed_symptoms)) < 2 or not ask_issued:
        return False, False, False
    ordered = rank_candidates(candidates)
    top1 = ordered[0].confidence
    if top1 >= 0.70:
        return True, False, False
    if len(ordered) > 1 and top1 - ordered[1].confidence >= 0.30:
        return True, False, False
    if current_round >= 5 and len(ordered) >= 5 and top1 - ordered[4].confidence < 0.05:
        return True, False, True
    return False, False, False


def select_question_symptoms(
    candidates: Iterable[Candidate],
    confirmed: Iterable[str] = (),
    denied: Iterable[str] = (),
    asked: Iterable[str] = (),
    limit: int = 3,
) -> list[str]:
    candidates = list(candidates)
    owners: Counter[str] = Counter()
    highest_confidence: dict[str, float] = {}
    for candidate in candidates:
        for symptom in set(candidate.all_symptoms):
            owners[symptom] += 1
            highest_confidence[symptom] = max(highest_confidence.get(symptom, 0.0), candidate.confidence)
    excluded = set(confirmed) | set(denied) | set(asked)
    available = (symptom for symptom in owners if symptom not in excluded)
    ordered = sorted(available, key=lambda symptom: (owners[symptom], -highest_confidence[symptom], symptom))
    return ordered[: max(0, limit)]


def booking_intent(message: str) -> BookingIntent:
    text = "".join(char for char in message if not char.isspace() and not unicodedata.category(char).startswith("P"))
    if (any(word in text for word in REFUSAL_WORDS)
            or text == "不好意思" or re.search(r"不(?:要|想|挂|约|好|行|可以)", text)):
        return BookingIntent.NO
    if any(phrase in message for phrase in ("没想好", "还没决定", "再考虑", "想一想")):
        return BookingIntent.UNCLEAR
    compact = re.sub("[嗯啊吧呢的了]", "", text)
    if re.fullmatch("(?:" + "|".join(ACCEPTANCE_WORDS) + ")+", compact):
        return BookingIntent.YES
    return BookingIntent.UNCLEAR


def contains_exit_word(message: str) -> bool:
    return any(word in message for word in EXIT_WORDS)


def find_emergency_keyword(message: str) -> str | None:
    return next((word for word in EMERGENCY_KEYWORDS if word in message), None)


def split_long_term_memory(message: str) -> tuple[str, list[str]]:
    marker = "[长期记忆]"
    if marker not in message:
        return message.strip(), []
    original, memories = message.split(marker, 1)
    return original.rstrip(), [memories.strip()] if memories.strip() else []
