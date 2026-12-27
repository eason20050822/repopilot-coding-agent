"""Run with python -m backend.mcp_server [--case 001]. Stdout is reserved for MCP."""

from argparse import ArgumentParser

from backend.config import Settings

from .registry import build_mcp


def main() -> None:
    parser = ArgumentParser(description="RepoPilot MCP server (stdio)")
    parser.add_argument("--case", default=Settings.read().mcp_case, help="bundled case ID")
    server = build_mcp(parser.parse_args().case)
    try:
        server.run(transport="stdio")
    finally:
        server.close()


if __name__ == "__main__":
    main()
