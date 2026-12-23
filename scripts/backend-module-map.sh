#!/usr/bin/env bash
# Mapa completo de reorganização do backend Python em módulos compactos.
# Executado após aprovação do Bruno; mantido como registro reproduzível da movimentação.
# Base mapeada: topo da stack desktop em 6a0aaf4, 585 arquivos rastreados em backend/.
# Uso futuro, a partir da raiz do repositório: bash scripts/backend-module-map.sh
# git mv preserva o histórico de cada arquivo. Ao final, o próprio script
# corrige os imports automaticamente (ver seção final) e cria __init__.py
# nos diretórios novos. Interface.py de cada módulo e suíte completa são
# passos seguintes, fora deste script.
# Raiz de backend/ fica só com main.py e __init__.py.
set -euo pipefail

# Já estão no destino final, sem movimentação:
# backend/__init__.py
# backend/main.py
# backend/mcp/__init__.py
# backend/mcp/server.py
# backend/sandbox/__init__.py
# backend/sandbox/audit.py
# backend/sandbox/docker.py
# backend/sandbox/dry_run.py
# backend/sandbox/egress_bridge.py
# backend/sandbox/egress_proxy.py
# backend/sandbox/isolation.py
# backend/sandbox/jail_exec.py
# backend/sandbox/landlock.py
# backend/sandbox/linux.py
# backend/sandbox/macos.py
# backend/sandbox/mcp_launcher.py
# backend/sandbox/modal.py
# backend/sandbox/policy.py
# backend/sandbox/rlimits.py
# backend/sandbox/runner.py
# backend/sandbox/singularity.py
# backend/sandbox/ssh.py
# backend/sandbox/tls_interception.py
# backend/sandbox/windows.py
# backend/sandbox/worker.py
# backend/sandbox/workspace_jail.py
# backend/scheduling/__init__.py
# backend/scheduling/background_tasks.py
# backend/scheduling/boards.py
# backend/scheduling/budget.py
# backend/scheduling/dag.py
# backend/scheduling/dag_runner.py
# backend/scheduling/delegate.py
# backend/scheduling/file_watcher.py
# backend/scheduling/kanban.py
# backend/scheduling/liveness.py
# backend/scheduling/mq.py
# backend/scheduling/nats_sidecar.py
# backend/scheduling/nl_schedule.py
# backend/scheduling/subagent_runner.py
# backend/storage/__init__.py
# backend/storage/benchmark.py
# backend/storage/dev_stack.py
# backend/storage/dsn.py
# backend/storage/factory.py
# backend/storage/lancedb/__init__.py
# backend/storage/lancedb/connection.py
# backend/storage/lancedb/index.py
# backend/storage/lancedb/optimize.py
# backend/storage/migrations/__init__.py
# backend/storage/migrations/data_migration.py
# backend/storage/migrations/postgres/schema.sql
# backend/storage/migrations/postgres_runner.py
# backend/storage/migrations/runner.py
# backend/storage/migrations/sqlite/schema.sql
# backend/storage/protocols.py
# backend/storage/recipes/__init__.py
# backend/storage/recipes/neon.py
# backend/storage/recipes/qdrant_cloud.py
# backend/storage/recipes/supabase.py
# backend/storage/sqlite/__init__.py
# backend/storage/sqlite/pool.py
# backend/storage/vectorstore/__init__.py
# backend/storage/vectorstore/base.py
# backend/storage/vectorstore/lancedb_backend.py
# backend/storage/vectorstore/qdrant_backend.py
# backend/tools/__init__.py
# backend/tools/aitl.py
# backend/tools/background.py
# backend/tools/context.py
# backend/tools/groups.py
# backend/tools/media.py
# backend/tools/media_native.py
# backend/tools/native/__init__.py
# backend/tools/native/crypto_utils.py
# backend/tools/native/http_request.py
# backend/tools/native/time_now.py
# backend/tools/native/time_parse.py
# backend/tools/questions.py
# backend/tools/registry.py
# backend/tools/search_registry.py
# backend/tools/session_search.py
# backend/tools/thinking.py
# backend/tools/toolsets.py
# backend/tools/web.py

# --- backend/core (68 movimentações) ---
mkdir -p backend/core
mkdir -p backend/core/config
mkdir -p backend/core/contracts
mkdir -p backend/core/contracts/errors
mkdir -p backend/core/contracts/harness
mkdir -p backend/core/contracts/http
mkdir -p backend/core/contracts/quality_gates
mkdir -p backend/core/contracts/settings
mkdir -p backend/core/contracts/sse
mkdir -p backend/core/contracts/tools
mkdir -p backend/core/evaluation
mkdir -p backend/core/evaluation/scenarios/v1
mkdir -p backend/core/evaluation/scenarios/v1/fixtures
mkdir -p backend/core/evaluation/studies/v1
mkdir -p backend/core/http/handlers
mkdir -p backend/core/observability
mkdir -p backend/core/testing
mkdir -p backend/core/types
git mv backend/defaults.env backend/core/config/defaults.env
git mv backend/services/env.py backend/core/config/env.py
git mv backend/contracts/README.md backend/core/contracts/README.md
git mv backend/contracts/VERSION backend/core/contracts/VERSION
git mv backend/contracts/__init__.py backend/core/contracts/__init__.py
git mv backend/contracts/__main__.py backend/core/contracts/__main__.py
git mv backend/contracts/compat.py backend/core/contracts/compat.py
git mv backend/contracts/errors/matrix.json backend/core/contracts/errors/matrix.json
git mv backend/contracts/harness/schema.json backend/core/contracts/harness/schema.json
git mv backend/contracts/http/critical-routes.json backend/core/contracts/http/critical-routes.json
git mv backend/contracts/http/openapi.json backend/core/contracts/http/openapi.json
git mv backend/contracts/http/routes.json backend/core/contracts/http/routes.json
git mv backend/contracts/models.py backend/core/contracts/models.py
git mv backend/contracts/normalize.py backend/core/contracts/normalize.py
git mv backend/contracts/protocol_v1.py backend/core/contracts/protocol_v1.py
git mv backend/contracts/quality_gates/schema.json backend/core/contracts/quality_gates/schema.json
git mv backend/contracts/redaction.py backend/core/contracts/redaction.py
git mv backend/contracts/settings/v1.schema.json backend/core/contracts/settings/v1.schema.json
git mv backend/contracts/sse/events.schema.json backend/core/contracts/sse/events.schema.json
git mv backend/contracts/tools/catalog.json backend/core/contracts/tools/catalog.json
git mv backend/services/debug_dump.py backend/core/debug_dump.py
git mv backend/evaluation/README.md backend/core/evaluation/README.md
git mv backend/evaluation/__init__.py backend/core/evaluation/__init__.py
git mv backend/evaluation/cassette.py backend/core/evaluation/cassette.py
git mv backend/evaluation/installed.py backend/core/evaluation/installed.py
git mv backend/evaluation/isolation.py backend/core/evaluation/isolation.py
git mv backend/evaluation/metrics.py backend/core/evaluation/metrics.py
git mv backend/evaluation/recording.py backend/core/evaluation/recording.py
git mv backend/evaluation/replay_client.py backend/core/evaluation/replay_client.py
git mv backend/evaluation/reports.py backend/core/evaluation/reports.py
git mv backend/evaluation/resources.py backend/core/evaluation/resources.py
git mv backend/evaluation/runner.py backend/core/evaluation/runner.py
git mv backend/evaluation/scenario_runner.py backend/core/evaluation/scenario_runner.py
git mv backend/evaluation/scenarios.py backend/core/evaluation/scenarios.py
git mv backend/evaluation/scenarios/v1/catalog.json backend/core/evaluation/scenarios/v1/catalog.json
git mv backend/evaluation/scenarios/v1/fixtures/browser-search.json backend/core/evaluation/scenarios/v1/fixtures/browser-search.json
git mv backend/evaluation/scenarios/v1/fixtures/file-edit.json backend/core/evaluation/scenarios/v1/fixtures/file-edit.json
git mv backend/evaluation/scenarios/v1/fixtures/mcp.json backend/core/evaluation/scenarios/v1/fixtures/mcp.json
git mv backend/evaluation/scenarios/v1/fixtures/memory.json backend/core/evaluation/scenarios/v1/fixtures/memory.json
git mv backend/evaluation/scenarios/v1/fixtures/rag-context-graph.json backend/core/evaluation/scenarios/v1/fixtures/rag-context-graph.json
git mv backend/evaluation/scenarios/v1/fixtures/terminal-git.json backend/core/evaluation/scenarios/v1/fixtures/terminal-git.json
git mv backend/evaluation/scenarios/v1/fixtures/workspace.json backend/core/evaluation/scenarios/v1/fixtures/workspace.json
git mv backend/evaluation_stages.py backend/core/evaluation/stages.py
git mv backend/evaluation/studies.py backend/core/evaluation/studies.py
git mv backend/evaluation/studies/v1/ncm-reproduction.json backend/core/evaluation/studies/v1/ncm-reproduction.json
git mv backend/evaluation/studies/v1/template.json backend/core/evaluation/studies/v1/template.json
git mv backend/evaluation/studies/v1/tool-policy-dispatch-audit.json backend/core/evaluation/studies/v1/tool-policy-dispatch-audit.json
git mv backend/evaluation/study_evidence.py backend/core/evaluation/study_evidence.py
git mv backend/evaluation/verification.py backend/core/evaluation/verification.py
git mv backend/api/handlers/protocol.py backend/core/http/handlers/protocol.py
git mv backend/services/log_setup.py backend/core/observability/log_setup.py
git mv backend/services/subprocess_logging.py backend/core/observability/subprocess_logging.py
git mv backend/persistence/telemetry.py backend/core/observability/telemetry.py
git mv backend/persistence/tracer.py backend/core/observability/tracer.py
git mv backend/testing/__init__.py backend/core/testing/__init__.py
git mv backend/testing/assertions.py backend/core/testing/assertions.py
git mv backend/testing/fixtures.py backend/core/testing/fixtures.py
git mv backend/testing/message_factory.py backend/core/testing/message_factory.py
git mv backend/testing/mocks.py backend/core/testing/mocks.py
git mv backend/services/text.py backend/core/text.py
git mv backend/vtypes/__init__.py backend/core/types/__init__.py
git mv backend/vtypes/contracts.py backend/core/types/contracts.py
git mv backend/vtypes/ids.py backend/core/types/ids.py
git mv backend/vtypes/logging.py backend/core/types/logging.py
git mv backend/vtypes/metrics.py backend/core/types/metrics.py
git mv backend/vtypes/yaml.py backend/core/types/yaml.py
git mv backend/services/utils.py backend/core/utils.py
git mv backend/version.py backend/core/version.py

