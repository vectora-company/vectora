// Vectora Tailwind -> Figma
// Converte classes Tailwind (copiadas dos .tsx de components/ui) em nós
// Figma com Auto Layout. O Figma lê o mesmo modelo de caixa do CSS:
// flex -> Auto Layout, gap/padding/radius/height -> propriedades iguais.

const TOKENS = {
  background: "#1F1F1F", foreground: "#D4D4D4", muted: "#262626",
  "muted-foreground": "#9E9E9E", card: "#1A1A1A", "card-foreground": "#D4D4D4",
  popover: "#1A1A1A", "popover-foreground": "#D4D4D4", secondary: "#2A2A2A",
  "secondary-foreground": "#D4D4D4", accent: "#2A2A2A",
  "accent-foreground": "#D4D4D4", border: "#2A2A2A", input: "#2A2A2A",
  primary: "#D4D4D4", "primary-foreground": "#1A1A1A", ring: "#D4D4D4",
  destructive: "#F97583", "destructive-foreground": "#1A1A1A",
  success: "#3FB950", warning: "#D29922", info: "#58A6FF", sidebar: "#181818",
  white: "#FFFFFF", black: "#000000", transparent: null,
  "blue-400": "#60A5FA", "blue-500": "#3B82F6", "blue-100": "#DBEAFE",
  "amber-400": "#FBBF24", "amber-500": "#F59E0B", "amber-100": "#FEF3C7",
  "amber-600": "#D97706", "red-400": "#F87171", "red-500": "#EF4444",
  "red-100": "#FEE2E2", "red-600": "#DC2626", "emerald-400": "#34D399",
  "emerald-500": "#10B981", "emerald-100": "#D1FAE5", "emerald-600": "#059669",
};
const SPACE = (n) => parseFloat(n) * 4; // escala Tailwind: 1 = 0.25rem = 4px
const RADIUS = { none: 0, xs: 2, sm: 4, md: 6, lg: 8, xl: 12, full: 999 };
const TEXT = { "2xs": [10, 14], xs: [12, 16], sm: [14, 20], base: [16, 24], lg: [18, 28], xl: [20, 28], "2xl": [24, 32] };
const WEIGHT = { normal: "Regular", medium: "Medium", semibold: "SemiBold", bold: "Bold" };

function hexToRgb(hex, alpha = 1) {
  const n = parseInt(hex.slice(1), 16);
  return { type: "SOLID", color: { r: ((n >> 16) & 255) / 255, g: ((n >> 8) & 255) / 255, b: (n & 255) / 255 }, opacity: alpha };
}
function colorOf(name) {
  if (!name) return null;
  const [base, alpha] = name.split("/");
  const hex = TOKENS[base];
  if (!hex) return null;
  return hexToRgb(hex, alpha ? parseInt(alpha) / 100 : 1);
}

