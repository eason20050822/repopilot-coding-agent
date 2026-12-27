import pytest

from bookmarks import Shelf


def test_move_one_article():
    shelf = Shelf()
    shelf.save("01", "Paris", ["recipes"])
    cake = shelf.save("02", "Cake", ["recipes"])
    guide = shelf.save("01", "Paris", ["travel"])
    assert shelf.tagged("recipes") == [cake]
    assert shelf.tagged("travel") == [guide]


def test_save_and_find_by_case():
    shelf = Shelf()
    item = shelf.save("a", " Cakes ", [" Desserts ", "desserts", "  "])
    assert item.title == "Cakes"
    assert shelf.tagged("DESSERTS") == [item]
    assert shelf.tagged("") == []


def test_rename_keeps_one_result():
    shelf = Shelf()
    shelf.save("a", "Bread", ["baking"])
    updated = shelf.save("a", "Flatbread", ["baking"])
    assert shelf.tagged("baking") == [updated]


def test_remove_article():
    shelf = Shelf()
    shelf.save("a", "Berlin", ["guide", "cities"])
    shelf.remove("a")
    assert shelf.tagged("cities") == []
    with pytest.raises(KeyError):
        shelf.get("a")


def test_results_sorted_by_key():
    shelf = Shelf()
    z = shelf.save("z", "First", ["blog"])
    a = shelf.save("a", "Second", ["blog"])
    assert shelf.tagged("blog") == [a, z]


def test_invalid_edit_keeps_the_original():
    shelf = Shelf()
    item = shelf.save("x", "Plants", ["garden"])
    with pytest.raises(ValueError):
        shelf.save("x", " ", ["deck"])
    assert shelf.tagged("garden") == [item]
