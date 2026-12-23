import pytest
from pydantic import ValidationError

from grounded.browser import BrowserConfig, BrowserSessionConfig, SessionIsolationConfig


@pytest.mark.parametrize(
    "options",
    [
        {"headless": "true"},
        {"max_sessions": 0},
        {"max_sessions": True},
        {"launch_timeout_ms": -1},
        {"launch_timeout_ms": 2**31},
        {"extra": True},
        {"lifecycle_timeout_ms": 0},
        {"shutdown_timeout_ms": 0},
    ],
)
def test_invalid_browser_config(options: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        BrowserConfig.model_validate(options)


@pytest.mark.parametrize(
    "options",
    [
        {"viewport_width": 0},
        {"viewport_height": 32768},
        {"viewport_height": "720"},
        {"locale": "en_US"},
        {"locale": "en-US\n"},
        {"timezone_id": "Invalid/Zone"},
        {"timezone_id": "../UTC"},
        {"timezone_id": "europe/paris"},
        {"timezone_id": "posixrules"},
        {"timezone_id": "localtime"},
        {"operation_timeout_ms": 0},
        {"max_pages": 0},
        {"operation_timeout_ms": float("inf")},
    ],
)
def test_invalid_session_config(options: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        BrowserSessionConfig.model_validate(options)


def test_session_config_round_trip_and_copy_validation() -> None:
    config = BrowserSessionConfig(locale="zh-Hant-TW", timezone_id="Africa/Addis_Ababa")
    assert BrowserSessionConfig.model_validate_json(config.model_dump_json()) == config
    with pytest.raises(ValidationError):
        config.model_copy(update={"operation_timeout_ms": -1})


@pytest.mark.parametrize(
    "options", [{"session_lifetime_ms": 0}, {"export_timeout_ms": 0}, {"session_lifetime_ms": None}]
)
def test_invalid_isolation_config(options: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        SessionIsolationConfig.model_validate(options)