# --- backend/identity (7 movimentações) ---
mkdir -p backend/identity
mkdir -p backend/identity/agents
mkdir -p backend/identity/http/handlers
mkdir -p backend/identity/types
git mv backend/services/agent_profiles.py backend/identity/agent_profiles.py
git mv backend/agents/__init__.py backend/identity/agents/__init__.py
git mv backend/agents/_identity.py backend/identity/agents/_identity.py
git mv backend/rbac/device_id.py backend/identity/device_id.py
git mv backend/api/handlers/agent_profiles.py backend/identity/http/handlers/agent_profiles.py
git mv backend/vtypes/agents.py backend/identity/types/agents.py
git mv backend/rbac/username.py backend/identity/username.py

# --- backend/auth (24 movimentações) ---
mkdir -p backend/auth
mkdir -p backend/auth/http/handlers
mkdir -p backend/auth/oauth
mkdir -p backend/auth/rbac
mkdir -p backend/auth/secrets
mkdir -p backend/auth/types
git mv backend/auth.py backend/auth/auth.py
git mv backend/services/env_keys.py backend/auth/env_keys.py
git mv backend/api/handlers/auth.py backend/auth/http/handlers/auth.py
git mv backend/api/handlers/oauth.py backend/auth/http/handlers/oauth.py
git mv backend/api/handlers/oidc.py backend/auth/http/handlers/oidc.py
git mv backend/services/google_oauth.py backend/auth/oauth/google_oauth.py
git mv backend/services/oauth_credentials.py backend/auth/oauth/oauth_credentials.py
git mv backend/services/oauth_http.py backend/auth/oauth/oauth_http.py
git mv backend/services/oauth_products.py backend/auth/oauth/oauth_products.py
git mv backend/services/oauth_state.py backend/auth/oauth/oauth_state.py
git mv backend/rbac/__init__.py backend/auth/rbac/__init__.py
git mv backend/rbac/auth.py backend/auth/rbac/auth.py
git mv backend/rbac/oidc.py backend/auth/rbac/oidc.py
git mv backend/rbac/permissions.py backend/auth/rbac/permissions.py
git mv backend/rbac/token_auth.py backend/auth/rbac/token_auth.py
git mv backend/secrets/__init__.py backend/auth/secrets/__init__.py
git mv backend/secrets/base.py backend/auth/secrets/base.py
git mv backend/secrets/internal.py backend/auth/secrets/internal.py
git mv backend/secrets/keepass.py backend/auth/secrets/keepass.py
git mv backend/secrets/ssh_keys.py backend/auth/secrets/ssh_keys.py
git mv backend/services/security.py backend/auth/security.py
git mv backend/services/service_auth.py backend/auth/service_auth.py
git mv backend/vtypes/auth.py backend/auth/types/auth.py
git mv backend/vtypes/permission.py backend/auth/types/permission.py

# --- backend/settings (13 movimentações) ---
mkdir -p backend/settings
mkdir -p backend/settings/config
mkdir -p backend/settings/http/handlers
mkdir -p backend/settings/types
mkdir -p backend/settings/workspace
git mv backend/config/__init__.py backend/settings/config/__init__.py
git mv backend/config/adapters.py backend/settings/config/adapters.py
git mv backend/config/collection_fields.py backend/settings/config/collection_fields.py
git mv backend/config/collections.py backend/settings/config/collections.py
git mv backend/config/fields.py backend/settings/config/fields.py
git mv backend/config/registry.py backend/settings/config/registry.py
git mv backend/config/server_file.py backend/settings/config/server_file.py
git mv backend/api/handlers/flags.py backend/settings/http/handlers/flags.py
git mv backend/rbac/safe_roots.py backend/settings/safe_roots.py
git mv backend/settings.py backend/settings/settings.py
git mv backend/vtypes/safe_root.py backend/settings/types/safe_root.py
git mv backend/workspace/preference_schema.py backend/settings/workspace/preference_schema.py
git mv backend/workspace/runtime_settings.py backend/settings/workspace/runtime_settings.py

