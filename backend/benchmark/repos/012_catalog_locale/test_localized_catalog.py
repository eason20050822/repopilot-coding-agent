import asyncio

import pytest
from localized_catalog import Catalog


def make_catalog():
    seen = []

    async def load(selection):
        seen.append(selection)
        return f"{selection.shop}/{selection.department}/{selection.locale}"

    return Catalog(load), seen


def test_switch_locale_then_return():
    catalog, seen = make_catalog()

    async def check():
        assert await catalog.page("island", "car", "en") == "island/car/en"
        assert await catalog.page("island", "car", "zh_CN") == "island/car/zh-cn"
        assert await catalog.page("island", "car", "en") == "island/car/en"

    asyncio.run(check())
    assert len(seen) == 2


def test_regional_variants_are_distinct():
    catalog, seen = make_catalog()

    async def check():
        await catalog.page("mall", "garden", "pt-BR")
        await catalog.page("mall", "garden", "pt-PT")

    asyncio.run(check())
    assert len(seen) == 2


def test_equivalent_locale_spellings_reuse_result():
    catalog, seen = make_catalog()

    async def check():
        first = await catalog.page("street", "tea", "en_US ")
        assert await catalog.page("street", "tea", "en-us") == first

    asyncio.run(check())
    assert len(seen) == 1


def test_shop_and_department_have_separate_entries():
    catalog, seen = make_catalog()

    async def check():
        assert await catalog.page("a", "b-c", "en") == "a/b-c/en"
        assert await catalog.page("a-b", "c", "en") == "a-b/c/en"
        assert await catalog.page("a", "c", "en") == "a/c/en"

    asyncio.run(check())
    assert len(seen) == 3


def test_incomplete_request_is_rejected_before_loading():
    catalog, seen = make_catalog()
    with pytest.raises(ValueError):
        asyncio.run(catalog.page("a", "tea", " "))
    assert seen == []
