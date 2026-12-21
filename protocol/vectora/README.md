# Protocolo Vectora

O schema `v1.schema.json` define a descoberta de capacidades compartilhada pelos backends. Os bindings Python, TypeScript e Rust são gerados com `uv run python utils/generate_vectora_protocol.py`. O comando com `--check` detecta divergências sem alterar arquivos.

## Descoberta

`GET /protocol/capabilities` retorna a versão do protocolo, o backend ativo e as capacidades implementadas. Um valor nulo em instalação, configuração ou autorização indica que o estado ainda não foi avaliado. A autorização depende do usuário e da operação. O cliente não deve interpretar um valor desconhecido como permissão.

A identidade do backend serve para diagnóstico. O frontend usa os identificadores de capacidade para decidir quais operações oferecer. O endpoint mantém a autenticação normal da API.

O contrato HTTP e os eventos SSE existentes continuam documentados em `backend/contracts/http` e `backend/contracts/sse`. A evolução desses contratos deve preservar os clientes existentes e ser validada por testes de conformidade entre os backends.