# --- backend/providers (33 movimentações) ---
mkdir -p backend/providers
mkdir -p backend/providers/anthropic
mkdir -p backend/providers/cohere
mkdir -p backend/providers/google
mkdir -p backend/providers/http/handlers
mkdir -p backend/providers/local
mkdir -p backend/providers/ollama
mkdir -p backend/providers/openai
mkdir -p backend/providers/openrouter
mkdir -p backend/providers/types
mkdir -p backend/providers/voyage
git mv backend/llm/__init__.py backend/providers/__init__.py
git mv backend/llm/anthropic/__init__.py backend/providers/anthropic/__init__.py
git mv backend/llm/anthropic/chat_client.py backend/providers/anthropic/chat_client.py
git mv backend/llm/anthropic/client.py backend/providers/anthropic/client.py
git mv backend/llm/backends.py backend/providers/backends.py
git mv backend/llm/base.py backend/providers/base.py
git mv backend/llm/capabilities.py backend/providers/capabilities.py
git mv backend/llm/cohere/__init__.py backend/providers/cohere/__init__.py
git mv backend/llm/cohere/chat_client.py backend/providers/cohere/chat_client.py
git mv backend/llm/cohere/client.py backend/providers/cohere/client.py
git mv backend/llm/fallback_chat_client.py backend/providers/fallback_chat_client.py
git mv backend/llm/google/__init__.py backend/providers/google/__init__.py
git mv backend/llm/google/chat_client.py backend/providers/google/chat_client.py
git mv backend/llm/google/client.py backend/providers/google/client.py
git mv backend/api/handlers/provider_routing.py backend/providers/http/handlers/provider_routing.py
git mv backend/services/docker_model_runner.py backend/providers/local/docker_model_runner.py
git mv backend/services/llamacpp_sidecar.py backend/providers/local/llamacpp_sidecar.py
git mv backend/services/model_catalog.py backend/providers/model_catalog.py
git mv backend/llm/ollama/__init__.py backend/providers/ollama/__init__.py
git mv backend/llm/ollama/capabilities.py backend/providers/ollama/capabilities.py
git mv backend/llm/ollama/chat_client.py backend/providers/ollama/chat_client.py
git mv backend/llm/ollama/client.py backend/providers/ollama/client.py
git mv backend/llm/openai/__init__.py backend/providers/openai/__init__.py
git mv backend/llm/openai/chat_client.py backend/providers/openai/chat_client.py
git mv backend/llm/openai/client.py backend/providers/openai/client.py
git mv backend/llm/openrouter/__init__.py backend/providers/openrouter/__init__.py
git mv backend/llm/openrouter/chat_client.py backend/providers/openrouter/chat_client.py
git mv backend/llm/openrouter/client.py backend/providers/openrouter/client.py
git mv backend/llm/provider_fallback.py backend/providers/provider_fallback.py
git mv backend/vtypes/dmr.py backend/providers/types/dmr.py
git mv backend/vtypes/providers.py backend/providers/types/providers.py
git mv backend/llm/voyage/__init__.py backend/providers/voyage/__init__.py
git mv backend/llm/voyage/client.py backend/providers/voyage/client.py

# --- backend/models (57 movimentações) ---
mkdir -p backend/models
mkdir -p backend/models/cache
mkdir -p backend/models/cache/google
mkdir -p backend/models/decision
mkdir -p backend/models/decision/systemone
mkdir -p backend/models/embedding
mkdir -p backend/models/embedding/cohere
mkdir -p backend/models/embedding/google
mkdir -p backend/models/embedding/ollama
mkdir -p backend/models/embedding/openai
mkdir -p backend/models/embedding/openrouter
mkdir -p backend/models/embedding/voyage
mkdir -p backend/models/http/handlers
mkdir -p backend/models/media
mkdir -p backend/models/media/openrouter
mkdir -p backend/models/rerank/cohere
mkdir -p backend/models/rerank/openrouter
mkdir -p backend/models/rerank/voyage
mkdir -p backend/models/search/ollama
mkdir -p backend/models/speech/macos
mkdir -p backend/models/transcription
mkdir -p backend/models/transcription/openrouter
mkdir -p backend/models/types
git mv backend/llm/google/prompt_cache.py backend/models/cache/google/prompt_cache.py
git mv backend/llm/prompt_cache.py backend/models/cache/prompt_cache.py
git mv backend/llm/systemone/__init__.py backend/models/decision/systemone/__init__.py
git mv backend/llm/systemone/api_adapters.py backend/models/decision/systemone/api_adapters.py
git mv backend/llm/systemone/catalog.py backend/models/decision/systemone/catalog.py
git mv backend/llm/systemone/clef_local.py backend/models/decision/systemone/clef_local.py
git mv backend/llm/systemone/endpoints.py backend/models/decision/systemone/endpoints.py
git mv backend/llm/systemone/errors.py backend/models/decision/systemone/errors.py
git mv backend/llm/systemone/harness.py backend/models/decision/systemone/harness.py
git mv backend/llm/systemone/laya_local.py backend/models/decision/systemone/laya_local.py
git mv backend/llm/systemone/patterns.py backend/models/decision/systemone/patterns.py
git mv backend/llm/systemone/policy.py backend/models/decision/systemone/policy.py
git mv backend/llm/systemone/preferences.py backend/models/decision/systemone/preferences.py
git mv backend/llm/systemone/protocol.py backend/models/decision/systemone/protocol.py
git mv backend/llm/systemone/settings.py backend/models/decision/systemone/settings.py
git mv backend/llm/systemone/types.py backend/models/decision/systemone/types.py
git mv backend/tools/systemone_tools.py backend/models/decision/tools.py
git mv backend/embedding/__init__.py backend/models/embedding/__init__.py
git mv backend/embedding/background.py backend/models/embedding/background.py
git mv backend/embedding/cache_embeddings.py backend/models/embedding/cache_embeddings.py
git mv backend/embedding/cache_sync.py backend/models/embedding/cache_sync.py
git mv backend/llm/cohere/embeddings.py backend/models/embedding/cohere/embeddings.py
git mv backend/embedding/curator.py backend/models/embedding/curator.py
git mv backend/llm/google/embeddings.py backend/models/embedding/google/embeddings.py
git mv backend/llm/ollama/embeddings.py backend/models/embedding/ollama/embeddings.py
git mv backend/llm/openai/embeddings.py backend/models/embedding/openai/embeddings.py
git mv backend/llm/openrouter/embeddings.py backend/models/embedding/openrouter/embeddings.py
git mv backend/embedding/queue.py backend/models/embedding/queue.py
git mv backend/embedding/rag_ingest.py backend/models/embedding/rag_ingest.py
git mv backend/llm/voyage/embeddings.py backend/models/embedding/voyage/embeddings.py
git mv backend/api/handlers/models.py backend/models/http/handlers/models.py
git mv backend/api/handlers/usage.py backend/models/http/handlers/usage.py
git mv backend/services/image_token_cost.py backend/models/media/image_token_cost.py
git mv backend/services/media_adapter.py backend/models/media/media_adapter.py
git mv backend/services/media_billing.py backend/models/media/media_billing.py
git mv backend/services/media_hydration.py backend/models/media/media_hydration.py
git mv backend/services/media_limits.py backend/models/media/media_limits.py
git mv backend/llm/media_parts.py backend/models/media/media_parts.py
git mv backend/services/media_previews.py backend/models/media/media_previews.py
git mv backend/services/media_quota.py backend/models/media/media_quota.py
git mv backend/services/media_types.py backend/models/media/media_types.py
git mv backend/llm/openrouter/media.py backend/models/media/openrouter/media.py
git mv backend/llm/openrouter/video.py backend/models/media/openrouter/video.py
git mv backend/llm/reasoning.py backend/models/reasoning.py
git mv backend/llm/cohere/rerank.py backend/models/rerank/cohere/rerank.py
git mv backend/llm/openrouter/rerank.py backend/models/rerank/openrouter/rerank.py
git mv backend/llm/voyage/rerank.py backend/models/rerank/voyage/rerank.py
git mv backend/llm/ollama/web_search.py backend/models/search/ollama/web_search.py
git mv backend/speech/macos/main.swift backend/models/speech/macos/main.swift
git mv backend/llm/openrouter/stt.py backend/models/transcription/openrouter/stt.py
git mv backend/services/speech_to_text.py backend/models/transcription/speech_to_text.py
git mv backend/llm/transcription.py backend/models/transcription/transcription.py
git mv backend/vtypes/embedding_queue.py backend/models/types/embedding_queue.py
git mv backend/vtypes/embeddings.py backend/models/types/embeddings.py
git mv backend/vtypes/rerank.py backend/models/types/rerank.py
git mv backend/services/usage.py backend/models/usage.py
git mv backend/services/usage_insights.py backend/models/usage_insights.py

