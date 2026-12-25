# Vectora · Tailwind → Figma

**Do código para o Figma, sem redesenhar.** Este plugin importa o
frontend React + Tailwind inteiro para o Figma: theme em variáveis,
componentes com variantes e Layout automático, e telas montadas com
instâncias dos mesmos componentes. O código continua sendo a fonte da
verdade; o Figma vira um espelho fiel dele.

## Por que existe

Prototipar na mão cria uma segunda fonte da verdade que apodrece:
botão desenhado na tela não é o botão do sistema, cor copiada não é o
token, espaçamento no olho não é o `gap-2`. Aqui, cada componente é
criado **uma vez** e reusado como instância onde o código usa ele —
mudou o componente, muda em todo lugar, igual no React.

## Como funciona

1. **Scanner** (`scan.mjs`): você passa a pasta do frontend; ele lê o
   theme de `src/styles.css` (modos dark e light), todos os
   componentes de `components/**` e as telas de `src/routes/**`, monta
   o grafo de dependências (quem usa quem) e ordena a importação:
   componente base primeiro, quem usa depois, tela por último.
2. **Plugin** (`code.js` + `ui.html`): painel de importação com
   validação do bundle, progresso e seleção de tamanhos. Ele cria a
   coleção de variáveis do theme, os conjuntos `ui/*` literais das
   classes Tailwind e as telas nos tamanhos escolhidos.

```bash
node scan.mjs frontend vectora-figma-bundle.json
```

## Instalação

Requer o **Figma desktop** (Mac ou Windows; no Linux, a versão Windows
via Wine). Importar plugin de desenvolvimento não existe no Figma web.

1. Figma desktop → **Plugins → Development → Import plugin from
   manifest…**
2. Selecione o `manifest.json` desta pasta.
3. Rode **Vectora Tailwind → Figma**, escolha o bundle gerado pelo
   scanner e os tamanhos de tela: **mobile 390×844, tablet 768×1024,
   laptop 1440×900, widescreen 1920×1080**.

## Regras do produto

- Só entra componente que existe no código. Nada inventado, duplicado
  ou com elemento extra.
- Tudo com Layout automático, igual ao `flex`/`grid` do Tailwind:
  `gap`, `padding`, raio, altura, `w-full`/`flex-1` e alinhamento são
  traduzidos, não desenhados no olho.
- Telas sempre com largura e altura definidas na importação — nada de
  tamanho aleatório.
- Fonte de interface no Figma: Noto Sans (decisão do projeto,
  substituindo a Inter do frontend); código e hash: JetBrains Mono.

## Desenvolvimento

```bash
npm test   # sintaxe + mock da API do Figma gerando os 23 conjuntos ui/*
npm run scan
```

Versões em [CHANGELOG.md](CHANGELOG.md).
