// Scanner do frontend do Vectora -> bundle de importação pro Figma.
// Uso: node scan.mjs [pasta-frontend] [saida.json]
// Escaneia theme (styles.css), componentes (components/**) e telas
// (src/routes/**), monta o grafo de dependências (quem usa quem) e
// ordena topologicamente: componente base antes de quem usa ele, tela
// por último. É isso que evita duplicação no Figma: cada componente é
// criado uma vez e reusado como instância onde o código usa ele.
import { readFileSync, writeFileSync, readdirSync, statSync } from "node:fs";
import { join, relative, basename } from "node:path";

const frontend = process.argv[2] || "frontend";
const out = process.argv[3] || "vectora-figma-bundle.json";

function walk(dir, exts, acc = []) {
  for (const name of readdirSync(dir)) {
    const p = join(dir, name);
    if (statSync(p).isDirectory()) { if (name !== "__tests__" && name !== "node_modules") walk(p, exts, acc); }
    else if (exts.some((e) => name.endsWith(e))) acc.push(p);
  }
  return acc;
}

// ---- Theme: variáveis CSS de styles.css (dark padrão + .light) ----
function parseTheme(css) {
  const modes = {};
  const block = (selector) => {
    const m = css.match(new RegExp(selector.replace(".", "\\.") + "\\s*\\{([^}]*)\\}"));
    const vars = {};
    if (m) for (const [, k, v] of m[1].matchAll(/--([\w-]+):\s*([^;]+);/g)) vars[k] = v.trim();
    return vars;
  };
  modes.dark = block(":root");
  modes.light = { ...modes.dark, ...block(".light") };
  return modes;
}

// ---- Componentes e telas: imports, exports, uso JSX, classes ----
function parseFile(path) {
  const src = readFileSync(path, "utf8");
  const imports = [...src.matchAll(/import\s+(?:\{([^}]*)\}|(\w+))\s+from\s+["']([^"']+)["']/g)]
    .flatMap((m) => (m[1] ? m[1].split(",").map((s) => s.trim().split(/\s+as\s+/).pop()) : [m[2]])
      .filter(Boolean).map((name) => ({ name, from: m[3] })));
  const exports = [...src.matchAll(/export\s+(?:function|const|class)\s+(\w+)/g)].map((m) => m[1]);
  const uses = {};
  for (const [, tag] of src.matchAll(/<([A-Z][\w.]*)/g)) uses[tag] = (uses[tag] || 0) + 1;
  const classes = [...src.matchAll(/className=(?:"([^"]*)"|\{`([^`]*)`\})/g)]
    .map((m) => (m[1] || m[2]).replace(/\$\{[^}]*\}/g, "").trim()).filter(Boolean);
  return { path: relative(frontend, path), name: basename(path).replace(/\.tsx?$/, ""),
    imports, exports, uses, classes };
}

const componentFiles = walk(join(frontend, "components"), [".tsx"]);
const screenFiles = walk(join(frontend, "src/routes"), [".tsx"]);
const components = componentFiles.map(parseFile);
const screens = screenFiles.map(parseFile);

// Grafo: aresta A -> B se A importa B de um caminho de components/
const byExport = new Map();
for (const c of components) for (const e of c.exports) byExport.set(e, c.path);
for (const node of [...components, ...screens]) {
  node.dependsOn = [...new Set(node.imports
    .filter((i) => byExport.has(i.name) && byExport.get(i.name) !== node.path)
    .map((i) => byExport.get(i.name)))];
  node.instances = Object.fromEntries(Object.entries(node.uses)
    .filter(([tag]) => byExport.has(tag)));
}
// Ordem topológica (base primeiro), telas por último
function topo(nodes) {
  const done = new Set(), order = [], byPath = new Map(nodes.map((n) => [n.path, n]));
  const visit = (n, seen) => {
    if (done.has(n.path) || seen.has(n.path)) return;
    seen.add(n.path);
    for (const d of n.dependsOn) if (byPath.has(d)) visit(byPath.get(d), seen);
    done.add(n.path); order.push(n.path);
  };
  for (const n of nodes) visit(n, new Set());
  return order;
}

const bundle = {
  version: 1,
  generatedFrom: frontend,
  theme: parseTheme(readFileSync(join(frontend, "src/styles.css"), "utf8")),
  components, screens,
  importOrder: [...topo(components), ...screens.map((s) => s.path)],
};
writeFileSync(out, JSON.stringify(bundle, null, 2));
console.log(`theme: ${Object.keys(bundle.theme.dark).length} variáveis (dark/light)`);
console.log(`componentes: ${components.length}, telas: ${screens.length}`);
console.log(`ordem de importação: ${bundle.importOrder.length} arquivos -> ${out}`);
