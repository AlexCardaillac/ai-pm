import pytest
from pydantic import ValidationError

from app.config import DEV_MCP_TOKEN, Settings

PROD = {"app_env": "prod", "session_secret": "s" * 40, "mcp_token": "m" * 40}


def test_production_settings_load_when_secrets_are_set() -> None:
    settings = Settings(**PROD)  # pyright: ignore[reportArgumentType]
    assert settings.mcp_token.get_secret_value() == "m" * 40


@pytest.mark.parametrize(
    ("override", "message"),
    [
        ({"mcp_token": ""}, "MCP_TOKEN"),
        ({"session_secret": ""}, "SESSION_SECRET"),
        ({"agent_fake_model": True}, "AGENT_FAKE_MODEL"),
    ],
)
def test_production_refuses_dev_defaults(override: dict[str, object], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        Settings(**{**PROD, **override})  # pyright: ignore[reportArgumentType]


def test_blank_values_mean_unset() -> None:
    settings = Settings(mcp_token="", gemini_api_key="", llm_fallback="")  # pyright: ignore[reportArgumentType]
    assert settings.mcp_token.get_secret_value() == DEV_MCP_TOKEN
    assert settings.gemini_api_key is None
    assert settings.llm_fallback is None
