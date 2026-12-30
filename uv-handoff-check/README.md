# UV Handoff Check · 0.1.1

[中文使用说明](README.zh-CN.md)

A no-install, offline, read-only preflight for handing off an **unpacked Keil MDK .uvprojx tree**. Is the startup file in the handoff? Will a Windows-tolerated spelling work on a case-sensitive runner? Can two targets overwrite the same output? This is an independent tool, not a compiler, converter or complete build validator.

## Try it (Python 3.10+)

```sh
python uvhandoff.py examples/good --fail-on warning
python uvhandoff.py examples/bad --json
python uvhandoff.py examples/good/MDK/Demo.uvprojx --root examples/good
python -m unittest discover -s tests -v
```

The first example returns 0, the bad example returns 1 and has nine findings. For your own handoff, unzip it yourself into an isolated directory and pass **that directory**, or select one project and its whole package root. The tool does not unzip, upload, rewrite or compile anything. Relative references originate at each project directory, not the shell working directory. A parent such as `../Firmware` may be valid inside the selected package.

Exit 0 = no findings at or above the selected threshold; 1 = findings at/above it; 2 = unusable/unsupported input, no complete result. Default threshold is error; use `--fail-on warning` in a strict CI gate. `--json` returns a compactly structured report with target index and name, field, code, severity, reference and correction detail; input errors have an `input_error` field instead. Repeated targets may report the same physical dependency independently. Backslashes, forward slashes and mixed separators are interpreted as Windows path syntax; backslashes alone are not defects.

## What it checks

| Family | Typical finding | What to do |
|---|---|---|
| References | missing-file, missing-directory, wrong-kind, missing-path-field | Restore the file, choose its actual project-relative location, or remove a stale reference. The scanner never guesses by basename. |
| Spelling | case-mismatch, ambiguous-case | Use the spelling on disk; rename conflicting entries. Even an exact spelling is ambiguous if two names differ only by case. |
| Boundaries | machine-path, outside-root, link-skipped, dynamic-path, unsupported-path, unreadable-dir | Include permitted dependencies below the package boundary; explicitly document packs or external prerequisites. No expansion or outside lookup. |
| Output | shared-output-dir, output-name-overlap | Give each target its own objects directory, or deliberately handle overlapping base names. Outputs don't have to exist yet. |
| Objects | object-stem | Distinct active source paths share a stem. µVision may index names; this is not a compile-error assertion. Inspect post-build scripts and map consumption. |

Scope: grouped `FilePath` entries, including non-compiled files; explicit C/assembler `IncludePath` under target `TargetArmAds/*/VariousControls` (semicolon lists), and explicit `OutputDirectory` / literal `OutputName` under `TargetCommonOption`. Object-stem is an extension-based heuristic for .c/.cc/.cpp/.cxx/.s/.asm, not an object-name emulator. Only explicit group/file `IncludeInBuild=0` exclusions are skipped; complex option inheritance is out of scope. Output overlaps include multiple projects under the same scan root. If an output field is missing, this version does not guess the IDE default. No quote-aware handling of semicolons inside a filename.

**Do not interpret “0 findings” as build success.** The tool neither verifies XSD conformance nor interprets RTE/pack/device requirements, transitive C includes, scatter scripts, generated files, per-file include flags, raw compiler switches, linker options, board hardware or file contents. Generated files not present may be reported missing. Target labels/project-relative paths can be sensitive; inspect before sharing any report. Local absolute/external references are withheld. Links/reparse points are skipped, not interpreted as missing physical files. Use a stable, trusted unpacked tree (not a concurrently modified or hostile filesystem); this is not an archive sanitizer, forensic sandbox, or a replacement for a clean MDK build. Case folding approximates Windows; not exact for all Unicode/NTFS cases.

Inputs: regular UTF-8 XML (BOM OK), 4 MiB/project, no DTD or entity declarations, bounded depth (96), up to 60,000 XML nodes, 256 projects per scan and bounded directory enumeration (100,000). Hidden VCS directories .git/.svn and __pycache__ are skipped in discovery. Code never opens the payload of a referenced C/header/binary file. It reads project XML and directory/stat metadata only; it does not execute pre/post-build programs, network requests or child processes.

## Why this exists / non-goals

* [Keil: Building a project](https://www.keil.com/support/man/docs/uv4cl/uv4cl_ca_buildproject.htm) describes missing-path build diagnostics; [adding project files](https://www.keil.com/support/man/docs/uv4/uv4_ca_sourcefiles.asp) explains the indexing of duplicate source names.
* [Keil: Arm compiler output settings](https://www.keil.com/support/man/docs/uv4/uv4_dg_adsout.asp) documents output directories; two handoff targets can point at the same location. That is a risk signal, not proof that two builds interfered.
* [ST community: changing computers](https://community.st.com/others-stm32-mcus-related-142/cube-mx-and-keil-cannot-read-project-error-70657) illustrates a real handoff symptom, **not** a diagnosed instance of any specific scanner rule or proof of adoption.
* [Arm's uv2csolution](https://arm-software.github.io/MDK-Toolbox/04_uv2csolution/) converts projects to CMSIS solution format. This tool instead **preserves** the original project and checks package-local evidence; use the official converter if migration is your goal.

All bundled fixtures and test source files are synthetic and not buildable MCU board projects. No source from the public acceptance sample, lab assignments, pack or vendor SDK is bundled.
