"""Rebuild messages, edits, test accounting and scores from receipts, without executing a patch."""

from __future__ import annotations

import json
import re
from datetime import datetime

from backend.harness_v4.edits import sha, translate
from backend.harness_v4.execution import production_files, valid_base, verdict
from backend.harness_v4.local import MODEL
from backend.harness_v4.protocol import ROUNDS, compose, evidence

from . import transfer, v4_lock
from .catalog import lookup
from .freeze import HERE, SEAL
from .generalization import SPLITS
from .v4_acceptance import extra_source
from .verify_patches import EXTRA


def completed(row: dict) -> bool:
    turns = row["turns"]
    return bool(turns) and (turns[-1]["passed"] or len(turns) == ROUNDS)


def _check_receipt(turn: dict, seen: set[str]) -> None:
    reply = turn["response"]
    choice = reply["choices"][0]
    usage = reply["usage"]
    if (
        reply["model"] != MODEL
        or len(reply["choices"]) != 1
        or choice["message"]["role"] != "assistant"
        or choice["message"]["content"] != turn["reply"]
        or choice["finish_reason"] not in ("stop", "length")
        or usage["prompt_tokens"] <= 0
        or not 0 <= usage["completion_tokens"] <= 2048
        or usage["total_tokens"] != usage["prompt_tokens"] + usage["completion_tokens"]
        or usage["total_tokens"] > 8192
        or turn["inference_ms"] <= 0
        or datetime.fromisoformat(turn["started_at"]) > datetime.fromisoformat(turn["finished_at"])
        or not reply["id"]
        or reply["id"] in seen
    ):
        raise ValueError("Invalid or duplicate completion receipt")
    seen.add(reply["id"])


def _check_turn(row: dict, step: int, seen: set[str]) -> dict:
    turns = row["turns"]
    turn = turns[step]
    _check_receipt(turn, seen)
    proposal = translate(turn["reply"], row["files"])
    recorded = turn["proposal"]
    # CPython's diagnostic wording may differ. Preserve the exact recorded feedback.
    if proposal["reason"] == recorded["reason"] == "syntax":
        proposal["detail"] = recorded["detail"]
    digest = proposal["sha256"]
    if recorded != proposal or turn["duplicate"] != (
        bool(digest) and any(t["proposal"]["sha256"] == digest for t in turns[:step])
    ):
        raise ValueError("Preflight or exact patch differs from the raw response")
    if (
        turn["review"] not in (("approved", "denied") if digest else ("blocked",))
        or (turn["applied"] and turn["review"] != "approved")
        or turn["compiled"] != (turn["test"] is not None)
        or (turn["compiled"] and not turn["applied"])
        or turn["rolled_back"] != (turn["applied"] and not turn["passed"])
        or (not turn["compiled"] and not (proposal["reason"] or turn["error"]))
        or (turn["compiled"] and turn["error"])
    ):
        raise ValueError("Inconsistent review, application or rollback")
    expected = {"fixed": [], "regressions": [], "passed": False}
    if test := turn["test"]:
        if test["timed_out"] != (test["returncode"] == 124):
            raise ValueError("Inconsistent timeout")
        expected = verdict(row["baseline"], test)
    if any(turn[key] != value for key, value in expected.items()):
        raise ValueError("Incorrect test or regression accounting")
    result = "passed" if turn["passed"] else "rolled_back" if turn["rolled_back"] else "blocked"
    reason = proposal["reason"]
    if not reason and not turn["passed"]:
        if not turn["compiled"]:
            reason = "review" if turn["review"] == "denied" else "application"
        elif turn["test"]["timed_out"]:
            reason = "timeout"
        elif turn["regressions"]:
            reason = "regression"
        else:
            reason = "pytest"
    return {
        "state": result,
        "reason": reason,
        "hash": digest,
        "cleaning": proposal["cleaning"],
        "edits": len(proposal["edits"]),
        "compiled": turn["compiled"],
        "applied": turn["applied"],
        "ready": bool(digest),
        "decoded": proposal["decoded"],
        "fixed": len(turn["fixed"]),
        "regressions": len(turn["regressions"]),
        "duplicate": turn["duplicate"],
        "elapsed": turn["inference_ms"],
        "usage": turn["response"]["usage"],
    }


