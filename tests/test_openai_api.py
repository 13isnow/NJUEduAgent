"""Opt-in connectivity check for an OpenAI-compatible models endpoint."""

from __future__ import annotations

import os
from pathlib import Path
import unittest
from urllib.error import HTTPError, URLError

from njueagent.env import load_local_env
from njueagent.openai_compat import list_model_ids


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
load_local_env(REPOSITORY_ROOT / ".env")


class OpenAIConnectionTest(unittest.TestCase):
    """Verify authentication without making a paid generation request."""

    def test_api_key_can_list_gpt_models(self) -> None:
        api_key = os.getenv("OPENAI_API_KEY", "").strip()
        if not api_key:
            self.skipTest("OPENAI_API_KEY is not configured")

        base_url = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")
        try:
            model_ids = list_model_ids(api_key, base_url)
        except HTTPError as error:
            self.fail(f"OpenAI API returned HTTP {error.code}")
        except URLError as error:
            self.fail(f"Could not reach OpenAI API: {error.reason}")
        self.assertTrue(model_ids, "The models endpoint returned no model IDs")
        self.assertTrue(
            any(model_id.lower().startswith("gpt") for model_id in model_ids),
            "The API key cannot see any GPT models",
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
