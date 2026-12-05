"""Small-talk prompts must not carry the full agent context."""

from __future__ import annotations

from backend.services.lightweight_chat import compact_social_turn
from backend.vtypes.message import ContentBlock, MessageRole, VMessage, text_message


def test_greeting_drops_large_system_prompt_and_prior_project_context() -> None:
    messages = [
        text_message(MessageRole.SYSTEM, "x" * 20_000),
        text_message(MessageRole.USER, "Oi!"),
    ]

    compacted = compact_social_turn(messages)

    assert compacted is not None
    assert len(compacted) == 2
    assert compacted[0].role is MessageRole.SYSTEM
    assert len(compacted[0].text()) < 100
    assert compacted[1].text() == "Oi!"


def test_social_followup_keeps_only_recent_short_exchange() -> None:
    messages = [
        text_message(MessageRole.SYSTEM, "workspace context"),
        text_message(MessageRole.USER, "Olá"),
        text_message(MessageRole.ASSISTANT, "Oi! Como posso ajudar?"),
        text_message(MessageRole.USER, "Tudo bem?"),
    ]

    compacted = compact_social_turn(messages)

    assert compacted is not None
    assert [message.role for message in compacted] == [
        MessageRole.SYSTEM,
        MessageRole.USER,
        MessageRole.ASSISTANT,
        MessageRole.USER,
    ]
    assert compacted[-1].text() == "Tudo bem?"


def test_greeting_followed_by_a_real_request_keeps_full_agent_context() -> None:
    messages = [
        text_message(MessageRole.SYSTEM, "workspace context"),
        text_message(MessageRole.USER, "Oi"),
        text_message(MessageRole.ASSISTANT, "Oi!"),
        text_message(MessageRole.USER, "Investigue o erro no backend"),
    ]

    assert compact_social_turn(messages) is None


def test_greeting_with_attachment_keeps_full_agent_context() -> None:
    message = VMessage(
        role=MessageRole.USER,
        content=[
            ContentBlock(kind="text", text="Oi"),
            ContentBlock(kind="image_url", image_url="https://example.invalid/image"),
        ],
    )

    assert compact_social_turn([message]) is None


def test_tool_history_never_uses_social_shortcut() -> None:
    messages = [
        text_message(MessageRole.USER, "Oi"),
        VMessage(role=MessageRole.TOOL, content=[ContentBlock(kind="text", text="ok")]),
    ]

    assert compact_social_turn(messages) is None
