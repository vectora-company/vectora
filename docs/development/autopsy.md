# Autópsia de interação

`vectora start --audit` mantém a auditoria atual do agente e acrescenta
`$VECTORA_HOME/logs/autopsy.jsonl`. O arquivo é JSONL: cada linha é um evento
independente com `schema_version`, `timestamp`, `event_id`, `source` e `event`.

Os nomes de evento são estáveis e podem ser pesquisados sem interpretar outros
campos:

```sh
grep -E '"event":"frontend\.ui\.click"' ~/.vectora/logs/autopsy.jsonl
grep -E '"event":"backend\.http\.(request|response)' ~/.vectora/logs/autopsy.jsonl
grep -E '"interaction_id":"ID_DA_INTERACAO"' ~/.vectora/logs/autopsy.jsonl
jq 'select(.source == "backend" and .status >= 500)' ~/.vectora/logs/autopsy.jsonl
```

Eventos de clique registram coordenadas da janela, página e tela, densidade de
pixels, rota sem query string e até oito elementos ancestrais. Para identificar
componentes React sem coletar texto da interface, componentes podem declarar
`data-autopsy-component`; também são registrados `data-slot`, `role` e a tag
HTML. Eventos de rede usam método, caminho sanitizado, status, duração, tamanho
e IDs de request, correlação e interação. HTTP streaming registra cada fragmento
recebido com tamanho e tempo; WebSocket registra estado e contagens/tamanhos,
nunca conteúdo.

Texto digitado, conteúdo de mensagens, corpos de request/response, frames,
cookies, credenciais e query strings não são gravados na autópsia. Os arquivos
`agent-audit.jsonl` e `agent-audit.md` permanecem separados e mantêm o formato
existente. A captura só é ativada quando `--audit` define
`VECTORA_AGENT_AUDIT=1`; sem isso, o frontend não envia eventos.
