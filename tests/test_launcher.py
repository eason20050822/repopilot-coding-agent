"""Launcher tests are offline and do not require Node, a prepared venv or fixed ports."""

import json
import multiprocessing
import os
import shutil
import socket
import sys
from pathlib import Path
from threading import Event, Thread
from unittest.mock import MagicMock, Mock

import httpx
import pytest

from backend.history import History
from scripts import start_local as launcher


def test_occupied_port_fails_without_disturbing_another_service():
    with socket.socket() as owner:
        owner.bind((launcher.HOST, 0))
        owner.listen()
        port = owner.getsockname()[1]
        with pytest.raises(RuntimeError, match=f"{port} is in use"):
            launcher.check_port(port)
        assert owner.getsockname()[1] == port
    launcher.check_port(port)


@pytest.mark.parametrize(
    "node, supported", [("v22.11.9", False), ("v22.12.0", True), ("v24.0.0", True)]
)
def test_node_version(monkeypatch, node, supported):
    monkeypatch.setattr(launcher.shutil, "which", lambda name: "/tools/node")
    monkeypatch.setattr(launcher.subprocess, "check_output", Mock(return_value=node))
    if supported:
        assert launcher.node_binary() == "/tools/node"
    else:
        with pytest.raises(RuntimeError, match="22.12"):
            launcher.node_binary()


@pytest.fixture
def frontend_package(tmp_path, monkeypatch):
    monkeypatch.setattr(launcher, "FRONT", tmp_path)
    entry = tmp_path / "node_modules/vite/bin/vite.js"
    entry.parent.mkdir(parents=True)
    entry.touch()
    monkeypatch.setattr(launcher, "VITE", entry)
    packages = {
        "": {"devDependencies": {"vite": "^8"}},
        "node_modules/vite": {"version": "8.1.0"},
    }
    (tmp_path / "package-lock.json").write_text(json.dumps({"packages": packages}))
    return tmp_path / "node_modules/vite/package.json"


def test_installed_packages_match_lockfile(frontend_package, monkeypatch):
    probe = Mock(return_value=Mock(returncode=0))
    monkeypatch.setattr(launcher.subprocess, "run", probe)
    assert not launcher.frontend_ready("/tools/node")
    frontend_package.write_text('{"version": "8.0.0"}')
    assert not launcher.frontend_ready("/tools/node")
    probe.assert_not_called()
    frontend_package.write_text('{"version": "8.1.0"}')
    assert launcher.frontend_ready("/tools/node")
    probe.assert_called_once()


def test_offline_detects_unloadable_bindings_with_matching_versions(frontend_package, monkeypatch):
    frontend_package.write_text('{"version": "8.1.0"}')
    monkeypatch.setattr(launcher, "python_ready", lambda: True)
    probe = Mock(return_value=Mock(returncode=1, stderr=b"Cannot find native binding"))
    monkeypatch.setattr(launcher.subprocess, "run", probe)
    with pytest.raises(RuntimeError, match="native bindings"):
        launcher.prepare(False, "/tools/node")
    probe.assert_called_once()
    args = probe.call_args.args[0]
    assert args[:3] == ["/tools/node", "--input-type=module", "--eval"]
    assert "import 'vite'" in args[3] and "import 'lightningcss'" in args[3]
    assert probe.call_args.kwargs["cwd"] == launcher.FRONT


@pytest.mark.parametrize("repaired", [True, False])
def test_install_rechecks_native_bindings(frontend_package, monkeypatch, repaired):
    frontend_package.write_text('{"version": "8.1.0"}')
    monkeypatch.setattr(launcher, "python_ready", lambda: True)
    monkeypatch.setattr(launcher.shutil, "which", lambda name: "/tools/npm")
    commands = Mock(side_effect=[Mock(returncode=1), None, Mock(returncode=0 if repaired else 1)])
    monkeypatch.setattr(launcher.subprocess, "run", commands)
    if repaired:
        assert launcher.prepare(True, "/tools/node") is False
    else:
        with pytest.raises(RuntimeError, match="native bindings"):
            launcher.prepare(True, "/tools/node")
    probe, install, recheck = commands.call_args_list
    assert probe == recheck
    assert install.args[0][:2] == ["/tools/npm", "ci"]
    assert "--include=optional" in install.args[0]


