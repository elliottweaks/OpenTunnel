# OpenTunnel — Gemini Project Instructions

**Project:** OpenTunnel  
**Initial release:** v0.1.0 MVP  
**Platform:** Windows 11  
**Future platforms:** Linux and macOS  
**Interface:** Native desktop GUI  
**Language:** Python 3.12+  
**GUI framework:** PySide6  
**Licence:** MIT  
**Development standard:** Production-minded, modular, secure and maintainable.

---

# 1. PROJECT OVERVIEW

OpenTunnel is an open-source desktop application designed to make managing, connecting and securely exposing Model Context Protocol (MCP) servers easier.

The application should provide a clean graphical interface for:

- Managing local MCP servers.
- Starting and stopping MCP server processes.
- Monitoring server health and connection status.
- Connecting local MCP servers to an authenticated HTTP gateway.
- Managing authentication credentials.
- Viewing logs and diagnostics.
- Configuring connection settings.
- Managing multiple MCP server configurations.

The long-term goal is to create a lightweight, reliable and developer-friendly MCP infrastructure application.

OpenTunnel must be a genuine open-source software project, not a demonstration application or a collection of mocked features.

## Core development principle

Every feature must be implemented, tested and verified before being marked as complete.

Never pretend a feature works when it is only a placeholder.

Never use fake connection statuses, simulated server responses or hardcoded dashboard statistics.

---

# 2. DEVELOPMENT RULES

You are the principal software architect and lead developer.

Follow these rules throughout development:

1. Inspect the existing project before changing anything.
2. Never overwrite working code without understanding its purpose.
3. Build incrementally.
4. Keep modules independent and reusable.
5. Avoid unnecessary dependencies.
6. Prefer official SDKs and established libraries.
7. Write automated tests alongside implementation.
8. Handle errors explicitly.
9. Never hardcode credentials or secrets.
10. Never disable security checks to make tests pass.
11. Never claim tests passed without executing them.
12. Never silently remove existing functionality.
13. Document important architectural decisions.
14. Keep the application responsive during background operations.
15. Use type hints throughout the codebase.

Before introducing a dependency, explain why it is required.

Use current stable package versions and verify compatibility using official documentation.

Do not invent APIs or rely on outdated SDK examples.

---

# 3. TECHNOLOGY STACK

Use the following technology stack unless a documented technical limitation requires a change.

| Component | Technology |
|---|---|
| Language | Python 3.12+ |
| Desktop GUI | PySide6 |
| MCP implementation | Official MCP Python SDK |
| Asynchronous operations | asyncio |
| HTTP server | Starlette |
| ASGI server | Uvicorn |
| Configuration | JSON |
| Secure credential storage | OS keyring |
| Testing | pytest |
| Async testing | pytest-asyncio |
| Code quality | Ruff |
| Type checking | mypy or Pyright |
| Packaging | PyInstaller |
| CI/CD | GitHub Actions |
| Version control | Git |

Use the official MCP SDK rather than implementing the MCP protocol manually.

Use the official MCP documentation as the authoritative reference:

https://modelcontextprotocol.io/

https://github.com/modelcontextprotocol/python-sdk

---

# 4. SOFTWARE ARCHITECTURE

Use a modular architecture.

Separate the graphical interface, application logic, MCP connectivity, gateway, authentication and configuration.

Suggested project structure:

```text
OpenTunnel/
│
├── GEMINI.md
├── README.md
├── LICENSE
├── SECURITY.md
├── CONTRIBUTING.md
├── CHANGELOG.md
├── pyproject.toml
├── .gitignore
│
├── src/
│   └── opentunnel/
│       │
│       ├── __init__.py
│       ├── main.py
│       │
│       ├── application/
│       │   ├── lifecycle.py
│       │   └── events.py
│       │
│       ├── core/
│       │   ├── server_manager.py
│       │   ├── connection_manager.py
│       │   ├── process_manager.py
│       │   └── health_monitor.py
│       │
│       ├── mcp/
│       │   ├── client.py
│       │   ├── transports.py
│       │   ├── discovery.py
│       │   └── proxy.py
│       │
│       ├── gateway/
│       │   ├── server.py
│       │   ├── middleware.py
│       │   └── routes.py
│       │
│       ├── security/
│       │   ├── authentication.py
│       │   ├── credentials.py
│       │   └── permissions.py
│       │
│       ├── configuration/
│       │   ├── settings.py
│       │   └── storage.py
│       │
│       ├── logging/
│       │   └── logger.py
│       │
│       └── gui/
│           ├── main_window.py
│           ├── dashboard.py
│           ├── servers.py
│           ├── connections.py
│           ├── security.py
│           ├── settings.py
│           ├── logs.py
│           │
│           └── widgets/
│               ├── sidebar.py
│               ├── status_card.py
│               ├── server_card.py
│               └── dialogs.py
│
├── tests/
│   ├── unit/
│   ├── integration/
│   ├── security/
│   └── gui/
│
├── examples/
│   └── example_mcp_server.py
│
├── docs/
│   ├── ARCHITECTURE.md
│   ├── SECURITY.md
│   ├── INSTALLATION.md
│   └── DEVELOPMENT.md
│
└── .github/
    └── workflows/
        └── ci.yml
```

