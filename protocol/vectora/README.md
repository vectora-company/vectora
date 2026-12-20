# Protocolo Vectora

O schema `v1.schema.json` define a descoberta de capacidades compartilhada pelos backends. Os bindings Python, TypeScript e Rust são gerados com `uv run python utils/generate_vectora_protocol.py`. O comando com `--check` detecta divergências sem alterar arquivos.

## Descoberta

`GET /protocol/capabilities` retorna a versão do protocolo, o backend ativo e as capacidades implementadas. Um valor nulo em instalação, configuração ou autorização indica que o estado ainda não foi avaliado. A autorização depende do usuário e da operação. O cliente não deve interpretar um valor desconhecido como permissão.

A identidade do backend serve para diagnóstico. O frontend usa os identificadores de capacidade para decidir quais operações oferecer. O endpoint mantém a autenticação normal da API.

O contrato HTTP e os eventos SSE existentes continuam documentados em `backend/contracts/http` e `backend/contracts/sse`. A evolução desses contratos deve preservar os clientes existentes e ser validada por testes de conformidade entre os backends.

## Projeção nativa de contexto

No host Rust, `POST /protocol/engine/context/project-byte-bounded` recebe
`chat` no contrato de chat da Engine e `budget` com `window_tokens` e
`reserved_output_tokens`. Retorna `projection` e o `chat` projetado.
A operação é somente leitura e usa a autenticação do produto. O corpo é
limitado a 256 KiB. Entradas inválidas retornam 400, orçamento ou sequência
incompatível retornam 422. Mídia não é suportada por este estimador.

A operação deve ser usada apenas quando o tokenizer do modelo satisfaz a
premissa de limite por bytes da Engine. A rota não altera automaticamente o
chat existente. O frontend pode consultar a capacidade
`engine.context.project_byte_bounded` antes de oferecê-la.

## Stream nativo da Engine

O host Rust oferece `POST /protocol/engine/chat/stream` para integração
explícita com um provider OpenAI-compatible. O JSON recebe `base_url`,
`api_key` opcional e `chat` no contrato da Engine. O corpo é limitado a
256 KiB e a credencial é usada somente na chamada. A resposta é SSE com
eventos da Engine. Encerrar a conexão descarta o stream do provider.

A rota requer autenticação do produto e `Content-Type: application/json`.
Chamadas de ferramentas são devolvidas como dados. A autorização, execução e
persistência das ferramentas continuam sob responsabilidade do host do produto.
A integração ainda não substitui o stream de conversa do Vectora.
