from __future__ import annotations

from backend.chat.types.context import VectoraContext, ctx_from_config
from backend.chat.types.questions import QuestionStatus, StructuredQuestionRecord
from backend.conversations.types.message import (
    ContentBlock,
    MessageRole,
    ToolCall,
    ToolCallChunk,
    VMessage,
    VMessageChunk,
    text_message,
)
from backend.conversations.types.session import SessionMetadata
from backend.core.types.contracts import (
    ApprovalMetadata,
    ChangedFile,
    JsonObject,
    JsonValue,
    ToolOption,
    UsageSnapshot,
)
from backend.files.types.documents import ArtifactMetadata, Document
from backend.files.types.workspace import Workspace
from backend.identity.types.agents import MemoryEntry, UIMetrics
from backend.integrations.types.web import (
    CrawlRequest,
    FetchedDocument,
    MapRequest,
    SearchDiagnostic,
    SearchResponse,
    SearchResult,
)
from backend.memory.types.context_graph import (
    GraphConfidence,
    GraphDocument,
    GraphEdge,
    GraphFileType,
    GraphHyperedge,
    GraphNode,
    GraphRelation,
)
from backend.providers.types.providers import (
    ProviderDownloadProgress,
    ProviderKind,
    ProviderModel,
)
from backend.settings.types.safe_root import SafeRoot
from backend.storage.types.storage import HealthResult, QueueTask
from backend.workbenches.browser.types.browser import (
    BrowserConsoleEntry,
    BrowserNetworkEntry,
    BrowserProfileKind,
    BrowserTab,
    BrowserTarget,
    NetworkProfile,
    NetworkProfileName,
)
from backend.workbenches.git.types.git import (
    GitCommitSnapshot,
    GitContract,
    GitDiffSnapshot,
    GitLogSnapshot,
    GitOperationSnapshot,
    GitStatusSnapshot,
)
from backend.workbenches.plan.types.plan import (
    BlockKind,
    DecompositionNode,
    KanbanCard,
    KanbanStatus,
)
from backend.workbenches.terminal.types.shell import (
    ShellState,
    TerminalCommand,
    TerminalResult,
)

__all__ = [
    "ApprovalMetadata",
    "ArtifactMetadata",
    "BlockKind",
    "BrowserConsoleEntry",
    "BrowserNetworkEntry",
    "BrowserProfileKind",
    "BrowserTab",
    "BrowserTarget",
    "ChangedFile",
    "ContentBlock",
    "CrawlRequest",
    "DecompositionNode",
    "Document",
    "FetchedDocument",
    "GitCommitSnapshot",
    "GitContract",
    "GitDiffSnapshot",
    "GitLogSnapshot",
    "GitOperationSnapshot",
    "GitStatusSnapshot",
    "GraphConfidence",
    "GraphDocument",
    "GraphEdge",
    "GraphFileType",
    "GraphHyperedge",
    "GraphNode",
    "GraphRelation",
    "HealthResult",
    "JsonObject",
    "JsonValue",
    "KanbanCard",
    "KanbanStatus",
    "MapRequest",
    "MemoryEntry",
    "MessageRole",
    "NetworkProfile",
    "NetworkProfileName",
    "ProviderDownloadProgress",
    "ProviderKind",
    "ProviderModel",
    "QuestionStatus",
    "QueueTask",
    "SafeRoot",
    "SearchDiagnostic",
    "SearchResponse",
    "SearchResult",
    "SessionMetadata",
    "ShellState",
    "StructuredQuestionRecord",
    "TerminalCommand",
    "TerminalResult",
    "ToolCall",
    "ToolCallChunk",
    "ToolOption",
    "UIMetrics",
    "UsageSnapshot",
    "VMessage",
    "VMessageChunk",
    "VectoraContext",
    "Workspace",
    "ctx_from_config",
    "text_message",
]
