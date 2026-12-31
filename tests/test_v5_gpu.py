"""No actual GPU, model, global lock, or network required."""

from contextlib import contextmanager

import pytest

from backend.config import PROJECT
from backend.harness_v5 import gpu


def test_contention_exact_poll_interval_and_release_even_on_error(tmp_path, monkeypatch):
    lock = tmp_path / "synthetic.lock"
    waits = []
    lock.write_text("another owner", encoding="ascii")

    def tick(seconds):
        waits.append(seconds)
        assert lock.read_text() == "another owner"
        if len(waits) == 2:
            lock.unlink()

    monkeypatch.setattr(gpu.time, "sleep", tick)
    with pytest.raises(RuntimeError, match="interrupt"):
        with gpu.lease(lock) as record:
            assert lock.exists()
            assert record["polls"] == 2 and "released" not in record
            raise RuntimeError("interrupt")
    assert not lock.exists() and waits == [15, 15]
    assert record["released"] >= record["acquired"]
    assert gpu.LOCK == PROJECT.parent / ".gpu_infer.lock"


def test_startup_failure_or_failed_byte_lock_cleans_own_marker(tmp_path, monkeypatch):
    lock = tmp_path / "test.lock"

    def fail(fd):
        raise OSError("occupied")

    monkeypatch.setattr(gpu, "_lock", fail)
    with pytest.raises(OSError, match="occupied"):
        with gpu.lease(lock):
            pytest.fail("must not proceed without a byte lock")
    assert not lock.exists()


def test_launch_order_and_early_failure(tmp_path, monkeypatch):
    lock = tmp_path / "model.lock"
    real_lease = gpu.lease
    monkeypatch.setattr(gpu, "lease", lambda: real_lease(lock))
    state = []

    @contextmanager
    def launch(exe, weights, log):
        assert lock.exists() and exe.name == "llama-server.exe" and weights.suffix == ".gguf"
        state.append("started")
        try:
            yield "private"
        finally:
            assert lock.exists()
            state.append("stopped")

    monkeypatch.setattr(gpu, "launch", launch)
    with gpu.server(tmp_path, tmp_path / "log") as (client, record):
        assert client == "private" and lock.is_file()
    assert not lock.exists()
    assert record["acquired"] <= record["ready"] <= record["stopped"] <= record["released"]
    with pytest.raises(KeyboardInterrupt):
        with gpu.server(tmp_path, tmp_path / "log"):
            raise KeyboardInterrupt
    assert state == ["started", "stopped"] * 2 and not lock.exists()


def test_cannot_unlink_another_lease(tmp_path, monkeypatch):
    lock = tmp_path / "test.lock"
    close = gpu.os.close

    def replace(fd):
        close(fd)
        lock.unlink()
        lock.write_text("new owner")

    with monkeypatch.context() as m:
        m.setattr(gpu.os, "close", replace)
        with pytest.raises(RuntimeError, match="ownership"):
            with gpu.lease(lock):
                assert lock.exists()
    assert lock.read_text() == "new owner"


def test_token_count_uses_model_and_no_template():
    class Fake:
        def post(self, route, json):
            assert route == "/tokenize"
            assert json == {"content": "x", "add_special": False, "parse_special": False}
            return self

        def raise_for_status(self):
            return self

        def json(self):
            return {"tokens": [75]}

    assert gpu.tokenize(Fake(), "x") == [75]
