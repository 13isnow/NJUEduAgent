"""Deep Agents tool contract for opening the Rutherford model."""

from __future__ import annotations

import json
from urllib.parse import urlencode

from langchain_core.tools import BaseTool, tool

from .model import build_rutherford_model
from .server import ViewerServer


def create_rutherford_tool(server: ViewerServer) -> BaseTool:
    """Create a model-callable tool bound to a viewer server."""

    @tool("show_rutherford_model")
    def show_rutherford_model(electron_count: int = 8) -> str:
        """Open an interactive 1911 Rutherford nuclear atom model.

        Use this when the user asks to view, inspect, rotate, zoom, pan, or select
        parts of Rutherford's atomic model. The electron count is schematic and
        does not identify a chemical element.

        Args:
            electron_count: Illustrative electron count from 1 through 24.
        """
        model = build_rutherford_model(electron_count)
        query = urlencode({"electron_count": electron_count})
        return json.dumps(
            {
                "artifact_type": "chem_history_model",
                "model": model,
                "viewer": {
                    "url": f"{server.start()}/?{query}",
                    "embed": "iframe",
                    "sandbox": "allow-scripts",
                },
                "message": "交互模型已生成。请在 viewer.url 中打开或嵌入查看器。",
            },
            ensure_ascii=False,
        )

    return show_rutherford_model
