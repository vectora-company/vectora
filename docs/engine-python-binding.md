# Engine pelo binding Python no backend

O backend Python consome a Engine compartilhada pelo binding oficial
`vectora_engine`, pinado por revisão do repositório da Engine. O adaptador
tipado vive em `backend/engine_binding/` e concentra import, versões de
contrato, settings de provider e tradução de tipos. Nenhum outro módulo do
backend importa o binding direto.

## O que executa na Engine

Embeddings e rerank dos protocolos com equivalente, chat nativo e
compatível com OpenAI sem troca silenciosa de provider, decisão local,
imagem e transcrição remotas onde há protocolo, preparação de mídia,
KV, pubsub, fila, vetores em coleções novas com escopo, ledger, conversa
como log, checkpoints, backup do arquivo dedicado, skills, estados OAuth,
catálogo de serviços e máquina de estados de loop e policy.

Policy entra em modo sombra: compara a decisão da Engine com a do host e
registra divergência sem bloquear, até todas as tools estarem
classificadas nos contratos da Engine.

## O que continua no host

Execução de tools, aprovação humana, sandbox, scheduling, autenticação,
RBAC, cofre de segredos, settings de produto, schema de produto, busca
textual, workbenches, browser, terminal e git. Embeddings do Google,
transcrição local, TTS genérico e vídeo seguem no host por falta de
equivalente no binding.

## Regras de fronteira

O SQLite da Engine é arquivo dedicado, nunca o banco de produto.
Coleções vetoriais da Engine são novas e namespaced; reindexação é
conferida por contagem antes de trocar leitura. Bytes de mídia nunca
entram em histórico persistido nem em log. Capacidade declarada pela
Engine não é prova de disponibilidade no Python nem de saúde.

## Empacotamento

A dependência vem do repositório da Engine por git, revisão pinada e
subdiretório do binding. Sincronização fria compila Rust e exige protoc.
O bundle coleta `vectora_engine` por inteiro. Publicação de wheels é
trabalho próprio na Engine.
