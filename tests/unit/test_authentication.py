"""Unit tests for cryptographic bearer-token authentication and fail-closed resilience."""

from __future__ import annotations

import pytest

from opentunnel.security.authentication import (
    GATEWAY_TOKEN_KEY,
    TOKEN_PREFIX,
    TokenAuthenticator,
    extract_bearer_token,
    hash_token,
    is_valid_stored_digest,
    verify_token_digest,
)
from opentunnel.security.credentials import CredentialStorageError, InMemoryCredentialStore


class _FaultyCredentialStore(InMemoryCredentialStore):
    """Configurable test credential store to simulate keyring failures at each step."""

    def __init__(
        self,
        *,
        initial: dict[str, str] | None = None,
        fail_verify: bool = False,
        fail_get: bool = False,
        fail_set: bool = False,
        fail_delete: bool = False,
        corrupt_write: bool = False,
        ignore_delete: bool = False,
    ) -> None:
        super().__init__(initial=initial)
        self.fail_verify = fail_verify
        self.fail_get = fail_get
        self.fail_set = fail_set
        self.fail_delete = fail_delete
        self.corrupt_write = corrupt_write
        self.ignore_delete = ignore_delete

    def verify_available(self) -> None:
        if self.fail_verify:
            raise CredentialStorageError("Keyring service unavailable")

    def get_secret(self, key: str) -> str | None:
        if self.fail_get:
            raise CredentialStorageError("Keyring read failed")
        return super().get_secret(key)

    def set_secret(self, key: str, value: str) -> None:
        if self.fail_set:
            raise CredentialStorageError("Keyring write failed")
        if self.corrupt_write:
            super().set_secret(key, "0" * 32 + "$" + "f" * 64)
            return
        super().set_secret(key, value)

    def delete_secret(self, key: str) -> None:
        if self.fail_delete:
            raise CredentialStorageError("Keyring delete failed")
        if self.ignore_delete:
            return
        super().delete_secret(key)


def test_token_generation_stores_only_salted_sha256_hash() -> None:
    """Generated tokens have 'ot_' prefix, unique salts, and never persist plaintext."""
    store = InMemoryCredentialStore()
    auth = TokenAuthenticator(store)

    assert auth.is_configured is False
    assert auth.status.storage_available is True

    token1 = auth.generate_token()
    assert token1.startswith(TOKEN_PREFIX)
    assert len(token1) >= 40

    stored1 = store.get_secret(GATEWAY_TOKEN_KEY)
    assert stored1 is not None
    assert token1 not in stored1
    assert is_valid_stored_digest(stored1)
    assert verify_token_digest(token1, stored1)
    assert auth.verify_bearer_token(f"Bearer {token1}") is True
    assert auth.verify_bearer_token(f"bearer {token1}") is True
    assert auth.verify_bearer_token(f"Bearer {token1}_wrong") is False
    assert auth.verify_bearer_token(None) is False
    assert auth.verify_bearer_token(f"Basic {token1}") is False
    assert auth.verify_bearer_token(token1) is False

    # Fresh salt per hash even for the same plaintext token
    assert hash_token(token1) != hash_token(token1)


def test_extract_bearer_token_rejects_malformed_headers() -> None:
    """Only strictly formatted 'Bearer <token>' headers are accepted."""
    assert extract_bearer_token(None) is None
    assert extract_bearer_token("") is None
    assert extract_bearer_token("Bearer") is None
    assert extract_bearer_token("Bearer short") is None
    assert extract_bearer_token("Bearer a b c") is None
    assert extract_bearer_token("Token ot_validlength1234567890") is None
    assert extract_bearer_token("Bearer ot_validlength1234567890") == "ot_validlength1234567890"


