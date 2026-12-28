"""Pytest configuration for webgl-pro-max: allow clean local runs without Playwright while enforcing it in CI."""

from __future__ import annotations

import importlib.util

import pytest


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--require-playwright",
        action="store_true",
        default=False,
        help="Fail instead of skipping Playwright browser tests when playwright is not installed.",
    )


@pytest.fixture
def require_playwright(request: pytest.FixtureRequest) -> None:
    if importlib.util.find_spec("playwright") is not None:
        return
    if request.config.getoption("--require-playwright"):
        pytest.fail("playwright is required when --require-playwright is set")
    pytest.skip("playwright not installed (install with `pip install -e .[dev]` or run CI)")
