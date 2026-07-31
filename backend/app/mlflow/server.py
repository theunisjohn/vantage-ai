"""Launch the MLflow tracking server inside the `app` container.

Per the integration plan, MLflow runs alongside FastAPI/Prefect/Node — not
as a separate docker-compose service. This module manages a single
subprocess shared by all worker imports; the FastAPI lifespan calls
:func:`start_mlflow_server` once during startup and :func:`stop_mlflow_server`
on shutdown.

All operations are best-effort. A startup failure logs a warning and leaves
the rest of the app intact — chat continues to work; autolog calls no-op
through :func:`app.mlflow.client.get_tracking_client`.
"""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
import time
from pathlib import Path
from threading import Lock
from urllib.error import URLError
from urllib.request import urlopen

from app.core.logger import get_logger

from ..core.config import get_settings

logger = get_logger("MLFLOW/SERVER")

_proc: subprocess.Popen[bytes] | None = None
_lock = Lock()


def start_mlflow_server() -> None:
    """Start the tracking server if MLflow is enabled and the binary is
    present. No-op when ``settings.mlflow_enabled`` is False, when an
    instance is already running, or when ``mlflow`` isn't on PATH.
    """
    global _proc
    settings = get_settings()
    if not settings.mlflow_enabled:
        logger.log("MLflow disabled (settings.mlflow_enabled=False); skipping server start")
        return

    with _lock:
        if _proc is not None and _proc.poll() is None:
            logger.log(f"MLflow server already running (pid={_proc.pid}); skipping")
            return

        binary = shutil.which("mlflow")
        if not binary:
            logger.log(
                "MLflow binary not on PATH; tracking server will not start",
                level="error",
            )
            return

        artifact_root = Path(settings.mlflow_artifact_root)
        artifact_root.mkdir(parents=True, exist_ok=True)

        host, _, port = settings.mlflow_tracking_uri.removeprefix("http://").rpartition(":")
        host = host or "localhost"
        port = port or "5000"

        # Capture server stderr next to the artifact root so a crash leaves
        # a readable trail instead of disappearing into /dev/null. Common
        # crash causes: bad backend-store-uri, missing python deps in this
        # venv, port already in use.
        log_path = artifact_root.parent / "server.log"
        log_path.parent.mkdir(parents=True, exist_ok=True)

        cmd = [
            binary, "server",
            "--host", "0.0.0.0",
            "--port", str(port),
            "--backend-store-uri", settings.mlflow_backend_store_uri,
            "--default-artifact-root", str(artifact_root),
            "--serve-artifacts",
        ]
        try:
            log_fp = open(log_path, "ab")
            _proc = subprocess.Popen(
                cmd,
                stdout=log_fp,
                stderr=subprocess.STDOUT,
                start_new_session=True,
                env={**os.environ},
            )
            logger.log(
                f"MLflow server launched: pid={_proc.pid} "
                f"backend={settings.mlflow_backend_store_uri} "
                f"artifacts={artifact_root} "
                f"log={log_path} listening on :{port}"
            )
        except Exception as exc:  # noqa: BLE001
            logger.log(
                f"failed to launch MLflow server ({exc!r}); autolog will no-op",
                level="error",
            )
            _proc = None
            return

        # Readiness probe — give the server up to ~10 s to bind the port
        # and start answering. If it dies or never comes up, log the tail
        # of server.log so the operator sees the crash reason on startup.
        if not _await_mlflow_ready(host="127.0.0.1", port=int(port), proc=_proc, timeout_s=10.0):
            _log_server_tail(log_path)


def _await_mlflow_ready(
    *, host: str, port: int, proc: subprocess.Popen[bytes], timeout_s: float,
) -> bool:
    """Poll the configured port until MLflow answers HTTP 200 on the
    experiments-search endpoint, or until ``proc`` dies, or until the
    timeout expires. Returns ``True`` on success."""
    deadline = time.monotonic() + timeout_s
    probe_url = f"http://{host}:{port}/api/2.0/mlflow/experiments/search?max_results=1"
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            logger.log(
                f"MLflow server exited early with code={proc.returncode} "
                "during startup; check server.log",
                level="error",
            )
            return False
        try:
            with socket.create_connection((host, port), timeout=0.5):
                pass
        except OSError:
            time.sleep(0.25)
            continue
        try:
            with urlopen(probe_url, timeout=1.0) as resp:
                if 200 <= resp.status < 500:
                    logger.log(f"MLflow server ready at http://{host}:{port}")
                    return True
        except (URLError, ConnectionError, TimeoutError):
            pass
        time.sleep(0.25)
    logger.log(
        f"MLflow server did not become ready within {timeout_s:.1f}s; "
        "autolog will no-op until it recovers",
        level="error",
    )
    return False


def _log_server_tail(log_path: Path, max_bytes: int = 4096) -> None:
    """Emit the last few KB of server.log so the operator can see why MLflow
    failed to start without having to shell into the container."""
    try:
        if not log_path.exists():
            return
        size = log_path.stat().st_size
        with open(log_path, "rb") as fp:
            if size > max_bytes:
                fp.seek(size - max_bytes)
            tail = fp.read().decode("utf-8", errors="replace").strip()
        if tail:
            logger.log(f"MLflow server.log tail:\n{tail}")
    except Exception as exc:  # noqa: BLE001
        logger.log(f"could not read MLflow server.log ({exc!r})")


def stop_mlflow_server() -> None:
    """Terminate the tracking server subprocess, if we started one."""
    global _proc
    with _lock:
        if _proc is None:
            return
        if _proc.poll() is not None:
            _proc = None
            return
        try:
            _proc.terminate()
            try:
                _proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                _proc.kill()
                _proc.wait(timeout=2)
            logger.log("MLflow server stopped")
        except Exception as exc:  # noqa: BLE001
            logger.log(f"error stopping MLflow server ({exc!r})", level="error")
        _proc = None
