"""Toolsets adiados: tools raras que só entram no schema quando o agente pede.

Mandar as ~195 tools em toda chamada custa dezenas de milhares de tokens. As
integrações externas e as ferramentas especializadas abaixo ficam fora do
schema inicial; o agente as liga com ``enable_toolset`` e elas valem a partir
da chamada seguinte do mesmo turno.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from pydantic import BaseModel, Field

from backend.tools.registry import ToolExtras, ToolRegistry, ToolSpec

if TYPE_CHECKING:
    from collections.abc import Iterable

ENABLE_TOOLSET_TOOL = "enable_toolset"
SEARCH_TOOLS_TOOL = "search_tools"
DESCRIBE_TOOL = "describe_tool"

# toolset -> (descrição curta, módulos cujas tools pertencem a ele)
DEFERRED_TOOLSETS: dict[str, tuple[str, frozenset[str]]] = {
    "browser": ("navegação e automação do navegador", frozenset({"browser"})),
    "browser_devtools": (
        "DevTools do navegador: rede, console, DOM, performance, storage",
        frozenset({"browser_devtools"}),
    ),
    "computer_use": (
        "controle de mouse, teclado e tela do desktop",
        frozenset({"computer_use"}),
    ),
    "crypto": (
        "hash, HMAC, UUID, base64 e utilidades criptográficas",
        frozenset({"crypto_utils"}),
    ),
    "context_graph": ("grafo de contexto do código", frozenset({"context_graph"})),
    "fs": ("leitura, edição, busca e operações de arquivos", frozenset({"fs"})),
    "git": ("operações Git e GitHub", frozenset({"git", "github", "gh"})),
    "google_workspace": ("Gmail e Google Drive", frozenset({"gmail", "gdrive"})),
    "team_tools": (
        "Slack, Jira, Linear e Notion",
        frozenset({"slack", "jira", "linear", "notion"}),
    ),
    "home_and_media": (
        "Home Assistant e YouTube",
        frozenset({"homeassistant", "youtube"}),
    ),
    "kanban": ("quadro kanban do workspace", frozenset({"kanban"})),
}


def toolset_for(spec: ToolSpec) -> str | None:
    """Toolset adiado a que a tool pertence, ou ``None`` se for sempre ativa."""
    module = getattr(spec.handler, "__module__", "").rsplit(".", 1)[-1]
    for name, (_desc, modules) in DEFERRED_TOOLSETS.items():
        if module in modules:
            return name
    # Progressive disclosure: qualquer módulo fora da superfície essencial
    # também fica pesquisável, sem exigir uma lista manual para cada integração.
    return module or None


def toolset_description(name: str) -> str:
    """Descrição estável para um grupo explícito ou derivado do módulo."""
    configured = DEFERRED_TOOLSETS.get(name)
    if configured is not None:
        return configured[0]
    return f"Capacidades do módulo {name.replace('_', ' ')}"


class _EnableToolsetArgs(BaseModel):
    name: str = Field(description="Nome do toolset a ativar.")


def _enable_description(
    toolsets: dict[str, list[str]], *, include_tools: bool = True
) -> str:
    lines = [
        (
            "Ativa um grupo de tools que não está no schema atual. As tools "
            "ativadas ficam disponíveis a partir da próxima chamada. "
            "Toolsets disponíveis:"
        )
    ]
    for name, tools in sorted(toolsets.items()):
        summary = f"- {name}: {toolset_description(name)} ({len(tools)} tools"
        if include_tools:
            summary += f": {', '.join(tools)}"
        lines.append(f"{summary})")
    return "\n".join(lines)


class _SearchToolsArgs(BaseModel):
    query: str = Field(
        default="", description="Capacidade ou palavra-chave para pesquisar."
    )


class _DescribeToolArgs(BaseModel):
    name: str = Field(description="Nome da tool ou grupo a descrever.")


def _search_description(
    toolsets: dict[str, list[str]], *, include_tools: bool = True
) -> str:
    return (
        "Pesquisa o catálogo de capacidades que ainda não está no schema. "
        "Use antes de tentar uma integração ou ferramenta especializada. "
        "Os resultados mostram os nomes das ferramentas encontradas. "
        "Grupos disponíveis:\n"
        + _enable_description(toolsets, include_tools=include_tools)
    )


def build_registry_with_deferred(
    specs: Iterable[ToolSpec],
    *,
    defer: bool = True,
    always_active: frozenset[str] = frozenset(),
) -> ToolRegistry:
    """Registro com as tools sempre ativas e as raras adiadas.

    ``always_active`` lista tools que nunca são adiadas (as das Workbenches,
    compartilhadas com o usuário). Com ``defer=False`` tudo entra ativo.
    """
    registry = ToolRegistry()
    for spec in specs:
        toolset = (
            toolset_for(spec) if defer and spec.name not in always_active else None
        )
        if toolset is None:
            registry.register(spec)
        else:
            registry.defer(toolset, spec)

    pending = registry.deferred_toolsets()
    if not pending:
        return registry

    def _matches(query: str, name: str, tools: list[str]) -> bool:
        haystack = f"{name} {toolset_description(name)} {' '.join(tools)}".casefold()
        return not query or all(token in haystack for token in query.casefold().split())

    async def _search(query: str = "") -> str:
        matches = {
            name: tools
            for name, tools in registry.deferred_toolsets().items()
            if _matches(query.strip(), name, tools)
        }
        if not matches:
            return "Nenhuma capacidade encontrada no catálogo."
        return _search_description(matches)

    async def _describe(name: str) -> str:
        normalized = name.strip().casefold()
        for group, deferred_specs in registry._deferred.items():
            if group.casefold() == normalized:
                return _search_description({group: sorted(deferred_specs)})
            for spec_name, spec in deferred_specs.items():
                if spec_name.casefold() == normalized:
                    return f"{spec.name}: {spec.description}"
        return f"Nenhuma capacidade adiada chamada '{name}'."

    async def _enable(name: str) -> str:
        if name not in registry.deferred_toolsets():
            active = ", ".join(sorted(registry.deferred_toolsets())) or "nenhum"
            return f"Error: toolset '{name}' não existe ou já está ativo. Disponíveis: {active}."
        tools = registry.activate(name)
        return (
            f"Toolset '{name}' ativado: {', '.join(tools)}. "
            "As tools ficam disponíveis a partir da próxima chamada."
        )

    registry.register(
        ToolSpec(
            name=ENABLE_TOOLSET_TOOL,
            description=_enable_description(pending, include_tools=False),
            args_model=_EnableToolsetArgs,
            handler=_enable,
            extras=ToolExtras(category="meta", icon="plug"),
            needs_ctx=False,
        )
    )
    registry.register(
        ToolSpec(
            name=SEARCH_TOOLS_TOOL,
            description=(
                "Pesquisa os toolsets adiados por capacidade ou nome e retorna "
                "os grupos correspondentes. Ative um grupo com enable_toolset."
            ),
            args_model=_SearchToolsArgs,
            handler=_search,
            extras=ToolExtras(category="meta", icon="search"),
            needs_ctx=False,
        )
    )
    registry.register(
        ToolSpec(
            name=DESCRIBE_TOOL,
            description="Descreve uma capacidade ou tool encontrada no catálogo.",
            args_model=_DescribeToolArgs,
            handler=_describe,
            extras=ToolExtras(category="meta", icon="info"),
            needs_ctx=False,
        )
    )
    return registry
