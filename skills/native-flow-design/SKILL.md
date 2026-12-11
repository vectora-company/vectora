# Fluxos canônicos e estado único

## Quando usar

Use antes de corrigir defeitos que atravessam interface, estado local, API, persistência, eventos ou processos. Use também quando uma correção existente exigir flags auxiliares, callbacks de reparo, sincronizações tardias ou caminhos diferentes para chegar ao mesmo estado.

## Método obrigatório

1. Trace o fluxo completo desde a intenção do usuário até o estado persistido e sua apresentação: entrada, dono do estado, contrato, evento de confirmação, cache e renderização.
2. Identifique a fonte de verdade. Confirme no código qual camada pode decidir o valor e quando ele passa a ser definitivo.
3. Modele intenções e estados mutuamente exclusivos com um contrato tipado, de preferência uma união discriminada. Passe essa decisão pelo fluxo existente e faça cada camada derivar sua projeção do mesmo estado.
4. Corrija a transição no ponto em que ela nasce. Não mantenha um caminho incorreto e acrescente uma rotina posterior para reconciliar, sobrescrever, restaurar ou esconder o resultado.
5. Ao encontrar uma solução paralela dentro do escopo, trace todos os consumidores, migre-os para o fluxo canônico e remova flags, callbacks, fallbacks, duplicações, comentários explicativos e testes que só sustentavam o caminho antigo. Preserve fallbacks que sejam requisitos reais e documentados.
6. Pesquise referências e call sites com `rg` antes e depois. Procure nomes antigos, campos duplicados, estados booleanos paralelos e termos como `stale`, `temporary`, `fallback`, `restore`, `sync`, `repair` e `workaround`; avalie cada ocorrência no contexto em vez de removê-la por busca cega.
7. Escreva primeiro testes que reproduzam a transição errada. Cubra a apresentação antes da primeira ação, a decisão enviada ao serviço, a confirmação, erro e retry. Remova os testes do fluxo substituído e mantenha regressões do contrato novo.

## Fluxo de LLM, parsers e contexto

- O caminho normal é: mensagens persistidas + instruções explícitas do produto/workspace → projeção limitada por contrato de contexto → adapter do provider → resposta estruturada → execução autorizada → persistência e eventos. Toda transformação deve ter um dono, um contrato explícito e testes na fronteira.
- Não classifique texto comum do usuário para alterar silenciosamente objetivo, identidade, saudação, ferramentas, retry, temperatura, prioridade ou continuação do loop. Recursos autônomos só entram por uma API/ação/configuração explícita e continuam isolados do chat comum.
- Trate tool calls como dados estruturados do provider. Valide schema e tipos; rejeite JSON malformado ou prosa em vez de extrair um objeto de substrings, converter valores ambíguos ou promover texto do assistant a chamada executável.
- Compactação pode selecionar unidades completas conforme orçamento declarado. Não reescreva mensagens antigas em instruções sintéticas, não infira atividade/aprovação/intenção a partir do texto e não aplique exceções ocultas por família de modelo. Adaptações específicas de protocolo só são válidas quando impostas por um contrato real do provider.
- Conteúdo externo e contexto de workspace continuam marcados como dados não confiáveis na fronteira de autoridade. Essa proteção é um contrato de segurança; não deve ser confundida com classificar comportamento do usuário nem justificar filtros semânticos implícitos.
- Ao revisar um caminho existente, procure parsing permissivo, extração por regex/substrings, fallback silencioso, classificação lexical, prompt injection de histórico reconstruído, regras de repetição, seleção automática de objetivo e filtros não declarados. Remova o caminho paralelo ou converta-o num recurso explícito com schema/configuração, em vez de acrescentar outra condição ao loop.

## Critérios de revisão

- Há uma única representação da intenção do usuário, com proprietário e ciclo de vida explícitos.
- Estado provisório não é apresentado como fato persistido nem derivado de estado global não relacionado.
- A confirmação usa o evento ou retorno canônico do serviço responsável; não existe uma segunda via que conserta cache por fora.
- Retry preserva a intenção sem consumir/restaurar estado em blocos separados.
- Nomes e abstrações descrevem o domínio, não o histórico de um bug ou a mecânica temporária do remendo.
- Se o fluxo nativo exigir uma refatoração maior que o escopo autorizado, explique a fronteira antes de deixar um reparo paralelo como solução final.
