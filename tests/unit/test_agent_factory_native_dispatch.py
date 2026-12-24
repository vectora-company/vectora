"""``get_native_agent`` e o fallback nativo-primeiro de
``aget_thread_messages``/``aget_thread_pending_interrupt`` — a superfície de
``backend/services/agent_factory.py`` que ``backend/api/handlers/chat.py``
consome no dispatch de produção (StreamChat/ResumeChat).
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

from backend.chat import agent_factory as af
from backend.conversations.types.message import (
    ContentBlock,
    MessageRole,
    ToolCall,
    VMessage,
    text_message,
)
from backend.storage.persistence.native.session_store import SessionStore
from backend.storage.sqlite.pool import AsyncConnectionPool


@pytest.fixture(autouse=True)
def _limpa_cache_native_agent() -> Iterator[None]:
    af._native_agents.clear()
    yield
    af._native_agents.clear()


@pytest.fixture
async def session_store(tmp_path: Path) -> AsyncIterator[SessionStore]:
    pool = AsyncConnectionPool(str(tmp_path / "native.db"), min_size=1, max_size=2)
    await pool.open()
    store = SessionStore(pool)
    await store.setup()
    try:
        yield store
    finally:
        await pool.close()


class TestGetNativeAgent:
    def test_unknown_workspace_does_not_fall_back_to_process_directory(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from backend.files.workspace.workspace import workspace_registry

        monkeypatch.setattr(workspace_registry, "get", lambda _workspace_id: None)

        with pytest.raises(LookupError, match="workspace não encontrado"):
            af._load_project_docs("missing-workspace")

    def test_local_model_uses_the_same_system_prompt_as_remote_model(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(af, "_load_session_context", lambda _workspace_id: None)
        monkeypatch.setattr(
            af,
            "_build_skills_context",
            lambda _user_id, _workspace_id, _project_root, _runtime_id: None,
        )
        monkeypatch.setattr(
            af, "_native_tool_registry", lambda *_args, **_kwargs: af.ToolRegistry()
        )

        local_agent = af._build_native_agent(
            None, True, None, None, None, model_id="llamacpp:qwen-local"
        )
        remote_agent = af._build_native_agent(
            None, True, None, None, None, model_id="openrouter:vendor/model"
        )

        assert local_agent.system_prompt == remote_agent.system_prompt
        assert (
            "Use as ferramentas disponíveis quando a solicitação exigir"
            in local_agent.system_prompt
        )
        assert (
            "Use ferramentas para concluir o pedido atual"
            not in local_agent.system_prompt
        )

    def test_local_model_uses_progressive_tool_discovery(
        self,
    ) -> None:
        registry = af._native_tool_registry(False, None, model_id="llamacpp:qwen-local")

        active_names = {tool.name for tool in registry.all()}
        deferred = registry.deferred_toolsets()

        assert active_names == {"enable_toolset", "search_tools", "describe_tool"}
        assert "fs" in deferred
        assert "file_search" in deferred["fs"]

        registry.activate("fs")

        assert registry.get("file_search") is not None

    def test_system_prompts_separate_agent_from_language_model(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(af, "_load_session_context", lambda _workspace_id: None)
        monkeypatch.setattr(
            af,
            "_build_skills_context",
            lambda _user_id, _workspace_id, _project_root, _runtime_id: None,
        )

        prompt = af._build_session_system_prompt()

        assert "Vectora Ltda" in prompt
        assert "modelo de linguagem selecionado é um componente separado" in prompt
        assert "Vectora não desenvolve nem é o modelo selecionado" in prompt

    def test_workspace_instruction_errors_abort_prompt_construction(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def raise_context_error(_workspace_id: str | None) -> str:
            raise OSError("workspace configuration unavailable")

        monkeypatch.setattr(af, "_load_session_context", raise_context_error)

        with pytest.raises(RuntimeError, match="conversa não será iniciada"):
            af._build_session_system_prompt(workspace_id="workspace-1")

    async def test_local_model_defers_tools_until_their_group_is_requested(
        self,
    ) -> None:
        agent = await af.get_native_agent(
            user_id="local-defaults",
            chat_mode=False,
            model_id="llamacpp:qwen-local",
        )
        names = {tool.name for tool in agent.tool_registry.all()}

        assert names == {"enable_toolset", "search_tools", "describe_tool"}
        assert "delegate_to_subagent" not in names
        assert agent.subagent_catalog == {}
        deferred = agent.tool_registry.deferred_toolsets()
        deferred_names = {name for group in deferred.values() for name in group}
        assert {"file_read", "terminal", "web_search"} <= deferred_names
        assert "fs" in deferred
        assert (
            not (af._LOCAL_BACKGROUND_TOOLS | af._LOCAL_KANBAN_TOOLS) & deferred_names
        )

    async def test_local_model_preferences_restore_each_capability_group(self) -> None:
        agent = await af.get_native_agent(
            user_id="local-enabled",
            chat_mode=False,
            model_id="ollama:qwen-local",
            local_subagents_enabled=True,
            local_background_tasks_enabled=True,
            local_kanban_enabled=True,
        )
        names = {tool.name for tool in agent.tool_registry.all()}

        assert "delegate_to_subagent" not in names
        assert agent.subagent_catalog
        deferred = agent.tool_registry.deferred_toolsets()
        deferred_names = {name for group in deferred.values() for name in group}
        assert "delegate_to_subagent" in deferred_names
        assert {"schedule_task", "create_background_task"} <= set(
            deferred.get("background", [])
        )
        assert {"kanban_list", "kanban_create"} <= set(deferred.get("kanban", []))

    async def test_local_profile_switches_do_not_disable_remote_capabilities(
        self,
    ) -> None:
        agent = await af.get_native_agent(
            user_id="remote-defaults",
            chat_mode=False,
            model_id="openai:gpt-5.5",
        )
        names = {tool.name for tool in agent.tool_registry.all()}

        assert "delegate_to_subagent" in names
        assert agent.subagent_catalog
        deferred = agent.tool_registry.deferred_toolsets()
        assert "schedule_task" in deferred.get("background", [])
        assert "kanban_list" in deferred.get("kanban", [])

    async def test_local_provider_detection_does_not_match_model_name_substrings(
        self,
    ) -> None:
        assert af._is_local_model("ollama:qwen3")
        assert af._is_local_model("llamacpp:qwen-local")
        assert af._is_local_model("dmr:llama3")
        assert not af._is_local_model("openrouter:vendor/llamacpp-test")
        assert not af._is_local_model("openai:gpt-5")

    async def test_dev_mode_inclui_delegate_to_subagent_e_catalogo_de_souls(
        self,
    ) -> None:
        agent = await af.get_native_agent(user_id="local", chat_mode=False)

        nomes = {t.name for t in agent.tool_registry.all()}
        assert "file_read" in nomes
        assert "web_search" in nomes
        assert "delegate_to_subagent" in nomes

        assert set(agent.subagent_catalog) == {
            "coder",
            "search",
            "reviewer",
            "tester",
            "devops",
            "writer-docs",
            "data-analyst",
            "security-auditor",
            "browser-qa",
            "planner",
        }
        coder = agent.subagent_catalog["coder"]
        assert any(t.name == "file_write" for t in coder.tools)
        # ask_parent_agent só faz sentido dentro de uma delegação.
        assert any(t.name == "ask_parent_agent" for t in coder.tools)

    async def test_chat_mode_restringe_tools_e_nao_tem_subagentes(self) -> None:
        agent = await af.get_native_agent(user_id="local", chat_mode=True)

        nomes = {t.name for t in agent.tool_registry.all()}
        assert "web_search" in nomes
        assert "file_write" not in nomes
        assert "delegate_to_subagent" not in nomes
        assert agent.subagent_catalog == {}

    async def test_native_agent_catalog_matches_node_contract(self) -> None:
        """O dispatch em produção não pode perder tools entre node e agente."""
        from backend.tools.nodes.tools import ALL_TOOL_NAMES, CHAT_TOOL_NAMES

        code_agent = await af.get_native_agent(user_id="contract", chat_mode=False)
        code_names = {tool.name for tool in code_agent.tool_registry.all()}
        from backend.tools.toolsets import (
            DESCRIBE_TOOL,
            ENABLE_TOOLSET_TOOL,
            SEARCH_TOOLS_TOOL,
        )

        active_names = {
            "delegate_to_subagent",
            "file_read",
            "file_edit",
            "file_search",
            "grep",
            "list_dir",
            "terminal",
            "git_status",
            "git_diff",
            "web_search",
        }
        assert code_names == {
            *active_names,
            ENABLE_TOOLSET_TOOL,
            SEARCH_TOOLS_TOOL,
            DESCRIBE_TOOL,
        }
        deferred_names = {
            name
            for names in code_agent.tool_registry.deferred_toolsets().values()
            for name in names
        }
        assert (code_names | deferred_names) - {
            ENABLE_TOOLSET_TOOL,
            SEARCH_TOOLS_TOOL,
            DESCRIBE_TOOL,
        } == {
            *ALL_TOOL_NAMES,
            "delegate_to_subagent",
        }

        chat_agent = await af.get_native_agent(user_id="contract-chat", chat_mode=True)
        chat_names = {tool.name for tool in chat_agent.tool_registry.all()}
        assert chat_names == set(CHAT_TOOL_NAMES)

    async def test_cache_por_user_chat_mode_workspace(self) -> None:
        a1 = await af.get_native_agent(user_id="alice", chat_mode=False)
        a2 = await af.get_native_agent(user_id="alice", chat_mode=False)
        a3 = await af.get_native_agent(user_id="bob", chat_mode=False)

        assert a1 is a2
        assert a1 is not a3


class TestNativeSubagentCatalogAbac:
    def test_souls_expoem_matrizes_de_tools_sem_excesso_de_permissao(self) -> None:
        """Cada Soul deve receber exatamente a superfície do seu contrato."""
        from backend.chat.agents.souls import SOUL_CATALOG

        def names(soul_name: str) -> set[str]:
            return {tool.name for tool in SOUL_CATALOG[soul_name].tools}

        coder = names("coder")
        assert "browser_navigate" not in coder
        assert "gh_pr_merge" not in coder
        assert "git_merge" not in coder
        assert "git_revert" not in coder

        reviewer = names("reviewer")
        assert reviewer <= {
            "git_status",
            "git_operation",
            "git_operations",
            "git_commit_suggestion",
            "git_log",
            "git_diff",
            "file_read",
            "grep",
            "list_dir",
            "vector_search",
            "ask_parent_agent",
        }

        writer = names("writer-docs")
        assert "terminal" not in writer
        assert "file_delete" not in writer
        assert "file_move" not in writer
        assert "git_commit" not in writer

        planner = names("planner")
        assert "file_write" not in planner
        assert "terminal" not in planner
        assert "git_commit" not in planner

        search = names("search")
        assert "vector_search" in search
        assert "ingest_docs" not in search
        assert "embedding" not in search
        assert "manage_retriever" not in search

        security = names("security-auditor")
        assert "git_branch" not in security
        assert "file_write" not in security
        assert "manage_retriever" not in security

        analyst = names("data-analyst")
        assert "write_terminal" not in analyst
        assert "terminal" not in analyst
        assert "file_write" not in analyst

        readonly_git = {
            "git_status",
            "git_operation",
            "git_operations",
            "git_commit_suggestion",
            "git_log",
            "git_diff",
        }
        for soul_name in SOUL_CATALOG:
            assert readonly_git <= names(soul_name), soul_name

    async def test_coder_nao_reescreve_historico_via_amend(self) -> None:
        """O subagente Coder recebe git_commit sem amend: o handler recusa
        ``amend=True`` antes de tocar no repositório."""
        from unittest.mock import MagicMock

        catalog = af._native_subagent_catalog(None)
        commit = next(t for t in catalog["coder"].tools if t.name == "git_commit")

        resultado = await commit.handler(ctx=MagicMock(), message="rewrite", amend=True)

        assert resultado.startswith("Error:")
        assert "amend" in resultado

    def test_disabled_tools_filtradas_do_catalogo(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """ABAC/kill-switch: tools desabilitadas saem das specs nativas de
        subagente (substitui a cobertura do antigo _subagent_specs legado)."""
        from backend.tools import tool_policy

        monkeypatch.setattr(
            tool_policy, "effective_disabled", lambda user_id: {"file_write"}
        )

        catalog = af._native_subagent_catalog(user_id="u1")
        coder_tools = {t.name for t in catalog["coder"].tools}
        assert "file_write" not in coder_tools
        assert "terminal" in coder_tools
        # ask_parent_agent continua presente (via grupo `aitl`).
        assert "ask_parent_agent" in coder_tools

    def test_soul_readonly_nunca_ganha_tool_de_escrita_mesmo_sem_kill_switch(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Gap real (revisão de 2026-08-30): o teste acima só provava ABAC
        pra `coder` — não prova que uma SOUL genuinamente read-only
        (`reviewer`: só `git_readonly`/`fs_readonly`/`rag`/`aitl` nos
        `tool_groups`) permanece sem tool de escrita mesmo com
        `effective_disabled` vazio, ou seja, que a resolução de tool_groups
        em si (não o kill-switch) é quem garante o enforcement."""
        from backend.tools import tool_policy

        monkeypatch.setattr(tool_policy, "effective_disabled", lambda user_id: set())

        catalog = af._native_subagent_catalog(user_id="u1")
        reviewer_tools = {t.name for t in catalog["reviewer"].tools}
        assert "file_write" not in reviewer_tools
        assert "file_edit" not in reviewer_tools
        assert "terminal" not in reviewer_tools
        assert "git_status" in reviewer_tools
        assert "ask_parent_agent" in reviewer_tools


