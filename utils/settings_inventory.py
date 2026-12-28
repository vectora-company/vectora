"""Generate the settings inventory from source without importing application code."""

from __future__ import annotations

import ast
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def location(path: Path, line: int) -> str:
    return f"`{path.relative_to(ROOT)}:{line}`"


def main() -> None:
    source = ROOT / "backend/settings.py"
    tree = ast.parse(source.read_text())
    cls = next(
        n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Settings"
    )
    fields = {
        n.target.id: n
        for n in cls.body
        if isinstance(n, ast.AnnAssign)
        and isinstance(n.target, ast.Name)
        and not n.target.id.startswith("_")
    }
    reads: dict[str, list[str]] = defaultdict(list)
    writes: dict[str, list[str]] = defaultdict(list)
    runtime: dict[str, list[str]] = defaultdict(list)
    for path in sorted((ROOT / "backend").rglob("*.py")):
        try:
            module = ast.parse(path.read_text())
        except (UnicodeError, SyntaxError):
            continue
        for n in ast.walk(module):
            if isinstance(n, ast.Attribute) and n.attr in fields:
                owner = ast.unparse(n.value)
                if owner in {
                    "settings",
                    "_settings",
                    "self.settings",
                    "get_settings()",
                }:
                    (writes if isinstance(n.ctx, ast.Store) else reads)[n.attr].append(
                        location(path, n.lineno)
                    )
            if (
                isinstance(n, ast.Call)
                and isinstance(n.func, ast.Name)
                and n.func.id == "getattr"
                and len(n.args) >= 2
            ):
                if (
                    ast.unparse(n.args[0]) in {"settings", "_settings"}
                    and isinstance(n.args[1], ast.Constant)
                    and isinstance(n.args[1].value, str)
                    and n.args[1].value in fields
                ):
                    reads[n.args[1].value].append(location(path, n.lineno))
            if (
                isinstance(n, ast.Call)
                and isinstance(n.func, ast.Attribute)
                and n.func.attr in {"get", "set", "has"}
                and n.args
            ):
                owner = ast.unparse(n.func.value)
                key = n.args[0]
                if (
                    owner in {"runtime_settings", "self"}
                    and isinstance(key, ast.Constant)
                    and isinstance(key.value, str)
                ):
                    if (
                        owner == "runtime_settings"
                        or path.name == "runtime_settings.py"
                    ):
                        runtime[key.value].append(
                            f"{n.func.attr} {location(path, n.lineno)}"
                        )
    registry: dict[str, str] = {}
    path = ROOT / "backend/config/fields.py"
    for n in ast.walk(ast.parse(path.read_text())):
        if (
            isinstance(n, ast.Call)
            and isinstance(n.func, ast.Name)
            and n.func.id == "setting_field"
            and n.args
            and isinstance(n.args[0], ast.Constant)
        ):
            adapter = next(
                (ast.unparse(k.value) for k in n.keywords if k.arg == "adapter"),
                "não declarado",
            )
            registry[str(n.args[0].value)] = f"{adapter} · {location(path, n.lineno)}"
    print("# Inventário de settings\n")
    print(
        "Gerado por `python utils/settings_inventory.py > docs/architecture/settings-inventory.md`. Valores e segredos são omitidos. Referências estáticas incluem acessos diretos e getattr literal; aliases, chamadas dinâmicas, consumidores externos e propriedades exigem revisão manual.\n"
    )
    print("## Configuração de processo\n")
    print(
        "Pydantic carrega defaults e ambiente na inicialização. Arquivos de ambiente e config.toml são resolvidos em backend/settings.py. A coluna de escrita lista atribuições diretas encontradas, incluindo o registry quando aplicável.\n"
    )
    print("| Campo e declaração | Leituras diretas | Escritas diretas | Registry |")
    print("|---|---|---|---|")
    for key, field in sorted(fields.items()):
        print(
            f"| `{key}` · {location(source, field.lineno)} | {', '.join(sorted(set(reads[key]))) or '—'} | {', '.join(sorted(set(writes[key]))) or '—'} | {registry.get(key, '—')} |"
        )
    print("\n## Campos do registry\n")
    print("| Campo | Persistência e declaração |\n|---|---|")
    for key, adapter in sorted(registry.items()):
        print(f"| `{key}` | {adapter.replace('|', '&#124;')} |")
    print("\n## Chaves SQLite em runtime\n")
    print(
        "A tabela é app_settings em checkpoints.db. Chamadas com chave literal aparecem abaixo. Os campos compostos têm seus schemas em runtime_settings.py e nos handlers.\n"
    )
    print("| Chave | Leituras e escritas literais |\n|---|---|")
    for key, refs in sorted(runtime.items()):
        print(f"| `{key}` | {', '.join(sorted(set(refs)))} |")


if __name__ == "__main__":
    main()