# --- backend/storage (17 movimentações) ---
mkdir -p backend/storage
mkdir -p backend/storage/persistence
mkdir -p backend/storage/persistence/native
mkdir -p backend/storage/types
git mv backend/services/cold_storage.py backend/storage/cold_storage.py
git mv backend/persistence/__init__.py backend/storage/persistence/__init__.py
git mv backend/persistence/checkpoint.py backend/storage/persistence/checkpoint.py
git mv backend/persistence/kv.py backend/storage/persistence/kv.py
git mv backend/persistence/native/__init__.py backend/storage/persistence/native/__init__.py
git mv backend/persistence/native/agent_run.py backend/storage/persistence/native/agent_run.py
git mv backend/persistence/native/ledger.py backend/storage/persistence/native/ledger.py
git mv backend/persistence/native/postgres_session_store.py backend/storage/persistence/native/postgres_session_store.py
git mv backend/persistence/native/postgres_store.py backend/storage/persistence/native/postgres_store.py
git mv backend/persistence/native/schema.py backend/storage/persistence/native/schema.py
git mv backend/persistence/native/session_store.py backend/storage/persistence/native/session_store.py
git mv backend/persistence/native/store.py backend/storage/persistence/native/store.py
git mv backend/services/storage_maintenance.py backend/storage/storage_maintenance.py
git mv backend/vtypes/persistence.py backend/storage/types/persistence.py
git mv backend/vtypes/sql.py backend/storage/types/sql.py
git mv backend/vtypes/storage.py backend/storage/types/storage.py
git mv backend/vtypes/store.py backend/storage/types/store.py

# --- backend/conversations (16 movimentações) ---
mkdir -p backend/conversations
mkdir -p backend/conversations/http/handlers
mkdir -p backend/conversations/transfer
mkdir -p backend/conversations/types
git mv backend/services/chat_attachments.py backend/conversations/chat_attachments.py
git mv backend/api/handlers/chat_transfer.py backend/conversations/http/handlers/chat_transfer.py
git mv backend/api/handlers/share.py backend/conversations/http/handlers/share.py
git mv backend/api/handlers/threads.py backend/conversations/http/handlers/threads.py
git mv backend/services/importers.py backend/conversations/importers.py
git mv backend/persistence/thread_activity.py backend/conversations/thread_activity.py
git mv backend/services/chat_transfer/__init__.py backend/conversations/transfer/__init__.py
git mv backend/services/chat_transfer/discovery.py backend/conversations/transfer/discovery.py
git mv backend/services/chat_transfer/exporters.py backend/conversations/transfer/exporters.py
git mv backend/services/chat_transfer/importer.py backend/conversations/transfer/importer.py
git mv backend/services/chat_transfer/model.py backend/conversations/transfer/model.py
git mv backend/services/chat_transfer/parsers.py backend/conversations/transfer/parsers.py
git mv backend/vtypes/checkpoint.py backend/conversations/types/checkpoint.py
git mv backend/vtypes/history.py backend/conversations/types/history.py
git mv backend/vtypes/message.py backend/conversations/types/message.py
git mv backend/vtypes/session.py backend/conversations/types/session.py

# --- backend/chat (36 movimentações) ---
mkdir -p backend/chat
mkdir -p backend/chat/agents
mkdir -p backend/chat/context
mkdir -p backend/chat/hitl
mkdir -p backend/chat/http
mkdir -p backend/chat/http/handlers
mkdir -p backend/chat/loop
mkdir -p backend/chat/steering
mkdir -p backend/chat/streaming
mkdir -p backend/chat/subagents
mkdir -p backend/chat/types
mkdir -p backend/chat/verification
git mv backend/engine/__init__.py backend/chat/__init__.py
git mv backend/services/agent_audit.py backend/chat/agent_audit.py
git mv backend/services/agent_factory.py backend/chat/agent_factory.py
git mv backend/agents/souls.py backend/chat/agents/souls.py
git mv backend/services/autopsy.py backend/chat/autopsy.py
git mv backend/services/context_budget.py backend/chat/context/context_budget.py
git mv backend/services/context_compaction.py backend/chat/context/context_compaction.py
git mv backend/services/context_files.py backend/chat/context/context_files.py
git mv backend/services/context_manifest.py backend/chat/context/context_manifest.py
git mv backend/services/context_planner.py backend/chat/context/context_planner.py
git mv backend/engine/hitl.py backend/chat/hitl/hitl.py
git mv backend/api/handlers/autopsy.py backend/chat/http/handlers/autopsy.py
git mv backend/api/handlers/chat.py backend/chat/http/handlers/chat.py
git mv backend/api/turn_files.py backend/chat/http/turn_files.py
git mv backend/engine/conversation_loop.py backend/chat/loop/conversation_loop.py
git mv backend/engine/decision_record.py backend/chat/loop/decision_record.py
git mv backend/engine/goal_mode.py backend/chat/loop/goal_mode.py
git mv backend/engine/guardrails.py backend/chat/loop/guardrails.py
git mv backend/engine/hooks.py backend/chat/loop/hooks.py
git mv backend/engine/tool_batch.py backend/chat/loop/tool_batch.py
git mv backend/engine/turn_state.py backend/chat/loop/turn_state.py
git mv backend/services/prompt_injection.py backend/chat/prompt_injection.py
git mv backend/services/smart_approval.py backend/chat/smart_approval.py
git mv backend/engine/steering.py backend/chat/steering/steering.py
git mv backend/engine/sse_adapter.py backend/chat/streaming/sse_adapter.py
git mv backend/engine/stream_events.py backend/chat/streaming/stream_events.py
git mv backend/services/structured_questions.py backend/chat/structured_questions.py
git mv backend/engine/subagents.py backend/chat/subagents/subagents.py
git mv backend/tools/subagent_delegate.py backend/chat/subagents/tools.py
git mv backend/vtypes/context.py backend/chat/types/context.py
git mv backend/vtypes/engine.py backend/chat/types/engine.py
git mv backend/vtypes/questions.py backend/chat/types/questions.py
git mv backend/services/verification/__init__.py backend/chat/verification/__init__.py
git mv backend/services/verification/engine.py backend/chat/verification/engine.py
git mv backend/services/verification/profile_store.py backend/chat/verification/profile_store.py
git mv backend/services/verification/snapshot.py backend/chat/verification/snapshot.py

# --- backend/tools (11 movimentações) ---
mkdir -p backend/tools
mkdir -p backend/tools/http/handlers
mkdir -p backend/tools/nodes
mkdir -p backend/tools/types
git mv backend/api/handlers/tools.py backend/tools/http/handlers/tools.py
git mv backend/llm/llm_tools.py backend/tools/llm_tools.py
git mv backend/nodes/__init__.py backend/tools/nodes/__init__.py
git mv backend/nodes/tools.py backend/tools/nodes/tools.py
git mv backend/services/policy_compiler.py backend/tools/policy_compiler.py
git mv backend/services/tool_media.py backend/tools/tool_media.py
git mv backend/rbac/tool_policy.py backend/tools/tool_policy.py
git mv backend/services/tool_resolver.py backend/tools/tool_resolver.py
git mv backend/llm/tool_schema.py backend/tools/tool_schema.py
git mv backend/services/tool_usage.py backend/tools/tool_usage.py
git mv backend/vtypes/tools.py backend/tools/types/tools.py

