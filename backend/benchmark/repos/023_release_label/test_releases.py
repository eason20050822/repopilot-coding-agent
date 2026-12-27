import pytest
from image_reference import Image
from release_catalog import Catalog


def test_explicit_port_is_part_of_repository():
    catalog = Catalog()
    image = catalog.import_release("infra:registry.local:5000/tools/builder:v3")
    assert image == Image("registry.local:5000/tools/builder", "v3")
    assert catalog.labels("infra") == ["registry.local:5000/tools/builder@v3"]


def test_ordinary_tagged_image():
    catalog = Catalog()
    catalog.import_release("ops:cloud/exporter:1.9.1")
    assert catalog.labels("ops") == ["cloud/exporter@1.9.1"]


def test_duplicate_import_ignores_line_whitespace():
    catalog = Catalog()
    catalog.import_release("lab:runner:stable")
    catalog.import_release("  lab:runner:stable\n")
    assert catalog.labels("lab") == ["runner@stable"]


def test_owner_lists_are_independent():
    catalog = Catalog()
    prod = catalog.import_release("games:viewer:prod")
    catalog.import_release("arts:viewer:staging")
    catalog.import_release("film:viewer:prod")
    assert catalog.labels("games") == ["viewer@prod"]
    assert catalog.labels("sales") == []
    assert catalog.owners(prod) == ["film", "games"]


@pytest.mark.parametrize("bad", ["owner:runner", ":runner:test", "ops:builder:"])
def test_incomplete_entry_is_not_recorded(bad):
    catalog = Catalog()
    with pytest.raises(ValueError):
        catalog.import_release(bad)
    assert catalog.teams == {}
