# Host Rust do Vectora

O host usa a Engine como biblioteca Rust fixada por revisão. O protocolo do produto fica em `protocol/vectora`. O host encaminha as operações ainda atendidas pelo Python por HTTP local, preservando os fluxos SSE e os upgrades WebSocket. O Python continua responsável pela autenticação dessas operações e pelos efeitos executados nelas.

## Desenvolvimento

- `scons build-rust` compila o host com o lockfile.
- `scons dev backend=python` inicia o backend Python.
- `scons dev backend=rust` compila e inicia o host Rust e sua ponte Python.
- `port=8080` seleciona a porta pública. O padrão é 8080.

O seletor é destinado ao servidor de desenvolvimento acessível pelo navegador. Execute o frontend Vite com `pnpm --dir frontend run dev` ou use o build estático do frontend. O ambiente de desenvolvimento usa `~/.vectora-dev/backend-comparison` por padrão. Defina `VECTORA_HOME` para escolher outro diretório. Os dois modos usam o mesmo diretório e não podem ser executados simultaneamente com ele.

## Verificação

`cargo test --locked --manifest-path backend-rust/Cargo.toml` verifica o host. O contrato de descoberta é autenticado pela ponte e informa o host selecionado. O endpoint `/protocol/engine/contracts` informa as versões dos contratos efetivamente vinculados da Engine. O backend Python retorna uma lista vazia quando não possui a Engine nativa. O encaminhamento mantém o corpo em streaming e não concede permissões próprias.

A distribuição desktop ainda usa o launcher Python. A adoção nativa das capacidades da Engine e a retirada da ponte exigem validação por capacidade antes da troca do padrão.

## Comparação

Execute cada backend separadamente com os mesmos dados e configuração. Capture os resultados em arquivos distintos.

```bash
uv run python utils/compare_backends.py sample --url http://127.0.0.1:8080 --output python.json
uv run python utils/compare_backends.py sample --url http://127.0.0.1:8080 --output rust.json
uv run python utils/compare_backends.py compare python.json rust.json
```

Para uma instalação autenticada, forneça o token por `VECTORA_BENCH_TOKEN`. As medições cobrem as sondas e a descoberta, sem executar ferramentas ou gerar respostas de modelos. Compare também a matriz de capacidades e os códigos HTTP.

## Versão e dependência da Engine

A versão do produto tem fonte única no `pyproject.toml` da raiz: o `build.rs` lê esse valor e o expõe ao host em tempo de compilação. O campo `version` do `Cargo.toml` fica em `0.0.0` com `publish = false` de propósito, para não criar uma segunda versão manual que diverge a cada release.

A Engine entra como dependência Git fixada por revisão (`rev` no `Cargo.toml`) enquanto não é publicada no registro de pacotes. Para atualizar o pino: escolha a revisão desejada no repositório da Engine, troque o `rev`, rode `cargo update -p vectora-engine --manifest-path backend-rust/Cargo.toml` para regenerar o lockfile e valide com `cargo test --locked --manifest-path backend-rust/Cargo.toml` antes de commitar os dois arquivos juntos. Quem propõe a atualização é quem precisa da revisão nova; a troca nunca é automática nem segue a ponta da branch principal da Engine.

## Streaming de providers

O endpoint `/protocol/engine/chat/stream` recebe o endereço base do provider e a conversa, mas nunca a chave: a credencial vem da variável de ambiente `VECTORA_ENGINE_PROVIDER_API_KEY` do processo do host, quando definida. O destino segue uma política fixa: HTTP simples só em loopback, destinos públicos exigem HTTPS, credenciais embutidas na URL são recusadas e endereços privados, link-local ou nomes locais são bloqueados. A autenticação continua sendo a da ponte Python; não há permissão fina por capacidade, então qualquer sessão autenticada pode usar o streaming dentro dessa política.
