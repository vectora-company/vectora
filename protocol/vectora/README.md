# Protocolo Vectora

O schema `v1.schema.json` define a descoberta de capacidades compartilhada pelos backends. Os bindings Python, TypeScript e Rust são gerados com `uv run python utils/generate_vectora_protocol.py`. O comando com `--check` detecta divergências sem alterar arquivos.

## Descoberta

`GET /protocol/capabilities` retorna a versão do protocolo, o backend ativo e as capacidades implementadas. Um valor nulo em instalação, configuração ou autorização indica que o estado ainda não foi avaliado. A autorização depende do usuário e da operação. O cliente não deve interpretar um valor desconhecido como permissão.
A interface só habilita operações que anunciam instalação, configuração e
autorização confirmadas. O backend verifica a autorização em cada operação.

A identidade do backend serve para diagnóstico. O frontend usa os identificadores de capacidade para decidir quais operações oferecer. O endpoint mantém a autenticação normal da API.

O contrato HTTP e os eventos SSE existentes continuam documentados em `backend/core/contracts/http` e `backend/core/contracts/sse`. A evolução desses contratos deve preservar os clientes existentes e ser validada por testes de conformidade entre os backends.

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
explícita com um provider OpenAI-compatible. O JSON recebe `base_url` e
`chat` no contrato da Engine. O destino e o modelo devem corresponder à
configuração do host descrita em [Host Rust](../../backend-rust/README.md).
Credenciais não são aceitas no corpo.

A rota requer autenticação e papel admin. O corpo é limitado a 256 KiB.
Cada evento SSE contém `seq` e `event_id`. Erros de stream incluem
`type: error` e detalhes sanitizados. Encerrar a conexão descarta o stream
do provider. Chamadas de ferramentas são dados e nunca são executadas
pelo host. O chat existente permanece no backend Python.

## Desenvolvimento

A Engine é fixada por revisão Git no manifesto do host. O checkout do
Vectora compila sem um repositório irmão. Consulte o README do host para
atualizar a revisão e configurar o provider.