# --- backend/mcp (19 movimentações) ---
mkdir -p backend/mcp
mkdir -p backend/mcp/extensions
mkdir -p backend/mcp/http/handlers
mkdir -p backend/mcp/plugins
mkdir -p backend/mcp/skills
mkdir -p backend/mcp/tools
mkdir -p backend/mcp/types
git mv backend/extensions/README.md backend/mcp/extensions/README.md
git mv backend/extensions/__init__.py backend/mcp/extensions/__init__.py
git mv backend/services/extension_trust.py backend/mcp/extensions/extension_trust.py
git mv backend/extensions/host.py backend/mcp/extensions/host.py
git mv backend/extensions/models.py backend/mcp/extensions/models.py
git mv backend/extensions/store.py backend/mcp/extensions/store.py
git mv backend/tools/extensions.py backend/mcp/extensions/tools.py
git mv backend/api/handlers/extensions.py backend/mcp/http/handlers/extensions.py
git mv backend/api/handlers/mcp_marketplace.py backend/mcp/http/handlers/mcp_marketplace.py
git mv backend/api/handlers/plugins.py backend/mcp/http/handlers/plugins.py
git mv backend/api/handlers/skills.py backend/mcp/http/handlers/skills.py
git mv backend/services/mcp_policy.py backend/mcp/mcp_policy.py
git mv backend/workspace/plugins.py backend/mcp/plugins/plugins.py
git mv backend/services/registry_client.py backend/mcp/registry_client.py
git mv backend/workspace/skills.py backend/mcp/skills/skills.py
git mv backend/workspace/skills_lock.py backend/mcp/skills/skills_lock.py
git mv backend/tools/mcp.py backend/mcp/tools/mcp.py
git mv backend/vtypes/extensions.py backend/mcp/types/extensions.py
git mv backend/vtypes/skill.py backend/mcp/types/skill.py

# --- backend/memory (41 movimentações) ---
mkdir -p backend/memory
mkdir -p backend/memory/context_graph
mkdir -p backend/memory/http
mkdir -p backend/memory/http/handlers
mkdir -p backend/memory/tools
mkdir -p backend/memory/types
git mv backend/context_graph/__init__.py backend/memory/context_graph/__init__.py
git mv backend/context_graph/_minhash.py backend/memory/context_graph/_minhash.py
git mv backend/context_graph/affected.py backend/memory/context_graph/affected.py
git mv backend/context_graph/analyze.py backend/memory/context_graph/analyze.py
git mv backend/context_graph/build.py backend/memory/context_graph/build.py
git mv backend/context_graph/cache.py backend/memory/context_graph/cache.py
git mv backend/context_graph/cluster.py backend/memory/context_graph/cluster.py
git mv backend/context_graph/cluster_service.py backend/memory/context_graph/cluster_service.py
git mv backend/context_graph/dedup.py backend/memory/context_graph/dedup.py
git mv backend/context_graph/detect.py backend/memory/context_graph/detect.py
git mv backend/context_graph/export.py backend/memory/context_graph/export.py
git mv backend/context_graph/extract.py backend/memory/context_graph/extract.py
git mv backend/context_graph/file_slice.py backend/memory/context_graph/file_slice.py
git mv backend/context_graph/graph_index.py backend/memory/context_graph/graph_index.py
git mv backend/context_graph/ids.py backend/memory/context_graph/ids.py
git mv backend/context_graph/manifest_ingest.py backend/memory/context_graph/manifest_ingest.py
git mv backend/context_graph/mcp_ingest.py backend/memory/context_graph/mcp_ingest.py
git mv backend/context_graph/multigraph_compat.py backend/memory/context_graph/multigraph_compat.py
git mv backend/context_graph/paths.py backend/memory/context_graph/paths.py
git mv backend/context_graph/pipeline.py backend/memory/context_graph/pipeline.py
git mv backend/context_graph/query.py backend/memory/context_graph/query.py
git mv backend/context_graph/report.py backend/memory/context_graph/report.py
git mv backend/context_graph/security.py backend/memory/context_graph/security.py
git mv backend/context_graph/semantic.py backend/memory/context_graph/semantic.py
git mv backend/context_graph/semantic_cleanup.py backend/memory/context_graph/semantic_cleanup.py
git mv backend/context_graph/symbol_resolution.py backend/memory/context_graph/symbol_resolution.py
git mv backend/context_graph/validate.py backend/memory/context_graph/validate.py
git mv backend/api/handlers/context_graph.py backend/memory/http/handlers/context_graph.py
git mv backend/api/handlers/memory.py backend/memory/http/handlers/memory.py
git mv backend/api/handlers/memory_buckets.py backend/memory/http/handlers/memory_buckets.py
git mv backend/api/handlers/rag.py backend/memory/http/handlers/rag.py
git mv backend/api/node_labels.py backend/memory/http/node_labels.py
git mv backend/services/memory_buckets.py backend/memory/memory_buckets.py
git mv backend/services/memory_index.py backend/memory/memory_index.py
git mv backend/services/memory_store.py backend/memory/memory_store.py
git mv backend/services/rag_buckets.py backend/memory/rag_buckets.py
git mv backend/services/retrieval_eval.py backend/memory/retrieval_eval.py
git mv backend/tools/context_graph.py backend/memory/tools/context_graph.py
git mv backend/tools/memory.py backend/memory/tools/memory.py
git mv backend/tools/rag.py backend/memory/tools/rag.py
git mv backend/vtypes/context_graph.py backend/memory/types/context_graph.py

# --- backend/files (17 movimentações) ---
mkdir -p backend/files
mkdir -p backend/files/http/handlers
mkdir -p backend/files/media
mkdir -p backend/files/types
mkdir -p backend/files/workspace
git mv backend/services/artifact_retention.py backend/files/artifact_retention.py
git mv backend/services/assets.py backend/files/assets.py
git mv backend/api/handlers/artifacts.py backend/files/http/handlers/artifacts.py
git mv backend/api/handlers/url_preview.py backend/files/http/handlers/url_preview.py
git mv backend/api/handlers/workspaces.py backend/files/http/handlers/workspaces.py
git mv backend/services/ignore.py backend/files/ignore.py
git mv backend/services/ignore_validator.py backend/files/ignore_validator.py
git mv backend/services/ffmpeg_binary.py backend/files/media/ffmpeg_binary.py
git mv backend/vtypes/documents.py backend/files/types/documents.py
git mv backend/vtypes/workspace.py backend/files/types/workspace.py
git mv backend/workspace/__init__.py backend/files/workspace/__init__.py
git mv backend/workspace/fs_watch.py backend/files/workspace/fs_watch.py
git mv backend/workspace/git_repos.py backend/files/workspace/git_repos.py
git mv backend/workspace/paths.py backend/files/workspace/paths.py
git mv backend/workspace/remote_fs.py backend/files/workspace/remote_fs.py
git mv backend/workspace/workspace.py backend/files/workspace/workspace.py
git mv backend/workspace/workspace_config.py backend/files/workspace/workspace_config.py

# --- backend/scheduling (4 movimentações) ---
mkdir -p backend/scheduling
mkdir -p backend/scheduling/http/handlers
mkdir -p backend/scheduling/types
git mv backend/services/background_task_registry.py backend/scheduling/background_task_registry.py
git mv backend/api/handlers/background.py backend/scheduling/http/handlers/background.py
git mv backend/api/handlers/dag.py backend/scheduling/http/handlers/dag.py
git mv backend/vtypes/dag.py backend/scheduling/types/dag.py

# --- backend/sandbox (8 movimentações) ---
mkdir -p backend/sandbox
mkdir -p backend/sandbox/transport
mkdir -p backend/sandbox/types
git mv backend/services/egress_policy.py backend/sandbox/egress_policy.py
git mv backend/transport/__init__.py backend/sandbox/transport/__init__.py
git mv backend/transport/base.py backend/sandbox/transport/base.py
git mv backend/transport/codespace.py backend/sandbox/transport/codespace.py
git mv backend/transport/factory.py backend/sandbox/transport/factory.py
git mv backend/transport/local.py backend/sandbox/transport/local.py
git mv backend/transport/ssh.py backend/sandbox/transport/ssh.py
git mv backend/vtypes/sandbox.py backend/sandbox/types/sandbox.py