def test_python_versions_and_missing_requirement(tmp_path, monkeypatch):
    monkeypatch.setattr(launcher, "ROOT", tmp_path)
    requirements = tmp_path / "requirements.txt"
    requirements.write_text("# comment\n\npytest>=8.0\n")
    assert launcher.python_ready()
    requirements.write_text("pytest<1\n")
    assert not launcher.python_ready()
    requirements.write_text('pytest<1 ; python_version < "3.0"\n')
    assert launcher.python_ready()
    requirements.write_text("repopilot-never-installed-placeholder\n")
    assert not launcher.python_ready()


def test_existing_installation_is_never_reinstalled(monkeypatch):
    monkeypatch.setattr(launcher, "python_ready", lambda: True)
    ready = Mock(return_value=True)
    monkeypatch.setattr(launcher, "frontend_ready", ready)
    runner = Mock()
    monkeypatch.setattr(launcher.subprocess, "run", runner)
    assert launcher.prepare(True, "/tools/node") is False
    ready.assert_called_once_with("/tools/node")
    runner.assert_not_called()


def test_offline_missing_deps_never_invokes_pip_or_npm(monkeypatch):
    monkeypatch.setattr(launcher, "python_ready", lambda: False)
    monkeypatch.setattr(launcher, "frontend_ready", lambda node: False)
    runner = Mock()
    monkeypatch.setattr(launcher.subprocess, "run", runner)
    with pytest.raises(RuntimeError, match="Python dependencies"):
        launcher.prepare(False, "/tools/node")
    monkeypatch.setattr(launcher, "python_ready", lambda: True)
    with pytest.raises(RuntimeError, match="frontend dependencies"):
        launcher.prepare(False, "/tools/node")
    runner.assert_not_called()


def test_checkout_with_no_environment_prepares_dependencies(monkeypatch):
    commands = Mock()
    monkeypatch.setattr(launcher.subprocess, "run", commands)
    monkeypatch.setattr(launcher.shutil, "which", lambda binary: binary)
    monkeypatch.setattr(launcher, "python_ready", Mock(side_effect=[False, True]))
    monkeypatch.setattr(launcher, "frontend_ready", Mock(side_effect=[False, True]))
    assert launcher.prepare(True, "/tools/node") is True
    pip, npm = commands.call_args_list
    assert pip.args[0][1:] == ["-m", "pip", "install", "-r", "requirements.txt"]
    assert npm.args[0][1] == "ci" and npm.kwargs["cwd"] == launcher.FRONT


@pytest.mark.parametrize("flags", [[], ["--smoke-test"]])
def test_pip_install_restarts_once_offline_before_importing_backend(monkeypatch, flags):
    monkeypatch.setattr(sys, "argv", ["start_local.py", *flags])
    monkeypatch.setattr(launcher, "VENV", Path(sys.prefix))
    monkeypatch.setattr(launcher, "check_port", Mock())
    monkeypatch.setattr(launcher, "node_binary", lambda: "/tools/node")
    monkeypatch.setattr(launcher, "python_ready", Mock(side_effect=[False, True, True]))
    monkeypatch.setattr(launcher, "frontend_ready", lambda node: True)
    pip, spawn, serve = Mock(), MagicMock(), Mock()
    monkeypatch.setattr(launcher.subprocess, "run", pip)
    monkeypatch.setattr(launcher.subprocess, "Popen", spawn)
    monkeypatch.setattr(launcher, "serve", serve)
    spawn.return_value.__enter__.return_value.wait.return_value = 7
    assert launcher.main() == 7
    serve.assert_not_called()
    command = spawn.call_args.args[0]
    assert command == [
        str(launcher.PYTHON),
        "-X",
        "utf8",
        str(Path(launcher.__file__).resolve()),
        *flags,
        "--offline",
    ]
    # Exercise the exact argv that the fresh interpreter receives.
    monkeypatch.setattr(sys, "argv", command[3:])
    assert launcher.main() == 0
    serve.assert_called_once_with("/tools/node", "--smoke-test" in flags)
    spawn.assert_called_once()
    pip.assert_called_once()


