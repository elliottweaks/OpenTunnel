"""Secure OS keyring credential storage abstraction for OpenTunnel."""

from __future__ import annotations

from threading import RLock
from typing import Protocol

DEFAULT_KEYRING_SERVICE = "OpenTunnel"


class CredentialStorageError(RuntimeError):
    """Raised when secure OS credential storage is unavailable or fails."""


class CredentialStore(Protocol):
    """Protocol for storing and retrieving gateway credential digests securely."""

    def verify_available(self) -> None:
        """Verify that the secure credential backend is operational or raise."""
        ...

    def get_secret(self, key: str) -> str | None:
        """Return stored secret string for key, or None if not set."""
        ...

    def set_secret(self, key: str, value: str) -> None:
        """Persist secret string for key securely."""
        ...

    def delete_secret(self, key: str) -> None:
        """Delete stored secret for key (idempotent if key does not exist)."""
        ...


class KeyringCredentialStore:
    """Production credential store backed by Windows Credential Manager / OS keyring.

    Never falls back to plaintext files, environment variables, or configuration JSON.
    """

    def __init__(self, service_name: str = DEFAULT_KEYRING_SERVICE) -> None:
        if not service_name.strip():
            raise ValueError("Keyring service name must be non-empty.")
        self._service_name = service_name

    @property
    def service_name(self) -> str:
        """Return the OS keyring service identifier."""
        return self._service_name

    def verify_available(self) -> None:
        """Verify an active, non-null OS keyring backend is configured."""
        try:
            import keyring
            from keyring.errors import KeyringError

            backend = keyring.get_keyring()
        except Exception as exc:
            raise CredentialStorageError(f"OS keyring backend could not be loaded: {exc}") from exc

        backend_module = type(backend).__module__
        backend_name = type(backend).__name__
        if (
            "fail" in backend_module
            or "null" in backend_module
            or backend_name
            in (
                "FailKeyring",
                "NullKeyring",
            )
        ):
            raise CredentialStorageError(
                f"No secure OS keyring backend is available (resolved backend: {backend_name})."
            )

        # Perform a read probe on a non-secret probe key to ensure Credential Manager responds.
        try:
            keyring.get_password(self._service_name, "__opentunnel_health_probe__")
        except (KeyringError, OSError, RuntimeError) as exc:
            raise CredentialStorageError(f"OS credential storage probe failed: {exc}") from exc

    def get_secret(self, key: str) -> str | None:
        """Read a stored credential value from the OS keyring."""
        try:
            import keyring
            from keyring.errors import KeyringError

            value = keyring.get_password(self._service_name, key)
        except (KeyringError, OSError, RuntimeError) as exc:
            raise CredentialStorageError(
                f"Failed to read credential '{key}' from OS keyring: {exc}"
            ) from exc
        except Exception as exc:
            raise CredentialStorageError(
                f"Unexpected OS keyring error reading '{key}': {exc}"
            ) from exc
        return value if isinstance(value, str) else None

    def set_secret(self, key: str, value: str) -> None:
        """Persist a credential value in the OS keyring."""
        try:
            import keyring
            from keyring.errors import KeyringError

            keyring.set_password(self._service_name, key, value)
        except (KeyringError, OSError, RuntimeError) as exc:
            raise CredentialStorageError(
                f"Failed to store credential '{key}' in OS keyring: {exc}"
            ) from exc
        except Exception as exc:
            raise CredentialStorageError(
                f"Unexpected OS keyring error storing '{key}': {exc}"
            ) from exc

    def delete_secret(self, key: str) -> None:
        """Delete a credential value from the OS keyring (idempotent if already absent)."""
        try:
            import keyring
            from keyring.errors import KeyringError, PasswordDeleteError

            try:
                keyring.delete_password(self._service_name, key)
            except PasswordDeleteError:
                # Verify whether the entry is genuinely absent vs an underlying delete failure.
                if keyring.get_password(self._service_name, key) is not None:
                    raise CredentialStorageError(
                        f"Credential '{key}' could not be deleted from OS keyring."
                    ) from None
        except CredentialStorageError:
            raise
        except (KeyringError, OSError, RuntimeError) as exc:
            raise CredentialStorageError(
                f"Failed to delete credential '{key}' from OS keyring: {exc}"
            ) from exc
        except Exception as exc:
            raise CredentialStorageError(
                f"Unexpected OS keyring error deleting '{key}': {exc}"
            ) from exc


class InMemoryCredentialStore:
    """Thread-safe in-memory credential store for isolated automated tests."""

    def __init__(self, initial: dict[str, str] | None = None) -> None:
        self._lock = RLock()
        self._secrets: dict[str, str] = dict(initial) if initial else {}

    def verify_available(self) -> None:
        """In-memory test store is always available."""

    def get_secret(self, key: str) -> str | None:
        """Return stored secret for key, or None."""
        with self._lock:
            return self._secrets.get(key)

    def set_secret(self, key: str, value: str) -> None:
        """Store secret for key in memory."""
        with self._lock:
            self._secrets[key] = value

    def delete_secret(self, key: str) -> None:
        """Remove secret for key in memory if present."""
        with self._lock:
            self._secrets.pop(key, None)