You may adjust the structure when technically justified, but keep clear separation between application layers.

---

# 5. GUI DESIGN REQUIREMENTS

OpenTunnel must look like a polished modern desktop application.

Do not create a generic default-looking PySide6 interface.

## Visual direction

- Modern dark interface.
- Purple accent colour.
- Minimalist design.
- Clean typography.
- Consistent spacing.
- Rounded panels and controls.
- Subtle borders.
- Clear status indicators.
- Responsive layouts.
- Consistent iconography.

Avoid excessive gradients, visual clutter and unnecessary animations.

## Main application layout

Create a persistent sidebar with:

1. Dashboard
2. Servers
3. Connections
4. Security
5. Activity Logs
6. Settings
7. About OpenTunnel

The main content area should change according to the selected section.

## Dashboard

Display real application information:

- Gateway status.
- Configured MCP servers.
- Active connections.
- Server health.
- Current listening address.
- Recent events.
- Quick actions.

All displayed information must come from actual application state.

## Servers

Provide functionality to:

- Add an MCP server.
- Edit an MCP server.
- Remove an MCP server.
- Start an MCP server.
- Stop an MCP server.
- Restart an MCP server.
- View its connection status.
- View its configuration.
- View its logs.

Support stdio-based servers initially.

Design the architecture so additional transports can be added later.

## Connections

Display:

- Connected MCP clients.
- Connection state.
- Connection duration.
- Associated server.
- Last activity.
- Connection errors.

Do not expose sensitive connection information.

## Security

Provide:

- Generate authentication token.
- Rotate authentication token.
- Revoke authentication token.
- Display authentication status.
- Configure gateway access.
- Explain the security implications of each setting.

Never display an existing secret again after it has been securely stored. Only reveal newly generated credentials once, with an explicit copy action.

## Logs

Include:

- Timestamp.
- Severity.
- Component.
- Event description.

Provide search and filtering.

Never log access tokens, passwords or sensitive environment variables.

## Settings

Include:

- Gateway configuration.
- Application startup behaviour.
- Logging settings.
- Theme settings.
- Configuration location.
- Application version.
- Diagnostic information.

---

# 6. MCP FUNCTIONALITY

MCP support is the core functionality of OpenTunnel.

Use the official MCP Python SDK.

## Initial transport support

Implement:

- stdio transport.
- Streamable HTTP transport.

Do not assume that every transport behaves identically.

Use the correct SDK client and server implementations.

## Server management

Users must be able to configure:

- Server name.
- Executable.
- Command arguments.
- Working directory.
- Approved environment variables.
- Transport type.

Execute configured commands without shell interpolation.

Do not use shell=True.

Validate configuration before launching a process.

## Server lifecycle

Implement:

- Start.
- Stop.
- Restart.
- Health checks.
- Process monitoring.
- Graceful shutdown.
- Error reporting.
- Unexpected process termination detection.

Prevent orphaned subprocesses.

Handle cancellation correctly.

## Tool discovery

When an MCP server connects:

1. Initialise the MCP session.
2. Discover available tools.
3. Record tool names and descriptions.
4. Preserve input schemas.
5. Make available tools accessible through the appropriate gateway.

Do not silently alter tool arguments or schemas.

Handle unsupported schema features explicitly.

## Protocol compatibility

Ensure protocol operations are implemented using the official SDK.

Test:

- Initialisation.
- Capability negotiation.
- Tool discovery.
- Tool invocation.
- Error responses.
- Session lifecycle.
- Connection termination.

Resources and prompts should be designed into the architecture, even if full proxy support is deferred beyond the first MVP.

---

# 7. GATEWAY REQUIREMENTS

The gateway is responsible for exposing configured MCP functionality through an HTTP transport.

## Initial gateway

For the first MVP:

- Use Streamable HTTP.
- Bind to 127.0.0.1 by default.
- Provide configurable local ports.
- Require authentication.
- Support multiple configured upstream servers through a clearly defined routing strategy.
- Provide clean shutdown.
- Provide health monitoring.

The gateway must not be publicly exposed by default.

Do not bind to 0.0.0.0 in the initial release.

Do not instruct users to port-forward their routers.

## Authentication

Use cryptographically secure random tokens.

Use the operating system's secure credential storage.

Requirements:

- Generate sufficiently long random tokens.
- Store credentials securely.
- Support token rotation.
- Support token revocation.
- Reject invalid credentials.
- Use constant-time comparisons where applicable.
- Avoid leaking credentials in exceptions or logs.

