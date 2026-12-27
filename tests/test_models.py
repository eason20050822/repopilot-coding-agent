"""Local mutation semantics and HTTP adapter contract tests, with no external I/O."""

from __future__ import annotations

import json

import httpx
import pytest

from backend.config import Settings
from backend.engine.context import Context, Slice, estimate_tokens, production, select_context
from backend.engine.feedback import analyze
from backend.engine.local import synthesize
from backend.engine.remote import ModelFailure, complete
from backend.graph.types import STRATEGIES
from backend.indexer import RepoIndex
from backend.sandbox.patch import apply_diff, make_diff

SOURCE = "def eligible(n):\n    return n < 7\n"
DIFF = make_diff("fees.py", SOURCE, SOURCE.replace("<", "<="))
CONTEXT = Context((Slice("fees.py", 1, "eligible", SOURCE),), 100, "fees.py:eligible")
ISSUE = "临界订单 eligible should accept the exact limit"
KEY = "unit-test-only-placeholder"


@pytest.mark.parametrize("version", ["v1", "v2"])
def test_external_stack_paths_cannot_change_retrieval(version):
    report = "src\\orders.py:9: in checkout\nE   AssertionError: missing item\n"
    external = (
        r"..\..\Programs\Python\Lib\asyncio\base_events.py:654: in run_until_complete"
        "\n/usr/lib/python3.11/asyncio/tasks.py:489: in wait_for\n"
        "lib/asyncio/tasks.py:477: in wait_for\n"
    )
    args = (["tests/test_app.py::test_purchase"], [], version)
    base = analyze(report, *args, files={"src/orders.py"})
    assert "src/orders.py:9" in base.query
    assert analyze(external + report, *args, files={"src/orders.py"}) == base


@pytest.mark.parametrize(
    ("text", "count"),
    [
        ("", 0),
        (" \n\t", 0),
        ("boundary", 1),
        ("boundary1", 2),
        ("从 0 到 1", 4),
        ("x >= 12", 4),
        ("故障，修复。", 6),
    ],
)
def test_code_volume_proxy(text, count):
    assert estimate_tokens(text) == count


@pytest.mark.parametrize(
    "path",
    [
        "test_fees.py",
        "src/test/test_util.py",
        "Tests/data.py",
        "currency_test.py",
        "src/conftest.py",
        "money_tests.py",
        "tests.py",
        "test.py",
    ],
)
def test_acceptance_files_are_not_candidate_sources(path):
    assert not production(path)


@pytest.mark.parametrize("strategy", STRATEGIES)
def test_test_code_never_appears_in_prompt_or_token_denominator(tmp_path, strategy):
    (tmp_path / "fees.py").write_text(SOURCE, encoding="utf-8")
    (tmp_path / "test_fees.py").write_text(
        "def test_eligible():\n    assert 'ACCEPTANCE_SENTINEL'\n", encoding="utf-8"
    )
    index = RepoIndex.build(tmp_path)
    ctx = select_context(index, ISSUE, strategy, "v1")
    assert ctx.full_tokens == estimate_tokens("# fees.py:1\n" + SOURCE)
    assert ctx.tokens == estimate_tokens(ctx.text)
    assert SOURCE in ctx.text and "ACCEPTANCE_SENTINEL" not in ctx.text
    assert all(s.path == "fees.py" for s in ctx.snippets)
    if strategy == "Baseline-SingleFile":
        assert not ctx.repo_map
    else:
        assert "fees.py:eligible" in ctx.repo_map


def test_no_production_file_yields_no_proposal(tmp_path):
    (tmp_path / "test_only.py").write_text("def test_only(): assert False\n", encoding="utf-8")
    index = RepoIndex.build(tmp_path)
    ctx = select_context(index, "test_only", "RepoPilot-Full", "v1")
    assert not ctx.snippets and not ctx.tokens and not ctx.full_tokens
    assert synthesize(index, ctx, ISSUE, "v1", ()) is None


def test_local_splice_accounts_for_utf8_columns_and_method_indentation(tmp_path):
    source = """class Theater:
    def admits(self, 名额):
        return ('人数', 名额 < 4)  # Keep this annotation
"""
    path = tmp_path / "venue.py"
    path.write_text(source, encoding="utf-8")
    index = RepoIndex.build(tmp_path)
    ctx = select_context(index, "admits the exact limit", "RepoPilot-Full", "v1")
    proposal = synthesize(index, ctx, ISSUE, "v1", ())
    assert proposal and proposal.target == "venue.py:Theater.admits"
    receipt = apply_diff(tmp_path, proposal.diff)
    assert path.read_text(encoding="utf-8") == source.replace("名额 < 4", "名额 <= 4")
    receipt.rollback()
    assert path.read_text(encoding="utf-8") == source
    assert synthesize(index, ctx, ISSUE, "v1", {proposal.diff}) is None