// Parser de classes Tailwind -> propriedades Figma
function parseTw(cls) {
  const p = { layout: null, gap: 0, pad: [0, 0, 0, 0], radius: 0, fill: undefined,
    stroke: null, strokeW: 0, h: null, w: null, minH: null, minW: null,
    align: "MIN", justify: "MIN", textSize: null, textColor: null,
    weight: null, opacity: 1, shadow: false, underline: false };
  for (const c of cls.split(/\s+/)) {
    if (!c || /^(hover|focus|dark|disabled|data-|aria-|peer|group|focus-visible|placeholder|selection|file|has-\[|animate|transition|duration|ease|outline|ring|shadow-xs|sr-only|cursor|select|touch|pointer-events|overflow|whitespace|truncate|line-clamp|shrink|grow|relative|absolute|fixed|z-|inset|top-|bottom-|left-|right-|translate|rotate|origin|field-sizing|break-|tracking|leading-none)/.test(c)) {
      if (c === "shadow" || c === "shadow-sm" || c === "shadow-md" || c === "shadow-lg" || c === "shadow-xl") p.shadow = true;
      if (c === "leading-none") p.leadingNone = true;
      continue;
    }
    let m;
    if (c === "flex" || c === "inline-flex") p.layout = "HORIZONTAL";
    else if (c === "flex-col") p.layout = "VERTICAL";
    else if (c === "flex-row") p.layout = "HORIZONTAL";
    else if (c === "grid" || c === "inline-grid") p.layout = "HORIZONTAL";
    else if (c === "items-center") p.align = "CENTER";
    else if (c === "items-start") p.align = "MIN";
    else if (c === "items-end") p.align = "MAX";
    else if (c === "justify-center") p.justify = "CENTER";
    else if (c === "justify-between") p.justify = "SPACE_BETWEEN";
    else if (c === "justify-end") p.justify = "MAX";
    else if (c === "justify-start") p.justify = "MIN";
    else if ((m = c.match(/^gap-([\d.]+)$/))) p.gap = SPACE(m[1]);
    else if ((m = c.match(/^space-y-([\d.]+)$/))) p.gap = SPACE(m[1]);
    else if ((m = c.match(/^p-([\d.]+)$/))) p.pad = [SPACE(m[1]), SPACE(m[1]), SPACE(m[1]), SPACE(m[1])];
    else if ((m = c.match(/^px-([\d.]+)$/))) { p.pad[1] = p.pad[3] = SPACE(m[1]); }
    else if ((m = c.match(/^py-([\d.]+)$/))) { p.pad[0] = p.pad[2] = SPACE(m[1]); }
    else if ((m = c.match(/^pt-([\d.]+)$/))) p.pad[0] = SPACE(m[1]);
    else if ((m = c.match(/^pb-([\d.]+)$/))) p.pad[2] = SPACE(m[1]);
    else if ((m = c.match(/^pl-([\d.]+)$/))) p.pad[3] = SPACE(m[1]);
    else if ((m = c.match(/^pr-([\d.]+)$/))) p.pad[1] = SPACE(m[1]);
    else if ((m = c.match(/^rounded(?:-(none|xs|sm|md|lg|xl|full))?$/))) p.radius = RADIUS[m[1] || "md"] ?? 4;
    else if ((m = c.match(/^h-([\d.]+)$/))) p.h = SPACE(m[1]);
    else if ((m = c.match(/^w-([\d.]+)$/))) p.w = SPACE(m[1]);
    else if ((m = c.match(/^size-([\d.]+)$/))) { p.h = p.w = SPACE(m[1]); }
    else if ((m = c.match(/^min-h-([\d.]+)$/))) p.minH = SPACE(m[1]);
    else if ((m = c.match(/^min-w-\[(\d+)rem\]$/))) p.minW = parseInt(m[1]) * 16;
    else if ((m = c.match(/^max-w-lg$/))) p.w = 512;
    else if (c === "w-full") p.fillW = true;
    else if (c === "h-full") p.fillH = true;
    else if ((m = c.match(/^bg-(.+)$/))) p.fill = colorOf(m[1]);
    else if (c === "border") { p.strokeW = 1; p.stroke = colorOf("border"); }
    else if ((m = c.match(/^border-([1248])$/))) p.strokeW = parseInt(m[1]);
    else if ((m = c.match(/^border-(.+)$/))) { p.stroke = colorOf(m[1]); if (!p.strokeW) p.strokeW = 1; }
    else if ((m = c.match(/^text-(2xs|xs|sm|base|lg|xl|2xl)$/))) p.textSize = TEXT[m[1]];
    else if ((m = c.match(/^text-\[(\d+)px\]$/))) p.textSize = [parseInt(m[1]), parseInt(m[1])];
    else if ((m = c.match(/^text-(.+)$/))) p.textColor = colorOf(m[1]);
    else if ((m = c.match(/^font-(normal|medium|semibold|bold)$/))) p.weight = WEIGHT[m[1]];
    else if ((m = c.match(/^opacity-(\d+)$/))) p.opacity = parseInt(m[1]) / 100;
    else if (c === "underline") p.underline = true;
  }
  return p;
}

async function loadFonts() {
  for (const style of ["Regular", "Medium", "SemiBold", "Bold"])
    await figma.loadFontAsync({ family: "Noto Sans", style });
  await figma.loadFontAsync({ family: "JetBrains Mono", style: "Regular" });
}

// Nó a partir de {cls, text, children, name, mono}
function build(spec) {
  const p = parseTw(spec.cls || "");
  if (spec.text !== undefined && !spec.children) {
    const t = figma.createText();
    t.fontName = { family: spec.mono ? "JetBrains Mono" : "Noto Sans", style: p.weight || "Regular" };
    t.fontSize = p.textSize ? p.textSize[0] : 14;
    t.lineHeight = { value: p.leadingNone ? p.textSize[0] : (p.textSize ? p.textSize[1] : 20), unit: "PIXELS" };
    t.characters = spec.text;
    t.fills = [p.textColor || colorOf("foreground")];
    if (p.underline) t.textDecoration = "UNDERLINE";
    t.name = spec.name || spec.text;
    return t;
  }
  const f = figma.createFrame();
  f.name = spec.name || "frame";
  f.layoutMode = p.layout || "HORIZONTAL";
  f.itemSpacing = p.gap;
  f.paddingTop = p.pad[0]; f.paddingRight = p.pad[1];
  f.paddingBottom = p.pad[2]; f.paddingLeft = p.pad[3];
  f.counterAxisAlignItems = p.align;
  f.primaryAxisAlignItems = p.justify === "SPACE_BETWEEN" ? "SPACE_BETWEEN" : p.justify;
  f.cornerRadius = p.radius;
  f.fills = p.fill ? [p.fill] : [];
  if (p.stroke && p.strokeW) { f.strokes = [p.stroke]; f.strokeWeight = p.strokeW; }
  if (p.shadow) f.effects = [{ type: "DROP_SHADOW", color: { r: 0, g: 0, b: 0, a: 0.25 }, offset: { x: 0, y: 1 }, radius: 2, visible: true, blendMode: "NORMAL" }];
  f.opacity = p.opacity;
  f.clipsContent = p.radius >= 999;
  for (const child of spec.children || []) {
    const n = build(child); f.appendChild(n);
    if (/\bw-full\b/.test(child.cls || "")) { n.layoutAlign = "STRETCH"; n.layoutSizingHorizontal = "FILL"; }
    if (/\bflex-1\b/.test(child.cls || "")) n.layoutGrow = 1;
  }
  // hug por padrão; tamanho fixo quando a classe manda
  f.primaryAxisSizingMode = "AUTO"; f.counterAxisSizingMode = "AUTO";
  if (p.w) { f.resize(p.w, f.height); if (f.layoutMode === "HORIZONTAL") f.primaryAxisSizingMode = "FIXED"; else f.counterAxisSizingMode = "FIXED"; }
  if (p.h) { f.resize(f.width, p.h); if (f.layoutMode === "HORIZONTAL") f.counterAxisSizingMode = "FIXED"; else f.primaryAxisSizingMode = "FIXED"; }
  if (p.minH && f.height < p.minH) f.resize(f.width, p.minH);
  if (p.minW && f.width < p.minW) f.resize(p.minW, f.height);
  return f;
}
function component(name, spec) {
  const node = build({ ...spec, name });
  const comp = figma.createComponent();
  comp.name = name;
  comp.layoutMode = node.layoutMode; comp.itemSpacing = node.itemSpacing;
  comp.paddingTop = node.paddingTop; comp.paddingRight = node.paddingRight;
  comp.paddingBottom = node.paddingBottom; comp.paddingLeft = node.paddingLeft;
  comp.counterAxisAlignItems = node.counterAxisAlignItems;
  comp.primaryAxisAlignItems = node.primaryAxisAlignItems;
  comp.cornerRadius = node.cornerRadius; comp.fills = node.fills;
  comp.strokes = node.strokes; comp.strokeWeight = node.strokeWeight;
  comp.effects = node.effects; comp.opacity = node.opacity;
  comp.clipsContent = node.clipsContent;
  while (node.children.length) comp.appendChild(node.children[0]);
  comp.primaryAxisSizingMode = node.primaryAxisSizingMode;
  comp.counterAxisSizingMode = node.counterAxisSizingMode;
  const w = comp.layoutMode === "HORIZONTAL"
    ? (comp.primaryAxisSizingMode === "FIXED" ? node.width : comp.width)
    : (comp.counterAxisSizingMode === "FIXED" ? node.width : comp.width);
  const h = comp.layoutMode === "HORIZONTAL"
    ? (comp.counterAxisSizingMode === "FIXED" ? node.height : comp.height)
    : (comp.primaryAxisSizingMode === "FIXED" ? node.height : comp.height);
  comp.resize(w, h);
  node.remove();
  return comp;
}
// Conjunto de variantes: linhas = prop A, colunas = prop B
function variantSet(name, propA, valuesA, propB, valuesB, make) {
  const comps = [];
  for (const a of valuesA) for (const b of valuesB) {
    const c = component(`${propA}=${a}, ${propB}=${b}`, make(a, b));
    comps.push(c);
  }
  const set = figma.combineAsVariants(comps, figma.currentPage);
  set.name = name;
  set.layoutMode = "HORIZONTAL"; set.layoutWrap = "WRAP";
  set.itemSpacing = 16; set.counterAxisSpacing = 16;
  set.primaryAxisSizingMode = "FIXED"; set.counterAxisSizingMode = "AUTO";
  set.resize(1000, set.height); set.clipsContent = false;
  set.paddingTop = set.paddingBottom = set.paddingLeft = set.paddingRight = 16;
  set.fills = [];
  return set;
}
const T = (text, cls) => ({ text, cls });
const ICON = (cls = "size-4") => ({ name: "icon", cls: cls + " rounded-sm bg-muted-foreground/40", children: [] });

// ===== Definições: classes copiadas dos .tsx de components/ui =====
const BTN_BASE = "inline-flex items-center justify-center gap-2 whitespace-nowrap rounded-md text-sm font-medium shrink-0";
const BTN_VARIANT = {
  default: "bg-primary text-primary-foreground",
  destructive: "bg-destructive text-white",
  outline: "border bg-background",
  secondary: "bg-secondary text-secondary-foreground",
  ghost: "text-foreground",
  link: "text-primary underline",
};
const BTN_SIZE = {
  default: "h-9 px-4 py-2", xs: "h-6 gap-1 px-2 text-xs", sm: "h-8 gap-1.5 px-3",
  lg: "h-10 px-6", icon: "size-9", "icon-xs": "size-6", "icon-sm": "size-8", "icon-lg": "size-10",
};
const BADGE = {
  default: "border-transparent bg-primary text-primary-foreground",
  secondary: "border-transparent bg-secondary text-secondary-foreground",
  destructive: "border-transparent bg-destructive text-destructive-foreground",
  outline: "text-foreground",
};
const INPUT = "border-input h-9 w-full rounded-md border bg-transparent px-3 py-1 text-sm placeholder:text-muted-foreground";
const CALLOUT = {
  info: "border-blue-500/30 bg-blue-500/5 text-blue-100",
  warning: "border-amber-500/30 bg-amber-500/5 text-amber-100",
  error: "border-red-500/30 bg-red-500/5 text-red-100",
  success: "border-emerald-500/30 bg-emerald-500/5 text-emerald-100",
};

async function main() {
  await loadFonts();
  let page = figma.root.children.find((p) => p.name === "Componentes");
  if (!page) { page = figma.createPage(); page.name = "Componentes"; }
  await figma.setCurrentPageAsync(page);
  for (const n of [...page.children]) n.remove();

  const root = figma.createFrame();
  root.name = "UI"; root.layoutMode = "VERTICAL"; root.itemSpacing = 64;
  root.paddingTop = root.paddingBottom = root.paddingLeft = root.paddingRight = 64;
  root.fills = [colorOf("background")]; root.resize(1200, 100);
  root.primaryAxisSizingMode = "AUTO"; root.counterAxisSizingMode = "FIXED";
  page.appendChild(root);
  const add = (title, node) => {
    const wrap = figma.createFrame(); wrap.name = title; wrap.layoutMode = "VERTICAL";
    wrap.itemSpacing = 16; wrap.fills = [];
    wrap.counterAxisSizingMode = "AUTO"; wrap.primaryAxisSizingMode = "AUTO";
    wrap.clipsContent = false;
    const label = build(T(title, "text-sm font-medium text-foreground"));
    wrap.appendChild(label); wrap.appendChild(node); root.appendChild(wrap);
    wrap.layoutAlign = "STRETCH"; wrap.layoutSizingHorizontal = "FILL";
    if (node.type === "COMPONENT_SET") { node.layoutAlign = "STRETCH"; node.layoutSizingHorizontal = "FILL"; }
  };

  add("ui/button", variantSet("ui/button", "variant", Object.keys(BTN_VARIANT), "size", Object.keys(BTN_SIZE),
    (v, s) => ({ cls: `${BTN_BASE} ${BTN_VARIANT[v]} ${BTN_SIZE[s]}`,
      children: [s.startsWith("icon") ? ICON(s === "icon-xs" ? "size-3" : "size-4")
        : T("Botão", `text-${s === "xs" ? "xs" : "sm"} font-medium ${BTN_VARIANT[v].match(/text-\S+/)?.[0] || ""}`)] })));

  add("ui/badge", variantSet("ui/badge", "variant", Object.keys(BADGE), "state", ["default"],
    (v) => ({ cls: `inline-flex items-center rounded-md border px-2.5 py-0.5 text-xs font-semibold ${BADGE[v]}`,
      children: [T("Badge", `text-xs font-semibold ${BADGE[v].match(/text-\S+/)?.[0] || "text-foreground"}`)] })));

  add("ui/input", variantSet("ui/input", "state", ["default", "focus", "disabled", "invalid"], "size", ["default"],
    (s) => ({ cls: INPUT + (s === "disabled" ? " opacity-50" : "") + (s === "invalid" ? " border-destructive" : s === "focus" ? " border-ring" : ""),
      children: [T("Placeholder", "text-sm text-muted-foreground")] })));

  add("ui/label", variantSet("ui/label", "state", ["default", "disabled"], "size", ["default"],
    (s) => ({ cls: "flex items-center gap-2 text-sm font-medium" + (s === "disabled" ? " opacity-50" : ""),
      children: [T("Rótulo", "text-sm font-medium text-foreground")] })));

  add("ui/textarea", variantSet("ui/textarea", "state", ["default", "disabled", "invalid"], "size", ["default"],
    (s) => ({ cls: "border-input flex min-h-16 w-full rounded-md border bg-transparent px-3 py-2 text-sm" + (s === "disabled" ? " opacity-50" : s === "invalid" ? " border-destructive" : ""),
      children: [T("Placeholder", "text-sm text-muted-foreground")] })));

  add("ui/select", variantSet("ui/select", "state", ["closed", "open", "disabled"], "size", ["default", "sm"],
    (s, z) => s === "open"
      ? { cls: "flex flex-col", children: [
          { name: "trigger", cls: `border-input flex items-center justify-between gap-2 rounded-md border bg-transparent px-3 py-2 text-sm ${z === "sm" ? "h-8" : "h-9"}`,
            children: [T("Selecione", "text-sm text-muted-foreground"), ICON("size-4")] },
          { name: "content", cls: "bg-popover text-popover-foreground rounded-md border shadow-md p-1 flex flex-col min-w-[8rem]",
            children: ["Opção 1", "Opção 2", "Opção 3"].map((o, i) => ({
              name: "item", cls: "relative flex items-center gap-2 rounded-sm py-1.5 pr-8 pl-2 text-sm" + (i === 0 ? " bg-accent" : ""),
              children: [T(o, "text-sm text-foreground")] })) } ] }
      : { cls: `border-input flex items-center justify-between gap-2 rounded-md border bg-transparent px-3 py-2 text-sm ${z === "sm" ? "h-8" : "h-9"}` + (s === "disabled" ? " opacity-50" : ""),
          children: [T("Selecione", "text-sm text-muted-foreground"), ICON("size-4")] }));

  add("ui/switch", variantSet("ui/switch", "state", ["checked", "unchecked", "disabled"], "size", ["default"],
    (s) => ({ cls: `inline-flex h-5 w-9 items-center rounded-full border-2 border-transparent ${s === "unchecked" ? "bg-input justify-start" : "bg-primary justify-end"}` + (s === "disabled" ? " opacity-50" : ""),
      children: [{ name: "thumb", cls: "h-4 w-4 rounded-full bg-background", children: [] }] })));

  add("ui/tabs", variantSet("ui/tabs", "active", ["1", "2", "3"], "size", ["default"],
    (a) => ({ cls: "inline-flex h-9 items-center justify-center rounded-lg bg-muted p-1 text-muted-foreground",
      children: ["Aba 1", "Aba 2", "Aba 3"].map((t, i) => ({
        name: "trigger", cls: "inline-flex items-center justify-center rounded-md px-3 py-1 text-sm font-medium" + (String(i + 1) === a ? " bg-background text-foreground shadow" : ""),
        children: [T(t, "text-sm font-medium " + (String(i + 1) === a ? "text-foreground" : "text-muted-foreground"))] })) })));

  add("ui/card", component("ui/card", { cls: "rounded-lg border bg-card text-card-foreground shadow-sm flex flex-col w-96", children: [
    { name: "header", cls: "flex flex-col gap-1.5 p-6", children: [
      T("Título", "text-2xl font-semibold text-card-foreground"),
      T("Descrição", "text-sm text-muted-foreground")] },
    { name: "content", cls: "p-6 pt-0", children: [T("Conteúdo", "text-sm text-card-foreground")] },
    { name: "footer", cls: "flex items-center p-6 pt-0", children: [T("Rodapé", "text-sm text-muted-foreground")] },
  ] }));

  add("ui/avatar", component("ui/avatar", { cls: "flex h-10 w-10 items-center justify-center rounded-full bg-muted",
    children: [T("BR", "text-sm font-medium text-foreground")] }));

  add("ui/segmented-control", variantSet("ui/segmented-control", "active", ["1", "2", "3"], "size", ["default"],
    (a) => ({ cls: "inline-grid rounded-md bg-muted p-0.5",
      children: ["Opção 1", "Opção 2", "Opção 3"].map((t, i) => ({
        name: "item", cls: "flex w-28 items-center justify-center gap-1.5 rounded px-2.5 py-1 text-xs font-medium" + (String(i + 1) === a ? " bg-background text-foreground shadow-sm" : ""),
        children: [T(t, "text-xs font-medium " + (String(i + 1) === a ? "text-foreground" : "text-muted-foreground"))] })) })));

  add("ui/accordion", variantSet("ui/accordion", "state", ["closed", "open"], "size", ["default"],
    (s) => ({ cls: "flex flex-col w-96", children: [
      { name: "item", cls: "border-b border-border flex w-full flex-col", children: [
        { name: "trigger", cls: "flex w-full items-center justify-between gap-2 py-3 text-sm font-medium",
          children: [T("Título", "text-sm font-medium text-foreground"), ICON("size-4")] },
        ...(s === "open" ? [{ name: "content", cls: "pb-4 text-sm", children: [T("Conteúdo", "text-sm text-muted-foreground")] }] : []),
      ] } ] })));

  add("ui/dialog", component("ui/dialog", { cls: "bg-background grid gap-4 rounded-lg border p-6 shadow-lg w-full max-w-lg flex flex-col", children: [
    { name: "header", cls: "flex flex-col gap-2", children: [
      T("Título", "text-lg font-semibold text-foreground"),
      T("Descrição", "text-sm text-muted-foreground")] },
    { name: "footer", cls: "flex justify-end gap-2", children: [
      { name: "cancel", cls: `${BTN_BASE} ${BTN_VARIANT.outline} ${BTN_SIZE.default}`, children: [T("Cancelar", "text-sm font-medium text-foreground")] },
      { name: "confirm", cls: `${BTN_BASE} ${BTN_VARIANT.default} ${BTN_SIZE.default}`, children: [T("Confirmar", "text-sm font-medium text-primary-foreground")] },
    ] } ] }));

  add("ui/dropdown-menu", component("ui/dropdown-menu", { cls: "min-w-[8rem] rounded-md border bg-popover p-1 text-popover-foreground shadow-lg flex flex-col", children: [
    { name: "label", cls: "px-2 py-1.5 text-sm font-semibold", children: [T("Rótulo", "text-sm font-semibold text-foreground")] },
    { name: "item", cls: "flex items-center rounded-sm px-2 py-1.5 text-sm", children: [T("Item", "text-sm text-foreground")] },
    { name: "item-active", cls: "flex items-center rounded-sm px-2 py-1.5 text-sm bg-accent", children: [T("Item ativo", "text-sm text-foreground")] },
    { name: "separator", cls: "h-px bg-muted", children: [] },
    { name: "item-destructive", cls: "flex items-center rounded-sm px-2 py-1.5 text-sm", children: [T("Excluir", "text-sm text-destructive")] },
  ] }));

  add("ui/popover", component("ui/popover", { cls: "w-72 rounded-md border bg-popover p-4 text-popover-foreground shadow-md flex flex-col gap-2", children: [
    T("Título", "text-sm font-semibold text-foreground"), T("Conteúdo do popover", "text-sm text-muted-foreground")] }));

  add("ui/tooltip", component("ui/tooltip", { cls: "rounded-md border bg-popover px-3 py-1.5 text-sm text-popover-foreground shadow-md",
    children: [T("Dica", "text-sm text-popover-foreground")] }));

  add("ui/slider", variantSet("ui/slider", "value", ["0", "50", "100"], "size", ["default"],
    (v) => ({ cls: "relative flex items-center w-64", children: [
      { name: "track", cls: "h-1.5 w-full rounded-full bg-primary/20 flex", children: [
        { name: "range", cls: "h-1.5 rounded-full bg-primary", children: [] }] },
      { name: "thumb", cls: "h-4 w-4 rounded-full border border-primary bg-background shadow", children: [] },
    ] })));

  add("ui/callout", variantSet("ui/callout", "type", Object.keys(CALLOUT), "size", ["default"],
    (t) => ({ cls: `relative w-full rounded-lg border px-4 py-3 ${CALLOUT[t]}`, children: [
      { name: "row", cls: "flex gap-3", children: [ICON("size-5"),
        { name: "body", cls: "flex flex-col gap-1", children: [
          T("Título", "text-sm font-semibold"), T("Descrição do aviso", "text-sm opacity-90")] }] }] })));

  add("ui/snackbar", variantSet("ui/snackbar", "type", ["default", "success", "error", "warning"], "size", ["default"],
    (t) => ({ cls: "flex items-center gap-3 rounded-md px-4 py-3 text-sm shadow-lg " +
      { default: "bg-foreground text-background", success: "bg-emerald-600 text-white", error: "bg-red-600 text-white", warning: "bg-amber-600 text-white" }[t],
      children: [T("Mensagem", "text-sm")] })));

  add("ui/pro-badge", component("ui/pro-badge", { cls: "inline-flex items-center rounded-md border px-1.5 h-4 text-[9px] font-semibold bg-primary text-primary-foreground border-transparent",
    children: [T("PRO", "text-[9px] font-semibold text-primary-foreground")] }));

  add("ui/hover-card", component("ui/hover-card", { cls: "w-64 rounded-md border bg-popover p-4 text-popover-foreground shadow-md flex flex-col gap-2", children: [
    T("Título", "text-sm font-semibold text-foreground"), T("Conteúdo", "text-sm text-muted-foreground")] }));

  add("ui/error-banner", component("ui/error-banner", { cls: "flex gap-2.5 rounded-lg border border-destructive bg-destructive/10 px-3.5 py-2.5 text-sm text-destructive", children: [
    ICON("size-4"),
    { name: "body", cls: "flex flex-col", children: [
      T("Erro", "text-sm font-medium text-destructive"),
      T("Descrição do erro", "text-sm text-destructive")] }] }));

  add("ui/scroll-area", component("ui/scroll-area", { cls: "flex h-40 w-2.5 border-l border-transparent p-px", children: [
    { name: "thumb", cls: "flex-1 rounded-full bg-border h-16 w-2", children: [] }] }));

  figma.viewport.scrollAndZoomIntoView([root]);
  figma.closePlugin("Vectora: componentes gerados na página Componentes (Auto Layout, literal do Tailwind).");
}
if (!globalThis.__html__) main();

// ===== Importação do bundle (scan.mjs): theme + componentes + telas =====
// Registro único nome -> componente: quem usa, instancia. Nunca duplica.
const REGISTRY = new Map();
function importTheme(theme) {
  const col = figma.variables.createVariableCollection("Vectora");
  const dark = col.modes[0].modeId;
  col.renameMode(dark, "dark");
  const light = col.addMode("light");
  for (const [name, value] of Object.entries(theme.dark)) {
    if (!/^#[0-9a-f]{6}$/i.test(value)) continue;
    const v = figma.variables.createVariable(name, col, "COLOR");
    const rgb = (hex) => { const n = parseInt(hex.slice(1), 16);
      return { r: ((n >> 16) & 255) / 255, g: ((n >> 8) & 255) / 255, b: (n & 255) / 255 }; };
    v.setValueForMode(dark, rgb(value));
    const lv = theme.light[name];
    if (lv && /^#[0-9a-f]{6}$/i.test(lv)) v.setValueForMode(light, rgb(lv));
  }
  return col;
}
async function importBundle(bundle, sizes) {
  await loadFonts();
  importTheme(bundle.theme);
  await main(); // ui/* literais primeiro, registrados abaixo
  for (const node of figma.currentPage.findAll((n) => n.type === "COMPONENT" || n.type === "COMPONENT_SET"))
    REGISTRY.set(node.name, node);
  const byPath = new Map([...bundle.components, ...bundle.screens].map((n) => [n.path, n]));
  const page = figma.currentPage;
  for (const path of bundle.importOrder) {
    const node = byPath.get(path);
    if (!node || path.startsWith("components/ui/")) continue;
    const isScreen = path.startsWith("src/routes/");
    const SIZES = { mobile: [390, 844], tablet: [768, 1024], laptop: [1440, 900], widescreen: [1920, 1080] };
    for (const [sizeName, [w, h]] of isScreen ? Object.entries(SIZES).filter(([n]) => !sizes || sizes.includes(n)) : [["default", [0, 0]]]) {
    const frame = isScreen ? figma.createFrame() : figma.createComponent();
    frame.name = (isScreen ? `tela/${node.name}/${sizeName}` : node.name);
    frame.layoutMode = "VERTICAL"; frame.itemSpacing = 8;
    frame.paddingTop = frame.paddingBottom = frame.paddingLeft = frame.paddingRight = 16;
    frame.fills = [colorOf("background")]; frame.clipsContent = true;
    if (isScreen) { frame.primaryAxisSizingMode = "FIXED"; frame.counterAxisSizingMode = "FIXED"; frame.resize(w, h); }
    for (const [tag, count] of Object.entries(node.instances || {})) {
      const target = REGISTRY.get("ui/" + tag.replace(/([a-z])([A-Z])/g, "$1-$2").toLowerCase())
        || REGISTRY.get(tag) || REGISTRY.get(tag.toLowerCase());
      if (!target) continue;
      for (let i = 0; i < count; i++)
        frame.appendChild(target.type === "COMPONENT_SET"
          ? target.defaultVariant.createInstance() : target.createInstance());
    }
    page.appendChild(frame);
    if (!isScreen) for (const e of node.exports) REGISTRY.set(e, frame);
    }
  }
}
if (globalThis.__html__ && figma.showUI) {
  figma.showUI(globalThis.__html__, { width: 320, height: 120 });
  figma.ui.onmessage = async (msg) => {
    if (msg.type !== "import-bundle") return;
    try {
      if (!msg.bundle || msg.bundle.version !== 1) throw new Error("Bundle inválido ou versão não suportada.");
      figma.ui.postMessage({ type: "progress", percent: 10, label: "Importando theme…" });
      await importBundle(msg.bundle, msg.sizes);
      figma.ui.postMessage({ type: "done", label: "Importação concluída: theme, componentes e telas." });
    } catch (err) {
      figma.ui.postMessage({ type: "error", label: String(err && err.message || err) });
    }
  };
}
