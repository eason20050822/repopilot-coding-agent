"""Read configuration on the server. The browser never supplies a model URL or key."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

from dotenv import load_dotenv

PROJECT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Settings:
    api_key: str = field(default="", repr=False)
    base_url: str = "https://api.openai.com/v1"
    model: str = "gpt-4o-mini"
    trusted: tuple[Path, ...] = ()
    mcp_case: str = "001"
    database: Path = PROJECT / ".local" / "audit.sqlite3"

    @classmethod
    def read(cls) -> Settings:
        load_dotenv(PROJECT / ".env", override=False)
        paths = [p.strip() for p in os.getenv("REPOPILOT_TRUSTED_REPOS", "").split(";")]
        trusted = tuple(Path(p).resolve(strict=True) for p in paths if p and Path(p).is_absolute())
        return cls(
            api_key=os.getenv("REPOPILOT_API_KEY", "").strip(),
            base_url=os.getenv("REPOPILOT_BASE_URL", cls.base_url).rstrip("/"),
            model=os.getenv("REPOPILOT_MODEL", cls.model),
            trusted=trusted,
            mcp_case=os.getenv("REPOPILOT_MCP_CASE", cls.mcp_case),
        )

    def check_endpoint(self) -> None:
        try:
            url = urlparse(self.base_url)
            port = url.port
        except ValueError:
            raise ValueError("Invalid model endpoint") from None
        if port == 0 or any(c.isspace() for c in self.base_url) or "\\" in self.base_url:
            raise ValueError("Invalid model endpoint")
        if not self.api_key:
            raise ValueError("Remote inference requires REPOPILOT_API_KEY")
        if url.scheme != "https" and not (
            url.scheme == "http" and url.hostname in {"localhost", "127.0.0.1", "::1"}
        ):
            raise ValueError("Use HTTPS or an HTTP loopback model server")
        if not url.hostname or url.username or url.password or url.query or url.fragment:
            raise ValueError("Invalid model endpoint")

    def resolve_trusted(self, supplied: str) -> Path:
        if not Path(supplied).is_absolute() or supplied.startswith(("//", "\\\\")):
            raise ValueError("Use an absolute local path from REPOPILOT_TRUSTED_REPOS")
        # Match before touching an arbitrary path sent by an HTTP client.
        candidate = Path(supplied)
        if candidate not in self.trusted or candidate.resolve(strict=True) != candidate:
            raise ValueError("Path is not in REPOPILOT_TRUSTED_REPOS")
        if candidate.parent == candidate or not candidate.is_dir():
            raise ValueError("Expected a trusted repository directory")
        return candidate