def test_rotation_and_revocation_invalidate_previous_tokens_and_lock_transition() -> None:
    """Rotation locks verification during transition, invalidates old token, and persists new."""
    store = InMemoryCredentialStore()
    auth = TokenAuthenticator(store)

    token1 = auth.generate_token()
    gen1 = auth.token_generation
    observed_during_transition: list[tuple[bool, bool]] = []

    def before_commit() -> None:
        observed_during_transition.append(
            (auth.status.transitioning, auth.verify_bearer_token(f"Bearer {token1}"))
        )

    token2 = auth.rotate_token(before_commit=before_commit)
    assert observed_during_transition == [(True, False)]
    assert token2 != token1
    assert auth.token_generation > gen1
    assert auth.verify_bearer_token(f"Bearer {token1}") is False
    assert auth.verify_bearer_token(f"Bearer {token2}") is True

    # Reload in a fresh authenticator verifies persistence
    reloaded = TokenAuthenticator(store)
    assert reloaded.is_configured is True
    assert reloaded.verify_bearer_token(f"Bearer {token2}") is True
    assert reloaded.verify_bearer_token(f"Bearer {token1}") is False

    # Revoke deletes credential and rejects token immediately
    revoke_hook_called = False

    def before_delete() -> None:
        nonlocal revoke_hook_called
        revoke_hook_called = True
        assert auth.verify_bearer_token(f"Bearer {token2}") is False

    auth.revoke_token(before_delete=before_delete)
    assert revoke_hook_called is True
    assert auth.is_configured is False
    assert store.get_secret(GATEWAY_TOKEN_KEY) is None
    assert auth.verify_bearer_token(f"Bearer {token2}") is False


def test_startup_fails_closed_when_keyring_unavailable_or_corrupt() -> None:
    """Unavailable keyring or corrupt stored digest fails closed without plaintext fallback."""
    unavailable_store = _FaultyCredentialStore(fail_verify=True)
    auth = TokenAuthenticator(unavailable_store)
    assert auth.is_configured is False
    assert auth.status.storage_available is False
    assert auth.status.recovery_required is True
    assert auth.status.storage_error is not None

    # Corrupt digest in store also fails closed
    corrupt_store = InMemoryCredentialStore({GATEWAY_TOKEN_KEY: "not-a-valid-salted-hash"})
    auth_corrupt = TokenAuthenticator(corrupt_store)
    assert auth_corrupt.is_configured is False
    assert auth_corrupt.status.recovery_required is True
    assert auth_corrupt.verify_bearer_token("Bearer not-a-valid-salted-hash") is False


def test_rotation_failure_fails_closed_and_requires_explicit_recovery() -> None:
    """If keyring write or verification fails during rotation, neither token is trusted."""
    store = _FaultyCredentialStore()
    auth = TokenAuthenticator(store)
    old_token = auth.generate_token()

    # Simulate write failure partway through rotation
    store.fail_set = True
    with pytest.raises(CredentialStorageError, match="credential update failed"):
        auth.rotate_token()

    assert auth.is_configured is False
    assert auth.status.storage_available is False
    assert auth.status.recovery_required is True
    assert auth.verify_bearer_token(f"Bearer {old_token}") is False

    # Simulate post-write verification mismatch
    store.fail_set = False
    store.corrupt_write = True
    with pytest.raises(CredentialStorageError, match="verification failed"):
        auth.rotate_token()
    assert auth.is_configured is False
    assert auth.status.recovery_required is True

    # Explicit recovery once storage is healthy again
    store.corrupt_write = False
    recovered_token = auth.generate_token()
    assert auth.is_configured is True
    assert auth.status.recovery_required is False
    assert auth.verify_bearer_token(f"Bearer {recovered_token}") is True


def test_revocation_failure_fails_closed_in_memory_and_reports_error() -> None:
    """If keyring deletion fails during revocation, old token is rejected immediately."""
    store = _FaultyCredentialStore()
    auth = TokenAuthenticator(store)
    token = auth.generate_token()

    store.fail_delete = True
    with pytest.raises(CredentialStorageError, match="revocation failed"):
        auth.revoke_token()

    assert auth.is_configured is False
    assert auth.status.recovery_required is True
    assert auth.verify_bearer_token(f"Bearer {token}") is False

    # Also catch silent non-deletion via post-delete verification
    store.fail_delete = False
    token2 = auth.generate_token()
    store.ignore_delete = True
    with pytest.raises(CredentialStorageError, match="still exists"):
        auth.revoke_token()
    assert auth.is_configured is False
    assert auth.verify_bearer_token(f"Bearer {token2}") is False
