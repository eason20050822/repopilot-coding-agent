"""Check that the optional model adapter has no access to unseen files or extra calls."""

import json

import httpx
import pytest

from backend.sandbox.patch import apply_diff
from scripts.function_adapter import INVALID, SYSTEM, convert, propose, request
from scripts.local_model_bridge import local_bridge


def test_symbol_edits_recover_indentation_and_source_lines(tmp_path):
    source = "class Fees:\n    x = 8\n\n    def cost(self, n: int):\n        return n + 5\n"
    path = tmp_path / "app.py"
    path.write_bytes(source.encode())
    context = (
        "cost → next\n# app.py:4\n"
        + source[source.index("    def") :]
        + "\n# other.py:5\ndef next():\n    pass\n"
    )
    diff = convert("```python\ndef cost(self, n: int):\n    return n - 2\n```", context)
    assert "@@ -4,2 +4,2 @@" in diff
    receipt = apply_diff(tmp_path, diff)
    assert path.read_bytes().decode() == source.replace("n + 5", "n - 2")
    receipt.rollback()
    assert path.read_bytes().decode() == source


@pytest.mark.parametrize(
    "reply",
    [
        "def area(x):\n    return x\n",
        "def area(n):\n    return n*2\n",
        "async def area(x):\n    return x*2\n",
        "def area(x):\n    return x*2\nprint(123)",
        "bad code",
        "",
    ],
)
def test_unchanged_or_ambiguous_output_does_not_generate_a_patch(reply):
    ctx = "# first.py:13\ndef area(x):\n    return x\n"
    messages = [
        {"role": "system", "content": "native"},
        {"role": "user", "content": json.dumps({"context": ctx})},
    ]
    assert propose(messages, reply) == (INVALID, "invalid")
    assert request({"messages": messages})["messages"] == [
        {"role": "system", "content": SYSTEM},
        messages[1],
    ]
    assert messages[0]["content"] == "native"
    with pytest.raises(ValueError, match="Ambiguous"):
        convert("def area(x):\n    return x*2\n", ctx + "\n" + ctx.replace("first", "second"))


def test_local_bridge_requires_ephemeral_token_and_rejects_browser_origin():
    with local_bridge("function", 1, "test", lambda _: None) as (url, token):
        assert url.startswith("http://127.0.0.1:")
        with httpx.Client(trust_env=False) as client:
            for headers in (
                {},
                {"Authorization": "Bearer " + token, "Origin": "https://example.org"},
            ):
                assert (
                    client.post(url + "/chat/completions", headers=headers, json={}).status_code
                    == 403
                )
