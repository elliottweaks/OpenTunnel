"""Cryptographic bearer-token authentication with fail-closed keyring lifecycle."""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from collections.abc import Callable
from dataclasses import dataclass
from threading import RLock

from opentunnel.security.credentials import CredentialStorageError, CredentialStore

TOKEN_PREFIX = "ot_"
TOKEN_RANDOM_BYTES = 32
SALT_BYTES = 16
GATEWAY_TOKEN_KEY = "gateway_bearer_token_hash"

_STORED_DIGEST_PATTERN = re.compile(r"^[0-9a-f]{32}\$[0-9a-f]{64}$")
_TOKEN_CHAR_PATTERN = re.compile(r"^[A-Za-z0-9_-]{16,256}$")


@dataclass(frozen=True, slots=True)
class AuthStatus:
    """Immutable snapshot of current gateway authentication and credential storage state."""

    is_configured: bool
    storage_available: bool
    recovery_required: bool
    transitioning: bool
    token_generation: int
    storage_error: str | None = None


def generate_raw_token() -> str:
    """Generate a cryptographically secure 256-bit bearer token prefixed with 'ot_'."""
    return f"{TOKEN_PREFIX}{secrets.token_urlsafe(TOKEN_RANDOM_BYTES)}"


def hash_token(token: str, *, salt_hex: str | None = None) -> str:
    """Return a freshly salted SHA-256 digest ('<salt_hex>$<sha256_hex>') for token."""
    if not token:
        raise ValueError("Token must be non-empty.")
    salt = secrets.token_hex(SALT_BYTES) if salt_hex is None else salt_hex
    if len(salt) != SALT_BYTES * 2:
        raise ValueError("Salt must be a 32-character lowercase hex string.")
    digest = hashlib.sha256(f"{salt}:{token}".encode()).hexdigest()
    return f"{salt}${digest}"


def is_valid_stored_digest(stored: str) -> bool:
    """Return True if stored string matches the expected salted SHA-256 format."""
    return bool(_STORED_DIGEST_PATTERN.match(stored))


def verify_token_digest(token: str, stored_digest: str) -> bool:
    """Verify a candidate plaintext token against a stored salted SHA-256 digest."""
    if not token or not is_valid_stored_digest(stored_digest):
        return False
    salt_hex, _ = stored_digest.split("$", 1)
    candidate_digest = hash_token(token, salt_hex=salt_hex)
    return hmac.compare_digest(candidate_digest, stored_digest)


def extract_bearer_token(authorization_header: str | None) -> str | None:
    """Parse an HTTP Authorization header strictly expecting 'Bearer <token>'."""
    if not authorization_header:
        return None
    parts = authorization_header.strip().split()
    if len(parts) != 2:
        return None
    scheme, token = parts
    if scheme.lower() != "bearer":
        return None
    if not _TOKEN_CHAR_PATTERN.match(token):
        return None
    return token