# --- backend/onboarding (12 movimentações) ---
mkdir -p backend/onboarding
mkdir -p backend/onboarding/http/handlers
mkdir -p backend/onboarding/transfer
git mv backend/services/distribution_channels.py backend/onboarding/distribution_channels.py
git mv backend/api/handlers/distribution.py backend/onboarding/http/handlers/distribution.py
git mv backend/api/handlers/feedback.py backend/onboarding/http/handlers/feedback.py
git mv backend/api/handlers/license.py backend/onboarding/http/handlers/license.py
git mv backend/api/handlers/transfer.py backend/onboarding/http/handlers/transfer.py
git mv backend/services/license.py backend/onboarding/license.py
git mv backend/rbac/subscription.py backend/onboarding/subscription.py
git mv backend/transfer/__init__.py backend/onboarding/transfer/__init__.py
git mv backend/transfer/contracts.py backend/onboarding/transfer/contracts.py
git mv backend/transfer/data.py backend/onboarding/transfer/data.py
git mv backend/transfer/envelope.py backend/onboarding/transfer/envelope.py
git mv backend/transfer/service.py backend/onboarding/transfer/service.py

# --- backend/integrations (42 movimentações) ---
mkdir -p backend/integrations
mkdir -p backend/integrations/asana/tools
mkdir -p backend/integrations/business_integrations/tools
mkdir -p backend/integrations/computer_use/tools
mkdir -p backend/integrations/connect
mkdir -p backend/integrations/discord/connect
mkdir -p backend/integrations/discord/tools
mkdir -p backend/integrations/email/connect
mkdir -p backend/integrations/figma/tools
mkdir -p backend/integrations/gateway
mkdir -p backend/integrations/gdrive/tools
mkdir -p backend/integrations/gh/tools
mkdir -p backend/integrations/github
mkdir -p backend/integrations/github/tools
mkdir -p backend/integrations/gmail/tools
mkdir -p backend/integrations/godot/tools
mkdir -p backend/integrations/homeassistant/tools
mkdir -p backend/integrations/http/handlers
mkdir -p backend/integrations/jira/tools
mkdir -p backend/integrations/linear/tools
mkdir -p backend/integrations/notion/tools
mkdir -p backend/integrations/office/tools
mkdir -p backend/integrations/slack/connect
mkdir -p backend/integrations/slack/tools
mkdir -p backend/integrations/spotify/tools
mkdir -p backend/integrations/tavily/tools
mkdir -p backend/integrations/telegram/connect
mkdir -p backend/integrations/todoist/tools
mkdir -p backend/integrations/types
mkdir -p backend/integrations/youtube/tools
git mv backend/tools/asana.py backend/integrations/asana/tools/asana.py
git mv backend/tools/business_integrations.py backend/integrations/business_integrations/tools/business_integrations.py
git mv backend/tools/computer_use.py backend/integrations/computer_use/tools/computer_use.py
git mv backend/services/connect/__init__.py backend/integrations/connect/__init__.py
git mv backend/services/connect/manager.py backend/integrations/connect/manager.py
git mv backend/services/connect/runner.py backend/integrations/connect/runner.py
git mv backend/services/connect/store.py backend/integrations/connect/store.py
git mv backend/services/connect/discord.py backend/integrations/discord/connect/discord.py
git mv backend/tools/discord.py backend/integrations/discord/tools/discord.py
git mv backend/services/connect/email.py backend/integrations/email/connect/email.py
git mv backend/tools/figma.py backend/integrations/figma/tools/figma.py
git mv backend/services/gateway/__init__.py backend/integrations/gateway/__init__.py
git mv backend/services/gateway/messaging.py backend/integrations/gateway/messaging.py
git mv backend/services/gateway/token.py backend/integrations/gateway/token.py
git mv backend/tools/gdrive.py backend/integrations/gdrive/tools/gdrive.py
git mv backend/tools/gh.py backend/integrations/gh/tools/gh.py
git mv backend/services/github_cli.py backend/integrations/github/github_cli.py
git mv backend/tools/github.py backend/integrations/github/tools/github.py
git mv backend/tools/gmail.py backend/integrations/gmail/tools/gmail.py
git mv backend/tools/godot.py backend/integrations/godot/tools/godot.py
git mv backend/tools/homeassistant.py backend/integrations/homeassistant/tools/homeassistant.py
git mv backend/api/handlers/connect.py backend/integrations/http/handlers/connect.py
git mv backend/api/handlers/gateway.py backend/integrations/http/handlers/gateway.py
git mv backend/api/handlers/github.py backend/integrations/http/handlers/github.py
git mv backend/api/handlers/webhooks.py backend/integrations/http/handlers/webhooks.py
git mv backend/services/integration_validation.py backend/integrations/integration_validation.py
git mv backend/tools/jira.py backend/integrations/jira/tools/jira.py
git mv backend/tools/linear.py backend/integrations/linear/tools/linear.py
git mv backend/tools/notion.py backend/integrations/notion/tools/notion.py
git mv backend/tools/office.py backend/integrations/office/tools/office.py
git mv backend/services/connect/slack.py backend/integrations/slack/connect/slack.py
git mv backend/tools/slack.py backend/integrations/slack/tools/slack.py
git mv backend/tools/spotify.py backend/integrations/spotify/tools/spotify.py
git mv backend/tools/tavily/__init__.py backend/integrations/tavily/tools/__init__.py
git mv backend/tools/tavily/client.py backend/integrations/tavily/tools/client.py
git mv backend/tools/tavily/research.py backend/integrations/tavily/tools/research.py
git mv backend/services/connect/telegram.py backend/integrations/telegram/connect/telegram.py
git mv backend/tools/todoist.py backend/integrations/todoist/tools/todoist.py
git mv backend/vtypes/connect.py backend/integrations/types/connect.py
git mv backend/vtypes/services.py backend/integrations/types/services.py
git mv backend/vtypes/web.py backend/integrations/types/web.py
git mv backend/tools/youtube.py backend/integrations/youtube/tools/youtube.py

# --- backend/workbenches/files (2 movimentações) ---
mkdir -p backend/workbenches/files/tools
git mv backend/tools/fs.py backend/workbenches/files/tools/fs.py
git mv backend/tools/workspace.py backend/workbenches/files/tools/workspace.py

# --- backend/workbenches/git (5 movimentações) ---
mkdir -p backend/workbenches/git
mkdir -p backend/workbenches/git/tools
mkdir -p backend/workbenches/git/types
git mv backend/services/commit_message.py backend/workbenches/git/commit_message.py
git mv backend/services/git.py backend/workbenches/git/git.py
git mv backend/services/git_people.py backend/workbenches/git/git_people.py
git mv backend/tools/git.py backend/workbenches/git/tools/git.py
git mv backend/vtypes/git.py backend/workbenches/git/types/git.py

# --- backend/workbenches/plan (3 movimentações) ---
mkdir -p backend/workbenches/plan
mkdir -p backend/workbenches/plan/tools
mkdir -p backend/workbenches/plan/types
git mv backend/services/plans.py backend/workbenches/plan/plans.py
git mv backend/tools/planning.py backend/workbenches/plan/tools/planning.py
git mv backend/vtypes/plan.py backend/workbenches/plan/types/plan.py

# --- backend/workbenches/tasks (2 movimentações) ---
mkdir -p backend/workbenches/tasks/http/handlers
mkdir -p backend/workbenches/tasks/tools
git mv backend/api/handlers/boards.py backend/workbenches/tasks/http/handlers/boards.py
git mv backend/tools/kanban.py backend/workbenches/tasks/tools/kanban.py

