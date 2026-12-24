# Host Rust do Vectora

O host usa a Engine do checkout irmão `../engine` como biblioteca Rust local. A integração com Python usa uma ponte HTTP local autenticada que também encaminha SSE e WebSocket. PyO3 não é usado nessa ponte. O protocolo do produto fica em `protocol/vectora`. O host encaminha as operações ainda atendidas pelo Python por HTTP local, preservando os fluxos SSE e os upgrades WebSocket. O Python continua responsável pela autenticação dessas operações e pelos efeitos executados nelas.

## Desenvolvimento

- `scons build-rust` compila o host com o lockfile.
- `scons dev backend=python` inicia o backend Python.
- `scons dev backend=rust` compila e inicia o host Rust, sua ponte Python e o app Electron quando há ambiente gráfico.
- `scons web backend=rust` inicia o host Rust e a ponte Python; o Electron pode rodar oculto quando o ambiente gráfico e o build já estão disponíveis. Acesse `http://127.0.0.1:8080` no navegador.
- `port=8080` seleciona a porta pública. O padrão é 8080.

O alvo `web` serve o frontend estático pelo backend no navegador. O seletor é destinado ao servidor de desenvolvimento acessível pelo navegador. Execute o frontend Vite com `pnpm --dir frontend run dev` quando precisar de HMR. O ambiente de desenvolvimento usa `~/.vectora-dev/backend-comparison` por padrão. Defina `VECTORA_HOME` para escolher outro diretório. Os dois modos usam o mesmo diretório e não podem ser executados simultaneamente com ele.

## Verificação

`cargo test --locked --manifest-path backend-rust/Cargo.toml` verifica o host. O contrato de descoberta é autenticado pela ponte e informa o host selecionado. O endpoint `/protocol/engine/contracts` informa as versões dos contratos efetivamente vinculados da Engine. O backend Python retorna uma lista vazia quando não possui a Engine nativa. O encaminhamento mantém o corpo em streaming e não concede permissões próprias.

O desktop empacotado inicia `vectora-backend --desktop` por padrão. O host supervisiona a ponte Python para as operações ainda não migradas. Ambos os transportes locais são autenticados. `VECTORA_DESKTOP_BACKEND=python` seleciona o launcher Python para diagnóstico. O release inclui os dois executáveis.

## Comparação

Execute cada backend separadamente com os mesmos dados e configuração. Capture os resultados em arquivos distintos.

```bash
uv run python utils/compare_backends.py sample --url http://127.0.0.1:8080 --output python.json
uv run python utils/compare_backends.py sample --url http://127.0.0.1:8080 --output rust.json
uv run python utils/compare_backends.py compare python.json rust.json
```

Para uma instalação autenticada, forneça o token por `VECTORA_BENCH_TOKEN`. As medições cobrem as sondas e a descoberta, sem executar ferramentas ou gerar respostas de modelos. Compare também a matriz de capacidades e os códigos HTTP.

## Streaming de providers

O host exige `VECTORA_ENGINE_PROVIDER_BASE_URL` e
`VECTORA_ENGINE_PROVIDER_MODEL` para habilitar o stream nativo. A chave
opcional `VECTORA_ENGINE_PROVIDER_API_KEY` pertence ao destino configurado
pelo operador e nunca é recebida no corpo da requisição. O endereço e o modelo
solicitados precisam coincidir com a configuração. Redirecionamentos do
provider não são seguidos pela Engine. O acesso requer o papel admin.
A projeção de contexto requer o papel member ou superior.
O host limita a quatro streams simultâneos e libera a vaga ao encerrar a conexão.

O caminho da Engine é definido em `Cargo.toml`. O build do SCons compartilha
o diretório `engine/target` para reaproveitar artefatos locais. O comando
`scons dev backend=rust port=8080` inicia o executável Rust com a ponte Python
de desenvolvimento. O host ainda depende dessa ponte para operações não migradas.

## Cenários de conformidade

Com cada backend em execução, valide os cenários versionados e registre as
latências com o mesmo número de amostras.

\`\`\`bash
uv run python -m utils.verify_backend_scenarios --url http://127.0.0.1:8080 --backend python --auth-required
uv run python -m utils.verify_backend_scenarios --url http://127.0.0.1:8080 --backend rust --auth-required
\`\`\`

Use \`VECTORA_BENCH_TOKEN\` para fornecer a sessão quando a autenticação estiver
ativa. Cenários não aplicáveis são identificados separadamente de aprovações.
