import asyncio

from localized_catalog import Catalog


def test_script_variants_reuse_only_their_own_normalized_spelling():
    loaded = []

    async def load(selection):
        loaded.append(selection.locale)
        return selection.locale

    async def check():
        catalog = Catalog(load)
        assert await catalog.page("city", "books", " sr_Latn_RS ") == "sr-latn-rs"
        assert await catalog.page("city", "books", "sr-Cyrl-RS") == "sr-cyrl-rs"
        assert await catalog.page("city", "books", "SR-LATN-RS") == "sr-latn-rs"
        assert await catalog.page("city", "books", "sr_cyrl_rs") == "sr-cyrl-rs"

    asyncio.run(check())
    assert loaded == ["sr-latn-rs", "sr-cyrl-rs"]
