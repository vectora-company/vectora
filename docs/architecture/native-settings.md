# Settings nativos

O host Rust atende as preferências do frontend, flags de inicialização, fuso, RAG, limites e modelos de mídia, transcrição, fallback de imagem, configuração global, raízes seguras e a seleção do modo de armazenamento e inicialização de serviços. O contrato de transferência de configuração usa o envelope compartilhado em `protocol/transfer`. O frontend mantém as rotas existentes.

## Persistência e precedência

| Domínio                 | Fonte                                                      | Precedência                                                                        |
| ----------------------- | ---------------------------------------------------------- | ---------------------------------------------------------------------------------- |
| Preferências e runtime  | `checkpoints.db`, tabela `app_settings`                    | Valor persistido, depois default do contrato                                       |
| Preferências de decisão | `frontend_prefs` por usuário e workspace                   | Workspace, usuário, default                                                        |
| Fuso de agendamento     | `user_timezone`                                            | Valor persistido, fuso local                                                       |
| Modelos de mídia        | `media_settings`                                           | Escolha persistida não vazia, configuração do processo                             |
| Configuração global     | `config.toml`, seção `server`                              | Arquivo alterado em runtime, valor inicial do processo                             |
| Raízes seguras          | `safe_roots.json`                                          | Registro persistido e raiz padrão resolvida no host                                |
| Segredos                | Serviço de credenciais existente, `.env` e seção `license` | Hierarquia do serviço de credenciais; nunca exportados no envelope de configuração |

A home segue `VECTORA_HOME`, depois `VECTORA_RUNTIME_PROFILE`, com padrão estável. A versão 1 do armazenamento marca o esquema em transação e conserva os registros existentes. O SQLite compartilhado permite que o Python remanescente observe as alterações imediatamente. A escrita usa transações com bloqueio de escritor; o TOML e o registro de raízes usam bloqueio entre processos e substituição atômica.

## Transição e reversão

A identidade das rotas nativas é resolvida no núcleo Rust (`backend-rust/crates/vectora-core`): o JWT HS256 é validado com a mesma `auth.key`, usuário e role atuais são conferidos no SQLite e o modo local reproduz o usuário virtual. A autorização de workspace continua no serviço Python até workspaces migrarem. A edição de credenciais de licença e storage, a sondagem de saúde e a descoberta de motores de transcrição ainda usam os serviços existentes. A validação de suporte a visão consulta o catálogo de providers. O núcleo é o único dono da Engine, dos caminhos, da abertura do SQLite com pragmas uniformes, da escrita atômica e do ledger da Engine em `engine.db` dedicado. Settings consome o núcleo e não depende da Engine diretamente. O host anuncia capacidades por operação em `/protocol/capabilities`.

A reversão deste host pode usar o backend Python com os mesmos registros de versão 1. Não apague o banco nem o TOML. O marcador `vectora_settings_schema` não modifica os dados antigos. Versões futuras são recusadas até que uma migração explícita exista.

## Cobertura e limites

A Engine fornece contratos de modelos, provedores, embeddings, reranking, decisões, execução e armazenamento especializado. O armazenamento chave/valor de mensageria da Engine depende de serviços próprios e não substitui o banco local de configurações do produto. As regras de identidade, preferências, licenciamento e administração pertencem ao Vectora.

O inventário de campos e referências está em [settings-inventory.md](settings-inventory.md). O catálogo de configuração de processo ainda é carregado pelo Python na inicialização. Registro de modelos, edição de credenciais, políticas de ferramentas, configuração por workspace e os endpoints operacionais de providers continuam no Python. A migração desses domínios e a remoção integral de `backend/settings.py` e `runtime_settings.py` permanecem pendentes. Não remova o fallback enquanto esses consumidores existirem.

Para verificar a interoperabilidade HTTP, compile o host e execute `python -m utils.validate_native_settings --binary backend-rust/target/debug/vectora-backend`. O teste usa uma home temporária, a API Python real e o host Rust.
