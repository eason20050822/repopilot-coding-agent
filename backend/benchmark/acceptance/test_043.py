from bookmarks import Shelf


def test_remove_all_tags_after_partial_edit():
    shelf = Shelf()
    shelf.save("t", "Tomatoes", ["home", "garden"])
    changed = shelf.save("t", "Tomatoes", [" FOOD ", "Garden"])
    assert shelf.tagged("home") == []
    assert shelf.tagged("GARDEN") == [changed]
    shelf.save("t", "Tomatoes", iter(()))
    shelf.remove("t")
    for tag in ["food", "garden", "home"]:
        assert shelf.tagged(tag) == []
