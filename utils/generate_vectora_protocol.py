"""Generate the Python, TypeScript and Rust bindings for the Vectora wire schema."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import TypedDict

SchemaNode = TypedDict(
    "SchemaNode",
    {"$ref": str, "type": str | list[str], "enum": list[str], "items": "SchemaNode"},
    total=False,
)

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = ROOT / "protocol/vectora/v1.schema.json"
HEADER = "Generated from protocol/vectora/v1.schema.json. Do not edit."


def field_type(schema: SchemaNode, language: str) -> str:
    """Translate the deliberately small wire-schema vocabulary, rejecting unknown forms."""
    if "$ref" in schema:
        name = schema["$ref"].removeprefix("#/$defs/")
        if name == schema["$ref"]:
            raise ValueError("Only local definitions are supported")
        return str(name)
    if "enum" in schema:
        values = schema["enum"]
        if language == "rust":
            raise ValueError("Rust enums must be emitted as named types")
        if language == "python":
            return "Literal[" + ", ".join(json.dumps(v) for v in values) + "]"
        return " | ".join(json.dumps(v) for v in values)
    kind = schema["type"]
    if isinstance(kind, list):
        if len(kind) != 2 or kind[1] != "null":
            raise ValueError(f"Unsupported union {kind}")
        inner = field_type({"type": kind[0]}, language)
        return {
            "python": f"{inner} | None",
            "typescript": f"{inner} | null",
            "rust": f"Option<{inner}>",
        }[language]
    if kind == "array":
        inner = field_type(schema["items"], language)
        return {
            "python": f"list[{inner}]",
            "typescript": f"Array<{inner}>",
            "rust": f"Vec<{inner}>",
        }[language]
    return {
        "python": {"string": "str", "boolean": "bool", "integer": "int"},
        "typescript": {"string": "string", "boolean": "boolean", "integer": "number"},
        "rust": {"string": "String", "boolean": "bool", "integer": "u64"},
    }[language][kind]


def zod_type(schema: SchemaNode) -> str:
    """Generate runtime validation from the same wire schema."""
    if "$ref" in schema:
        return str(schema["$ref"].split("/")[-1]) + "Schema"
    if "enum" in schema:
        return "z.enum(" + json.dumps(schema["enum"]) + ")"
    kind = schema["type"]
    if isinstance(kind, list):
        return zod_type({"type": kind[0]}) + ".nullable()"
    if kind == "array":
        return "z.array(" + zod_type(schema["items"]) + ")"
    return {
        "string": "z.string()",
        "boolean": "z.boolean()",
        "integer": "z.number().int().nonnegative().safe()",
    }[kind]


def generate() -> dict[Path, str]:
    definitions = json.loads(SCHEMA.read_text())["$defs"]
    py = [
        f'"""{HEADER}"""',
        "",
        "from typing import Literal",
        "",
        "from pydantic import BaseModel, ConfigDict, Field",
    ]
    ts = [f"// {HEADER}", 'import { z } from "zod";']
    rs = [f"// {HEADER}", "use serde::{Deserialize, Serialize};"]
    for name, definition in definitions.items():
        if (
            definition["type"] != "object"
            or definition.get("additionalProperties") is not False
        ):
            raise ValueError(f"Unsupported object {name}")
        fields = definition["properties"]
        if set(definition["required"]) != set(fields):
            raise ValueError(f"All fields must be required in {name}")
        py.extend(
            [
                "",
                "",
                f"class {name}(BaseModel):",
                '    model_config = ConfigDict(extra="forbid", strict=True)',
                "",
            ]
        )
        ts.extend(["", f"export interface {name} {{"])
        rs.extend(
            [
                "",
                "#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]",
                "#[serde(deny_unknown_fields)]",
                f"pub struct {name} {{",
            ]
        )
        for key, spec in fields.items():
            if spec.get("type") == "integer" and spec.get("minimum") == 0:
                py.append(f"    {key}: int = Field(ge=0)")
            else:
                py.append(f"    {key}: {field_type(spec, 'python')}")
            ts.append(f"  {key}: {field_type(spec, 'typescript')};")
            if "enum" in spec:
                enum_name = name + "".join(part.capitalize() for part in key.split("_"))
                variants = spec["enum"]
                if not all(v.isidentifier() or v.isdigit() for v in variants):
                    raise ValueError(f"Invalid Rust enum values in {key}")
                rs.append(f"    pub {key}: {enum_name},")
            else:
                rs.append(f"    pub {key}: {field_type(spec, 'rust')},")
        ts.append("}")
        ts.extend(["", f"export const {name}Schema = z", "  .object({"])
        for key, spec in fields.items():
            ts.append(f"    {key}: {zod_type(spec)},")
        ts.extend(["  })", "  .strict();"])
        rs.append("}")
        for key, spec in fields.items():
            if "enum" in spec:
                enum_name = name + "".join(part.capitalize() for part in key.split("_"))
                rs.extend(
                    [
                        "",
                        "#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]",
                        f"pub enum {enum_name} {{",
                    ]
                )
                for value in spec["enum"]:
                    rs.extend(
                        [
                            f'    #[serde(rename = "{value}")]',
                            f"    {'V' if value.isdigit() else ''}{value.capitalize()},",
                        ]
                    )
                rs.append("}")
    return {
        ROOT / "backend/core/contracts/protocol_v1.py": "\n".join(py) + "\n",
        ROOT / "frontend/lib/contracts/protocol-v1.ts": "\n".join(ts) + "\n",
        ROOT / "protocol/vectora/src/lib.rs": "\n".join(rs) + "\n",
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    stale = []
    for path, content in generate().items():
        if args.check:
            if not path.exists() or path.read_text() != content:
                stale.append(str(path.relative_to(ROOT)))
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content)
    if stale:
        parser.exit(1, "Outdated bindings: " + ", ".join(stale) + "\\n")


if __name__ == "__main__":
    main()
