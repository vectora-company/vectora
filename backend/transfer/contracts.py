"""Contratos estritos de transferência. Nenhum contrato contém credenciais de origem."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue, StringConstraints

Identifier = Annotated[
    str, StringConstraints(min_length=1, max_length=128, pattern=r"^[a-zA-Z0-9_.-]+$")
]
Text = Annotated[str, StringConstraints(max_length=1_000_000)]
Kind = Literal["config", "users", "data"]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class PortableConfig(Contract):
    theme: Literal["system", "dark", "light"] | None = None
    language: Literal["pt", "en", "es"] | None = None
    timezone: (
        Annotated[
            str,
            StringConstraints(
                max_length=64, pattern=r"^[A-Za-z_]+(?:/[A-Za-z0-9_+-]+)*$"
            ),
        ]
        | None
    ) = None
    selectedModel: (  # noqa: N815
        Annotated[
            str,
            StringConstraints(
                min_length=1,
                max_length=160,
                pattern=r"^[A-Za-z0-9_][A-Za-z0-9_. -]*(?:/[A-Za-z0-9_][A-Za-z0-9_. -]*)?(?::[A-Za-z0-9_][A-Za-z0-9_.-]*)?$",
            ),
        ]
        | None
    ) = None
    sidebarPosition: Literal["left", "right"] | None = None  # noqa: N815


class PortableUser(Contract):
    source_id: Identifier
    name: Annotated[str, StringConstraints(min_length=1, max_length=100)]
    username: Annotated[
        str,
        StringConstraints(min_length=1, max_length=100, pattern=r"^[a-zA-Z0-9_.#-]+$"),
    ]
    email: Annotated[str, StringConstraints(max_length=254)]
    proposed_role: Literal["root", "admin", "member", "viewer"]


class PortableToolCall(Contract):
    id: Identifier
    name: Annotated[str, StringConstraints(min_length=1, max_length=200)]
    args: dict[str, JsonValue]


class PortableMessage(Contract):
    role: Literal["user", "assistant", "tool"]
    text: Text
    asset_ids: Annotated[list[Identifier], Field(max_length=100)] = Field(
        default_factory=list
    )
    tool_calls: Annotated[list[PortableToolCall], Field(max_length=100)] = Field(
        default_factory=list
    )
    tool_call_id: Identifier | None = None
    name: Annotated[str, StringConstraints(max_length=200)] | None = None


class ConversationRecord(Contract):
    kind: Literal["conversation"]
    source_id: Identifier
    owner: Identifier
    workspace: Identifier | None
    messages: Annotated[list[PortableMessage], Field(max_length=10000)]


class MemoryRecord(Contract):
    kind: Literal["memory"]
    source_id: Identifier
    owner: Identifier
    workspace: Identifier | None
    scope_kind: Literal["workspace", "conversation"]
    scope_id: Identifier
    text: Text


class ArtifactRecord(Contract):
    kind: Literal["artifact"]
    source_id: Identifier
    owner: Identifier
    workspace: Identifier | None
    media_type: Literal[
        "image/png",
        "image/jpeg",
        "image/gif",
        "image/webp",
        "audio/mpeg",
        "audio/wav",
        "audio/ogg",
        "audio/webm",
        "audio/mp4",
        "audio/flac",
        "video/mp4",
        "video/webm",
        "video/quicktime",
        "application/pdf",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        "application/vnd.oasis.opendocument.text",
        "application/vnd.oasis.opendocument.spreadsheet",
        "application/vnd.oasis.opendocument.presentation",
    ]
    content_base64: Annotated[str, Field(max_length=22_000_000)]
    conversation: Identifier | None = None


class WorkspaceRecord(Contract):
    kind: Literal["workspace"]
    source_id: Identifier
    owner: Identifier
    name: Annotated[str, StringConstraints(min_length=1, max_length=200)]


DataRecord = Annotated[
    ConversationRecord | MemoryRecord | ArtifactRecord | WorkspaceRecord,
    Field(discriminator="kind"),
]


class UsersPayload(Contract):
    users: Annotated[list[PortableUser], Field(max_length=10000)]


class DataPayload(Contract):
    records: Annotated[list[DataRecord], Field(max_length=10000)]