def test_local_rule_changes_only_the_chosen_span(tmp_path):
    original = """def admits(n):
    if n < 0:
        return False
    return n < 5
"""
    (tmp_path / "venue.py").write_text(original, encoding="utf-8")
    index = RepoIndex.build(tmp_path)
    ctx = select_context(index, "admits", "RepoPilot-Full", "v1")
    first = synthesize(index, ctx, ISSUE, "v1", ())
    assert first
    second = synthesize(index, ctx, ISSUE, "v1", [first.diff])
    assert second and second.diff != first.diff
    for proposal in (first, second):
        assert sum(line.startswith("+ ") for line in proposal.diff.splitlines()) == 1
        assert sum(line.startswith("- ") for line in proposal.diff.splitlines()) == 1


def test_v1_traceback_selects_application_frame_and_bounds_error():
    output = (
        "test_prices.py:7: in test_limit\napp/fees.py:13: in eligible\n"
        "E   ValueError: " + "x" * 1000
    )
    evidence = analyze(output, ["test_prices.py::test_limit[3]"], ["test_other.py::test_ok"], "v1")
    assert "limit" in evidence.query and "app/fees.py:13" in evidence.query
    assert "test_prices.py" not in evidence.query
    assert "ValueError" in evidence.summary and len(evidence.summary) < 400


@pytest.mark.parametrize(
    ("base", "model"),
    [
        ("https://provider.example/v1", "gpt-4o-mini"),
        ("https://provider.example/compatible-mode/v1", "qwen-plus"),
        ("https://provider.example", "deepseek-chat"),
        ("https://provider.example/api/paas/v4", "glm-4"),
        ("http://127.0.0.1:11434/v1", "qwen2.5-coder:7b"),
        ("http://[::1]:11434/v1", "local-model"),
    ],
)
def test_chat_completion_protocol_and_fenced_diff(base, model):
    cfg = Settings(api_key=KEY, base_url=base, model=model)
    assert KEY not in repr(cfg)
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        content = "\x60\x60\x60diff\n" + DIFF + "\x60\x60\x60\n"
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})

    proposal = complete(cfg, CONTEXT, ISSUE, "trace" * 1300, transport=httpx.MockTransport(handler))
    assert len(requests) == 1
    sent = requests[0]
    assert str(sent.url) == base + "/chat/completions"
    assert sent.method == "POST" and sent.headers["authorization"] == "Bearer " + KEY
    assert KEY not in sent.content.decode()
    body = json.loads(sent.content)
    assert body["model"] == model and body["temperature"] == 0 and body["max_tokens"] > 0
    system, user = body["messages"]
    assert [system["role"], user["role"]] == ["system", "user"]
    evidence = json.loads(user["content"])
    assert evidence["issue"] == ISSUE and evidence["context"] == CONTEXT.text
    assert evidence["previous_attempt"] == ("trace" * 1300)[:4000]
    assert proposal.diff == DIFF
    assert proposal.target == "fees.py" and proposal.rule == "chat.completions"


@pytest.mark.parametrize(
    "url",
    [
        "http://remote.example/v1",
        "http://localhost.example/v1",
        "https://user:password@remote.example/v1",
        "https://remote.example/v1?token=x",
        "https://remote.example/v1#other",
        "file:///v1",
        "https:///missing-host",
        "https://remote.example:bad/v1",
        "https://remote.example:666666/v1",
        "https://remote.example:0/v1",
        "https://remote.example/bad path/v1",
        "https://remote.example\\nested/v1",
    ],
)
def test_endpoint_validation_precedes_transport(url):
    with pytest.raises(ValueError):
        complete(
            Settings(api_key=KEY, base_url=url),
            CONTEXT,
            ISSUE,
            "",
            transport=httpx.MockTransport(lambda _: pytest.fail("endpoint must be rejected")),
        )


@pytest.mark.parametrize(
    "failure",
    [
        "auth",
        "limit",
        "timeout",
        "malformed",
        "missing",
        "empty",
        "null",
        "oversize",
        "redirect",
    ],
)
def test_model_errors_do_not_echo_body_or_credentials(failure):
    requests = []
    sentinel = "mask-the-private-response"

    def fail(request):
        requests.append(request)
        if failure == "timeout":
            raise httpx.ReadTimeout(sentinel + KEY, request=request)
        if failure == "oversize":
            return httpx.Response(200, content=b"X" * (512 * 1024 + 1))
        if failure == "redirect":
            return httpx.Response(307, headers={"Location": "https://other.example/v1"})
        if failure in {"auth", "limit"}:
            return httpx.Response(401 if failure == "auth" else 429, text=sentinel + KEY)
        if failure == "malformed":
            return httpx.Response(200, text=sentinel + KEY)
        if failure == "missing":
            return httpx.Response(200, json={"choices": [], "debug": sentinel})
        value = None if failure == "null" else " \n "
        return httpx.Response(200, json={"choices": [{"message": {"content": value}}]})

    with pytest.raises(ModelFailure) as caught:
        complete(Settings(api_key=KEY), CONTEXT, ISSUE, "", transport=httpx.MockTransport(fail))
    assert len(requests) == 1
    assert KEY not in str(caught.value) and sentinel not in str(caught.value)
    if failure == "oversize":
        assert "512" in str(caught.value)
    if failure == "limit":
        assert "429" in str(caught.value)
