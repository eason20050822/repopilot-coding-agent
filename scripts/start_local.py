"""Install missing dependencies and supervise the local RepoPilot console."""

from __future__ import annotations

import argparse
import asyncio
import http.client
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FRONT = ROOT / "frontend"
VENV = ROOT / ".venv"
PYTHON = VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
VITE = FRONT / "node_modules/vite/bin/vite.js"
HOST, API, UI = "127.0.0.1", 8765, 5173


def check_port(port: int) -> None:
    with socket.socket() as sock:
        if os.name == "nt":
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((HOST, port))
        except OSError as exc:
            raise RuntimeError(
                f"{HOST}:{port} is in use or unavailable. Check the existing service first."
            ) from exc


def node_binary() -> str:
    node = shutil.which("node")
    if not node:
        raise RuntimeError("Install Node.js 22.12+ (24 recommended) with npm.")
    version = subprocess.check_output([node, "--version"], text=True).strip()
    major, minor, *_ = version.lstrip("v").split(".")
    if (int(major), int(minor)) < (22, 12):
        raise RuntimeError(f"Node.js 22.12+ required, found {version}.")
    print(f"Node.js {version} / Python {sys.version.split()[0]}", flush=True)
    return node


def python_ready() -> bool:
    # packaging ships with pytest. It may be absent in a fresh virtualenv.
    try:
        from importlib.metadata import PackageNotFoundError, version

        from packaging.requirements import Requirement
    except ImportError:
        return False
    for line in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.lstrip().startswith("#"):
            req = Requirement(line)
            if req.marker and not req.marker.evaluate():
                continue
            try:
                if version(req.name) not in req.specifier:
                    return False
            except PackageNotFoundError:
                return False
    return True


