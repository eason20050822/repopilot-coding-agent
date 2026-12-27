"""Private test-only backend for Playwright. Do not touch the user's .env or history."""

from pathlib import Path
from tempfile import TemporaryDirectory

import uvicorn

from backend.api import create_app
from backend.config import Settings

if __name__ == "__main__":
    with TemporaryDirectory(prefix="repo-e2e-") as tmp:
        local = Path(tmp) / "cart"
        local.mkdir()
        (local / "cart.py").write_text(
            "def fits(weight, limit):\n    return weight < limit\n", encoding="utf8"
        )
        (local / "test_cart.py").write_text(
            "from cart import fits\n\ndef test_equal():\n    assert fits(20,20)\n"
            "\ndef test_above():\n    assert not fits(21,20)\n",
            encoding="utf8",
        )
        settings = Settings(
            database=Path(tmp) / "history.db", trusted=(local.resolve(),), mcp_case="021"
        )
        app = create_app(settings)

        @app.get("/test/fixture")
        def fixture_path():
            return {"path": str(local.resolve())}

        uvicorn.run(app, host="127.0.0.1", port=8765, log_level="warning")
