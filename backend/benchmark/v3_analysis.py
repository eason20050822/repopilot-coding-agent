"""Derive paired results from per-case decisions, independent of test execution."""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from math import comb, sqrt
from statistics import fmean

from backend.config import PROJECT
from backend.graph.types import STRATEGIES

from .freeze import HERE, verify_suite
from .generalization import PRIMARY, PUBLIC, SPLITS, VERSIONS, split_metrics
from .run_swe_eval import fingerprint
from .verify_patches import digest

STORE = PROJECT / PRIMARY
WEB = PROJECT / PUBLIC
FULL = STRATEGIES[-1]
SIZES = {"foundation": "首批", "extension": "旧新增", "blind": "冻结后盲测"}
CATEGORIES = {
    "boundary": "算法边界",
    "state": "跨文件状态",
    "async": "并发缓存",
    "parsing": "解析与类型",
    "regression": "回归保护",
}
VARIANTS = {
    "v2/neutral": "v2 · 无业务提示",
    "v2/renamed": "v2 · 无提示并改名",
    "v3/neutral": "v3 · 无业务提示",
    "v3/renamed": "v3 · 无提示并改名",
    "v3/plain": "v3 · 中文不含入口",
    "v3/named": "v3 · 中文含入口",
}


def wilson(k: int, n: int) -> list[float]:
    if not (0 <= k <= n and n):
        raise ValueError("Invalid binomial denominator")
    z = 1.959963984540054
    p = k / n
    mid = p + z**2 / (2 * n)
    gap = z * sqrt(p * (1 - p) / n + z**2 / (4 * n**2))
    return [round(100 * v / (1 + z**2 / n), 2) for v in (mid - gap, mid + gap)]


def paired(result: dict, ids: list[str]) -> dict:
    outcomes = {
        (False, True): "gained",
        (True, False): "lost",
        (True, True): "both",
        (False, False): "neither",
    }
    rows = {label: [] for label in outcomes.values()}
    for i in ids:
        a, b = (result["versions"][v]["runs"][i][FULL]["status"] == "passed" for v in ("v2", "v3"))
        rows[outcomes[a, b]].append(i)
    wins, losses = len(rows["gained"]), len(rows["lost"])
    n = wins + losses
    # Conditional exact two-sided sign test (unadjusted exploratory statistic).
    tail = sum(comb(n, k) for k in range(min(wins, losses) + 1)) / 2**n
    return {**rows, "delta": round((wins - losses) * 100 / len(ids), 2), "p": min(1, 2 * tail)}


def family_summary(result: dict) -> tuple[dict, dict]:
    groups = json.loads((HERE / "blind_families.json").read_bytes())
    if sorted(sum(groups.values(), [])) != SPLITS["blind"] or any(not g for g in groups.values()):
        raise ValueError("Mechanism groups must form an exact partition")
    rows = {}
    for title, ids in groups.items():
        rows[title] = {
            "ids": ids,
            **{
                v: sum(result["versions"][v]["runs"][i][FULL]["status"] == "passed" for i in ids)
                for v in VERSIONS
            },
        }
    rates = {
        v: round(100 * fmean(row[v] / len(row["ids"]) for row in rows.values()), 2)
        for v in VERSIONS
    }
    return rows, rates


def classify(report: dict, location: dict, target: str) -> str:
    if report["status"] == "passed":
        return "通过"
    if not report["attempts"]:
        return "未生成补丁"
    if location["edited"]:
        return "改到参考函数仍失败"
    if any(target in row for row in location["rankings"]):
        return "检索命中但只改其他位置"
    return "未检索到参考函数"


def breakdown(result: dict, locations: dict, version: str, ids: list[str]) -> dict:
    labels = locations["labels"]
    records = locations["versions"][version]
    runs = result["versions"][version]["runs"]
    rows = {i: classify(runs[i][FULL], records[i], labels[i]["target"]) for i in ids}
    first = [
        records[i]["rankings"][0].index(labels[i]["target"]) + 1
        if labels[i]["target"] in records[i]["rankings"][0]
        else 0
        for i in ids
    ]
    return {
        "top1": first.count(1),
        "top3": sum(bool(rank) for rank in first),
        "any": sum(any(labels[i]["target"] in seq for seq in records[i]["rankings"]) for i in ids),
        "edited": sum(records[i]["edited"] for i in ids),
        "stages": rows,
        "counts": dict(Counter(rows.values())),
    }


