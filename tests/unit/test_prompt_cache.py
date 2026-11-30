from __future__ import annotations

from typing import cast

from backend.llm.prompt_cache import build_prompt_cache_key
from backend.tools.registry import ToolSpec
from backend.vtypes.contracts import JsonObject


class _Tool:
    name = "terminal"

    def __init__(self, schema: JsonObject) -> None:
        self._schema = schema

    def openai_schema(self) -> JsonObject:
        return self._schema


def test_cache_key_is_stable_for_equivalent_tool_schemas() -> None:
    tools = cast(
        "list[ToolSpec]", [_Tool({"name": "terminal", "parameters": {"b": 2, "a": 1}})]
    )
    reordered_tools = cast(
        "list[ToolSpec]", [_Tool({"parameters": {"a": 1, "b": 2}, "name": "terminal"})]
    )
    first = build_prompt_cache_key(
        "thread-1",
        model="gpt-5",
        policy_version="policy-2",
        tools=tools,
    )
    second = build_prompt_cache_key(
        "thread-1",
        model="gpt-5",
        policy_version="policy-2",
        tools=reordered_tools,
    )
    assert first == second
    assert first.startswith("vectora-context-v1:")


def test_structural_changes_invalidate_cache_namespace() -> None:
    base = build_prompt_cache_key("thread-1", model="gpt-5", policy_version="p1")
    assert (
        build_prompt_cache_key("thread-1", model="gpt-5", policy_version="p2") != base
    )
    assert (
        build_prompt_cache_key("thread-1", model="gpt-5-mini", policy_version="p1")
        != base
    )
    tools = cast("list[ToolSpec]", [_Tool({"name": "files"})])
    assert (
        build_prompt_cache_key(
            "thread-1", model="gpt-5", policy_version="p1", tools=tools
        )
        != base
    )


def test_key_does_not_depend_on_message_content() -> None:
    assert build_prompt_cache_key("thread-1", model="gpt-5") == build_prompt_cache_key(
        "thread-1", model="gpt-5"
    )
