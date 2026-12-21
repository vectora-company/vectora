"""Run the selectable development backend with an isolated runtime home."""

from __future__ import annotations

import argparse
import contextlib
import http.client
import os
import shutil
import signal
import socket
import subprocess  # nosec B404
import sys
import time
from pathlib import Path

from backend.runtime_lock import lock_runtime_home

ROOT = Path(__file__).resolve().parents[1]


def free_loopback_port() -> int:
    """Reserve an ephemeral port long enough to obtain its number."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def rust_binary() -> Path:
    """Resolve the development binary built by Cargo."""
    name = "vectora-backend.exe" if os.name == "nt" else "vectora-backend"
    target = Path(os.environ.get("CARGO_TARGET_DIR", ROOT / "backend-rust/target"))
    if not target.is_absolute():
        target = ROOT / target
    return target / "debug" / name


def stop_process(process: subprocess.Popen[bytes]) -> None:
    """Terminate a child and reap it, including after startup failures."""
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def wait_for_host(port: int, children: list[subprocess.Popen[bytes]]) -> None:
    """Wait for the public host before connecting the desktop."""
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        if any(child.poll() is not None for child in children):
            raise RuntimeError("Backend terminou antes de iniciar o desktop")
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=1)
        try:
            connection.request("GET", "/health/live")
            if connection.getresponse().status == 200:
                return
        except OSError:
            pass
        finally:
            connection.close()
        time.sleep(0.25)
    raise TimeoutError("Backend não respondeu antes de iniciar o desktop")


def run_backend(backend: str, port: int) -> int:
    """Run one backend; Rust forwards unmigrated requests to the Python process."""
    home = (
        Path(
            os.environ.get(
                "VECTORA_HOME", Path.home() / ".vectora-dev" / "backend-comparison"
            )
        )
        .expanduser()
        .resolve()
    )
    environment = dict(os.environ)
    for key in ("VECTORA_DESKTOP", "VECTORA_SPAWN_ELECTRON"):
        environment.pop(key, None)
    environment.update(
        VECTORA_HOME=str(home),
        VECTORA_RUNTIME_PROFILE="dev",
        VECTORA_HEADLESS="1",
        VECTORA_WEB_MODE="1",
        VECTORA_PORT=str(port),
    )
    python_port = free_loopback_port() if backend == "rust" else port
    while backend == "rust" and python_port == port:
        python_port = free_loopback_port()
    children: list[subprocess.Popen[bytes]] = []
    with lock_runtime_home(home):
        try:
            # Fixed command arguments, without shell evaluation.
            python = subprocess.Popen(  # noqa: S603  # nosec B603
                [
                    sys.executable,
                    "-m",
                    "uvicorn",
                    "backend.api.server:create_app",
                    "--factory",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    str(python_port),
                ],
                cwd=ROOT,
                env=environment,
            )
            children.append(python)
            if backend == "rust":
                binary = rust_binary()
                if not binary.is_file():
                    raise FileNotFoundError(
                        "Build the Rust backend with scons build-rust"
                    )
                environment.update(
                    VECTORA_RUST_LISTEN=f"127.0.0.1:{port}",
                    VECTORA_PYTHON_BRIDGE=f"127.0.0.1:{python_port}",
                )
                node = shutil.which("node")
                if node is None:
                    raise FileNotFoundError("Node.js necessário para iniciar o desktop")
                children.append(
                    subprocess.Popen([str(binary)], cwd=ROOT, env=environment)  # noqa: S603  # nosec B603
                )
            if backend == "rust" and (
                os.name == "nt"
                or sys.platform == "darwin"
                or os.environ.get("DISPLAY")
                or os.environ.get("WAYLAND_DISPLAY")
            ):
                wait_for_host(port, children)
                desktop_env = dict(environment)
                for key in (
                    "VECTORA_HEADLESS",
                    "VECTORA_WEB_MODE",
                    "VECTORA_SPAWN_ELECTRON",
                ):
                    desktop_env.pop(key, None)
                desktop_env.update(
                    VECTORA_EXTERNAL_BACKEND="1",
                    VECTORA_EXTERNAL_HTTP="1",
                    VECTORA_PORT=str(port),
                )
                node = shutil.which("node")
                if node is None:
                    raise FileNotFoundError("Node.js necessário para iniciar o desktop")
                children.append(
                    subprocess.Popen(  # noqa: S603  # nosec B603
                        [node, "electron/start-source-backend.mjs"],
                        cwd=ROOT / "frontend",
                        env=desktop_env,
                    )
                )
            print(f"Vectora ({backend}): http://127.0.0.1:{port}", flush=True)
            while all(child.poll() is None for child in children):
                time.sleep(0.25)
            return next((child.returncode for child in children if child.returncode), 1)
        except KeyboardInterrupt:
            return 0
        finally:
            # A second terminal interrupt must not interrupt child cleanup.
            previous = signal.signal(signal.SIGINT, signal.SIG_IGN)
            try:
                for child in reversed(children):
                    with contextlib.suppress(ProcessLookupError):
                        stop_process(child)
            finally:
                signal.signal(signal.SIGINT, previous)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--backend", choices=("python", "rust"), default="python")
    parser.add_argument("--port", type=int, default=8080)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("port must be between 1 and 65535")
    raise SystemExit(run_backend(args.backend, args.port))


if __name__ == "__main__":
    main()
