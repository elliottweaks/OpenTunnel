## Description

<!-- Concisely explain what this pull request changes and why. -->

## Related Issue

<!-- Reference any related issue (e.g. Fixes #123 or Relates to #123). -->

## Security Implications

<!-- Briefly describe any impact on authentication, keyring storage, localhost-only policy, session isolation, subprocess execution, stderr/log redaction, or configuration backups. Write "None" if strictly non-security (e.g. docs/styling). -->

## Checklist

- [ ] Tests added or updated to cover the new behaviour or bug fix
- [ ] Full test suite passes locally (`pytest -v`)
- [ ] Headless GUI tests pass (`QT_QPA_PLATFORM=offscreen pytest tests/gui/ -v`)
- [ ] Ruff lint and format checks pass (`ruff check .` and `ruff format --check .`)
- [ ] Strict Mypy passes (`mypy`)
- [ ] Dependency integrity check passes (`python -m pip check`)
- [ ] Documentation updated (`README.md`, `docs/`, `SECURITY.md`, or `CHANGELOG.md`) where applicable
- [ ] Security implications reviewed (localhost-only, `shell=False`, fail-closed credentials/ACLs, `sdk_compat.py` isolation)
- [ ] Confirmed no bearer tokens, secrets, credentials, local config files, or temporary artifacts are included
