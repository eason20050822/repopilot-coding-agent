import pytest

from deploy_queue import pull_queue
from image_reference import ImageReference, parse_image_ref


DIGEST = "sha256:" + "ad" * 32


def test_preserves_order_and_skips_duplicate_pulls():
    items = ["# base", " redis ", "team/web:v2.1", "", "redis:latest"]
    assert pull_queue(items) == ["redis:latest", "team/web:v2.1"]


def test_digest_pin_does_not_gain_a_default_tag():
    pin = f"team/web@{DIGEST}"
    assert pull_queue([pin], default_tag="nightly") == [pin]


def test_empty_explicit_tag_is_rejected():
    with pytest.raises(ValueError, match="tag"):
        parse_image_ref("team/web:")


def test_rejects_truncated_digest():
    with pytest.raises(ValueError, match="digest"):
        pull_queue(["web:edge@sha256:ae12"])


def test_port_and_explicit_tag_have_separate_meanings():
    assert parse_image_ref("registry.intra:5000/ops/agent:canary") == ImageReference(
        "registry.intra:5000/ops/agent", "canary", None
    )


def test_default_tag_is_applied_to_port_qualified_repository():
    assert pull_queue(["localhost:8081/web"], default_tag="stable") == [
        "localhost:8081/web:stable"
    ]


def test_preserves_port_and_digest_with_no_tag():
    pin = f"mirror.lan:443/library/base@{DIGEST}"
    assert parse_image_ref(pin) == ImageReference("mirror.lan:443/library/base", None, DIGEST)
    assert pull_queue([pin]) == [pin]
