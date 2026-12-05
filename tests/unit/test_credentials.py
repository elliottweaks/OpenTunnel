"""Unit tests for OS keyring and in-memory credential storage."""

from __future__ import annotations

import sys
from types import SimpleNamespace

import pytest
from keyring.errors import KeyringError, NoKeyringError, PasswordDeleteError

from opentunnel.security.credentials import (
    CredentialStorageError,
    InMemoryCredentialStore,
    KeyringCredentialStore,
)


def test_in_memory_credential_store_crud() -> None:
    """InMemoryCredentialStore stores, retrieves, and idempotently deletes secrets."""
    store = InMemoryCredentialStore()
    store.verify_available()
    assert store.get_secret("k") is None

    store.set_secret("k", "digest_value")
    assert store.get_secret("k") == "digest_value"

    store.delete_secret("k")
    assert store.get_secret("k") is None

    # Deleting a missing key is idempotent
    store.delete_secret("k")


def test_keyring_store_rejects_empty_service_name() -> None:
    """KeyringCredentialStore rejects blank service identifiers."""
    with pytest.raises(ValueError, match="non-empty"):
        KeyringCredentialStore("   ")


def test_keyring_store_rejects_fail_and_null_backends(monkeypatch: pytest.MonkeyPatch) -> None:
    """FailKeyring and NullKeyring backends fail closed instead of pretending to work."""

    class FakeFailKeyring:
        pass

    FakeFailKeyring.__module__ = "keyring.backends.fail"
    fake_keyring = SimpleNamespace(get_keyring=lambda: FakeFailKeyring())
    monkeypatch.setitem(sys.modules, "keyring", fake_keyring)

    store = KeyringCredentialStore("OpenTunnelTest")
    with pytest.raises(CredentialStorageError, match="No secure OS keyring backend"):
        store.verify_available()


def test_keyring_store_wraps_backend_errors_without_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """All OS keyring errors surface explicitly as CredentialStorageError."""

    class HealthyBackend:
        pass

    HealthyBackend.__module__ = "keyring.backends.Windows"

    def raise_no_keyring(*_args: object, **_kwargs: object) -> object:
        raise NoKeyringError("backend unavailable")

    def raise_keyring_error(*_args: object, **_kwargs: object) -> object:
        raise KeyringError("access denied")

    fake_keyring = SimpleNamespace(
        get_keyring=lambda: HealthyBackend(),
        get_password=raise_no_keyring,
        set_password=raise_keyring_error,
        delete_password=raise_keyring_error,
    )
    monkeypatch.setitem(sys.modules, "keyring", fake_keyring)

    store = KeyringCredentialStore("OpenTunnelTest")
    with pytest.raises(CredentialStorageError, match="probe failed"):
        store.verify_available()
    with pytest.raises(CredentialStorageError, match="Failed to read"):
        store.get_secret("gateway_bearer_token_hash")
    with pytest.raises(CredentialStorageError, match="Failed to store"):
        store.set_secret("gateway_bearer_token_hash", "val")
    with pytest.raises(CredentialStorageError, match="Failed to delete"):
        store.delete_secret("gateway_bearer_token_hash")


def test_keyring_store_handles_delete_idempotency_and_stuck_entry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """PasswordDeleteError succeeds only if the entry is genuinely absent afterwards."""
    state: dict[str, str | None] = {"val": None}

    def fake_delete(_service: str, _key: str) -> None:
        raise PasswordDeleteError("not found or locked")

    def fake_get(_service: str, _key: str) -> str | None:
        return state["val"]

    fake_keyring = SimpleNamespace(delete_password=fake_delete, get_password=fake_get)
    monkeypatch.setitem(sys.modules, "keyring", fake_keyring)

    store = KeyringCredentialStore("OpenTunnelTest")
    # Entry absent -> idempotent success
    store.delete_secret("token")

    # Entry still present after PasswordDeleteError -> explicit failure
    state["val"] = "still_there"
    with pytest.raises(CredentialStorageError, match="could not be deleted"):
        store.delete_secret("token")


def test_windows_credential_manager_backend_is_available() -> None:
    """Verify the real Windows OS keyring backend resolves and responds to a read probe."""
    store = KeyringCredentialStore("OpenTunnelHealthCheckOnly")
    store.verify_available()
