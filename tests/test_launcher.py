"""Launcher tests are offline and do not require Node, a prepared venv or fixed ports."""

import json
import socket
import sys
from pathlib import Path
from threading import Event
from unittest.mock import Mock

import pytest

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


def test_installed_packages_match_lockfile(tmp_path, monkeypatch):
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
    package = tmp_path / "node_modules/vite/package.json"
    assert not launcher.frontend_ready()
    package.write_text('{"version": "8.0.0"}')
    assert not launcher.frontend_ready()
    package.write_text('{"version": "8.1.0"}')
    assert launcher.frontend_ready()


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
    monkeypatch.setattr(launcher, "frontend_ready", lambda: True)
    runner = Mock()
    monkeypatch.setattr(launcher.subprocess, "run", runner)
    launcher.prepare(True)
    runner.assert_not_called()


def test_offline_missing_deps_never_invokes_pip_or_npm(monkeypatch):
    monkeypatch.setattr(launcher, "python_ready", lambda: False)
    monkeypatch.setattr(launcher, "frontend_ready", lambda: False)
    runner = Mock()
    monkeypatch.setattr(launcher.subprocess, "run", runner)
    with pytest.raises(RuntimeError, match="Python dependencies"):
        launcher.prepare(False)
    monkeypatch.setattr(launcher, "python_ready", lambda: True)
    with pytest.raises(RuntimeError, match="frontend dependencies"):
        launcher.prepare(False)
    runner.assert_not_called()


def test_checkout_with_no_environment_prepares_dependencies(monkeypatch):
    commands = Mock()
    monkeypatch.setattr(launcher.subprocess, "run", commands)
    monkeypatch.setattr(launcher.shutil, "which", lambda binary: binary)
    monkeypatch.setattr(launcher, "python_ready", Mock(side_effect=[False, True]))
    monkeypatch.setattr(launcher, "frontend_ready", Mock(side_effect=[False, True]))
    launcher.prepare(True)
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
    prepare.assert_called_once_with(flag == "--install-only")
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