class TestAgetThreadMessagesNativePrimeiro:
    async def test_thread_com_historico_nativo_usa_sessionstore(
        self, session_store: SessionStore
    ) -> None:
        await session_store.create_session("thread-nativa", user_id="alice")
        await session_store.append_message(
            "thread-nativa", text_message(MessageRole.SYSTEM, "prompt de sistema")
        )
        id_user = await session_store.append_message(
            "thread-nativa", text_message(MessageRole.USER, "oi")
        )
        await session_store.append_message(
            "thread-nativa",
            text_message(MessageRole.ASSISTANT, "olá!"),
            parent_message_id=id_user,
        )

        with patch.object(
            af, "get_session_store", AsyncMock(return_value=session_store)
        ):
            pairs = await af.aget_thread_messages("thread-nativa")

        assert [p[:2] for p in pairs] == [("human", "oi"), ("assistant", "olá!")]
        # checkpoint_id nativo é o id da mensagem (fork target de
        # SessionStore.set_branch_head).
        assert pairs[0][2] == str(id_user)

    async def test_filtra_mensagens_de_tool_e_system(
        self, session_store: SessionStore
    ) -> None:
        await session_store.create_session("thread-2", user_id="alice")
        assistente = VMessage(
            role=MessageRole.ASSISTANT,
            content=[],
            tool_calls=[ToolCall(id="call_1", name="somar", args={"a": 1})],
        )
        id_a = await session_store.append_message("thread-2", assistente)
        await session_store.append_message(
            "thread-2",
            VMessage(
                role=MessageRole.TOOL,
                content=[],
                tool_call_id="call_1",
                name="somar",
            ),
            parent_message_id=id_a,
        )

        with patch.object(
            af, "get_session_store", AsyncMock(return_value=session_store)
        ):
            pairs = await af.aget_thread_messages("thread-2")

        # Mensagem do assistente sem texto (só tool_calls) e o resultado de
        # tool nunca aparecem no histórico exibido ao usuário.
        assert pairs == []

    async def test_preserva_mensagem_com_apenas_imagem_e_asset(
        self, session_store: SessionStore
    ) -> None:
        await session_store.create_session("thread-image", user_id="alice")
        await session_store.append_message(
            "thread-image",
            VMessage(
                role=MessageRole.USER,
                content=[
                    ContentBlock(
                        kind="image_url",
                        asset_id="asset-1",
                        image_url="data:image/png;base64,x",
                    )
                ],
            ),
        )

        with patch.object(
            af, "get_session_store", AsyncMock(return_value=session_store)
        ):
            pairs = await af.aget_thread_messages("thread-image")

        assert pairs[0][1] == ""
        assert pairs[0][3] == [
            {
                "kind": "image",
                "name": "asset-1",
                "mimeType": "image/png",
                "size": 0,
                "url": "/threads/thread-image/assets/asset-1",
                "asset_id": "asset-1",
            }
        ]

    async def test_reidrata_anexo_legado_por_filename(
        self, session_store: SessionStore
    ) -> None:
        await session_store.create_session("thread-legacy-image", user_id="alice")
        await session_store.append_message(
            "thread-legacy-image",
            VMessage(
                role=MessageRole.USER,
                content=[ContentBlock(kind="image_url", attachment_name="old.png")],
            ),
        )

        with patch.object(
            af, "get_session_store", AsyncMock(return_value=session_store)
        ):
            pairs = await af.aget_thread_messages("thread-legacy-image")

        assert pairs[0][3] == [
            {
                "kind": "image",
                "name": "old.png",
                "mimeType": "image/png",
                "size": 0,
                "url": "/threads/thread-legacy-image/attachments/old.png",
                "attachment_name": "old.png",
            }
        ]

    async def test_preserva_url_legada_sem_metadados(
        self, session_store: SessionStore
    ) -> None:
        await session_store.create_session("thread-legacy-url", user_id="alice")
        await session_store.append_message(
            "thread-legacy-url",
            VMessage(
                role=MessageRole.USER,
                content=[
                    ContentBlock(
                        kind="image_url",
                        image_url="https://cdn.example.test/legacy.png",
                    )
                ],
            ),
        )

        with patch.object(
            af, "get_session_store", AsyncMock(return_value=session_store)
        ):
            pairs = await af.aget_thread_messages("thread-legacy-url")

        assert pairs[0][3][0]["url"] == "https://cdn.example.test/legacy.png"

    async def test_thread_sem_mensagem_nativa_devolve_lista_vazia(
        self, session_store: SessionStore
    ) -> None:
        """Uma thread sem nenhum registro no SessionStore devolve lista
        vazia direto."""
        with patch.object(
            af, "get_session_store", AsyncMock(return_value=session_store)
        ):
            pairs = await af.aget_thread_messages("thread-inexistente")

        assert pairs == []