def test_bootstrap_waits_for_child_cleanup_on_console_interrupt(monkeypatch):
    spawn = MagicMock()
    child = spawn.return_value.__enter__.return_value
    child.wait.side_effect = [KeyboardInterrupt, 0]
    monkeypatch.setattr(launcher.subprocess, "Popen", spawn)
    assert launcher.run_in_venv("--offline") == 0
    assert child.wait.call_count == 2
    child.kill.assert_not_called()


@pytest.mark.parametrize("flag", ["--check-only", "--install-only"])
def test_check_and_install_never_start_servers(monkeypatch, flag):
    monkeypatch.setattr(sys, "argv", ["start_local.py", flag])
    monkeypatch.setattr(launcher, "VENV", Path(sys.prefix))
    monkeypatch.setattr(launcher, "node_binary", lambda: "/tools/node")
    prepare = Mock(return_value=flag == "--install-only")
    check, serve, restart = Mock(), Mock(), Mock()
    monkeypatch.setattr(launcher, "prepare", prepare)
    monkeypatch.setattr(launcher, "serve", serve)
    monkeypatch.setattr(launcher, "run_in_venv", restart)
    monkeypatch.setattr(launcher, "check_port", check)
    assert launcher.main() == 0
    prepare.assert_called_once_with(flag == "--install-only", "/tools/node")
    assert check.call_count == (2 if flag == "--check-only" else 0)
    serve.assert_not_called()
    restart.assert_not_called()


def test_failed_vite_and_wrong_server_are_detected(monkeypatch):
    failed = Mock(returncode=3)
    failed.poll.return_value = 3
    with pytest.raises(RuntimeError, match="Vite exited"):
        launcher.wait_ready(failed, Event())
    monkeypatch.setattr(launcher, "fetch", lambda port, path: b"{}")
    running = Mock()
    running.poll.return_value = None
    with pytest.raises(RuntimeError, match="Unexpected response"):
        launcher.wait_ready(running, Event())


@pytest.mark.parametrize(
    ("client", "entry", "ready"),
    [
        (b"<!doctype html>", b"createRoot(app)", False),
        (b"export function createHotContext() {}", b"createRoot(el).render(<App />)", False),
        (b"export function createHotContext() {}", b"createRoot(el).render(jsx(App, {}))", True),
    ],
)
def test_launcher_verifies_vite_modules_not_just_success_status(monkeypatch, client, entry, ready):
    responses = {
        (launcher.API, "/api/health"): b'{"version": "test"}',
        (launcher.UI, "/"): b'<div id="root"></div>',
        (launcher.UI, "/@vite/client"): client,
        (launcher.UI, "/src/main.tsx"): entry,
    }
    monkeypatch.setattr(launcher, "fetch", lambda port, path: responses[port, path])
    running = Mock()
    running.poll.return_value = None
    if ready:
        assert launcher.wait_ready(running, Event())
    else:
        with pytest.raises(RuntimeError, match="transformed application"):
            launcher.wait_ready(running, Event())


