"""A miniature synthetic study through the real sandbox. No benchmark input or server."""

from __future__ import annotations

import json
from contextlib import contextmanager
from copy import deepcopy
from uuid import uuid4

import pytest

from backend.benchmark import v5_lock
from backend.benchmark import v5_study as study
from backend.benchmark import v5_verify as verify
from backend.harness_v4.edits import sha
from backend.harness_v4.local import MODEL, stamp
from backend.sandbox import Workspace


@contextmanager
def project(group, source, name):
    with Workspace(source) as ws:
        yield "Return the input magnitude.", ws


@contextmanager
def server(runtime, log):
    record = {"acquired": stamp(), "ready": stamp(), "wait_ms": 0, "polls": 0, "poll_seconds": 15}
    yield None, record
    record.update(stopped=stamp(), released=stamp())


def completion(client, body):
    schema = body["response_format"]["json_schema"]["name"]
    edit = (
        {"start": 2, "end": 2, "new_lines": ["if x < 0:"]}
        if schema == "line_edits_v4"
        else {"site": "magnitude.if", "code": "x < 0"}
    )
    text = json.dumps({"change": "Use the negative branch for negative values.", "edits": [edit]})
    return {
        "started_at": stamp(),
        "inference_ms": 12,
        "request": body,
        "response": {
            "id": uuid4().hex,
            "model": MODEL,
            "choices": [
                {"message": {"role": "assistant", "content": text}, "finish_reason": "stop"}
            ],
            "usage": {"prompt_tokens": 75, "completion_tokens": 40, "total_tokens": 115},
        },
    }


@pytest.fixture(scope="module")
def experiment(tmp_path_factory):
    root = tmp_path_factory.mktemp("simulation")
    source = root / "src"
    source.mkdir()
    (source / "metrics.py").write_text(
        "def magnitude(x):\n    if x == 0:\n        return -x\n    return x\n"
    )
    (source / "test_metrics.py").write_text(
        "from metrics import magnitude\ndef test_pos(): assert magnitude(2)==2\n"
        "def test_neg(): assert magnitude(-6)==6\n"
    )
    identity = {"protocol_commit": "b" * 40, "name": "synthetic"}
    groups = {"projects": ["private_key_a"], "quixbugs": ["private_key_b"]}
    with pytest.MonkeyPatch.context() as m:
        m.setattr(study, "project", project)
        m.setattr(study.gpu, "server", server)
        m.setattr(study.gpu, "tokenize", lambda c, s: [17, 22])
        m.setattr(study, "completion", completion)
        for group, names in groups.items():
            folder = root / group
            wave = folder / "wave-1"
            wave.mkdir(parents=True)
            study.save(
                folder / "batch.json", {"identity": identity, "python": "sample", "group": group}
            )
            study.prepare(group, source, folder, names, 1)
            rows = {n: study._load(folder / f"{n}.json") for n in names}
            queue = study.active(group, rows, 1)
            study.infer(wave, rows, queue, root)
            assert len(list(wave.glob("*.patch"))) == len(queue)
            reviews = {sha(p.read_text(encoding="utf8")): "approved" for p in wave.glob("*.patch")}
            study.save(wave / "decisions.json", reviews)
            study.evaluate(group, source, wave, rows, queue, 1)
            assert not study.active(group, rows, 2)
        cohorts = study._cohorts(root, groups, identity)
        for group in groups:
            study.measure(group, source, root / group, cohorts, 1)
        cohorts = study._cohorts(root, groups, identity)
        for cohort in cohorts.values():
            for row in cohort["runs"].values():
                for att in row["arms"].values():
                    att.update(
                        accept_started_at=stamp(),
                        extra={"synthetic": True},
                        accept_finished_at=stamp(),
                    )
        return {
            "identity": identity,
            "quixbugs_license": "synthetic",
            "cohorts": cohorts,
            "published_at": stamp(),
        }


@pytest.fixture
def sample(experiment, monkeypatch):
    monkeypatch.setattr(v5_lock, "identity", lambda: {"name": "synthetic"})
    monkeypatch.setattr(
        verify,
        "read",
        lambda path: experiment if path == verify.v4_lock.OUTPUT else {"baseline": {}},
    )
    monkeypatch.setattr(
        verify.v4_verify, "_additional", lambda group, key, view, seal: view["extra"]["synthetic"]
    )
    return deepcopy(experiment)


def first(data):
    project = next(iter(data["cohorts"]["projects"]["runs"].values()))
    variant = project["arms"]["trace"]
    return project, variant, variant["turns"][0]


def test_synthetic_paired_receipts(sample):
    results = verify.audit(sample)
    assert results["projects"]["trace"]["private_key_a"] == {
        "compiled": 1,
        "passed": True,
        "losses": 0,
        "accepted": True,
    }
    row, variant, turn = first(sample)
    assert turn["board"][0]["fixed"] == 1 and variant["shadow"][0]["passed"]
    assert row["focus"]["first_divergence_line"] is None
    assert "private_key" not in str(turn["request"])
    for cohort in sample["cohorts"].values():
        for project in cohort["runs"].values():
            for arm in project["arms"]:
                verify._turn(project, arm, 0, set(), exact=True)


@pytest.mark.parametrize(
    "kind",
    [
        "anchor",
        "card",
        "usage",
        "shadow",
        "probe",
        "board",
        "timing",
        "lease",
        "order",
        "charge",
        "prompt",
        "verdict",
        "unpaid",
        "duplicate",
        "focus",
        "cost",
        "digest",
        "seal",
    ],
)
def test_post_hoc_manipulation_is_detected(sample, kind):
    row, variant, turn = first(sample)
    if kind == "anchor":
        turn["proposal"]["edits"][0]["signature"] = "forged"
    elif kind == "card":
        row["card"]["text"] += "modified"
    elif kind == "usage":
        turn["response"]["usage"]["total_tokens"] += 1
    elif kind == "shadow":
        variant["shadow"][0]["regressions"] = ["forged"]
    elif kind == "probe":
        turn["probe"]["plan"]["old"] = []
    elif kind == "board":
        turn["board"][0]["nodes"] += 1
    elif kind == "timing":
        variant["accept_started_at"] = "2019-01-01T00:00:00+00:00"
    elif kind == "lease":
        next(iter(sample["cohorts"]["projects"]["sessions"].values()))["poll_seconds"] = 1
    elif kind == "order":
        next(iter(sample["cohorts"]["projects"]["sessions"].values()))["slots"].reverse()
    elif kind == "charge":
        turn["reservation"]["request_sha256"] = "incorrect"
    elif kind == "prompt":
        turn["request"]["messages"][0]["content"] += "unregistered hints"
        turn["reservation"]["request_sha256"] = sha(json.dumps(turn["request"], sort_keys=True))
    elif kind == "verdict":
        turn["fixed"] = []
    elif kind == "unpaid":
        turn["compiled"] = False
    elif kind == "duplicate":
        turn["duplicate"] = True
    elif kind == "focus":
        row["focus"]["first_divergence_line"] = 999
        row["prepared_sha256"] = study._digest(row)
    elif kind == "cost":
        turn["proposal"]["cost"] += 1
    elif kind == "seal":
        sample["identity"]["name"] = "changed"
    elif kind == "digest":
        turn["turn_sha256"] = "0" * 64
    if kind != "digest":
        # Most checks must work even after the manipulable local hash is recomputed.
        turn["turn_sha256"] = sha(
            json.dumps({k: v for k, v in turn.items() if k != "turn_sha256"}, sort_keys=True)
        )
    with pytest.raises(ValueError):
        verify.audit(sample)
