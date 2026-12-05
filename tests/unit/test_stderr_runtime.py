"""Unit and platform tests for protected MCP subprocess stderr runtime files (S4)."""

from __future__ import annotations

import importlib
import os
import sys
from pathlib import Path
from typing import Any

import pytest

from opentunnel.configuration.settings import ServerConfig
from opentunnel.mcp.client import (
    STDERR_LOG_PREFIX,
    STDERR_LOG_SUFFIX,
    McpClientError,
    McpStdioClient,
    apply_restrictive_user_permissions,
    cleanup_abandoned_stderr_logs,
    default_runtime_dir,
    ensure_runtime_dir,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
EXAMPLE_SERVER = REPO_ROOT / "examples" / "example_mcp_server.py"


def test_runtime_dir_creation_and_windows_restrictive_acl(tmp_path: Path) -> None:
    """ensure_runtime_dir creates the runtime folder and verifies restrictive user-only ACLs."""
    runtime_path = ensure_runtime_dir(tmp_path / "runtime")
    assert runtime_path.exists()
    assert runtime_path.is_dir()

    # Default runtime path lives inside default_config_dir()/runtime
    assert default_runtime_dir().name == "runtime"

    if os.name == "nt":
        win32api: Any = importlib.import_module("win32api")
        win32security: Any = importlib.import_module("win32security")

        token_handle = win32security.OpenProcessToken(
            win32api.GetCurrentProcess(),
            win32security.TOKEN_QUERY,
        )
        try:
            current_sid = win32security.GetTokenInformation(token_handle, win32security.TokenUser)[
                0
            ]
        finally:
            win32api.CloseHandle(token_handle)

        sd = win32security.GetFileSecurity(
            str(runtime_path), win32security.DACL_SECURITY_INFORMATION
        )
        control, _ = sd.GetSecurityDescriptorControl()
        assert bool(control & win32security.SE_DACL_PROTECTED) is True
        dacl = sd.GetSecurityDescriptorDacl()
        assert dacl.GetAceCount() == 1
        assert dacl.GetAce(0)[2] == current_sid


def test_startup_cleanup_removes_only_abandoned_stderr_logs_and_handles_errors(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Startup cleanup removes stale logs, spares unrelated files, and tolerates OS errors."""
    runtime_dir = ensure_runtime_dir(tmp_path / "runtime")
    abandoned_1 = runtime_dir / f"{STDERR_LOG_PREFIX}srv1-aaaa{STDERR_LOG_SUFFIX}"
    abandoned_2 = runtime_dir / f"{STDERR_LOG_PREFIX}srv2-bbbb{STDERR_LOG_SUFFIX}"
    unrelated_file = runtime_dir / "keep-me.txt"
    unrelated_log = runtime_dir / "other-tool.log"
    unrelated_subdir = runtime_dir / f"{STDERR_LOG_PREFIX}dir{STDERR_LOG_SUFFIX}"

    abandoned_1.write_text("stale stderr 1", encoding="utf-8")
    abandoned_2.write_text("stale stderr 2", encoding="utf-8")
    unrelated_file.write_text("do not delete", encoding="utf-8")
    unrelated_log.write_text("do not delete", encoding="utf-8")
    unrelated_subdir.mkdir()

    # Simulate an OS failure deleting abandoned_1 (e.g., locked by another process)
    real_unlink = Path.unlink

    def _flaky_unlink(self: Path, missing_ok: bool = False) -> None:
        if self == abandoned_1:
            raise PermissionError("simulated file lock")
        real_unlink(self, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", _flaky_unlink)

    removed = cleanup_abandoned_stderr_logs(runtime_dir)
    assert removed == 1
    assert abandoned_1.exists()  # failed gracefully without aborting
    assert not abandoned_2.exists()  # remaining abandoned log still cleaned up
    assert unrelated_file.exists()
    assert unrelated_log.exists()
    assert unrelated_subdir.is_dir()


async def test_stdio_client_uses_protected_runtime_dir_and_cleans_up_on_stop(
    tmp_path: Path,
) -> None:
    """McpStdioClient creates named stderr logs in runtime_dir and removes them on normal stop."""
    runtime_dir = tmp_path / "runtime"
    config = ServerConfig(
        server_id="srv_stderr_test",
        name="Stderr Lifecycle MCP",
        executable=sys.executable,
        arguments=(str(EXAMPLE_SERVER),),
        working_directory=str(REPO_ROOT),
        env_vars={"OPENTUNNEL_DEMO_TAG": "super-secret-tag-999"},
    )
    client = McpStdioClient(config, runtime_dir=runtime_dir)

    await client.start()
    try:
        stderr_files = list(
            runtime_dir.glob(f"{STDERR_LOG_PREFIX}srv_stderr_test-*{STDERR_LOG_SUFFIX}")
        )
        assert len(stderr_files) == 1
        assert stderr_files[0].parent == runtime_dir
    finally:
        await client.stop()

    # Normal shutdown removes stderr file cleanly
    assert list(runtime_dir.glob(f"{STDERR_LOG_PREFIX}*{STDERR_LOG_SUFFIX}")) == []


async def test_acl_failure_on_runtime_dir_fails_closed_without_creating_stderr_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """If runtime dir ACL setup fails, server startup fails closed with zero stderr files left."""
    runtime_dir = tmp_path / "runtime"

    def _fail_acl(path: Path) -> None:
        raise McpClientError(f"Simulated ACL failure on {path}")

    monkeypatch.setattr("opentunnel.mcp.client.apply_restrictive_user_permissions", _fail_acl)

    with pytest.raises(McpClientError, match="Simulated ACL failure"):
        ensure_runtime_dir(runtime_dir)

    config = ServerConfig(
        server_id="srv_acl_dir_fail",
        name="ACL Dir Fail MCP",
        executable=sys.executable,
        arguments=(str(EXAMPLE_SERVER),),
        working_directory=str(REPO_ROOT),
    )
    client = McpStdioClient(config, runtime_dir=runtime_dir)
    with pytest.raises(McpClientError, match="Simulated ACL failure"):
        await client.start()

    assert list(runtime_dir.glob(f"{STDERR_LOG_PREFIX}*{STDERR_LOG_SUFFIX}")) == []


def test_acl_failure_on_stderr_file_unlinks_temp_file_and_fails_closed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """If ACL setup fails on a newly created stderr file, it is immediately unlinked."""
    runtime_dir = tmp_path / "runtime"
    real_apply = apply_restrictive_user_permissions

    def _fail_only_for_file(path: Path) -> None:
        if path.is_file():
            raise McpClientError("Simulated file ACL failure")
        real_apply(path)

    monkeypatch.setattr(
        "opentunnel.mcp.client.apply_restrictive_user_permissions",
        _fail_only_for_file,
    )

    config = ServerConfig(
        server_id="srv_acl_file_fail",
        name="ACL File Fail MCP",
        executable=sys.executable,
        arguments=(str(EXAMPLE_SERVER),),
        working_directory=str(REPO_ROOT),
    )
    client = McpStdioClient(config, runtime_dir=runtime_dir)
    with pytest.raises(McpClientError, match="Simulated file ACL failure"):
        client._allocate_stderr_path()

    # The created temp file must have been unlinked immediately
    assert list(runtime_dir.glob(f"{STDERR_LOG_PREFIX}*{STDERR_LOG_SUFFIX}")) == []


def test_windows_acl_missing_pywin32_or_unprotected_dacl_fails_closed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Missing Windows security module or failed DACL read-back verification raises clearly."""
    if os.name != "nt":
        pytest.skip("Windows-specific NTFS ACL verification test")

    target = tmp_path / "acl_probe"
    target.mkdir()

    # 1. Simulate missing pywin32 security module
    real_import = importlib.import_module

    def _missing_win32(name: str, package: str | None = None) -> Any:
        if name == "win32security":
            raise ImportError("win32security missing")
        return real_import(name, package)

    monkeypatch.setattr(importlib, "import_module", _missing_win32)
    with pytest.raises(McpClientError, match="pywin32 security modules unavailable"):
        apply_restrictive_user_permissions(target)

    # 2. Simulate GetFileSecurity returning an unprotected DACL (SE_DACL_PROTECTED=0)
    monkeypatch.setattr(importlib, "import_module", real_import)
    win32security: Any = importlib.import_module("win32security")

    from types import SimpleNamespace

    unprotected_sd = SimpleNamespace(
        GetSecurityDescriptorControl=lambda: (0, 1),
        GetSecurityDescriptorDacl=lambda: None,
    )

    monkeypatch.setattr(win32security, "GetFileSecurity", lambda *_args: unprotected_sd)
    with pytest.raises(McpClientError, match="DACL is not protected"):
        apply_restrictive_user_permissions(target)
