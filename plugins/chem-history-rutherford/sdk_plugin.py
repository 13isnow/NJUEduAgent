"""Contribution adapter for the central NJUEduAgent SDK harness."""

from __future__ import annotations

from pathlib import Path

from njueagent.plugins import PluginContribution
from rutherford_plugin import ViewerServer, create_rutherford_tool


def load_plugin(plugin_root: Path) -> PluginContribution:
    """Create the Rutherford tool and its lazy viewer lifecycle."""
    server = ViewerServer(plugin_root / "web")
    return PluginContribution(
        name="chem-history-rutherford",
        tools=(create_rutherford_tool(server),),
        system_prompt=(
            "用户要求查看、旋转、缩放、平移或选择卢瑟福原子模型时，必须调用 "
            "show_rutherford_model，并把 viewer.url 原样提供给用户。"
            "电子数和尺度是示意性的，辅助轨迹不是玻尔量子化轨道。"
        ),
        shutdown=(server.stop,),
    )