def accepted(result: dict, audit: dict) -> dict:
    outcome = {v: {} for v in VERSIONS}
    expected = {
        (i, v + "/" + s): digest(report["diff"])
        for v, data in result["versions"].items()
        for i, row in data["runs"].items()
        for s, report in row.items()
        if report["status"] == "passed"
    }
    covered = set()
    for row in audit["details"]:
        i = row["case_id"]
        path = HERE / "acceptance" / f"test_{i}.py"
        if row["extra_sha256"] != digest(path.read_text(encoding="utf-8")):
            raise RuntimeError(f"{i} stale acceptance tests")
        for key in row["runs"]:
            if (i, key) in covered or expected[i, key] != row["diff_sha256"]:
                raise RuntimeError("Duplicate or mismatched acceptance patch")
            covered.add((i, key))
            v, strategy = key.split("/")
            if strategy == FULL:
                outcome[v][i] = {
                    "tests": len(row["additional"]),
                    "before": len(row["failed_before"]),
                    "failed": len(row["failed_after"]),
                }
    if covered != expected.keys():
        raise RuntimeError("Not all winning patches received an independent check")
    return outcome


def assemble() -> tuple[dict, dict, dict]:
    result = json.loads((STORE / "v3.json").read_bytes())
    locations = json.loads((WEB / "localization.json").read_bytes())
    controls, audit, variants = (
        json.loads((STORE / (name + ".json")).read_bytes())["experiment"]
        for name in ("controls", "acceptance", "robustness")
    )
    frozen = {**verify_suite(), "source_sha256": fingerprint(extended=True)}
    if any(obj[k] != val for obj in (result, controls, audit) for k, val in frozen.items()):
        raise RuntimeError("Mismatched solver, inputs, controls or acceptance")
    if (
        variants["source_sha256"] != fingerprint()
        or locations["source_sha256"] != frozen["source_sha256"]
        or result["split_metrics"] != split_metrics(result)
        or json.loads((WEB / "results.json").read_bytes()) != result
    ):
        raise RuntimeError("Mismatched public study data")
    reviews = {}
    for split in ("extension", "blind"):
        notes = json.loads((HERE / f"{split}_review.json").read_bytes())
        if sorted(notes) != SPLITS[split] or any(
            set(row) != {"invariant", "v2", "v3", "check"} or not all(row.values())
            for row in notes.values()
        ):
            raise ValueError(f"{split} missing per-case analysis")
        reviews.update(notes)
    families, rates = family_summary(result)
    blind = SPLITS["blind"]
    probes = []
    for key, title in VARIANTS.items():
        row = variants["arms"][key]["metrics"]
        probes.append(
            {
                "title": title,
                "first": row["solved_first"],
                "solved": row["solved"],
                "regressions": row["regressions"],
            }
        )
    data = {
        **frozen,
        "generated_at": result["generated_at"],
        "reviews": reviews,
        "accepted": accepted(result, audit),
        "acceptance_groups": audit["groups"],
        "controls": [
            {
                "title": arm["title"],
                **{k: arm["metrics"][k]["solved"] for k in SIZES},
                "regressions": arm["metrics"]["blind"]["regressions"],
                "proposed": arm["metrics"]["blind"]["proposed"],
                "lost": [
                    i
                    for i, row in arm["runs"].items()
                    if row["status"] != "passed"
                    and controls["arms"]["reference"]["runs"][i]["status"] == "passed"
                ],
                "gained": [
                    i
                    for i, row in arm["runs"].items()
                    if row["status"] == "passed"
                    and controls["arms"]["reference"]["runs"][i]["status"] != "passed"
                ],
            }
            for arm in controls["arms"].values()
        ],
        "variants": probes,
        "intervals": {
            v: wilson(result["split_metrics"]["blind"][v][FULL]["solved"], len(blind))
            for v in VERSIONS
        },
        "families": families,
        "family_rates": rates,
        "paired": paired(result, blind),
        "by_group": {
            group: {v: breakdown(result, locations, v, ids) for v in VERSIONS}
            for group, ids in SPLITS.items()
        },
        "families_sha256": hashlib.sha256(
            (HERE / "blind_families.json").read_bytes().replace(b"\r\n", b"\n")
        ).hexdigest(),
    }
    return result, locations, data
