import pytest
from image_reference import Image
from release_catalog import Catalog


def test_owners_of_the_same_path_and_version_are_separated_by_port():
    catalog = Catalog()
    catalog.import_release("ops:host.local:443/team/api:v2.4")
    catalog.import_release("qa:host.local:443/team/api:v2.4")
    catalog.import_release("dev:host.local:8443/team/api:v2.4")
    assert catalog.owners(Image("host.local:443/team/api", "v2.4")) == ["ops", "qa"]
    assert catalog.labels("dev") == ["host.local:8443/team/api@v2.4"]


def test_missing_tag_after_port_is_rejected_before_recording():
    catalog = Catalog()
    with pytest.raises(ValueError):
        catalog.import_release("dev:host.local:8443/team/api:")
    assert catalog.labels("dev") == []
