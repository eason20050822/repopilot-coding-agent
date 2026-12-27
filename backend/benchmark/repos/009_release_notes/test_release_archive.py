import pytest

from release_archive import ReleaseArchive
from release_draft import Draft


def test_prior_release_keeps_original_section_contents():
    archive, draft = ReleaseArchive(), Draft()
    draft.add("Fixes", "Handle EOF")
    draft.publish_to(archive, "v1")
    draft.add("Fixes", "Retry uploads")
    draft.publish_to(archive, "v2")
    assert archive.render("v1") == "## Fixes\n- Handle EOF"
    assert archive.render("v2") == "## Fixes\n- Handle EOF\n- Retry uploads"
    assert archive.tags() == ("v1", "v2")


def test_removing_a_heading_from_draft_preserves_the_release():
    archive, draft = ReleaseArchive(), Draft()
    draft.add("New", "Dark mode")
    draft.publish_to(archive, "v1")
    draft.remove_section("New")
    assert archive.render("v1") == "## New\n- Dark mode"


def test_sections_keep_insertion_order_and_trim_extra_spaces():
    archive, draft = ReleaseArchive(), Draft()
    draft.add("New", " GPS  ")
    draft.add("Fixes", "Sync")
    draft.publish_to(archive, "preview")
    assert archive.render("preview") == "## New\n- GPS\n## Fixes\n- Sync"


def test_duplicate_tags_cannot_overwrite_history():
    archive = ReleaseArchive()
    archive.publish("stable", {"Features": ["A"]})
    with pytest.raises(ValueError):
        archive.publish("stable", {"Features": ["B"]})
    assert archive.render("stable") == "## Features\n- A"


def test_empty_draft_is_not_published():
    archive = ReleaseArchive()
    with pytest.raises(ValueError):
        Draft().publish_to(archive, "empty")
    assert archive.tags() == ()
