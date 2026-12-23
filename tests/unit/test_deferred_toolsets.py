"""Toolsets adiados (backend/tools/toolsets.py)."""

from __future__ import annotations

import pytest
from pydantic import BaseModel

from backend.tools.nodes.tools import ALL_TOOL_NAMES
from backend.tools.registry import TOOL_REGISTRY, ToolExtras, ToolSpec
from backend.tools.toolsets import (
    DESCRIBE_TOOL,
    ENABLE_TOOLSET_TOOL,
    SEARCH_TOOLS_TOOL,
    build_registry_with_deferred,
    toolset_for,
)


class _NoArgs(BaseModel):
    pass


def _spec(name: str, module: str) -> ToolSpec:
    async def handler() -> str:
        return "ok"

    handler.__module__ = f"backend.tools.{module}"
    return ToolSpec(
        name=name,
        description="d",
        args_model=_NoArgs,
        handler=handler,
        extras=ToolExtras(),
        needs_ctx=False,
    )


def test_rare_tools_stay_out_of_initial_schema() -> None:
    registry = build_registry_with_deferred(
        [_spec("read_file", "fs"), _spec("slack_post", "slack")]
    )
    names = {s.name for s in registry.all()}
    assert "read_file" not in names
    assert "slack_post" not in names
    assert ENABLE_TOOLSET_TOOL in names
    assert SEARCH_TOOLS_TOOL in names
    assert registry.get("slack_post") is None


@pytest.mark.asyncio
async def test_enable_toolset_activates_tools() -> None:
    registry = build_registry_with_deferred(
        [_spec("read_file", "fs"), _spec("slack_post", "slack")]
    )
    enable = registry.get(ENABLE_TOOLSET_TOOL)
    assert enable is not None

    result = await enable.handler(name="team_tools")

    assert "slack_post" in result
    assert registry.get("slack_post") is not None
    assert "Error" in await enable.handler(name="team_tools")


@pytest.mark.asyncio
async def test_search_tools_returns_matching_group_without_activating_it() -> None:
    registry = build_registry_with_deferred(
        [_spec("read_file", "fs"), _spec("slack_post", "slack")]
    )
    search = registry.get(SEARCH_TOOLS_TOOL)
    assert search is not None

    result = await search.handler(query="slack")

    assert "slack" in result.casefold()
    assert registry.get("slack_post") is None

    describe = registry.get(DESCRIBE_TOOL)
    assert describe is not None
    assert "slack_post" in (await describe.handler(name="team_tools"))


def test_always_active_workbench_tools_stay_visible() -> None:
    registry = build_registry_with_deferred(
        [_spec("read_file", "fs"), _spec("slack_post", "slack")],
        always_active=frozenset({"read_file"}),
    )
    assert registry.get("read_file") is not None
    assert registry.get("slack_post") is None


def test_without_deferral_everything_is_active() -> None:
    registry = build_registry_with_deferred([_spec("slack_post", "slack")], defer=False)
    assert registry.get("slack_post") is not None
    assert ENABLE_TOOLSET_TOOL not in registry


def test_code_mode_schema_shrinks() -> None:
    from backend.chat.context.context_budget import estimate_tools_tokens
    from backend.chat.loop.conversation_loop import _default_context_tokens

    specs = [TOOL_REGISTRY.get(n) for n in ALL_TOOL_NAMES]
    specs = [s for s in specs if s is not None]
    full = build_registry_with_deferred(specs, defer=False)
    slim = build_registry_with_deferred(specs, defer=True)

    assert len(slim.all()) < len(full.all())
    assert estimate_tools_tokens(
        [s.openai_schema() for s in slim.all()]
    ) < estimate_tools_tokens([s.openai_schema() for s in full.all()])
    assert all(
        toolset_for(s) is None
        for s in slim.all()
        if s.name not in {ENABLE_TOOLSET_TOOL, SEARCH_TOOLS_TOOL, DESCRIBE_TOOL}
    )


def test_initial_code_registry_keeps_only_core_workbench_tools() -> None:
    from backend.chat.agent_factory import _native_tool_registry

    registry = _native_tool_registry(chat_mode=False, user_id=None)
    active_names = {spec.name for spec in registry.all()}

    assert {"file_read", "file_search", "grep", "list_dir", "terminal"} <= active_names
    assert {"git_status", "web_search", SEARCH_TOOLS_TOOL} <= active_names
    assert "file_delete" not in active_names
    assert "git_commit" not in active_names
    assert "browser_lighthouse_audit" not in active_names
    from backend.chat.context.context_budget import estimate_tools_tokens

    assert (
        estimate_tools_tokens([spec.openai_schema() for spec in registry.all()]) < 3_000
    )


def test_initial_tool_discovery_description_does_not_dump_catalog() -> None:
    registry = build_registry_with_deferred(
        [_spec("slack_post_sensitive_long_tool_name", "slack")]
    )
    discovery = registry.get(ENABLE_TOOLSET_TOOL)
    assert discovery is not None

    assert "slack_post_sensitive_long_tool_name" not in discovery.description
    assert "team_tools" in discovery.description


@pytest.mark.asyncio
async def test_search_tool_schema_does_not_repeat_the_toolset_catalog() -> None:
    registry = build_registry_with_deferred([_spec("slack_post", "slack")])
    search = registry.get(SEARCH_TOOLS_TOOL)

    assert search is not None
    assert "team_tools" not in search.description

    assert "team_tools" in await search.handler(query="slack")