def frontend_ready(node: str) -> bool:
    packages = json.loads((FRONT / "package-lock.json").read_bytes())["packages"]
    for group in ("dependencies", "devDependencies"):
        for name in packages[""].get(group, {}):
            folder = "node_modules/" + name
            try:
                installed = json.loads((FRONT / folder / "package.json").read_bytes())
            except (OSError, json.JSONDecodeError):
                return False
            if installed.get("version") != packages[folder]["version"]:
                return False
    if not VITE.is_file():
        return False
    # npm classifies the platform binaries as optional. Vite loads Rolldown
    # immediately, but Lightning CSS only when the first stylesheet needs it.
    try:
        probe = subprocess.run(
            [
                node,
                "--input-type=module",
                "--eval",
                "import 'vite'; import '@vitejs/plugin-react'; import 'lightningcss'",
            ],
            cwd=FRONT,
            capture_output=True,
            timeout=15,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("Timed out loading Vite and its native dependencies.") from exc
    return probe.returncode == 0


def prepare(install: bool, node: str) -> bool:
    """Return whether pip changed the environment of this running interpreter."""
    installed_python_deps = not python_ready()
    if installed_python_deps:
        if not install:
            raise RuntimeError("Missing Python dependencies. Run with --install-only first.")
        subprocess.run(
            [sys.executable, "-m", "pip", "install", "-r", "requirements.txt"],
            cwd=ROOT,
            check=True,
        )
        if not python_ready():
            raise RuntimeError("Installed Python dependency versions do not match the project.")
    if not frontend_ready(node):
        if not install:
            raise RuntimeError(
                "Missing frontend dependencies or unusable native bindings. "
                "Run with --install-only first."
            )
        npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
        if not npm:
            raise RuntimeError("Install npm with Node.js first.")
        subprocess.run(
            [
                npm,
                "ci",
                "--include=dev",
                "--include=optional",
                "--prefer-offline",
                "--no-audit",
                "--no-fund",
            ],
            cwd=FRONT,
            check=True,
        )
        if not frontend_ready(node):
            raise RuntimeError("Check installed frontend versions and native bindings for Vite.")
    return installed_python_deps


def fetch(port: int, path: str) -> bytes:
    # Direct loopback connections ignore proxy settings on developer machines.
    conn = http.client.HTTPConnection(HOST, port, timeout=3)
    try:
        conn.request("GET", path)
        response = conn.getresponse()
        if response.status != 200:
            raise RuntimeError(f"HTTP {response.status} at {HOST}:{port}{path}")
        return response.read()
    finally:
        conn.close()


def wait_ready(vite: subprocess.Popen, stop: threading.Event) -> bool:
    deadline = time.monotonic() + 45
    while not stop.is_set():
        if vite.poll() is not None:
            raise RuntimeError(f"Vite exited with status {vite.returncode}.")
        try:
            health = json.loads(fetch(API, "/api/health"))
            if "version" not in health or b'id="root"' not in fetch(UI, "/"):
                raise RuntimeError("Unexpected response. Check ports 8765 and 5173.")
            # An unresolved Vite module can return raw TSX or the HTML shell
            # with HTTP 200. The dev client must be usable before claiming readiness.
            client = fetch(UI, "/@vite/client")
            entry = fetch(UI, "/src/main.tsx")
            if b"createHotContext" not in client or b"createRoot" not in entry or b"<App" in entry:
                raise RuntimeError(
                    "Vite did not serve its client and transformed application entry."
                )
            return True
        except (OSError, http.client.HTTPException) as exc:
            if time.monotonic() > deadline:
                raise RuntimeError("Services did not become ready in 45 seconds.") from exc
            stop.wait(0.2)
    return False


def api_server(app):
    import uvicorn

    class LocalServer(uvicorn.Server):
        async def shutdown(self, sockets=None):
            # Uvicorn drains responses before lifespan shutdown. Wake approvals
            # now so connected browsers receive the final event and release SSE.
            await asyncio.to_thread(app.state.service.cancel_all)
            await super().shutdown(sockets=sockets)

    config = uvicorn.Config(app, host=HOST, port=API, timeout_graceful_shutdown=3)
    return LocalServer(config)


@contextmanager
def dev_frontend(node: str):
    """Give Vite a temporary path without URL fragment/query delimiters if needed."""
    if not any(c in str(FRONT) for c in "#?"):
        yield FRONT
        return
    parent = Path(tempfile.mkdtemp(prefix="repopilot-vite-"))
    link = parent / "project"
    try:
        if any(c in str(parent) for c in "#?"):
            raise RuntimeError("Vite needs a project or temporary path without # or ?.")
        if os.name == "nt":
            # A local directory junction needs no developer mode or elevated rights.
            subprocess.run(
                [
                    node,
                    "-e",
                    "require('node:fs').symlinkSync(process.argv[1], process.argv[2], 'junction')",
                    str(ROOT),
                    str(link),
                ],
                check=True,
            )
        else:
            link.symlink_to(ROOT, target_is_directory=True)
        if not link.samefile(ROOT):
            raise RuntimeError("Unexpected temporary Vite directory.")
        yield link / "frontend"
    finally:
        # Remove only our directory entry, never recursively remove a link target.
        if os.path.lexists(link):
            if os.name == "nt":
                link.rmdir()
            else:
                link.unlink()
        parent.rmdir()


def start_vite(node: str, front: Path) -> subprocess.Popen:
    env = os.environ.copy()
    command = [node]
    if front != FRONT:
        command += ["--preserve-symlinks", "--preserve-symlinks-main"]
        env["REPOPILOT_VITE_ALIAS"] = "1"
    # On POSIX the working directory can resolve back to the physical path.
    # Keep the explicit root as well as the Node entry point under the alias.
    command += [str(front / VITE.relative_to(FRONT)), str(front), "--host", HOST, "--strictPort"]
    return subprocess.Popen(command, cwd=front, env=env)


def serve(node: str, smoke: bool) -> None:
    # Run FastAPI in this foreground interpreter. This avoids orphaning the
    # Python process behind a virtualenv launcher when a console is stopped.
    sys.path.insert(0, str(ROOT))
    from backend.main import app

    server = api_server(app)
    stop = threading.Event()
    errors: list[Exception] = []

    def monitor() -> None:
        try:
            if not wait_ready(vite, stop):
                return
            print(f"RepoPilot  http://{HOST}:{UI}/   API  http://{HOST}:{API}/docs", flush=True)
            if smoke:
                if not json.loads(fetch(API, "/api/cases")):
                    raise RuntimeError("No benchmark fixtures found.")
                if len(json.loads(fetch(API, "/api/tools"))["tools"]) != 6:
                    raise RuntimeError("Expected six MCP tools.")
                fetch(UI, "/src/App.tsx")
                print("Smoke test passed.", flush=True)
                return
            print("Press Ctrl+C to stop both services.", flush=True)
            while not stop.wait(0.5):
                if vite.poll() is not None:
                    raise RuntimeError(f"Vite stopped with status {vite.returncode}.")
        except Exception as exc:
            errors.append(exc)
        finally:
            server.should_exit = True

    # Launch Vite directly so cleanup never depends on a shell or npm wrapper.
    with dev_frontend(node) as front, start_vite(node, front) as vite:
        watch = threading.Thread(target=monitor, daemon=True)
        watch.start()
        try:
            server.run()
        finally:
            stop.set()
            if vite.poll() is None:
                vite.terminate()
                try:
                    vite.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    vite.kill()
            watch.join(timeout=5)
    if errors:
        raise RuntimeError(str(errors[0])) from errors[0]
    if not server.started:
        raise RuntimeError("FastAPI startup failed.")


def run_in_venv(*args: str) -> int:
    command = [str(PYTHON), "-X", "utf8", str(Path(__file__).resolve()), *args]
    with subprocess.Popen(command) as child:
        try:
            return child.wait()
        except KeyboardInterrupt:
            # The same console interrupt reaches Uvicorn. Let it flush pending
            # approvals and stop Vite before the bootstrap interpreter exits.
            return child.wait()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check-only", action="store_true", help="Inspect dependencies and ports")
    mode.add_argument("--install-only", action="store_true", help="Prepare dependencies and exit")
    mode.add_argument("--smoke-test", action="store_true", help="Start both, test HTTP, shut down")
    parser.add_argument("--offline", action="store_true", help="Do not install anything")
    args = parser.parse_args()
    if sys.version_info < (3, 10):  # noqa: UP036 - the bootstrap can run on older Python.
        raise RuntimeError("Install Python 3.10 or higher.")
    install = not (args.offline or args.check_only)
    if not args.install_only:
        check_port(API)
        check_port(UI)
    if Path(sys.prefix).resolve() != VENV.resolve():
        if Path(sys.executable).absolute() == PYTHON.absolute():
            raise RuntimeError("Broken .venv. Recreate it with Python 3.10+.")
        if not PYTHON.is_file():
            if not install:
                raise RuntimeError("Missing .venv. Run with --install-only first.")
            subprocess.run([sys.executable, "-m", "venv", str(VENV)], check=True)
        return run_in_venv(*sys.argv[1:])
    node = node_binary()
    installed_python_deps = prepare(install, node)
    start = not (args.check_only or args.install_only)
    if start and installed_python_deps:
        # Newly installed .pth files (notably pywin32's) run at interpreter
        # startup. Re-enter once without permission to install anything else.
        return run_in_venv(*sys.argv[1:], "--offline")
    print("RepoPilot dependencies verified.", flush=True)
    if start:
        serve(node, args.smoke_test)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("RepoPilot stopped.")
    except (RuntimeError, OSError, subprocess.CalledProcessError, ValueError) as error:
        print(f"RepoPilot: {error}", file=sys.stderr)
        raise SystemExit(1) from None
