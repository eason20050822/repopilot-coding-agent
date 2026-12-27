from itertools import product

from courier_rules import DeliveryPolicy


def test_all_missing_null_falsy_and_populated_combinations():
    parent = DeliveryPolicy(5, True, "X")
    missing = object()
    keys = ["retry_count", "signature_required", "label_prefix"]
    for data in product(
        [missing, None, 0, 2], [missing, None, False, True], [missing, None, "", "z"]
    ):
        supplied = {k: value for k, value in zip(keys, data, strict=True) if value is not missing}
        expected = [
            getattr(parent, k) if v is missing or v is None else v
            for k, v in zip(keys, data, strict=True)
        ]
        assert parent.for_route(supplied) == DeliveryPolicy(*expected)