# --- backend/workbenches/browser (11 movimentações) ---
mkdir -p backend/workbenches/browser
mkdir -p backend/workbenches/browser/http/handlers
mkdir -p backend/workbenches/browser/tools
mkdir -p backend/workbenches/browser/types
git mv backend/browser/__init__.py backend/workbenches/browser/__init__.py
git mv backend/services/browser_profiles.py backend/workbenches/browser/browser_profiles.py
git mv backend/browser/cdp.py backend/workbenches/browser/cdp.py
git mv backend/browser/dev_server.py backend/workbenches/browser/dev_server.py
git mv backend/api/handlers/browser_workbench.py backend/workbenches/browser/http/handlers/browser_workbench.py
git mv backend/browser/search_fallback.py backend/workbenches/browser/search_fallback.py
git mv backend/browser/session.py backend/workbenches/browser/session.py
git mv backend/browser/ssrf_guard.py backend/workbenches/browser/ssrf_guard.py
git mv backend/tools/browser.py backend/workbenches/browser/tools/browser.py
git mv backend/tools/browser_devtools.py backend/workbenches/browser/tools/browser_devtools.py
git mv backend/vtypes/browser.py backend/workbenches/browser/types/browser.py

# --- backend/workbenches/library (1 movimentações) ---
mkdir -p backend/workbenches/library/tools
git mv backend/tools/library.py backend/workbenches/library/tools/library.py

# --- backend/workbenches/terminal (8 movimentações) ---
mkdir -p backend/workbenches/terminal
mkdir -p backend/workbenches/terminal/http/handlers
mkdir -p backend/workbenches/terminal/tools
mkdir -p backend/workbenches/terminal/types
git mv backend/services/desktop_terminal_bridge.py backend/workbenches/terminal/desktop_terminal_bridge.py
git mv backend/api/handlers/terminal.py backend/workbenches/terminal/http/handlers/terminal.py
git mv backend/services/pty_registry.py backend/workbenches/terminal/pty_registry.py
git mv backend/services/pty_session.py backend/workbenches/terminal/pty_session.py
git mv backend/services/terminal_stream.py backend/workbenches/terminal/terminal_stream.py
git mv backend/tools/terminal_sessions.py backend/workbenches/terminal/tools/terminal_sessions.py
git mv backend/vtypes/shell.py backend/workbenches/terminal/types/shell.py
git mv backend/vtypes/terminal.py backend/workbenches/terminal/types/terminal.py

# --- backend/host (43 movimentações) ---
mkdir -p backend/host
mkdir -p backend/host/assets
mkdir -p backend/host/cli
mkdir -p backend/host/desktop
mkdir -p backend/host/http
mkdir -p backend/host/http/handlers
mkdir -p backend/host/http/middleware
mkdir -p backend/host/runtime
mkdir -p backend/host/services
mkdir -p backend/host/sidecars
mkdir -p backend/host/types
git mv backend/assets/vectora.ico backend/host/assets/vectora.ico
git mv backend/assets/vectora.png backend/host/assets/vectora.png
git mv backend/services/availability.py backend/host/availability.py
git mv backend/cli/__init__.py backend/host/cli/__init__.py
git mv backend/cli/config.py backend/host/cli/config.py
git mv backend/cli/doctor.py backend/host/cli/doctor.py
git mv backend/cli/eval.py backend/host/cli/eval.py
git mv backend/cli/hooks.py backend/host/cli/hooks.py
git mv backend/cli/infra.py backend/host/cli/infra.py
git mv backend/cli/keys.py backend/host/cli/keys.py
git mv backend/cli/marketplace.py backend/host/cli/marketplace.py
git mv backend/cli/media.py backend/host/cli/media.py
git mv backend/cli/runtime_tests.py backend/host/cli/runtime_tests.py
git mv backend/cli/sessions.py backend/host/cli/sessions.py
git mv backend/cli/storage.py backend/host/cli/storage.py
git mv backend/cli/transfer.py backend/host/cli/transfer.py
git mv backend/services/desktop_windows.py backend/host/desktop/desktop_windows.py
git mv backend/services/electron_launcher.py backend/host/desktop/electron_launcher.py
git mv backend/services/electron_sidecar.py backend/host/desktop/electron_sidecar.py
git mv backend/services/ipc_pipe_win.py backend/host/desktop/ipc_pipe_win.py
git mv backend/services/launch_handshake.py backend/host/desktop/launch_handshake.py
git mv backend/services/tray.py backend/host/desktop/tray.py
git mv backend/services/tray_win32.py backend/host/desktop/tray_win32.py
git mv backend/services/win_job_object.py backend/host/desktop/win_job_object.py
git mv backend/api/__init__.py backend/host/http/__init__.py
git mv backend/api/adapters.py backend/host/http/adapters.py
git mv backend/api/handlers/__init__.py backend/host/http/handlers/__init__.py
git mv backend/api/handlers/admin.py backend/host/http/handlers/admin.py
git mv backend/api/middleware/__init__.py backend/host/http/middleware/__init__.py
git mv backend/api/middleware/auth.py backend/host/http/middleware/auth.py
git mv backend/api/middleware/correlation.py backend/host/http/middleware/correlation.py
git mv backend/api/middleware/rate_limit.py backend/host/http/middleware/rate_limit.py
git mv backend/api/middleware/rust_bridge.py backend/host/http/middleware/rust_bridge.py
git mv backend/api/native_stream.py backend/host/http/native_stream.py
git mv backend/api/schemas.py backend/host/http/schemas.py
git mv backend/api/server.py backend/host/http/server.py
git mv backend/api/sse_sequence.py backend/host/http/sse_sequence.py
git mv backend/runtime_lock.py backend/host/runtime/runtime_lock.py
git mv backend/runtime_profile.py backend/host/runtime/runtime_profile.py
git mv backend/services/__init__.py backend/host/services/__init__.py
git mv backend/services/subprocess_sidecar_utils.py backend/host/sidecars/subprocess_sidecar_utils.py
git mv backend/vtypes/api.py backend/host/types/api.py
git mv backend/vtypes/desktop.py backend/host/types/desktop.py

# Total: 585 arquivos mapeados, 500 movimentações, 85 já estão no destino, 0 sem destino claro.

# ---------------------------------------------------------------------------
# Correção automática de imports após as movimentações acima.
# O corretor lê os pares git mv deste próprio script, monta o mapa
# módulo antigo -> módulo novo e reescreve, via AST:
#   - from backend.antigo import nome / submódulo
#   - import backend.antigo.modulo [as apelido]
#   - imports relativos, resolvidos pela localização antiga do arquivo
#   - cadeias de atributo backend.antigo.modulo.atributo
#   - strings que são caminho pontilhado exato de módulo conhecido
#     (alvos de patch/monkeypatch e entry points), sem tocar docstring
#   - referências em pyproject.toml, .pre-commit-config.yaml e workflows
# Também cria __init__.py nos diretórios novos que receberam .py.
# Import backend.* sem correspondência no mapa é listado e o script
# termina com erro: esses casos são manuais, nunca silenciosos.
# ---------------------------------------------------------------------------
python3 - <<'PYEOF'
import ast
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path.cwd()
SCRIPT = ROOT / "scripts" / "backend-module-map.sh"

moves = []
for line in SCRIPT.read_text(encoding="utf-8").splitlines():
    m = re.match(r"git mv (\S+) (\S+)$", line.strip())
    if m:
        moves.append((m.group(1), m.group(2)))

def module_of(path):
    if not path.endswith(".py"):
        return None
    parts = path[:-3].split("/")
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)

MODULE_MAP = {}
PATH_MAP = {}
for src, dst in moves:
    PATH_MAP[dst] = src
    old, new = module_of(src), module_of(dst)
    if old and new and old != new:
        MODULE_MAP[old] = new
# pacotes que ficaram: identidade, para resolver prefixo mais longo
for path in ROOT.glob("backend/**/*.py"):
    mod = module_of(path.relative_to(ROOT).as_posix())
    if mod:
        MODULE_MAP.setdefault(mod, mod)

def map_module(name):
    """Troca o prefixo de módulo conhecido mais longo; None se desconhecido."""
    parts = name.split(".")
    for i in range(len(parts), 0, -1):
        prefix = ".".join(parts[:i])
        if prefix in MODULE_MAP:
            rest = parts[i:]
            return ".".join([MODULE_MAP[prefix]] + rest)
    return None

unresolved = []
changed_files = 0
changed_spans = 0

