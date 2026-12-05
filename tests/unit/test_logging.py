"""Unit tests for structured, secret-safe activity logging."""

from __future__ import annotations

from opentunnel.logging.logger import ActivityLogStore, LogEntry, redact_sensitive_text


def test_redact_sensitive_text_masks_tokens_and_passwords() -> None:
    """Common bearer/basic tokens, quoted/unquoted key-value secrets, and extra values redact."""
    raw = (
        "Authorization: Bearer super_secret_token_123 password=myPass123 api_key:abc999 "
        "{\"token\": \"json_tok_456\", 'secret': 'single_sec_789'} custom_val_secret_000 "
        "ot_AbCdEfGhIjKlMnOpQrStUvWxYz0123456789"
    )
    redacted = redact_sensitive_text(raw, extra_values=("custom_val_secret_000",))

    for forbidden in (
        "super_secret_token_123",
        "myPass123",
        "abc999",
        "json_tok_456",
        "single_sec_789",
        "custom_val_secret_000",
        "ot_AbCdEfGhIjKlMnOpQrStUvWxYz0123456789",
    ):
        assert forbidden not in redacted
    assert "Bearer [REDACTED]" in redacted
    assert "password=[REDACTED]" in redacted
    assert "api_key:[REDACTED]" in redacted
    assert '"token": "[REDACTED]"' in redacted
    assert "'secret': '[REDACTED]'" in redacted


def test_log_store_records_filters_and_redacts() -> None:
    """ActivityLogStore filters by severity, component, and query while redacting secrets."""
    store = ActivityLogStore(max_entries=100, min_level="DEBUG")
    seen: list[LogEntry] = []
    store.add_listener(seen.append)

    store.record("DEBUG", "Gateway", "Checking bind address")
    store.record("INFO", "Servers", "Added server alpha")
    store.record("WARNING", "Security", "Rejected invalid token=topsecretvalue")
    store.record("ERROR", "Servers", "Process failed for beta")

    assert len(seen) == 4
    assert len(store.entries()) == 4
    assert store.components() == ("Gateway", "Security", "Servers")

    security_entries = store.filter_entries(component="Security")
    assert len(security_entries) == 1
    assert "topsecretvalue" not in security_entries[0].message
    assert "[REDACTED]" in security_entries[0].message

    assert len(store.filter_entries(severity="ERROR")) == 1
    assert len(store.filter_entries(query="alpha")) == 1
    assert len(store.recent(limit=2)) == 2
    assert store.recent(limit=2)[0].severity == "ERROR"


def test_log_store_enforces_min_level_and_max_entries() -> None:
    """Entries below min_level are ignored and capacity bounds are enforced."""
    store = ActivityLogStore(max_entries=3, min_level="WARNING")
    assert store.record("INFO", "App", "Ignored info") is None
    assert store.record("WARNING", "App", "Warn 1") is not None
    store.record("ERROR", "App", "Err 2")
    store.record("WARNING", "App", "Warn 3")
    store.record("ERROR", "App", "Err 4")

    messages = [entry.message for entry in store.entries()]
    assert messages == ["Err 2", "Warn 3", "Err 4"]

    store.clear()
    assert store.entries() == ()
