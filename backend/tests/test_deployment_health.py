"""
Deployment health tests for the Jeseci Smart Learning Academy API.

These tests cover the behaviours that decide whether a deployed instance comes
up and stays usable:

- the application starts and binds its port even when the database is down
- the health endpoint reports a truthful, machine readable state
- the CORS policy is driven by the environment instead of a hard coded wildcard
- the transactional email provider reports a failure instead of a false success
- the walker proxy route is registered on the public application

Author: Cavin Otieno
"""

import asyncio
import importlib
import os
import sys

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _reload_application():
    """Import the application with the current environment applied."""
    for module_name in list(sys.modules):
        if module_name == "main" or module_name.startswith("main."):
            del sys.modules[module_name]

    return importlib.import_module("main")


def _reload_email_module():
    """Import the email module with the current environment applied."""
    sys.modules.pop("email_verification", None)

    return importlib.import_module("email_verification")


@pytest.fixture(scope="module")
def application():
    return _reload_application()


@pytest.fixture(scope="module")
def client(application):
    with TestClient(application.app) as test_client:
        yield test_client


def test_health_endpoint_reports_a_state(client):
    """The health endpoint has to answer with a truthful status."""
    response = client.get("/health")

    assert response.status_code == 200

    payload = response.json()
    assert payload["status"] in ("healthy", "degraded")
    assert payload["database_status"] in ("connected", "disconnected")
    assert payload["service"]


def test_root_endpoint_lists_the_api_surface(client):
    """The root endpoint advertises the available route groups."""
    response = client.get("/")

    assert response.status_code == 200

    payload = response.json()
    assert payload["health"] == "/health"
    assert "auth" in payload["endpoints"]


def test_walker_proxy_route_is_registered(application):
    """The walker proxy has to be part of the public route table."""
    paths = {
        getattr(route, "path", None)
        for route in application.app.routes
    }

    assert "/walker/{walker_path:path}" in paths


def test_cors_policy_rejects_a_wildcard_with_credentials(monkeypatch):
    """A wildcard origin and credentialed requests are mutually exclusive."""
    monkeypatch.setenv("CORS_ORIGINS", "*")

    module = _reload_application()

    assert module.CORS_ORIGINS == ["*"]
    assert module.CORS_ALLOW_CREDENTIALS is False


def test_cors_policy_uses_the_configured_origins(monkeypatch):
    """Configured origins are parsed and normalised."""
    monkeypatch.setenv(
        "CORS_ORIGINS", "https://example.test/, https://other.test"
    )
    monkeypatch.setenv("CORS_ALLOW_CREDENTIALS", "true")

    module = _reload_application()

    assert module.CORS_ORIGINS == ["https://example.test", "https://other.test"]
    assert module.CORS_ALLOW_CREDENTIALS is True


def test_email_provider_reports_an_unconfigured_failure(monkeypatch):
    """An unconfigured provider has to fail instead of claiming success."""
    monkeypatch.setenv("EMAIL_PROVIDER", "resend")
    monkeypatch.setenv("RESEND_API_KEY", "")

    email_module = _reload_email_module()

    assert email_module._provider_is_configured() is False


def test_email_provider_reports_a_configured_provider(monkeypatch):
    """A configured provider is detected."""
    monkeypatch.setenv("EMAIL_PROVIDER", "resend")
    monkeypatch.setenv("RESEND_API_KEY", "test-key")

    email_module = _reload_email_module()

    assert email_module._provider_is_configured() is True


def test_verification_email_does_not_report_a_false_success(monkeypatch):
    """An unconfigured provider must not produce a successful send result."""
    monkeypatch.setenv("EMAIL_PROVIDER", "resend")
    monkeypatch.setenv("RESEND_API_KEY", "")

    email_module = _reload_email_module()

    result = asyncio.run(
        email_module.send_verification_email(
            email="student@example.test",
            username="student",
            verification_token="a-token-value-long-enough",
        )
    )

    assert result["success"] is False
    assert result["method"] == "unconfigured"
    assert result["error"]


def test_welcome_email_does_not_report_a_false_success(monkeypatch):
    """The welcome message has to fail in the same way."""
    monkeypatch.setenv("EMAIL_PROVIDER", "resend")
    monkeypatch.setenv("RESEND_API_KEY", "")

    email_module = _reload_email_module()

    result = email_module.send_welcome_email_sync(
        email="student@example.test", username="student"
    )

    assert result["success"] is False
    assert result["method"] == "unconfigured"