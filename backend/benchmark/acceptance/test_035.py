import pytest
from deploy_queue import pull_queue


def test_ports_nested_paths_and_preserving_first_occurrence():
    digest = "@sha256:" + "13" * 32
    base = "container.net:4040/x/y/z"
    items = [base, base + ":stable", base + digest, base + ":edge" + digest, base]
    assert pull_queue(items, "stable") == [base + ":stable", base + digest, base + ":edge" + digest]
    for bad in [base + ":", base + ":x:y", base + "/:v2", base + ":.dev"]:
        with pytest.raises(ValueError):
            pull_queue([bad])
