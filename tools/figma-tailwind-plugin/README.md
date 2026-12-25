# Plugin Figma: Tailwind → componentes

Plugin de desenvolvimento do Figma que converte os componentes de
`frontend/components/ui` (React + Tailwind) em componentes Figma com
Layout automático, de forma literal: as classes Tailwind dos arquivos
`.tsx` são interpretadas pelo mesmo modelo de caixa do CSS. `flex` e
`grid` viram Layout automático; `gap`, `padding`, raio, altura, texto e
cor viram as propriedades correspondentes no Figma; as cores vêm dos
tokens de `frontend/src/styles.css`.

## Como rodar

1. No Figma, abra o menu de plugins de desenvolvimento e escolha a
   opção de importar um plugin a partir do manifesto.
2. Selecione o `manifest.json` desta pasta.
3. Rode o plugin. Ele limpa ou cria a página **Componentes** e gera os
   conjuntos `ui/*` com as variantes definidas no código.

## Regras de manutenção

- Só entra componente que existe em `frontend/components/ui`. Nada de
  componente inventado, duplicado ou com elemento extra.
- Tudo usa Layout automático, igual ao `flex`/`grid` do código. Nada de
  elemento posicionado na mão dentro de componente.
- Mudou a classe no React? Atualize a string correspondente em
  `code.js` e rode o plugin de novo. A fonte da verdade é o código.
- A fonte de interface no Figma é Noto Sans, por decisão do projeto,
  substituindo a Inter do frontend; código e hash usam JetBrains Mono.