class TokenAuthenticator:
    """Manages gateway bearer-token generation, rotation, revocation, and verification.

    Security invariants:
    - Plaintext tokens are never persisted and are returned once upon creation.
    - Only freshly salted SHA-256 digests are stored in OS keyring storage.
    - Fails closed whenever credential storage is unavailable, mid-transition, or uncertain.
    """

    def __init__(self, store: CredentialStore) -> None:
        self._store = store
        self._lock = RLock()
        self._active_digest: str | None = None
        self._storage_available = False
        self._recovery_required = False
        self._transitioning = False
        self._token_generation = 0
        self._storage_error: str | None = None

        self.reload_from_storage()

    @property
    def status(self) -> AuthStatus:
        """Return a thread-safe immutable snapshot of authentication state."""
        with self._lock:
            return AuthStatus(
                is_configured=(
                    self._active_digest is not None
                    and self._storage_available
                    and not self._recovery_required
                    and not self._transitioning
                ),
                storage_available=self._storage_available,
                recovery_required=self._recovery_required,
                transitioning=self._transitioning,
                token_generation=self._token_generation,
                storage_error=self._storage_error,
            )

    @property
    def is_configured(self) -> bool:
        """Return True only when a verified token digest is active and storage is healthy."""
        return self.status.is_configured

    @property
    def token_generation(self) -> int:
        """Return the monotonically increasing credential generation counter."""
        with self._lock:
            return self._token_generation

    def reload_from_storage(self) -> AuthStatus:
        """Probe secure credential storage and load any existing token digest.

        Fails closed if storage is unavailable or the stored entry is malformed.
        """
        with self._lock:
            try:
                self._store.verify_available()
                stored = self._store.get_secret(GATEWAY_TOKEN_KEY)
            except CredentialStorageError as exc:
                self._active_digest = None
                self._storage_available = False
                self._recovery_required = True
                self._storage_error = str(exc)
                return self.status

            if stored is None:
                self._active_digest = None
                self._storage_available = True
                self._recovery_required = False
                self._storage_error = None
                return self.status

            if not is_valid_stored_digest(stored):
                self._active_digest = None
                self._storage_available = False
                self._recovery_required = True
                self._storage_error = (
                    "Stored gateway credential digest is malformed; explicit recovery or "
                    "token rotation is required."
                )
                return self.status

            self._active_digest = stored
            self._storage_available = True
            self._recovery_required = False
            self._storage_error = None
            if self._token_generation == 0:
                self._token_generation = 1
            return self.status

    def verify_bearer_token(self, authorization_header: str | None) -> bool:
        """Verify an HTTP Authorization header in constant time, failing closed on any issue."""
        token = extract_bearer_token(authorization_header)
        if token is None:
            return False

        with self._lock:
            if (
                self._transitioning
                or not self._storage_available
                or self._recovery_required
                or self._active_digest is None
            ):
                return False
            active_digest = self._active_digest

        return verify_token_digest(token, active_digest)

    def generate_token(self) -> str:
        """Generate a new gateway bearer token, persist and verify its salted digest."""
        return self._replace_token(before_commit=None)

    def rotate_token(self, *, before_commit: Callable[[], None] | None = None) -> str:
        """Rotate the gateway bearer token with fail-closed transition semantics.

        1. Enters transition lockout and invalidates in-memory verification immediately.
        2. Invokes `before_commit` (used by gateway to stop sessions/SSE streams).
        3. Writes and reads back the new salted SHA-256 digest in OS keyring.
        4. On any storage or verification failure, fails closed and marks recovery required
           without assuming either old or new token is valid.
        """
        return self._replace_token(before_commit=before_commit)

    def revoke_token(self, *, before_delete: Callable[[], None] | None = None) -> None:
        """Revoke the active gateway bearer token and verify deletion in OS keyring."""
        with self._lock:
            self._transitioning = True
            self._active_digest = None
            self._token_generation += 1

        try:
            if before_delete is not None:
                before_delete()

            self._store.verify_available()
            self._store.delete_secret(GATEWAY_TOKEN_KEY)
            remaining = self._store.get_secret(GATEWAY_TOKEN_KEY)
            if remaining is not None:
                raise CredentialStorageError(
                    "Gateway credential still exists in OS keyring after deletion."
                )
        except Exception as exc:
            error_msg = self._diagnose_failure("revocation", exc)
            with self._lock:
                self._active_digest = None
                self._storage_available = False
                self._recovery_required = True
                self._storage_error = error_msg
                self._transitioning = False
            raise CredentialStorageError(error_msg) from exc

        with self._lock:
            self._active_digest = None
            self._storage_available = True
            self._recovery_required = False
            self._storage_error = None
            self._transitioning = False

    def _replace_token(self, *, before_commit: Callable[[], None] | None) -> str:
        new_token = generate_raw_token()
        new_digest = hash_token(new_token)

        with self._lock:
            self._transitioning = True
            self._active_digest = None
            self._token_generation += 1

        try:
            if before_commit is not None:
                before_commit()

            self._store.verify_available()
            self._store.set_secret(GATEWAY_TOKEN_KEY, new_digest)
            verified = self._store.get_secret(GATEWAY_TOKEN_KEY)
            if verified is None or not hmac.compare_digest(verified, new_digest):
                raise CredentialStorageError(
                    "Stored gateway credential verification failed after write."
                )
        except Exception as exc:
            error_msg = self._diagnose_failure("credential update", exc)
            with self._lock:
                self._active_digest = None
                self._storage_available = False
                self._recovery_required = True
                self._storage_error = error_msg
                self._transitioning = False
            raise CredentialStorageError(error_msg) from exc

        with self._lock:
            self._active_digest = new_digest
            self._storage_available = True
            self._recovery_required = False
            self._storage_error = None
            self._transitioning = False

        return new_token

    def _diagnose_failure(self, operation: str, exc: Exception) -> str:
        """Inspect actual stored credential state without ever assuming token validity."""
        state_note = "Stored credential state could not be verified."
        try:
            observed = self._store.get_secret(GATEWAY_TOKEN_KEY)
            if observed is None:
                state_note = "Verified OS keyring currently contains no gateway credential."
            elif is_valid_stored_digest(observed):
                state_note = (
                    "OS keyring still contains a stored digest; explicit recovery or "
                    "re-rotation is required before restarting the gateway."
                )
            else:
                state_note = "OS keyring entry is malformed; explicit recovery is required."
        except Exception:
            state_note = "OS keyring remained unreachable during post-failure verification."
        return f"Gateway {operation} failed ({exc}). {state_note}"