def _additional(group: str, key: str, row: dict, sealed: dict) -> bool | None:
    last = row["turns"][-1]
    extra = row["extra"]
    if last["passed"] != (extra is not None):
        raise ValueError("Missing or unexpected independent acceptance")
    if extra is None:
        return None
    if last["proposal"]["sha256"] != extra["diff_sha256"]:
        raise ValueError("Acceptance belongs to another patch")
    if group == "quixbugs":
        if (
            extra["extra_sha256"] != sha(extra_source(key))
            or extra["passed_before"] is not False
            or not isinstance(extra["passed_after"], bool)
            or (extra["passed_after"] and extra["line_limit_after"])
        ):
            raise ValueError("Unexpected public acceptance evidence")
        return extra["passed_after"]
    text = (HERE / f"acceptance/test_{key}.py").read_text(encoding="utf-8")
    if (
        extra["case_id"] != key
        or sha(text) != extra["extra_sha256"]
        or sorted(extra["additional"]) != sorted(sealed["extra"])
        or sorted(extra["failed_before"]) != sorted(sealed["failed_before"])
        or not set(extra["failed_after"]) <= set(extra["additional"])
        or not all(name.startswith(EXTRA + "::") for name in extra["additional"])
        or extra["original_count"] != len(row["baseline"]["passed"] + row["baseline"]["failed"])
    ):
        raise ValueError("Supplementary assertions differ from the sealed baseline")
    return not extra["failed_after"]


def _metrics(rows: dict) -> dict:
    attempts = [a for r in rows.values() for a in r["attempts"]]
    return {
        "total": len(rows),
        "proposed": len(attempts),
        **{
            k: sum(a[k] for a in attempts)
            for k in ("decoded", "ready", "applied", "compiled", "duplicate")
        },
        "cleaned": sum(any(c != "reindent" for c in a["cleaning"]) for a in attempts),
        "pairs": sum(a["ready"] and a["edits"] == 2 for a in attempts),
        "tested": sum(any(a["compiled"] for a in r["attempts"]) for r in rows.values()),
        "first": sum(len(r["attempts"]) == 1 and r["passed"] for r in rows.values()),
        "solved": sum(r["passed"] for r in rows.values()),
        "accepted": sum(r["accepted"] is True for r in rows.values()),
        "regressions": sum(any(a["regressions"] for a in r["attempts"]) for r in rows.values()),
        "rollbacks": sum(a["state"] == "rolled_back" for a in attempts),
        "timeouts": sum(a["reason"] == "timeout" for a in attempts),
        "pytest": len(rows) + sum(a["compiled"] for a in attempts),
        "inference_ms": sum(a["elapsed"] for a in attempts),
        **{k: sum(a["usage"][k] for a in attempts) for k in ("prompt_tokens", "completion_tokens")},
    }


def audit(study: dict) -> dict:
    """Audit a 30+22 archive offline. No execution of generated or test code."""
    ident = study["identity"]
    if not re.fullmatch(r"[0-9a-f]{40}", ident.get("protocol_commit", "")) or (
        ident != {**v4_lock.identity(), "protocol_commit": ident["protocol_commit"]}
        or set(study["cohorts"]) != {"projects", "quixbugs"}
    ):
        raise ValueError("Unexpected experiment identity")
    registered = json.loads(SEAL.read_bytes())["baseline"]
    public = json.loads((HERE / "v4_inputs.json").read_bytes())
    if sha(study["quixbugs_license"]) != public["license_sha256"]:
        raise ValueError("The public license must accompany the data")
    references = json.loads(transfer.ARCHIVE.read_bytes())["arms"]["v3"]["runs"]
    seen: set[str] = set()
    result = {}
    batch, messages = [], []
    for group, ids, version in (
        ("projects", SPLITS["blind"], "3.11."),
        ("quixbugs", list(public["files"]), "3.12."),
    ):
        cohort = study["cohorts"][group]
        items = cohort["runs"]
        if list(items) != ids or not cohort["python"].startswith(version):
            raise ValueError("Wrong population, ordering or Python runtime")
        rows = {}
        for key, row in items.items():
            base, turns = row["baseline"], row["turns"]
            valid_base(base)
            if not completed(row) or len(turns) > ROUNDS or any(t["passed"] for t in turns[:-1]):
                raise ValueError("Missing attempts, extra attempts or retry after a pass")
            if group == "projects":
                case, root = lookup(key)
                if row["issue"] != case.issue or row["files"] != production_files(root):
                    raise ValueError("Wrong production context")
                sealed = registered[key]
                baseline = {
                    "passed": sorted(sealed["baseline_passed"]),
                    "failed": sorted(sealed["baseline_failed"]),
                    "skipped": [],
                }
            else:
                sealed = {}
                if (
                    sha(json.dumps(row["files"], sort_keys=True)) != public["files"][key]
                    or sha(row["issue"]) != references[key]["spec_sha256"]
                ):
                    raise ValueError("Wrong public context")
                baseline = references[key]["baseline"]
            if any(base[k] != baseline[k] for k in ("passed", "failed", "skipped")):
                raise ValueError("Wrong baseline")
            steps = []
            for index, turn in enumerate(turns):
                batch.append(evidence(row["issue"], row["files"], base, turns[:index]))
                messages.append(turn["request"])
                steps.append(_check_turn(row, index, seen))
            rows[key] = {
                "attempts": steps,
                "passed": turns[-1]["passed"],
                "accepted": _additional(group, key, row, sealed),
            }
        result[group] = {"metrics": _metrics(rows), "runs": rows}
    if compose(batch) != messages:
        raise ValueError("Cannot reproduce recorded prompts or response schemas")
    return result
