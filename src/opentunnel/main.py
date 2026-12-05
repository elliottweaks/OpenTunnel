"""Application entry point for OpenTunnel."""

from __future__ import annotations

import sys
from collections.abc import Sequence

from PySide6.QtWidgets import QApplication

from opentunnel import APP_NAME, __version__
from opentunnel.application.events import AppState
from opentunnel.configuration.storage import ConfigStorage
from opentunnel.gui.icons import create_app_icon
from opentunnel.gui.main_window import MainWindow
from opentunnel.gui.theme import build_stylesheet
from opentunnel.mcp.client import cleanup_abandoned_stderr_logs
from opentunnel.security.credentials import KeyringCredentialStore


def create_application(argv: Sequence[str] | None = None) -> QApplication:
    """Create and configure the Qt application instance."""
    args = list(sys.argv if argv is None else argv)
    app = QApplication(args)
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setOrganizationName(APP_NAME)
    app.setStyle("Fusion")
    app.setWindowIcon(create_app_icon(32))
    app.setStyleSheet(build_stylesheet())
    return app


def main(argv: Sequence[str] | None = None) -> int:
    """Launch the OpenTunnel desktop GUI and return the process exit code."""
    app = create_application(argv)
    cleanup_abandoned_stderr_logs()
    state = AppState(storage=ConfigStorage())
    credential_store = KeyringCredentialStore()
    window = MainWindow(state=state, credential_store=credential_store)
    if state.settings.start_minimized:
        window.showMinimized()
    else:
        window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
