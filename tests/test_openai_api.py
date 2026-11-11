"""Opt-in connectivity check for an OpenAI-compatible models endpoint."""

from __future__ import annotations

import json
import os
from pathlib import Path
import unittest
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]


def load_local_env(path: Path = REPOSITORY_ROOT / ".env") -> None:
    """Load simple KEY=VALUE entries without overriding the process environment."""
    if not path.is_file():
        return

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip("'\""))


load_local_env()


class OpenAIConnectionTest(unittest.TestCase):
    """Verify authentication without making a paid generation request."""

    def test_api_key_can_list_gpt_models(self) -> None:
        api_key = os.getenv("OPENAI_API_KEY", "").strip()
        if not api_key:
            self.skipTest("OPENAI_API_KEY is not configured")

        base_url = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")
        request = Request(
            f"{base_url.rstrip('/')}/models",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Accept": "application/json",
                "User-Agent": "NJUEduAgent/0.1",
            },
        )

        try:
            with urlopen(request, timeout=20) as response:
                payload = json.load(response)
        except HTTPError as error:
            self.fail(f"OpenAI API returned HTTP {error.code}")
        except URLError as error:
            self.fail(f"Could not reach OpenAI API: {error.reason}")

        model_ids = {
            item.get("id", "")
            for item in payload.get("data", [])
            if isinstance(item, dict)
        }
        self.assertTrue(model_ids, "The models endpoint returned no model IDs")
        self.assertTrue(
            any(model_id.lower().startswith("gpt") for model_id in model_ids),
            "The API key cannot see any GPT models",
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
