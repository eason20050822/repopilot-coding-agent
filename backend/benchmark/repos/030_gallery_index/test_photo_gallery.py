import pytest

from photo_gallery import Gallery


def test_label_variants_count_once_per_photo():
    gallery = Gallery()
    pier = gallery.publish("p1", "Pier", ["Blue  Hour", " blue hour ", " "])
    boat = gallery.publish("p2", "boat", ["BLUE HOUR"])
    assert gallery.search("Blue hour") == [boat, pier]
    assert gallery.sidebar() == {"blue hour": 2}


def test_retagging_keeps_other_photos_and_unchanged_labels():
    gallery = Gallery()
    gallery.publish("p1", "Sparrow", ["birds", "urban"])
    heron = gallery.publish("p2", "Heron", ["birds"])
    mural = gallery.publish("p1", "Painted sparrow", ["Art", " Urban "])
    assert gallery.search("birds") == [heron]
    assert gallery.search("art") == [mural]
    assert gallery.search("urban") == [mural]
    assert gallery.sidebar() == {"birds": 1, "urban": 1, "art": 1}


def test_clearing_all_labels_removes_unused_sidebar_entries():
    gallery = Gallery()
    gallery.publish("lake", "Mirror", ["water", "dawn"])
    gallery.publish("lake", "Mirror", [])
    assert gallery.sidebar() == {}
    assert gallery.search("dawn") == []


def test_withdraw_after_several_edits():
    gallery = Gallery()
    for label in ("mountain", "winter", "ridge"):
        gallery.publish("p9", "Summit", [label])
    gallery.withdraw("p9")
    assert gallery.search("mountain") == []
    assert gallery.sidebar() == {}


def test_invalid_edit_preserves_published_photo():
    gallery = Gallery()
    original = gallery.publish("p7", "Iris", ["garden"])
    with pytest.raises(ValueError):
        gallery.publish("p7", " ", ["orchard"])
    assert gallery.search("garden") == [original]
    assert gallery.sidebar() == {"garden": 1}


def test_republishing_same_labels_updates_title_once():
    gallery = Gallery()
    gallery.publish("p1", "Draft", ["studio"])
    final = gallery.publish("p1", "Portrait", ["STUDIO"])
    assert gallery.search("studio") == [final]
    assert gallery.sidebar() == {"studio": 1}
