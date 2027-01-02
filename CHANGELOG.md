# Changelog

All dates and versions refer to repository releases unless stated otherwise.
The standalone Keil CLI has its own version, shown by `uvhandoff --version`.

## Unreleased — candidate for repository v0.4.0 / CLI 0.2.0

- Installable zero-runtime-dependency `uvhandoff` and `keil-handoff` commands
  from a local source checkout or built wheel; the original script still works.
- Discover Keil C51 `.uvproj` and Arm MDK `.uvprojx` together. Check C51
  include directories, active command files, explicit MDK scatter/linker files,
  and selected group/file include fields. Preserve existing path boundaries.
- Inventory target toolset, device, pack ID and available compiler flags in
  text/JSON; report inconsistent toolset declarations, not installed versions.
- Read supported UTF-8, BOM UTF-16 and explicitly declared GBK-family XML
  while rejecting DTD/entity declarations. Interpret quoted include lists.
- Add independent synthetic C51 and MDK regression cases and instructions to
  repeat the public upstream sample scan. Add build/install and browser CI
  checks, contribution/security documentation and an issue form.

The six existing Agent Skills and other local tools retain their entrypoints.
Neither clean handoff-check results nor these tests imply a successful embedded
build, working board, or approval to redistribute a third-party project.

## [0.3.0](https://github.com/moguisantu/practical-agent-toolkit/releases/tag/v0.3.0) — 2026-12-30

- Added local citation verification, AI JSON/JSON Schema validation and Git
  test-evidence checks, with platform-aware tests and test dependency hashes.

## [0.2.0](https://github.com/moguisantu/practical-agent-toolkit/releases/tag/v0.2.0) — 2026-12-30

- Published the original three local workflows and three portable Agent Skills.
- Added offline regression checks and preserved UTF-8 diagnostic text on Windows.
