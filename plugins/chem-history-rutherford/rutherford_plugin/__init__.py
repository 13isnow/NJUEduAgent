"""Rutherford atomic model plugin and Deep Agents Code extension entry."""

from __future__ import annotations

from typing import TYPE_CHECKING

from .model import build_rutherford_model
from .server import ViewerServer
from .tool import create_rutherford_tool

if TYPE_CHECKING:
    from deepagents_code.extensions import ExtensionAPI

__all__ = ["ViewerServer", "build_rutherford_model", "create_rutherford_tool"]


async def extension(d: ExtensionAPI) -> None:  # noqa: RUF029 - async is required by the extension API.
    """Register the model viewer tool with Deep Agents Code."""
    server = ViewerServer(d.path.parent.parent / "web")
    d.register_tool(create_rutherford_tool(server))
    d.on_shutdown(server.stop)
