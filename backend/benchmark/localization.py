"""Score recorded retrievals after inference. Reference labels are never solver inputs."""

from __future__ import annotations

import json
from pathlib import Path

from backend.graph.types import STRATEGIES


def annotations(folder: str = "locations") -> dict:
    labels = {}
    for file in sorted(Path(__file__).with_name(folder).glob("*.json")):
        batch = json.loads(file.read_bytes())
        if labels.keys() & batch.keys():
            raise ValueError("Multiple reference locations for one case")
        labels.update(batch)
    return labels


def score(result: dict, replays: dict) -> dict:
    labels = annotations()
    if result.get("schema") == 3:
        held_out = annotations("blind_locations")
        if labels.keys() & held_out.keys():
            raise ValueError("Overlapping reference locations")
        labels.update(held_out)
    if labels.keys() != {c["id"] for c in result["cases"]}:
        raise ValueError("Reference functions must cover the current corpus")
    versions = {}
    for version, experiment in result["versions"].items():
        records = {}
        for case_id, label in labels.items():
            events = replays[case_id][version]
            full = experiment["runs"][case_id][STRATEGIES[-1]]
            if events[-1]["data"]["report"] != full:
                raise ValueError(f"{version}/{case_id} stale replay")
            graph = next(event["data"]["graph"] for event in events if "graph" in event["data"])
            target = label["target"]
            symbols = {symbol["id"] for symbol in graph["symbols"]}
            if target not in symbols:
                raise ValueError(f"Unknown reference function {target} for {case_id}")
            rankings = [
                event["data"]["targets"]
                for event in events
                if event["node"] == "LOCALIZE" and "targets" in event["data"]
            ]
            if not rankings or len(rankings) > 3 or any(len(ranking) > 3 for ranking in rankings):
                raise ValueError(f"{version}/{case_id} missing or oversized retrieval")
            records[case_id] = {
                "rankings": rankings,
                "edited": any(a["target"] == target for a in full["attempts"]),
            }
        versions[version] = records
    return {"source_sha256": result["source_sha256"], "labels": labels, "versions": versions}


def from_replays(public: Path, result: dict) -> dict:
    """Reconstruct the localizer report from already published, unmodified traces."""
    versions = result["versions"]
    traces = {case["id"]: {} for case in result["cases"]}
    for version in versions:
        folder = "runs" if version == next(reversed(versions)) else f"runs-{version}"
        if result.get("schema") == 3:
            folder = f"runs-{version}"
        for case_id, by_version in traces.items():
            by_version[version] = json.loads((public / folder / f"{case_id}.json").read_bytes())[
                "events"
            ]
    return score(result, traces)


def table(result: dict, data: dict) -> list[str]:
    if result["source_sha256"] != data["source_sha256"]:
        raise ValueError("Localization and repair evidence use different source trees")
    lines = [
        "",
        "## 定位与补丁生成分别卡在哪里",
        "",
        "依据原始问题、代码和验收契约，每题由独立编写者选定一处主要故障函数。"
        "标注时不读取求解器、补丁或结果。下表统计完整流程的实际检索事件，"
        "每次最多三个片段。首次检索排名与所有轮次累计命中均按题计数。"
        "“曾生成候选”表示至少一轮提案的目标与参考函数相同，包含回滚的提案。",
        "",
        "|版本|题组|题数|首位命中|首轮前三命中|任一轮命中|曾生成候选|修复通过|",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for version, records in data["versions"].items():
        for group, ids in (
            ("开发", [i for i in records if int(i) <= 25]),
            ("新增", [i for i in records if int(i) > 25]),
            ("全部", list(records)),
        ):
            counts = [0] * 5
            for case_id in ids:
                row = records[case_id]
                rankings = row["rankings"]
                target = data["labels"][case_id]["target"]
                counts[0] += target in rankings[0][:1]
                counts[1] += target in rankings[0][:3]
                counts[2] += any(target in ranking for ranking in rankings)
                counts[3] += row["edited"]
                attempt = result["versions"][version]["runs"][case_id][STRATEGIES[-1]]
                counts[4] += attempt["status"] == "passed"
            lines.append(f"|{version}|{group}|{len(ids)}|" + "|".join(map(str, counts)) + "|")
    lines.extend(
        [
            "",
            "参考函数只是一种合理的修复位置。例如 029 既涉及值班表更新，也涉及调度台持有的旧视图。"
            "检索到参考函数不能证明找到了具体错误行，其他位置也可能有可行修复。"
            "“修复通过”按整个题组计数，不要求修改参考函数。"
            "[逐题标注](../backend/benchmark/locations/)与"
            "[各轮候选排名](../frontend/public/data/localization.json)可独立检查。",
        ]
    )
    return lines
