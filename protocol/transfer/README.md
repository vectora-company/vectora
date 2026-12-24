# Transferência portátil

Os arquivos `.vectora-config`, `.vectora-users` e `.vectora-data` usam o mesmo envelope versionado, com contratos independentes. A extensão serve apenas para seleção de arquivos. O leitor valida o tipo interno, o schema, as contagens e os hashes antes de aplicar qualquer registro.

## Segurança

Configurações contêm somente os campos permitidos pelo schema. Identidade, autenticação, token Pro, credenciais, caminhos e endpoints arbitrários ficam fora. Usuários exigem criptografia autenticada e autorização administrativa. A importação cria convites vinculados ao e-mail, com papel escolhido explicitamente, para que cada pessoa defina uma credencial nova. A concessão de papéis privilegiados exige autorização root.

Dados podem ser criptografados e devem ser protegidos quando contiverem informações privadas. A importação exige mapeamento explícito de proprietários e workspaces. Workspaces de destino devem ser não confiáveis. Nenhum banco bruto ou conteúdo arbitrário de diretório é restaurado. Arquivos antigos não são aceitos.

## Contratos e implementação

Os modelos Python em `backend/transfer/contracts.py` geram os schemas e tipos TypeScript com `uv run python utils/generate_transfer_contracts.py`. O crate Rust em `protocol/transfer/rust` valida o mesmo envelope e schemas. O backend Rust valida os arquivos e delega a persistência ao backend Python enquanto a ponte estiver anunciada nas capabilities de cada operação.

Os testes em `tests/unit/test_transfer.py` e `protocol/transfer/rust` usam fixtures compartilhadas para verificar interoperabilidade. Para executar os testes do crate use `cargo test --manifest-path protocol/transfer/rust/Cargo.toml`.

## Operações

A interface apresenta exportação nas configurações, importação opcional no onboarding e fluxos administrativos separados para usuários e dados. A seleção de arquivo ocorre somente após ação explícita. A CLI oferece `vectora transfer --help` e exige uma instância autenticada quando aplicável. O arquivo de destino não é sobrescrito.
