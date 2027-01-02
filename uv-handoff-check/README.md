# UV Handoff Check · 0.2.0

[中文使用说明](https://github.com/moguisantu/practical-agent-toolkit/blob/main/uv-handoff-check/README.zh-CN.md)

An offline, read-only preflight for **unpacked Keil C51 `.uvproj` and Arm
MDK `.uvprojx` projects**. Before sending embedded code to another person:
are the package-local sources, include directories and explicitly configured
linker files available? Will Windows-tolerated casing work on a case-sensitive
runner? Are output targets separated? Which target, MCU and toolchain does the
project declare?

Not a compiler, project converter, archive installer, or build certification.

## Quick start (Python 3.10+)

From the **repository root**, in an activated virtual environment:

```sh
python -m pip install .
uvhandoff --version
uvhandoff uv-handoff-check/examples/c51 --fail-on warning
uvhandoff uv-handoff-check/examples/good --fail-on warning
uvhandoff uv-handoff-check/examples/bad --json
```

The two good examples return 0; the bad example returns 1 and contains nine
findings. The installed package provides `uvhandoff` and `keil-handoff` with
no runtime dependencies. A wheel built from the repository is equally usable
offline: `python -m pip install --no-deps /path/to/the-wheel.whl`.
There is no assumption of a PyPI-hosted package. The source distribution contains only the standalone checker, its tests/examples and documentation; the full repository includes the other tools.

No-install use still works:

```sh
python uv-handoff-check/uvhandoff.py uv-handoff-check/examples/c51
python uv-handoff-check/uvhandoff.py path/to/unpacked-project
python uv-handoff-check/uvhandoff.py path/to/package/MDK-ARM/Demo.uvprojx --root path/to/package
python -m unittest discover -s uv-handoff-check/tests -v
```

For your actual handoff, unzip it yourself and pass the **complete package
directory**, or select a project and use `--root` for the complete package root.
The tool does not unzip or modify anything. Paths are relative to the project
directory, not the shell working directory. For example, `../Firmware` is a
valid dependency if it stays inside the supplied package.

## Read the output

Exit 0 = no findings at or above the chosen threshold; 1 = threshold reached;
2 = unusable or unsupported input (no complete result). The default threshold
is error; use `--fail-on warning` to gate a CI handoff on portability warnings.
Add `--json` for machine-readable results with version, project count, counts
of scanned fields, target inventory, and findings (severity, code, project,
target name/index, field, reference, detail). The new `targets` array is
additive; existing keys and finding codes remain. Input errors have
`input_error` rather than a partial clean report.

Example workflow: resolve the reported missing source/include files first;
then unify actual spelling; review absolute references or pack tokens on the
destination machine; finally run a clean Keil Rebuild and hardware tests.

| Family | Typical finding | What to do |
|---|---|---|
| References | missing-file, missing-directory, wrong-kind, missing-path-field, empty-linker-input | Restore the actual file or directory, correct its relative path or remove the stale reference. If custom linker input is enabled, supply the configured file. Never guess by basename. |
| Case | case-mismatch, ambiguous-case | Match exact names on disk; resolve two entries differing only by case. |
| Portability | machine-path, outside-root, dynamic-path, unsupported-path, link-skipped, unreadable-dir | Include permitted dependencies inside the package; document external pack or toolchain prerequisites. External path values are withheld. |
| Target metadata | conflicting-toolset, toolset-mismatch | Inspect inconsistent C51/Arm blocks or declared toolset. The inventory shows project declarations, not installed compiler/pack versions. |
| Outputs | shared-output-dir, output-name-overlap | Separate target output directories/base names. The output directories need not exist yet. |
| Object names | object-stem | Review scripts or map consumers when distinct sources share a stem. µVision may index duplicate object names; this is not a build-error assertion. |

## Explicitly checked fields

- Grouped `FilePath` entries in both formats, including non-compiled file
  references. Object-stem is an extension heuristic for C/C++/assembly
  (.c/.cc/.cpp/.cxx/.s/.asm/.a51), not a linker implementation.
- Explicit target C/assembler `VariousControls/IncludePath`: MDK
  `TargetArmAds`, C51 `Target51`; selected explicit group/file
  `GroupArmAds`, `FileArmAds`, `Group51`, `File51` equivalents. Explicit
  `IncludeInBuild=0` group/file entries are skipped. The tool does not evaluate
  complex option inheritance, conditional build logic or effective flags.
- Target common include and library paths and Arm linker library search paths.
  Semicolon-separated lists accept fully double-quoted literal elements;
  unterminated quotes are not guessed. Library names found only in raw linker
  options are not guessed to be package paths.
- MDK `LDads/ScatterFile` when not marked auto-generated by `umfTarg=1`;
  explicitly enabled `LinkerInputFile` and C51 `Lx51/LinkerCmdFile`. Saved
  inactive linker values (`useFile=0`) are ignored. Generated dependencies
  that do not yet exist may be reported missing.
- Target common explicit `OutputDirectory` and literal `OutputName`; no
  guess at implicit IDE defaults. Overlapping outputs may span projects.
- Explicit `ToolsetName`, `Device`, `Vendor`, `PackID`, available
  `pCCUsed` numeric compiler code and `uAC6` flag. Only short safe labels and
  numeric codes are shown; `arm_compiler=not-6` means only that the AC6 flag is off, not a verified AC5 version. Unknown values stay empty or withheld. No chip
  identification or toolchain/pack installation validation.

**Important:** does not parse C includes, vendor pack paths, transitive
dependencies, IDE-managed startup/register templates, RTE generated instances,
raw flags, effective per-file options, linker script contents, memory layout,
hardware, or project XSD conformance. No device database or compiler launched.
An exit 0 is **not** evidence of a successful build or a flashable program.

Input boundaries: regular UTF-8 (BOM permitted), UTF-16 with BOM or explicitly
declared GBK/GB2312/GB18030/CP936/ASCII XML; unsupported encodings, DTD/entity
declarations and NUL input are rejected. Maximum 4 MiB XML, depth 96, 60,000
nodes, 256 projects and 100,000 reference/directory/finding/target inventory limits. Windows path casefold
approximates NTFS and does not emulate all Unicode/path semantics. Links and
reparse points within the supplied stable unpacked tree are not followed.
No source contents are read. No network, process execution or project writes.
Do not treat it as a hostile-archive sandbox or as protection from concurrent
filesystem changes. Project/relative filenames and target labels may still be
private; inspect reports before sharing.

## Real project samples and provenance

See [reproducible sample scan](https://github.com/moguisantu/practical-agent-toolkit/blob/main/docs/keil-acceptance.md) for exact public
upstream revisions and classifications. Source files are **not** bundled; the
local demos are synthetic filename fixtures, not buildable MCU projects.

References for the checked concepts:
[Keil C51 target options](https://www.keil.com/support/man/docs/uv4cl/uv4cl_dg_target51.htm),
[Keil Cx51 compiler include paths](https://www.keil.com/support/man/docs/uv4cl/uv4cl_dg_c51.htm),
[Keil linker control files](https://www.keil.com/support/docs/1308.htm),
[Arm linker settings](https://www.keil.com/support/man/docs/uv4/uv4_dg_adsld.asp),
[Keil adding source files](https://www.keil.com/support/man/docs/uv4/uv4_ca_sourcefiles.asp).
For conversion to CMSIS solutions, see [Arm uv2csolution](https://arm-software.github.io/MDK-Toolbox/04_uv2csolution/); this checker instead preserves original project files.

[Feedback](https://github.com/moguisantu/practical-agent-toolkit/blob/main/CONTRIBUTING.md) · [Security](https://github.com/moguisantu/practical-agent-toolkit/blob/main/SECURITY.md) · [Changes](https://github.com/moguisantu/practical-agent-toolkit/blob/main/CHANGELOG.md) · [MIT](https://github.com/moguisantu/practical-agent-toolkit/blob/main/LICENSE)
