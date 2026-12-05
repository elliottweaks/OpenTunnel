"""Unit tests for atomic JSON configuration storage, recovery, and backup/restore."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from opentunnel.application.events import AppState
from opentunnel.configuration.settings import (
    AppSettings,
    GatewaySettings,
    LoggingSettings,
    ServerConfig,
)
from opentunnel.configuration.storage import (
    MAX_CONFIG_FILE_BYTES,
    ConfigSnapshot,
    ConfigStorage,
    ConfigurationSizeError,
    deserialize_snapshot,
)


def test_storage_save_and_load_round_trip(tmp_path: Path) -> None:
    """Validated settings and server configs persist atomically and reload identically."""
    config_file = tmp_path / "config.json"
    storage = ConfigStorage(config_file)

    snapshot = ConfigSnapshot(
        settings=AppSettings(
            gateway=GatewaySettings(host="127.0.0.1", port=9001),
            logging=LoggingSettings(level="DEBUG", max_entries=500),
            start_minimized=True,
            auto_start_servers=True,
        ),
        servers=(
            ServerConfig(
                server_id="srv001",
                name="Example Server",
                executable="python",
                arguments=("-m", "example_mcp_server"),
                working_directory=str(tmp_path),
                env_vars={"OPENTUNNEL_DEMO_TAG": "test"},
                enabled=True,
            ),
        ),
    )

    storage.save(snapshot)
    assert config_file.exists()

    loaded = storage.load()
    assert loaded.loaded_from_disk is True
    assert loaded.warning is None
    assert loaded.snapshot.settings == snapshot.settings
    assert loaded.snapshot.servers == snapshot.servers


def test_storage_recovers_gracefully_from_corrupt_json(tmp_path: Path) -> None:
    """Corrupted config files are quarantined and safe defaults are returned."""
    config_file = tmp_path / "config.json"
    config_file.write_text("{not valid json", encoding="utf-8")

    storage = ConfigStorage(config_file)
    result = storage.load()

    assert result.loaded_from_disk is False
    assert result.warning is not None
    assert "invalid" in result.warning.lower()
    assert result.corrupt_backup_path is not None
    assert result.corrupt_backup_path.exists()
    assert result.snapshot.settings == AppSettings()
    assert result.snapshot.servers == ()


def test_storage_rejects_public_bind_in_config_file(tmp_path: Path) -> None:
    """Config files attempting to bind 0.0.0.0 are rejected safely on load."""
    config_file = tmp_path / "config.json"
    bad_payload = {
        "schema_version": 1,
        "settings": {
            "gateway": {"host": "0.0.0.0", "port": 8765, "require_authentication": True},
            "logging": {"level": "INFO", "max_entries": 1000},
            "start_minimized": False,
            "auto_start_servers": False,
            "theme": "dark",
        },
        "servers": [],
    }
    config_file.write_text(json.dumps(bad_payload), encoding="utf-8")

    result = ConfigStorage(config_file).load()
    assert result.loaded_from_disk is False
    assert result.warning is not None
    assert result.snapshot.settings.gateway.host == "127.0.0.1"


def test_app_state_persists_and_restores_backup(tmp_path: Path) -> None:
    """AppState automatically saves mutations and supports backup/restore."""
    storage = ConfigStorage(tmp_path / "config.json")
    state = AppState(storage=storage)
    state.add_server(ServerConfig(name="Persisted MCP", executable="python"))
    state.update_settings(AppSettings(gateway=GatewaySettings(port=9111)))

    backup_file = tmp_path / "backup.json"
    storage.export_backup(backup_file, state.snapshot())

    # Reload into a fresh AppState to prove persistence
    reloaded = AppState(storage=storage)
    assert reloaded.settings.gateway.port == 9111
    assert [s.name for s in reloaded.servers()] == ["Persisted MCP"]

    # Mutate then restore from backup
    reloaded.remove_server(reloaded.servers()[0].server_id)
    assert reloaded.servers() == ()

    restored_snapshot = storage.import_backup(backup_file)
    reloaded.apply_snapshot(restored_snapshot)
    assert [s.name for s in reloaded.servers()] == ["Persisted MCP"]

    # Invalid backup raises explicitly
    bad_backup = tmp_path / "bad_backup.json"
    bad_backup.write_text('{"schema_version": 99}', encoding="utf-8")
    with pytest.raises(ValueError, match="schema_version"):
        storage.import_backup(bad_backup)


def test_backup_excludes_env_var_values_while_preserving_names_and_live_config(
    tmp_path: Path,
) -> None:
    """Default backups omit server env_var secret values while preserving names and live config."""
    config_file = tmp_path / "config.json"
    storage = ConfigStorage(config_file)
    snapshot = ConfigSnapshot(
        settings=AppSettings(),
        servers=(
            ServerConfig(
                server_id="srv_secret_test",
                name="Secret Env MCP",
                executable="python",
                env_vars={
                    "GITHUB_TOKEN": "ghp_super_secret_github_value_123456",
                    "OPENAI_API_KEY": "sk-super-secret-openai-value-987654",
                    "CUSTOM_SERVICE_SECRET": "my-custom-secret-value-xyz",
                },
            ),
        ),
    )

    # Live config.json preserves server env_vars normally
    storage.save(snapshot)
    loaded_live = storage.load()
    assert loaded_live.loaded_from_disk is True
    assert loaded_live.snapshot.servers[0].env_vars["GITHUB_TOKEN"] == (
        "ghp_super_secret_github_value_123456"
    )

    # Exported backup excludes ALL env_var values while preserving names
    backup_file = tmp_path / "safe-backup.json"
    storage.export_backup(backup_file, snapshot)
    raw_backup = backup_file.read_text(encoding="utf-8")
    for secret_val in (
        "ghp_super_secret_github_value_123456",
        "sk-super-secret-openai-value-987654",
        "my-custom-secret-value-xyz",
    ):
        assert secret_val not in raw_backup

    decoded = json.loads(raw_backup)
    assert decoded["backup_metadata"]["env_var_values_excluded"] is True
    assert decoded["backup_metadata"]["excluded_env_var_count"] == 3
    assert decoded["servers"][0]["env_vars"] == {}
    assert decoded["servers"][0]["excluded_env_var_names"] == [
        "CUSTOM_SERVICE_SECRET",
        "GITHUB_TOKEN",
        "OPENAI_API_KEY",
    ]

    # Import report explicitly surfaces excluded env var names
    report = storage.import_backup_with_report(backup_file)
    assert report.env_var_values_excluded is True
    assert report.total_excluded_env_vars == 3
    assert report.excluded_env_vars == (
        ("Secret Env MCP", ("CUSTOM_SERVICE_SECRET", "GITHUB_TOKEN", "OPENAI_API_KEY")),
    )
    assert report.snapshot.servers[0].env_vars == {}


def test_config_and_backup_enforce_max_file_size_boundaries(tmp_path: Path) -> None:
    """Files below/at limit load cleanly; oversized files fail safely without harming live data."""
    assert MAX_CONFIG_FILE_BYTES == 2 * 1024 * 1024

    limit = 4096
    config_file = tmp_path / "config.json"
    storage = ConfigStorage(config_file, max_file_bytes=limit)
    valid_snapshot = ConfigSnapshot(
        settings=AppSettings(gateway=GatewaySettings(port=9123)),
        servers=(ServerConfig(server_id="srv_ok", name="Valid MCP", executable="python"),),
    )
    storage.save(valid_snapshot)
    original_config_bytes = config_file.read_bytes()

    # Exact boundary (== limit) via trailing whitespace succeeds
    exact_backup = tmp_path / "exact-limit.json"
    storage.export_backup(exact_backup, valid_snapshot)
    base_bytes = exact_backup.read_bytes()
    assert len(base_bytes) < limit
    exact_backup.write_bytes(base_bytes + b" " * (limit - len(base_bytes)))
    assert exact_backup.stat().st_size == limit
    imported_exact = storage.import_backup(exact_backup)
    assert imported_exact.settings.gateway.port == 9123

    # Above boundary (limit + 1) fails cleanly AND does NOT touch or quarantine valid config.json
    oversized_backup = tmp_path / "oversized-backup.json"
    oversized_backup.write_bytes(base_bytes + b" " * (limit - len(base_bytes) + 1))
    assert oversized_backup.stat().st_size == limit + 1
    with pytest.raises(ConfigurationSizeError, match="exceeds maximum allowed size"):
        storage.import_backup(oversized_backup)

    # Valid existing config.json must remain untouched and unquarantined
    assert config_file.exists()
    assert config_file.read_bytes() == original_config_bytes
    assert list(tmp_path.glob("config.json.corrupt.*.bak")) == []

    # Truncated backup fails cleanly without touching live config.json
    truncated_backup = tmp_path / "truncated.json"
    truncated_backup.write_text('{"schema_version": 1, "settings":', encoding="utf-8")
    with pytest.raises(json.JSONDecodeError):
        storage.import_backup(truncated_backup)
    assert config_file.read_bytes() == original_config_bytes

    # Oversized live config.json is safely quarantined and falls back to defaults
    oversized_live = tmp_path / "live_oversized.json"
    oversized_live.write_bytes(b" " * (limit + 1))
    live_result = ConfigStorage(oversized_live, max_file_bytes=limit).load()
    assert live_result.loaded_from_disk is False
    assert live_result.warning is not None
    assert "exceeds maximum allowed size" in live_result.warning
    assert live_result.corrupt_backup_path is not None
    assert live_result.corrupt_backup_path.exists()
    assert live_result.snapshot.settings == AppSettings()


def test_readme_config_example_matches_real_configuration_loader(tmp_path: Path) -> None:
    """The documented JSON config example in README.md parses cleanly with deserialize_snapshot."""
    readme_path = Path(__file__).resolve().parents[2] / "README.md"
    readme_text = readme_path.read_text(encoding="utf-8")

    # Ensure README documents the real Windows %LOCALAPPDATA% path, not %APPDATA%
    assert r"%LOCALAPPDATA%\OpenTunnel\config.json" in readme_text
    assert r"%APPDATA%\OpenTunnel\config.json" not in readme_text

    match = re.search(
        r"<!--\s*opentunnel:config-example\s*-->\s*```json\s*(\{.*?\})\s*```",
        readme_text,
        flags=re.DOTALL,
    )
    assert match is not None, (
        "README.md must contain a marked <!-- opentunnel:config-example --> block"
    )

    raw_json = match.group(1)
    decoded = json.loads(raw_json)
    snapshot = deserialize_snapshot(decoded)

    assert snapshot.schema_version == 1
    assert snapshot.settings.gateway.host == "127.0.0.1"
    assert snapshot.settings.gateway.port == 8765
    assert snapshot.settings.gateway.require_authentication is True
    assert snapshot.settings.logging.level == "INFO"
    assert snapshot.settings.logging.max_entries == 1000
    assert snapshot.settings.start_minimized is False
    assert snapshot.settings.auto_start_servers is False
    assert snapshot.settings.theme == "dark"
    assert len(snapshot.servers) == 1
    server = snapshot.servers[0]
    assert server.server_id == "srv_example01"
    assert server.name == "Example MCP Server"
    assert server.executable == "python"
    assert server.arguments == ("examples/example_mcp_server.py",)
    assert server.working_directory is None
    assert server.env_vars == {"OPENTUNNEL_DEMO_TAG": "local-dev"}
    assert server.transport == "stdio"
    assert server.enabled is True

    # Also prove end-to-end ConfigStorage.load() accepts the documented JSON verbatim
    config_file = tmp_path / "config.json"
    config_file.write_text(raw_json, encoding="utf-8")
    loaded = ConfigStorage(config_file).load()
    assert loaded.loaded_from_disk is True
    assert loaded.warning is None
    assert loaded.snapshot == snapshot
