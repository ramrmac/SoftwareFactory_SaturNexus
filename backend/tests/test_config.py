"""Configuration parsing behavior."""

import pytest
from pydantic import ValidationError

from app.core.config import Settings


def test_cors_origins_are_trimmed_and_empty_values_ignored() -> None:
    settings = Settings(cors_origins=" http://localhost:5173, ,http://127.0.0.1:5173 ")

    assert settings.cors_origin_list == [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]


@pytest.mark.parametrize(
    "origin",
    [
        "https://attacker.example",
        "http://localhost:5173/",
        "http://localhost:invalid",
        "ftp://localhost:5173",
    ],
)
def test_cors_origins_reject_non_local_or_malformed_values(origin: str) -> None:
    with pytest.raises(ValidationError):
        Settings(cors_origins=origin)
