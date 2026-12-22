"""Runtime configuration for API clients.

Values may be provided directly through environment variables or through
``*_FILE`` variables pointing to a protected secret file. The repository never
contains the values themselves.
"""
import os
from pathlib import Path


def secret(name: str, required: bool = True) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        file_name = os.getenv(f"{name}_FILE", "").strip()
        if file_name:
            value = Path(file_name).read_text(encoding="utf-8").strip()
    if required and not value:
        raise RuntimeError(f"Missing runtime secret: {name} or {name}_FILE")
    return value


def optional(name: str, default: str = "") -> str:
    return secret(name, required=False) or default
