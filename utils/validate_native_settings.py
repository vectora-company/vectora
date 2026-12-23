"""Exercise the Rust settings host against the real Python compatibility API."""
# ruff: noqa: S101, S310, S603
# O teste usa HTTP exclusivamente em loopback e executa os binários informados pelo operador.

from __future__ import annotations

import argparse
import contextlib
import json
import os
import socket
import subprocess  # nosec B404
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import cast

from backend.core.types.contracts import JsonObject


def serve_python(port: int) -> None:
    import uvicorn
    from fastapi import FastAPI

    from backend.host.http.handlers.admin import router as admin
    from backend.auth.http.handlers.auth import router as auth
    from backend.settings.http.handlers.flags import router as flags
    from backend.core.http.handlers.protocol import router as protocol
    from backend.memory.http.handlers.rag import router as rag
    from backend.onboarding.http.handlers.transfer import router as transfer
    from backend.host.http.middleware.auth import AuthMiddleware

    app = FastAPI()
    app.add_middleware(AuthMiddleware)
    for router in (auth, flags, admin, rag, transfer, protocol):
        app.include_router(router)
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def request(
    port: int, path: str, body: JsonObject | None = None, method: str | None = None
) -> tuple[int, JsonObject]:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}{path}",
        data=data,
        headers={"Content-Type": "application/json"},
        method=method,
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as response:  # nosec B310
            value = json.load(response)
            if not isinstance(value, dict):
                raise ValueError("Resposta JSON precisa ser um objeto")
            return response.status, cast("JsonObject", value)
    except urllib.error.HTTPError as exc:
        return exc.code, {}


def wait(port: int, child: subprocess.Popen[bytes]) -> None:
    for _ in range(180):
        if child.poll() is not None:
            raise RuntimeError(f"Processo terminou com código {child.returncode}")
        try:
            if request(port, "/settings/flags")[0] == 200:
                return
        except (OSError, ValueError):
            pass
        time.sleep(0.5)
    raise TimeoutError("Servidor não iniciou")


def validate(binary: Path) -> None:
    with (
        tempfile.TemporaryDirectory(prefix="vectora-settings-") as directory,
        contextlib.ExitStack() as stack,
    ):
        home = Path(directory)
        env = {
            **os.environ,
            "VECTORA_HOME": str(home),
            "VECTORA_AUTH_REQUIRED": "false",
            "VECTORA_WORKSPACES_ROOT": str(home / "workspaces"),
        }
        py_port, rust_port = free_port(), free_port()
        while rust_port == py_port:
            rust_port = free_port()
        env.update(
            VECTORA_RUST_LISTEN=f"127.0.0.1:{rust_port}",
            VECTORA_PYTHON_BRIDGE=f"127.0.0.1:{py_port}",
        )

        def start(command: list[str]) -> subprocess.Popen[bytes]:
            child = subprocess.Popen(command, env=env)  # nosec B603

            def stop() -> None:
                child.terminate()
                try:
                    child.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()

            stack.callback(stop)
            return child

        python = start(
            [
                sys.executable,
                "-m",
                "utils.validate_native_settings",
                "--serve-python",
                str(py_port),
            ]
        )
        wait(py_port, python)
        rust = start([str(binary.resolve())])
        wait(rust_port, rust)

        cases: list[tuple[str, JsonObject]] = [
            (
                "/settings/prefs",
                {
                    "theme": "light",
                    "selectedModel": "test:model",
                    "decisionModelSurfaces": {"subagents": True, "hitl": False},
                },
            ),
            ("/admin/timezone", {"timezone": "America/Sao_Paulo"}),
            ("/rag/settings", {"reranker_top_k": 8, "embed_model": "test:embed"}),
            ("/admin/media-limits", {"pdf_pages": 33, "quality": 91}),
            ("/admin/media-models", {"ollama_image_model": "image:test"}),
            ("/admin/transcription", {"model": "small", "language": "pt-BR"}),
            ("/admin/model/image-fallback", {"model": ""}),
            ("/admin/config", {"default_model": "test:model", "max_recursion": 63}),
        ]
        for path, body in cases:
            status, _ = request(rust_port, path, body, "PATCH")
            assert status == 200, (path, "Rust PATCH", status)
            py_status, py_value = request(py_port, path)
            rs_status, rs_value = request(rust_port, path)
            assert py_status == rs_status == 200, (path, py_status, rs_status)
            if path == "/admin/timezone":
                py_value = py_value["timezone"]
                rs_value = rs_value["timezone"]
            assert py_value == rs_value, (path, py_value, rs_value)
            status, _ = request(py_port, path, body, "PATCH")
            assert status == 200, (path, "Python PATCH", status)
        invalid_cases: list[tuple[str, JsonObject]] = [
            ("/settings/prefs", {"theme": "dark", "unexpected": None}),
            ("/admin/timezone", {"timezone": "invalid/zone"}),
            ("/admin/media-limits", {"quality": 999}),
            ("/admin/transcription", {"model": "unknown"}),
            ("/admin/config", {"max_recursion": -1}),
            ("/admin/storage", {"storage_mode": "unknown"}),
        ]
        for path, body in invalid_cases:
            status, _ = request(rust_port, path, body, "PATCH")
            assert status == 422, (path, status)
        status, created = request(
            rust_port,
            "/admin/safe-roots",
            {"path": str(home), "label": "Teste"},
            "POST",
        )
        assert status == 200, status
        status, roots = request(py_port, "/admin/safe-roots")
        assert status == 200
        root = created["root"]
        root_list = roots["roots"]
        assert isinstance(root, dict)
        assert isinstance(root_list, list)
        assert any(isinstance(r, dict) and r["id"] == root["id"] for r in root_list)
        status, exported = request(
            rust_port, "/settings/transfer/config/export", {}, "POST"
        )
        assert status == 200, ("export Rust", status)
        status, preview = request(
            py_port, "/settings/transfer/config/inspect", exported, "POST"
        )
        assert status == 200
        payload = preview["payload"]
        assert isinstance(payload, dict)
        assert payload["theme"] == "light"
        status, exported = request(
            py_port, "/settings/transfer/config/export", {}, "POST"
        )
        assert status == 200
        status, _ = request(
            rust_port,
            "/settings/transfer/config/apply",
            {**exported, "selected": ["theme"]},
            "POST",
        )
        assert status == 200
        print(
            f"Paridade validada em {len(cases)} contratos, 6 rejeições e ciclo de pasta segura."
        )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--serve-python", type=int)
    parser.add_argument("--binary", type=Path)
    args = parser.parse_args()
    if args.serve_python:
        serve_python(args.serve_python)
    elif args.binary:
        validate(args.binary)
    else:
        parser.error("Informe --binary com o executável vectora-backend")


if __name__ == "__main__":
    main()
