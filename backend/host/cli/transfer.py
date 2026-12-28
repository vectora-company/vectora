"""Cliente CLI da API de transferência. A autorização permanece no servidor."""

import argparse
import base64
import getpass
import json
import os
import sys
from pathlib import Path
from urllib.parse import urlparse

import httpx
from pydantic import JsonValue

from backend.onboarding.transfer.envelope import MAX_BYTES


def _read(path: Path, limit: int) -> bytes:
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    if path.is_symlink():
        raise ValueError("Links simbólicos não são aceitos.")
    with os.fdopen(os.open(path, flags), "rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Arquivo excede o limite.")
    return data


def run_transfer(args: argparse.Namespace) -> None:
    url = args.url.rstrip("/")
    parsed = urlparse(url)
    if (
        parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or (
            parsed.scheme != "https"
            and not (
                parsed.scheme == "http"
                and parsed.hostname in {"localhost", "127.0.0.1", "::1"}
            )
        )
    ):
        raise SystemExit("Use HTTPS ou HTTP em loopback.")
    password = getpass.getpass("Senha do arquivo (Enter para nenhuma): ") or None
    body: dict[str, JsonValue] = {"password": password}
    path = Path(args.file)
    try:
        if args.operation != "export":
            body["file"] = base64.b64encode(_read(path, MAX_BYTES)).decode()
        if args.selection:
            selection = json.loads(_read(Path(args.selection), 1024 * 1024))
            if not isinstance(selection, dict) or not set(selection) <= {
                "selected",
                "roles",
                "owners",
                "workspaces",
            }:
                raise ValueError("Seleção inválida.")
            body.update(selection)
        headers = {"Content-Type": "application/json"}
        if token := os.environ.get("VECTORA_TRANSFER_TOKEN"):
            headers["Authorization"] = f"Bearer {token}"
        with httpx.Client(follow_redirects=False, timeout=120) as client:
            response = client.post(
                f"{url}/settings/transfer/{args.kind}/{args.operation}",
                json=body,
                headers=headers,
            )
            response.raise_for_status()
            if len(response.content) > MAX_BYTES * 2:
                raise ValueError("Resposta excede o limite.")
            result = response.json()
        if args.operation == "export":
            data = base64.b64decode(result["file"], validate=True)
            if path.suffix != f".vectora-{args.kind}":
                raise ValueError("Extensão incompatível.")
            fd = os.open(
                path,
                os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0),
                0o600,
            )
            with os.fdopen(fd, "wb") as output:
                output.write(data)
        else:
            print(json.dumps(result, ensure_ascii=False, indent=2))
    except (ValueError, OSError, httpx.HTTPError) as exc:
        print(f"Transferência falhou: {type(exc).__name__}", file=sys.stderr)
        raise SystemExit(1) from exc
