# Contrato de contexto e cache

Este documento descreve o comportamento implementado pelo motor nativo. Cache
de prompt reduz o prefill e o custo quando o provider reutiliza um prefixo; ele
não aumenta a janela de contexto, não substitui o histórico lógico e não torna
tokens de saída um estado reutilizável pelo aplicativo.

## Gerações do prefixo

Cada chamada cria um namespace `vectora-context-v1` a partir da thread, modelo,
versão de policy e schemas canônicos das ferramentas. Mensagens, argumentos,
segredos e resultados não entram nessa chave. A ordenação de campos e de tools é
normalizada para que o mesmo prefixo produza a mesma impressão digital.

Uma alteração estrutural cria uma nova geração. Isso evita que uma mudança de
modelo, policy ou contrato de ferramenta leia um prefixo cacheado incompatível.
O provider continua livre para expirar o cache ou ignorar a chave.

## Adapters por provider

- Anthropic usa `cache_control` em tools, system e mensagens estáveis.
- Gemini pode mover system/tools para `cachedContent`, com TTL e fallback para
  o payload normal quando a criação ou leitura falha.
- OpenAI e gateways compatíveis recebem a chave de sessão/prompt quando o
  endpoint oferece esse contrato.
- Providers sem metadata de cache são classificados como `unknown`; o Vectora
  não inventa um hit a partir de uma estimativa local.

## Telemetria

Cada execução registra somente evidência redigida do contexto: namespace,
status (`hit`, `write`, `miss` ou `unknown`), invalidação e contadores de
entrada/saída/cache. O conteúdo das mensagens, argumentos de tools, API keys e
caminhos não são incluídos.

## Memória e compactação

Memória persistente é recuperada por relevância no turno e não é copiada inteira
para o prompt. A compactação preserva unidades causais de tool call/result,
aprovações, erros, decisões e referências de artefatos. O checkpoint permite
reidratar o estado depois de uma compactação ou retomada.

## Limites da implementação

Uma API remota pode continuar recebendo a representação lógica do histórico; o
cache é uma otimização de processamento do provider. Um cache KV persistente,
quantização ou offload de estados exige controle do runtime de inferência e não
é implementado no frontend do Vectora.

## Referências

- [OpenAI Prompt Caching](https://platform.openai.com/docs/guides/prompt-caching)
- [OpenAI Conversation State](https://platform.openai.com/docs/guides/conversation-state)
- [Anthropic Prompt Caching](https://platform.claude.com/docs/en/build-with-claude/prompt-caching)
- [Gemini Context Caching](https://ai.google.dev/gemini-api/docs/caching)
- [TurboQuant — Google Research](https://research.google/blog/turboquant-redefining-ai-efficiency-with-extreme-compression/)
- [TokenPilot](https://arxiv.org/html/2606.17016v1)
- [Make Each Token Count](https://arxiv.org/abs/2605.09649)
- [IndexMem](https://arxiv.org/abs/2605.25475)
- [MemDecay](https://arxiv.org/abs/2607.10582)
- [MosaicKV](https://arxiv.org/abs/2607.00760)