def old_package_of(rel_path):
    old_rel = PATH_MAP.get(rel_path, rel_path)
    parts = old_rel.split("/")[:-1]
    return parts  # ex.: ['backend', 'llm']

def rewrite_import_from(node, rel_path):
    if node.level:
        pkg = old_package_of(rel_path)
        base_parts = pkg[: len(pkg) - (node.level - 1)] if node.level > 1 else pkg
        base = ".".join(base_parts + ([node.module] if node.module else []))
    else:
        base = node.module or ""
    if base != "backend" and not base.startswith("backend."):
        return None
    groups = {}
    order = []
    for alias in node.names:
        if alias.name == "*":
            target = map_module(base)
            if target is None:
                unresolved.append(f"{rel_path}:{node.lineno} from {base} import *")
                return None
            key = (target, True)
            groups.setdefault(key, [])
            order.append(key)
            continue
        candidate = f"{base}.{alias.name}"
        if candidate in MODULE_MAP:
            # import de submódulo: liga o mesmo nome, vindo do novo pai
            new_mod = MODULE_MAP[candidate]
            parent, _, leaf = new_mod.rpartition(".")
            bind = alias.asname or alias.name
            item = leaf if bind == leaf else f"{leaf} as {bind}"
            key = (parent, False)
        else:
            target = map_module(base)
            if target is None:
                unresolved.append(f"{rel_path}:{node.lineno} from {base} import {alias.name}")
                return None
            item = alias.name + (f" as {alias.asname}" if alias.asname else "")
            key = (target, False)
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(item)
    lines = []
    for target, star in order:
        names = "*" if star else ", ".join(groups[(target, star)])
        lines.append(f"from {target} import {names}")
    return "\n".join(lines)

def rewrite_import(node, rel_path):
    parts = []
    for alias in node.names:
        if alias.name != "backend" and not alias.name.startswith("backend."):
            parts.append(alias.name + (f" as {alias.asname}" if alias.asname else ""))
            continue
        target = map_module(alias.name)
        if target is None:
            unresolved.append(f"{rel_path}:{node.lineno} import {alias.name}")
            return None
        parts.append(target + (f" as {alias.asname}" if alias.asname else ""))
    return "import " + ", ".join(parts)

DOTTED = re.compile(r"^backend(?:\.[A-Za-z_]\w*)+(?::[A-Za-z_]\w*)?$")

def rewrite_string(value):
    if not DOTTED.match(value):
        return None
    mod, sep, attr = value.partition(":")
    target = map_module(mod)
    if target is None or target == mod:
        return None
    return target + (sep + attr if sep else "")

def process_py(path):
    global changed_files, changed_spans
    rel = path.relative_to(ROOT).as_posix()
    source = path.read_text(encoding="utf-8")
    try:
        tree = ast.parse(source)
    except SyntaxError:
        unresolved.append(f"{rel}: SyntaxError, arquivo não reescrito")
        return
    lines = source.split("\n")
    lines = [line + "\n" for line in lines[:-1]] + lines[-1:]
    # offsets absolutos por linha, em caracteres
    offsets = [0]
    for line in lines:
        offsets.append(offsets[-1] + len(line))
    def span(node):
        # col_offset do AST é em bytes UTF-8; converter para caracteres
        def conv(lineno, col_bytes):
            raw = lines[lineno - 1].encode("utf-8")[:col_bytes]
            return offsets[lineno - 1] + len(raw.decode("utf-8"))
        return conv(node.lineno, node.col_offset), conv(node.end_lineno, node.end_col_offset)
    edits = []
    covered = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            new = rewrite_import_from(node, rel)
            if new is not None:
                indent = lines[node.lineno - 1][: node.col_offset]
                new = ("\n" + indent).join(new.split("\n"))
                s, e = span(node)
                if source[s:e] != new:
                    edits.append((s, e, new))
                covered.append((s, e))
        elif isinstance(node, ast.Import):
            new = rewrite_import(node, rel)
            if new is not None:
                indent = lines[node.lineno - 1][: node.col_offset]
                new = ("\n" + indent).join(new.split("\n"))
                s, e = span(node)
                if source[s:e] != new:
                    edits.append((s, e, new))
                covered.append((s, e))
    # cadeias de atributo backend.antigo... fora de imports
    for node in ast.walk(tree):
        if not isinstance(node, ast.Attribute):
            continue
        chain = []
        cur = node
        while isinstance(cur, ast.Attribute):
            chain.append(cur.attr)
            cur = cur.value
        if not (isinstance(cur, ast.Name) and cur.id == "backend"):
            continue
        dotted = "backend." + ".".join(reversed(chain))
        target = map_module(dotted)
        if target is None or target == dotted:
            continue
        s, e = span(node)
        if any(s >= cs and e <= ce for cs, ce in covered):
            continue
        if any(s >= es and e <= ee for es, ee, _ in edits):
            continue  # cadeia maior já reescrita
        edits.append((s, e, target))
    # strings-caminho exatas
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            new_val = rewrite_string(node.value)
            if new_val is None:
                continue
            s, e = span(node)
            segment = source[s:e]
            quote = segment[0] if segment[:1] in ("'", '"') else "'"
            edits.append((s, e, f"{quote}{new_val}{quote}"))
    if not edits:
        return
    edits.sort()
    out, last = [], 0
    for s, e, new in edits:
        if s < last:
            continue
        out.append(source[last:s])
        out.append(new)
        last = e
        changed_spans += 1
    out.append(source[last:])
    path.write_text("".join(out), encoding="utf-8")
    changed_files += 1

tracked = subprocess.run(
    ["git", "ls-files", "*.py"], capture_output=True, text=True, check=True
).stdout.splitlines()
for rel in tracked:
    if rel.startswith(("frontend/", "node_modules/")):
        continue
    path = ROOT / rel
    if path.exists():
        process_py(path)

# referências textuais em configuração e CI
text_targets = ["pyproject.toml", ".pre-commit-config.yaml", "SConstruct"]
text_targets += [p.relative_to(ROOT).as_posix() for p in ROOT.glob(".github/workflows/*.yml")]
pattern = re.compile(r"backend(?:\.[A-Za-z_]\w*)+")
for rel in text_targets:
    path = ROOT / rel
    if not path.exists():
        continue
    text = path.read_text(encoding="utf-8")
    def repl(m):
        target = map_module(m.group(0))
        return target if target else m.group(0)
    new_text = pattern.sub(repl, text)
    if new_text != text:
        path.write_text(new_text, encoding="utf-8")
        changed_files += 1

# __init__.py nos diretórios novos que receberam módulos
created = 0
for src, dst in moves:
    if not dst.endswith(".py"):
        continue
    directory = (ROOT / dst).parent
    while directory != ROOT / "backend" and "backend" in directory.parts:
        init = directory / "__init__.py"
        if not init.exists():
            init.write_text("", encoding="utf-8")
            created += 1
        directory = directory.parent

print(f"imports corrigidos: {changed_spans} trechos em {changed_files} arquivos; "
      f"{created} __init__.py criados")
if unresolved:
    print("NÃO RESOLVIDOS AUTOMATICAMENTE (correção manual):", file=sys.stderr)
    for item in sorted(set(unresolved)):
        print(f"  {item}", file=sys.stderr)
    sys.exit(1)
PYEOF

# Colisão pacote/módulo: from backend.settings import settings precisa
# resolver para a instância, não para o submódulo backend.settings.settings.
cat > backend/settings/__init__.py <<'INIT'
"""Módulo de settings.

Reexporta a instância ``settings`` para preservar o contrato histórico
``from backend.settings import settings``: sem isso, o import resolveria
para o submódulo ``backend.settings.settings`` em vez da instância.
"""

from backend.settings.settings import get_settings, settings

__all__ = ["get_settings", "settings"]
INIT

echo "Mapa aplicado e imports corrigidos. Rodar a suíte completa e revisar o diff."
