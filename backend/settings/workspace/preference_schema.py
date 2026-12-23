"""Validation for the public frontend preferences contract."""

from __future__ import annotations

from backend.core.types.contracts import JsonObject, JsonValue

_ENUMS = {
    "theme": {"dark", "light", "system"},
    "language": {"en", "es", "pt", "pt-BR"},
    "permissionMode": {"ask", "accept_edits", "plan", "auto", "bypass"},
    "reasoningEffort": {"low", "medium", "high", "max"},
    "transcriptionMode": {"local", "remote"},
    "sidebarPosition": {"left", "right"},
    "decisionModelProvider": {
        "clef-local",
        "laya-local",
        "clef-api",
        "jev-api",
        "openrouter-api",
    },
}
_BOOLEANS = {
    "chatMode",
    "decisionModelsEnabled",
    "autoUpdateEnabled",
    "weeklyInsightEnabled",
}
_SURFACES = {
    "hitl",
    "subagents",
    "plan_mode",
    "kanban",
    "browser",
    "mcp",
    "terminal",
    "network",
    "background",
    "connectors",
}
_STRINGS = {"selectedModel", "timezone", "weeklyInsightDismissedWindow"}


def valid_preferences(changes: JsonObject) -> bool:
    def valid(key: str, value: JsonValue) -> bool:
        if key in _ENUMS:
            return isinstance(value, str) and value in _ENUMS[key]
        if key in _BOOLEANS:
            return isinstance(value, bool)
        if key in _STRINGS:
            return isinstance(value, str) and len(value.encode()) <= 4096
        if key == "weeklyInsightWeeks":
            return type(value) is int and value in (1, 2, 4)
        if key == "decisionModelSurfaces":
            return isinstance(value, dict) and all(
                k in _SURFACES and isinstance(v, bool) for k, v in value.items()
            )
        return False

    return all(valid(key, value) for key, value in changes.items())
