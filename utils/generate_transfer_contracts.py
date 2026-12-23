"""Gera o schema compartilhado de transferência a partir dos contratos canônicos."""

import json
from pathlib import Path

from pydantic import JsonValue

from backend.onboarding.transfer.contracts import (
    DataPayload,
    PortableConfig,
    UsersPayload,
)
from backend.onboarding.transfer.envelope import Envelope

ROOT = Path(__file__).resolve().parents[1]
MODELS = {
    "config": PortableConfig,
    "users": UsersPayload,
    "data": DataPayload,
    "envelope": Envelope,
}


def ts_type(schema: dict[str, JsonValue], prefix: str) -> str:  # noqa: PLR0911
    """Converte o subconjunto de JSON Schema usado pelos contratos portáteis."""
    ref = schema.get("$ref")
    if isinstance(ref, str):
        return prefix + ref.split("/")[-1]
    if "const" in schema:
        return json.dumps(schema["const"], ensure_ascii=False)
    enum = schema.get("enum")
    if isinstance(enum, list):
        return " | ".join(json.dumps(v, ensure_ascii=False) for v in enum)
    variants = schema.get("anyOf", schema.get("oneOf"))
    if isinstance(variants, list):
        return " | ".join(ts_type(v, prefix) for v in variants if isinstance(v, dict))
    if schema.get("type") == "array":
        items = schema.get("items")
        if not isinstance(items, dict):
            raise ValueError("Schema de array inválido.")
        return "Array<" + ts_type(items, prefix) + ">"
    if schema.get("type") == "object":
        properties = schema.get("properties", {})
        required = schema.get("required", [])
        additional = schema.get("additionalProperties")
        if not properties and additional is not False:
            value = (
                ts_type(additional, prefix)
                if isinstance(additional, dict)
                else "unknown"
            )
            return f"Record<string, {value}>"
        if not isinstance(properties, dict) or not isinstance(required, list):
            raise ValueError("Schema de objeto inválido.")
        return (
            "{ "
            + "; ".join(
                json.dumps(k)
                + ("" if k in required else "?")
                + ": "
                + ts_type(v, prefix)
                for k, v in properties.items()
                if isinstance(v, dict)
            )
            + " }"
        )
    kind = schema.get("type")
    return {
        "string": "string",
        "integer": "number",
        "number": "number",
        "boolean": "boolean",
        "null": "null",
    }.get(kind if isinstance(kind, str) else "", "unknown")


def typescript() -> str:
    lines = ["// Gerado por utils/generate_transfer_contracts.py. Não editar."]
    for name, model in MODELS.items():
        schema = model.model_json_schema()
        prefix = "Transfer" + name.title()
        for key, definition in schema.get("$defs", {}).items():
            lines.append(f"export type {prefix}{key} = {ts_type(definition, prefix)};")
        lines.append(f"export type {prefix} = {ts_type(schema, prefix)};")
    return "\n".join(lines) + "\n"


def main() -> None:
    for name, model in MODELS.items():
        path = ROOT / "protocol" / "transfer" / f"{name}.schema.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(model.model_json_schema(), ensure_ascii=False, indent=2) + "\n"
        )

    (ROOT / "frontend/lib/contracts/transfer.ts").write_text(typescript())


if __name__ == "__main__":
    main()
