import pytest

from courier_jobs import DispatchJob, build_dispatch_job
from courier_rules import DeliveryPolicy


ACCOUNT = DeliveryPolicy(2, True, "EXP-")


def test_no_retries_still_books_one_attempt():
    job = build_dispatch_job("bx1", ACCOUNT, {"retry_count": 0})
    assert job.max_attempts == 1


def test_contactless_delivery():
    job = build_dispatch_job("bx1", ACCOUNT, {"signature_required": False})
    assert job.signature_required is False


def test_route_can_print_the_parcel_code_alone():
    job = build_dispatch_job(" bx1 ", ACCOUNT, {"label_prefix": ""})
    assert job.label == "BX1"


def test_unconfigured_route_inherits_the_account():
    assert build_dispatch_job("bx1", ACCOUNT, {}) == DispatchJob("EXP-BX1", 3, True)


def test_null_options_from_the_importer_inherit_individually():
    route = {"signature_required": None, "retry_count": None, "label_prefix": "X-"}
    assert build_dispatch_job("pr8", ACCOUNT, route) == DispatchJob("X-PR8", 3, True)


def test_explicit_settings_override_a_minimal_account():
    account = DeliveryPolicy(0, False, "")
    route = {"label_prefix": None, "retry_count": 4, "signature_required": True}
    assert build_dispatch_job("m7", account, route) == DispatchJob("M7", 5, True)
    assert account == DeliveryPolicy(0, False, "")


def test_invalid_retry_count_is_rejected():
    with pytest.raises(ValueError):
        build_dispatch_job("bx1", ACCOUNT, {"retry_count": -1})
