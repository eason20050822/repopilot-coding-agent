"""Launcher tests are offline and do not require Node, a prepared venv or fixed ports."""

import json
import multiprocessing
import socket
import sys
from pathlib import Path
from threading import Event, Thread
from unittest.mock import Mock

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
        launcher.prepare(True, "/tools/node")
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
    launcher.prepare(True, "/tools/node")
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
    launcher.prepare(True, "/tools/node")
    pip, npm = commands.call_args_list
    assert pip.args[0][1:] == ["-m", "pip", "install", "-r", "requirements.txt"]
    assert npm.args[0][1] == "ci" and npm.kwargs["cwd"] == launcher.FRONT


@pytest.mark.parametrize("flag", ["--check-only", "--install-only"])
def test_check_and_install_never_start_servers(monkeypatch, flag):
    monkeypatch.setattr(sys, "argv", ["start_local.py", flag])
    monkeypatch.setattr(launcher, "VENV", Path(sys.prefix))
    monkeypatch.setattr(launcher, "node_binary", lambda: "/tools/node")
    prepare, check, serve = Mock(), Mock(), Mock()
    monkeypatch.setattr(launcher, "prepare", prepare)
    monkeypatch.setattr(launcher, "serve", serve)
    monkeypatch.setattr(launcher, "check_port", check)
    assert launcher.main() == 0
    prepare.assert_called_once_with(flag == "--install-only", "/tools/node")
    assert check.call_count == (2 if flag == "--check-only" else 0)
    serve.assert_not_called()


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
