"""Unit tests for atomic JSON configuration storage, recovery, and backup/restore."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from opentunnel.application.events import AppState
from opentunnel.configuration.settings import (
    AppSettings,
    GatewaySettings,
    LoggingSettings,
    ServerConfig,
)
from opentunnel.configuration.storage import ConfigSnapshot, ConfigStorage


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
