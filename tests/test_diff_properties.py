"""Deterministic multi-hunk round trips against independently constructed bytes."""

from codecs import BOM_UTF8
from random import Random

import pytest

from backend.sandbox.patch import apply_diff, make_diff


@pytest.mark.parametrize("bom", [b"", BOM_UTF8], ids=["utf8", "utf8-sig"])
@pytest.mark.parametrize("eol", ["\n", "\r\n"], ids=["lf", "crlf"])
def test_sparse_edits_survive_line_drift_and_rollback(tmp_path, bom, eol):
    target = tmp_path / "库存.py"
    for seed in range(16):
        rng = Random(seed)
        size = rng.randint(40, 280)
        # Numbered names make each anchor unique. Leave ample unchanged context.
        original = [f"库存_{i} = {rng.randrange(1000)}" for i in range(size)]
        expected = original.copy()
        positions = [rng.randrange(3), rng.randint(13, size - 15), size - rng.randint(1, 3)]
        widths = [0, 1, rng.randint(2, 5)]  # delete, replace, expand
        rng.shuffle(widths)
        for i, width in zip(reversed(positions), widths, strict=True):
            expected[i : i + 1] = [f"调整_{i}_{n} = {rng.randrange(500)}" for n in range(width)]

        # Vary the two final-newline flags independently of the worktree format.
        before = eol.join(original) + (eol if seed & 1 else "")
        after = eol.join(expected) + (eol if seed & 2 else "")
        patch = make_diff(target.name, before, after)
        assert patch.count("@@ -") == 3, seed

        prefix = ("# 索引后新增" + eol) * rng.randint(0, 6)
        pristine = bom + (prefix + before).encode()
        target.write_bytes(pristine)
        receipt = apply_diff(tmp_path, patch)
        assert target.read_bytes() == bom + (prefix + after).encode(), seed
        receipt.rollback()
        assert target.read_bytes() == pristine, seed