def test_frontend_without_delimiters_starts_directly(tmp_path, monkeypatch):
    front = tmp_path / "项目 1" / "frontend"
    monkeypatch.setattr(launcher, "FRONT", front)
    monkeypatch.setattr(launcher, "VITE", front / "bin/vite.js")
    monkeypatch.delenv("REPOPILOT_VITE_ALIAS", raising=False)
    spawn = Mock()
    monkeypatch.setattr(launcher.subprocess, "Popen", spawn)
    with launcher.dev_frontend("node") as root:
        assert root == front
        launcher.start_vite("node", root)
    (args,), options = spawn.call_args
    assert args[:3] == ["node", str(front / "bin/vite.js"), str(front)]
    assert options["cwd"] == front
    assert "REPOPILOT_VITE_ALIAS" not in options["env"]


@pytest.mark.skipif(
    os.name == "nt" and not shutil.which("node"), reason="Windows junction uses Node"
)
def test_hash_in_project_path_uses_temporary_link_and_keeps_source(tmp_path, monkeypatch):
    project = tmp_path / "项目 #1"
    front = project / "frontend"
    front.mkdir(parents=True)
    entry = front / "index.html"
    entry.write_bytes(b"original content")
    node = shutil.which("node") or "node"
    monkeypatch.setattr(launcher, "ROOT", project)
    monkeypatch.setattr(launcher, "FRONT", front)
    monkeypatch.setattr(launcher, "VITE", front / "bin/vite.js")
    with pytest.raises(RuntimeError, match="startup interrupted"):
        with launcher.dev_frontend(node) as safe:
            assert "#" not in str(safe)
            assert safe.samefile(front) and (safe / "index.html").samefile(entry)
            spawn = Mock()
            monkeypatch.setattr(launcher.subprocess, "Popen", spawn)
            launcher.start_vite(node, safe)
            (args,), options = spawn.call_args
            assert options["cwd"] == safe and options["env"]["REPOPILOT_VITE_ALIAS"] == "1"
            assert "--preserve-symlinks" in args and "--preserve-symlinks-main" in args
            assert str(safe / "bin/vite.js") in args
            raise RuntimeError("startup interrupted")
    assert not os.path.lexists(safe.parent.parent)
    assert entry.read_bytes() == b"original content"


def _run_local_api(listener, database, stop):
    from backend.api import create_app
    from backend.config import Settings

    server = launcher.api_server(create_app(Settings(database=database)))

    def request_shutdown():
        stop.wait()
        server.should_exit = True

    Thread(target=request_shutdown, daemon=True).start()
    server.run(sockets=[listener])


def test_launcher_shutdown_with_pending_approval_and_open_sse(tmp_path):
    database = tmp_path / "待审批任务.sqlite3"
    ctx = multiprocessing.get_context("spawn")
    stop = ctx.Event()
    # Pass a listening socket to the child so the random port is never up for grabs.
    with socket.socket() as listener:
        listener.bind((launcher.HOST, 0))
        listener.listen()
        url = f"http://{launcher.HOST}:{listener.getsockname()[1]}"
        worker = ctx.Process(target=_run_local_api, args=(listener, database, stop))
        worker.start()
    try:
        with httpx.Client(base_url=url, trust_env=False, timeout=30) as client:
            payload = {"case_id": "001", "hitl": True, "runner": "python"}
            uid = client.post("/api/runs", json=payload).raise_for_status().json()["id"]
            with client.stream("GET", f"/api/runs/{uid}/events") as stream:
                stream.raise_for_status()
                # Releasing the iterator on break would close the underlying HTTP connection.
                lines = stream.iter_lines()
                for line in lines:
                    if line.startswith("data: ") and json.loads(line[6:]).get("kind") == "approval":
                        break
                else:
                    pytest.fail("The stream ended before approval")
                # Keep the stream open until the whole process, including its workers, exits.
                stop.set()
                worker.join(timeout=10)
                assert worker.exitcode == 0
                assert "event: done" in list(lines)
    finally:
        if worker.is_alive():
            worker.kill()
            worker.join(timeout=5)
        worker.close()
    row = History(database).get(uid)
    assert row["status"] == "cancelled"
    assert row["patches"][0]["decision"] == "cancelled"
    assert row["patches"][0]["outcome"] == "not_applied"
