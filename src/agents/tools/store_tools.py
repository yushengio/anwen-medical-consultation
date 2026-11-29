import hashlib
import time
import unicodedata
from itertools import zip_longest

from langchain_core.tools import tool
from langgraph.prebuilt import ToolRuntime


def normalize_memory(content: str) -> str:
    """只统一字符宽度和空白，保留否定、时间和医学含义。"""
    return " ".join(unicodedata.normalize("NFKC", content).split())


def get_user_id(runtime: ToolRuntime):
    # 从 thread_id 中提取用户ID
    if runtime.config.get("configurable"):
        thread_id = runtime.config.get("configurable").get("thread_id")
        if thread_id:
            return thread_id.split(":")[0]
    return None

@tool
async def save_memory(
    content: str,
    runtime: ToolRuntime,
) -> str:
    """
    将重要信息保存到长期记忆中。
    当用户提到重要的个人信息、偏好、病史、过敏史、药物史、手术史等需要跨会话记住的内容时调用。

    Args:
        content: 要记住的内容，用一句话描述
    """

    user_id = get_user_id(runtime)
    if not user_id:
        return "无法获取用户ID。"

    content = normalize_memory(content)
    if not content:
        return "没有可保存的记忆内容。"
    key = "memory_" + hashlib.sha256(content.encode("utf-8")).hexdigest()
    await runtime.store.aput(
        namespace=("users", user_id, "memories"),
        key=key,
        value={"content": content, "timestamp": time.time()},
    )
    return f"已记住：{content}"


@tool
async def search_memory(
    query: str,
    runtime: ToolRuntime,
) -> str:
    """
    从长期记忆中检索与问题相关的历史信息。
    当需要回忆用户之前说过的内容、历史病情、偏好等时调用。

    Args:
        query: 检索关键词或问题
    """

    user_id = get_user_id(runtime)
    if not user_id:
        return "无法获取用户ID。"

    queries = [query]
    # 复合问题分别召回，避免重复过敏记录挤掉既往病史。
    if "过敏" in query and any(word in query for word in ("病史", "疾病", "患过")):
        queries = ["既往病史，曾经患过哪些疾病", "过敏史，对什么过敏"]
    groups = []
    for search_query in queries:
        groups.append(await runtime.store.asearch(
            ("users", user_id, "memories"), query=search_query, limit=20,
        ))

    memories = []
    seen = set()
    # 各路交替选取，重复旧记录按规范化正文去重后再占用最终名额。
    for row in zip_longest(*groups):
        for item in row:
            if item is None:
                continue
            content = normalize_memory(item.value.get("content", ""))
            if content and content not in seen:
                seen.add(content)
                memories.append(f"- {content}")
            if len(memories) == 5:
                return "相关历史记忆：\n" + "\n".join(memories)
    if not memories:
        return "本次未检索到相关记录，不能据此认定用户没有相关病史或过敏史。"
    return "相关历史记忆：\n" + "\n".join(memories)