Do not invent cryptographic algorithms.

## HTTP security

Implement:

- Request validation.
- Authentication middleware.
- Appropriate request limits.
- Safe error responses.
- Timeouts.
- Secure session handling.
- Origin and DNS rebinding protections where applicable.

Do not assume that binding to localhost alone eliminates every local attack.

## Future remote access

Remote connectivity is a future development phase.

Before implementing public access, perform a separate security design covering:

- TLS.
- Authentication.
- Authorisation.
- Rate limiting.
- Abuse prevention.
- Session management.
- Network exposure.
- Threat modelling.

Never expose an unauthenticated MCP gateway.

---

# 8. SECURITY REQUIREMENTS

Security is not optional.

Treat every configured MCP server as potentially untrusted.

An MCP server process can execute code with the permissions of the user running OpenTunnel.

Implement:

- Input validation.
- Safe subprocess management.
- No shell execution.
- Secure secret storage.
- Restricted environment-variable handling.
- Secure logging.
- Authentication.
- Request timeouts.
- Graceful error handling.
- Dependency auditing.
- Security-focused tests.

Never commit:

- API keys.
- Tokens.
- Passwords.
- Private certificates.
- Personal configuration files.
- Developer credentials.

Add appropriate exclusions to .gitignore.

Use dependency lock files or reproducible dependency constraints for release builds.

Document known limitations honestly.

Do not claim OpenTunnel is secure or production-ready without appropriate testing and review.

---

# 9. PERFORMANCE REQUIREMENTS

OpenTunnel should remain lightweight.

Prioritise:

- Low idle CPU usage.
- Reasonable memory usage.
- Fast startup.
- Responsive GUI.
- Efficient background tasks.
- Minimal unnecessary polling.
- Proper resource cleanup.

Never block the GUI thread with network operations, subprocess waits or long-running tasks.

Use QThread, Qt signals or an appropriately integrated asynchronous execution model.

Do not introduce unnecessary background services.

Avoid running multiple event loops incorrectly.

Measure actual performance rather than inventing benchmark numbers.

---

# 10. CONFIGURATION AND DATA

Configuration should be persistent.

Use a clearly defined configuration schema.

Support:

- Server definitions.
- Gateway settings.
- Application preferences.
- Logging preferences.

Validate configuration on loading.

Handle corrupted configuration files gracefully.

Use safe atomic writes where appropriate.

Keep secrets out of ordinary configuration files.

Provide a way to back up and restore non-secret configuration.

---

# 11. TESTING REQUIREMENTS

Testing is mandatory.

Every major module must have automated tests.

## Unit tests

Test:

- Configuration loading.
- Configuration validation.
- Server management.
- Process management.
- Authentication.
- Token generation.
- Token revocation.
- Gateway configuration.
- Error handling.

## Integration tests

Test:

- Launching a real local test MCP server.
- Establishing a real MCP session.
- Discovering tools.
- Invoking tools.
- Starting and stopping the gateway.
- Authenticated requests.
- Unauthenticated requests.
- Invalid credentials.
- Unexpected process termination.

## GUI tests

Test:

- Application startup.
- Sidebar navigation.
- Server configuration.
- Gateway controls.
- Security controls.
- Error dialogs.
- Application shutdown.

Use a real test MCP server.

Do not substitute mocked success responses for integration tests.

Mocks are acceptable for isolated unit tests when clearly identified.

## Release requirements

Before creating a release:

- Run all tests.
- Run Ruff.
- Run static type checking.
- Check dependency compatibility.
- Check for accidental secrets.
- Test on a clean Windows environment.
- Verify the installer or executable.
- Verify application shutdown.
- Verify configuration persistence.

Report all failures honestly.

---

# 12. DOCUMENTATION REQUIREMENTS

Maintain the following documentation:

## README.md

Include:

- Project description.
- Features.
- Screenshots.
- Installation.
- Requirements.
- Usage.
- Example MCP server.
- Configuration.
- Troubleshooting.
- Development setup.
- Contribution instructions.
- Security limitations.
- Licence.

## ARCHITECTURE.md

Explain:

- Application architecture.
- Module responsibilities.
- Data flow.
- MCP connectivity.
- Gateway design.
- Authentication.
- Process lifecycle.

## SECURITY.md

Explain:

- Supported security features.
- Threat model.
- Known limitations.
- Vulnerability reporting procedure.

## CONTRIBUTING.md

Explain:

- Development setup.
- Coding standards.
- Testing.
- Pull request requirements.
- Issue reporting.

Never claim a feature exists if it has not been implemented.

---

# 13. GITHUB AND OPEN-SOURCE REQUIREMENTS

OpenTunnel must be developed as a genuine public open-source project.

