# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Fixed

- MCP package requires `fastmcp>=3.0.0`, the first release with the `list_tools()` call the tests use. `MockProvider` output now honors `const`, `allOf`, string length, list length and numeric bounds, and handles self-referencing models. `narratological.llm.providers` is type-checked again.
- MCP server: `diagnose_script` and `consult_script_doctor` no longer pass `model=None` or a `model` argument to `MockProvider`, preserving default provider models and letting `provider="mock"` run cleanly; `MockProvider` now resolves `$ref` sub-models in structured output schemas; `scripts/test_mcp_smoke.py` now uses FastMCP's `list_tools()` API and verifies all four tools instead of silently accepting an empty tool list.
- Fountain parser: uppercase action is no longer read as a character cue. A cue now needs an empty line before it (a scene heading counts) and a line under it; `!` forces action; `@` cues may be mixed case; extensions may be lowercase.

### Added

- Platinum Sprint: CI/CD workflow, standardized badge row, ADR documentation
- Initial CHANGELOG following Keep a Changelog format
- Claude Desktop project intake: 52 files, 27 conversation threads (119 files total)
- `docs/plans/there+back-again.md`: exhaustive macro→micro→macro roadmap

### Changed

- CI: Release Drafter v8, with its config moved to the `when` and `version-resolver` category form; same labels and version bumps
- README.md: fix study count (28), expand repo layout to all 13 spec directories, add Protocol Framework section, add Project History section, link roadmap from closing line

## [0.1.0] - 2026-02-11

### Added

- Initial public release as part of the organvm eight-organ system
- Core project structure and documentation
- README with portfolio-quality documentation

[Unreleased]: https://github.com/a-organvm/narratological-algorithmic-lenses/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/a-organvm/narratological-algorithmic-lenses/releases/tag/v0.1.0
