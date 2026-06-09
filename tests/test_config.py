"""Tests for environment-driven configuration in :mod:`copilot.config`."""
from __future__ import annotations

import os

import pytest

import copilot.config
from copilot.config import Settings


@pytest.fixture(autouse=True)
def _clear_settings_cache():
    """Ensure each test builds a fresh, un-cached Settings instance."""
    copilot.config.get_settings.cache_clear()
    yield
    copilot.config.get_settings.cache_clear()


def test_relative_credentials_path_is_exported_absolute(tmp_path, monkeypatch):
    """A relative GOOGLE_APPLICATION_CREDENTIALS is resolved + exported to env."""
    monkeypatch.chdir(tmp_path)
    key = tmp_path / "gcp_service_account.json"
    key.write_text("{}")
    monkeypatch.delenv("GOOGLE_APPLICATION_CREDENTIALS", raising=False)
    monkeypatch.setenv("GOOGLE_APPLICATION_CREDENTIALS", "./gcp_service_account.json")

    Settings()

    exported = os.environ["GOOGLE_APPLICATION_CREDENTIALS"]
    assert os.path.isabs(exported)
    assert os.path.samefile(exported, key)


def test_missing_credentials_file_warns_but_still_exports(tmp_path, monkeypatch):
    """A non-existent key path warns the developer instead of failing silently."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("GOOGLE_APPLICATION_CREDENTIALS", raising=False)
    monkeypatch.setenv("GOOGLE_APPLICATION_CREDENTIALS", "./does_not_exist.json")

    with pytest.warns(UserWarning, match="does not exist"):
        Settings()

    assert os.environ["GOOGLE_APPLICATION_CREDENTIALS"].endswith("does_not_exist.json")


def test_unset_credentials_leaves_env_untouched(monkeypatch):
    """When the setting is empty, os.environ is not modified."""
    monkeypatch.delenv("GOOGLE_APPLICATION_CREDENTIALS", raising=False)

    # Disable .env loading so a developer's local .env (which may set
    # GOOGLE_APPLICATION_CREDENTIALS for live Vertex) doesn't supply the value
    # under test — this isolates the "credentials genuinely unset" case.
    Settings(_env_file=None)

    assert "GOOGLE_APPLICATION_CREDENTIALS" not in os.environ