Use the MIT licence unless there is a documented reason to choose another OSI-approved licence.

Repository requirements:

- Clear project description.
- Professional README.
- Licence.
- Contributing guide.
- Security policy.
- Changelog.
- Issue templates.
- Pull request template.
- GitHub Actions CI.
- Versioned releases.
- Reproducible build instructions.

Encourage meaningful external contributions.

Do not manufacture:

- GitHub stars.
- Downloads.
- Contributors.
- Issues.
- Pull requests.
- Usage statistics.

Do not create artificial accounts or fake community activity.

The objective is to create useful software that people independently choose to use and improve.

---

# 14. DEVELOPMENT PHASES

Follow these phases in order.

## PHASE 1 — Project foundation

- Inspect development environment.
- Verify Python installation.
- Create repository structure.
- Set up virtual environment.
- Configure dependencies.
- Establish coding standards.
- Implement application entry point.
- Launch initial GUI.

Acceptance criteria: The application starts without errors and displays its main window.

## PHASE 2 — GUI foundation

- Build sidebar.
- Implement navigation.
- Create dashboard.
- Create server management interface.
- Create settings interface.
- Create logs interface.
- Establish consistent styling.

Acceptance criteria: Every navigation section works and the GUI remains responsive.

## PHASE 3 — MCP server management

- Implement server configuration.
- Implement subprocess lifecycle.
- Implement stdio transport.
- Implement MCP session initialisation.
- Implement tool discovery.
- Implement graceful shutdown.

Acceptance criteria: OpenTunnel can launch a real test MCP server, discover its tools and invoke them.

## PHASE 4 — Gateway

- Implement Streamable HTTP.
- Implement authentication.
- Implement upstream routing.
- Implement connection monitoring.
- Implement error handling.
- Implement shutdown.

Acceptance criteria: An external local MCP client can authenticate and successfully invoke a tool through OpenTunnel.

## PHASE 5 — Security and stability

- Review subprocess handling.
- Review token storage.
- Review HTTP security.
- Review session handling.
- Add security tests.
- Test unexpected failures.
- Check for resource leaks.

Acceptance criteria: All defined security and integration tests pass.

## PHASE 6 — Packaging

- Configure PyInstaller.
- Build Windows executable.
- Test on a clean Windows installation.
- Verify dependencies are included.
- Verify configuration storage.
- Test application startup and shutdown.

Acceptance criteria: Another Windows user can install and run OpenTunnel using the documented procedure.

## PHASE 7 — Public release

- Finalise documentation.
- Add screenshots.
- Review licence.
- Check Git history for secrets.
- Run complete CI pipeline.
- Publish v0.1.0 or v1.0.0 according to actual maturity.

Do not label an early developer preview as production-ready.

---

# 15. GEMINI WORKING METHOD

Work in small, controlled implementation steps.

At the beginning of each phase:

1. Inspect the current repository.
2. Identify existing functionality.
3. Identify missing functionality.
4. Explain the implementation plan.
5. List files that will be created or modified.

During implementation:

1. Implement one logical component at a time.
2. Run relevant tests.
3. Fix errors before proceeding.
4. Keep documentation updated.
5. Avoid unnecessary refactoring.
6. Preserve working functionality.

At the end of each phase, report:

- What was implemented.
- Files created.
- Files modified.
- Tests executed.
- Test results.
- Known issues.
- Remaining work.

Do not mark a phase complete until its acceptance criteria have been demonstrated.

If a test fails, investigate the actual cause.

Do not disable tests, weaken assertions or hide errors to make the build appear successful.

If an architectural decision is unclear, explain the options and recommend the safest maintainable solution.

---

# 16. FIRST TASK — BEGIN DEVELOPMENT

Start by inspecting the existing Windows development environment.

Check:

- Python version.
- Git installation.
- Available disk space.
- Project directory.
- Existing Git repository.
- Available development tools.

Then:

1. Create the OpenTunnel project directory.
2. Initialise the Git repository if necessary.
3. Create the proposed directory structure.
4. Configure pyproject.toml.
5. Create the initial README.
6. Create the MIT licence.
7. Configure Ruff and pytest.
8. Create the initial PySide6 application.
9. Implement the main window and sidebar.
10. Run the application and verify it opens.

Do not attempt to implement the entire application in one response.

Build the foundation, verify it, and then proceed to the next phase.

**First milestone: A working OpenTunnel desktop application with a polished GUI, a clean project structure and a passing initial test suite.**

---

# FINAL DEVELOPMENT PRINCIPLE

OpenTunnel should become a genuinely useful contribution to the open-source MCP ecosystem.

Prioritise:

1. Correctness.
2. Security.
3. Reliability.
4. Performance.
5. Maintainability.
6. User experience.
7. Community adoption.

Never sacrifice the first five to rush a release.

Build software that developers will genuinely want to use, recommend and contribute to.