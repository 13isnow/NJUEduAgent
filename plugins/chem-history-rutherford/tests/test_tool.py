"""Integration tests for the model tool and local viewer server."""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from urllib.request import urlopen

from rutherford_plugin.server import ViewerServer
from rutherford_plugin.tool import create_rutherford_tool

WEB_ROOT = Path(__file__).resolve().parents[1] / "web"


class RutherfordToolTests(unittest.TestCase):
    def test_tool_returns_a_reachable_viewer_and_structured_model(self) -> None:
        server = ViewerServer(WEB_ROOT)
        self.addCleanup(server.stop)

        result = json.loads(create_rutherford_tool(server).invoke({"electron_count": 3}))

        self.assertEqual(result["artifact_type"], "chem_history_model")
        self.assertEqual(len(result["model"]["particles"]), 4)
        self.assertTrue(result["viewer"]["url"].endswith("?electron_count=3"))
        self.assertLess(len(result["viewer"]["url"]), 100)
        with urlopen(result["viewer"]["url"], timeout=2) as response:  # noqa: S310 - localhost test server only.
            self.assertIn(b'<canvas id="model-canvas">', response.read())

    def test_stop_is_idempotent(self) -> None:
        server = ViewerServer(WEB_ROOT)
        server.start()
        server.stop()
        server.stop()


if __name__ == "__main__":
    unittest.main()
