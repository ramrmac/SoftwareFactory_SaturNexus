"""Configuration parsing behavior."""

from app.core.config import Settings


def test_cors_origins_are_trimmed_and_empty_values_ignored() -> None:
    settings = Settings(cors_origins=" http://localhost:5173, ,http://127.0.0.1:5173 ")

    assert settings.cors_origin_list == [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]
