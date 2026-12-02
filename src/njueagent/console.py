"""UTF-8 input/output for the Chinese command-line interface."""

import sys


def configure_console() -> None:
    """Do not depend on the terminal's inherited locale for Chinese input."""
    for stream, errors in (
        (sys.stdin, "strict"),
        (sys.stdout, "backslashreplace"),
        (sys.stderr, "backslashreplace"),
    ):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors=errors)


def normalize_prompt(text: str) -> str:
    """Recover UTF-8 bytes decoded with surrogateescape; reject damaged input.

    Python can decode argv or stdin this way under an ASCII locale. A strict
    round trip restores the original Chinese without dropping/replacing bytes.
    """
    return text.encode("utf-8", errors="surrogateescape").decode("utf-8")
