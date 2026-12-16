import logging

import pytest
from langchain_google_genai._function_utils import (  # pyright: ignore[reportPrivateUsage]
    _format_json_schema_to_gapic,  # pyright: ignore[reportPrivateUsage]
)

from app.config import Settings
from app.core.llm import GENAI_SCHEMA_LOGGER, build_models, quiet_schema_warnings


def test_the_additional_properties_warning_is_dropped(caplog: pytest.LogCaptureFixture) -> None:
    quiet_schema_warnings()
    with caplog.at_level(logging.WARNING, logger=GENAI_SCHEMA_LOGGER):
        _format_json_schema_to_gapic({"type": "object", "additionalProperties": False})
    assert caplog.records == []


def test_other_schema_warnings_still_show(caplog: pytest.LogCaptureFixture) -> None:
    quiet_schema_warnings()
    with caplog.at_level(logging.WARNING, logger=GENAI_SCHEMA_LOGGER):
        _format_json_schema_to_gapic({"type": "object", "patternProperties": {}})
    assert [r.getMessage() for r in caplog.records] == [
        "Key 'patternProperties' is not supported in schema, ignoring"
    ]


def test_building_a_gemini_model_installs_the_filter_once() -> None:
    logger = logging.getLogger(GENAI_SCHEMA_LOGGER)
    settings = Settings(_env_file=None, gemini_api_key="test-key")  # pyright: ignore[reportCallIssue]
    build_models(settings)
    build_models(settings)
    assert sum(type(f).__name__ == "_DropIgnoredSchemaKey" for f in logger.filters) == 1