class TestAgetThreadPendingInterruptNativePrimeiro:
    async def test_pendencia_nativa_e_devolvida_do_session_store(
        self, session_store: SessionStore
    ) -> None:
        await session_store.create_session("thread-hitl", user_id="alice")
        await session_store.put_pending_approval(
            "thread-hitl",
            interrupt_id="intr-1",
            tool_name="file_write",
            tool_call_id="call_1",
            args={"path": "a.py"},
        )

        with patch.object(
            af, "get_session_store", AsyncMock(return_value=session_store)
        ):
            pending = await af.aget_thread_pending_interrupt("thread-hitl")

        assert pending == {
            "tool_name": "file_write",
            "args": {"path": "a.py"},
            "interrupt_id": "intr-1",
            "options": [],
            "priority": 0,
            "expires_at": None,
        }

    async def test_sem_pendencia_nativa_devolve_none(
        self, session_store: SessionStore
    ) -> None:
        with patch.object(
            af, "get_session_store", AsyncMock(return_value=session_store)
        ):
            pending = await af.aget_thread_pending_interrupt("thread-sem-pendencia")

        assert pending is None


class TestAgetThreadTodosNativo:
    async def test_devolve_o_snapshot_da_ultima_chamada_de_write_todos(
        self, session_store: SessionStore
    ) -> None:
        import json

        await session_store.create_session("thread-todos", user_id="alice")
        assistente = VMessage(
            role=MessageRole.ASSISTANT,
            content=[],
            tool_calls=[ToolCall(id="call_1", name="write_todos", args={})],
        )
        id_a = await session_store.append_message("thread-todos", assistente)
        await session_store.append_message(
            "thread-todos",
            VMessage(
                role=MessageRole.TOOL,
                content=[
                    ContentBlock(
                        kind="text",
                        text=json.dumps(
                            [
                                {"content": "passo 1", "status": "completed"},
                                {"content": "passo 2", "status": "in_progress"},
                            ]
                        ),
                    )
                ],
                tool_call_id="call_1",
                name="write_todos",
            ),
            parent_message_id=id_a,
        )

        with patch.object(
            af, "get_session_store", AsyncMock(return_value=session_store)
        ):
            todos = await af.aget_thread_todos("thread-todos")

        assert todos == [
            {"content": "passo 1", "status": "completed"},
            {"content": "passo 2", "status": "in_progress"},
        ]

    async def test_usa_a_chamada_mais_recente_quando_ha_varias(
        self, session_store: SessionStore
    ) -> None:
        import json

        await session_store.create_session("thread-todos-2", user_id="alice")
        parent_id = None
        for i, todos_json in enumerate(
            [
                [{"content": "primeira versão", "status": "pending"}],
                [{"content": "segunda versão", "status": "completed"}],
            ]
        ):
            assistente = VMessage(
                role=MessageRole.ASSISTANT,
                content=[],
                tool_calls=[ToolCall(id=f"call_{i}", name="write_todos", args={})],
            )
            parent_id = await session_store.append_message(
                "thread-todos-2", assistente, parent_message_id=parent_id
            )
            parent_id = await session_store.append_message(
                "thread-todos-2",
                VMessage(
                    role=MessageRole.TOOL,
                    content=[ContentBlock(kind="text", text=json.dumps(todos_json))],
                    tool_call_id=f"call_{i}",
                    name="write_todos",
                ),
                parent_message_id=parent_id,
            )

        with patch.object(
            af, "get_session_store", AsyncMock(return_value=session_store)
        ):
            todos = await af.aget_thread_todos("thread-todos-2")

        assert todos == [{"content": "segunda versão", "status": "completed"}]

    async def test_thread_sem_chamada_de_write_todos_devolve_lista_vazia(
        self, session_store: SessionStore
    ) -> None:
        """Borda: thread com histórico normal (sem write_todos) não deve
        lançar nem confundir outra tool com a checklist."""
        await session_store.create_session("thread-sem-todos", user_id="alice")
        await session_store.append_message(
            "thread-sem-todos", text_message(MessageRole.USER, "oi")
        )

        with patch.object(
            af, "get_session_store", AsyncMock(return_value=session_store)
        ):
            todos = await af.aget_thread_todos("thread-sem-todos")

        assert todos == []

    async def test_ultima_chamada_com_erro_e_ignorada_usa_a_anterior_valida(
        self, session_store: SessionStore
    ) -> None:
        import json

        await session_store.create_session("thread-todos-erro", user_id="alice")
        assistente1 = VMessage(
            role=MessageRole.ASSISTANT,
            content=[],
            tool_calls=[ToolCall(id="call_1", name="write_todos", args={})],
        )
        parent_id = await session_store.append_message("thread-todos-erro", assistente1)
        parent_id = await session_store.append_message(
            "thread-todos-erro",
            VMessage(
                role=MessageRole.TOOL,
                content=[
                    ContentBlock(
                        kind="text",
                        text=json.dumps([{"content": "válido", "status": "pending"}]),
                    )
                ],
                tool_call_id="call_1",
                name="write_todos",
            ),
            parent_message_id=parent_id,
        )
        assistente2 = VMessage(
            role=MessageRole.ASSISTANT,
            content=[],
            tool_calls=[ToolCall(id="call_2", name="write_todos", args={})],
        )
        parent_id = await session_store.append_message(
            "thread-todos-erro", assistente2, parent_message_id=parent_id
        )
        await session_store.append_message(
            "thread-todos-erro",
            VMessage(
                role=MessageRole.TOOL,
                content=[ContentBlock(kind="text", text="Error: argumentos inválidos")],
                tool_call_id="call_2",
                name="write_todos",
                is_error=True,
            ),
            parent_message_id=parent_id,
        )

        with patch.object(
            af, "get_session_store", AsyncMock(return_value=session_store)
        ):
            todos = await af.aget_thread_todos("thread-todos-erro")

        assert todos == [{"content": "válido", "status": "pending"}]


def test_soul_prompts_preserve_tool_boundaries() -> None:
    """Prompts must agree with each SOUL's allowed tools."""
    from backend.chat.agents.souls import SOUL_CATALOG

    coder = SOUL_CATALOG["coder"].system_prompt
    assert "unrestricted" not in coder
    assert "browser_navigate" not in coder
    assert "The Coder Agent has no browser tools" in coder
    assert "### Git and terminal boundary" in coder
    assert "`file_read`, `file_edit`, `file_write`" in coder
    assert "`save_memory`, `get_memory`, `delete_memory`" in coder
    search = SOUL_CATALOG["search"].system_prompt
    assert "manage_retriever" not in search
    assert "cleanup to the Coder Agent" in search
    assert "### Read-only RAG-first strategy" in search
