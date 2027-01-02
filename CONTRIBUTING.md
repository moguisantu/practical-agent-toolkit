# Contributing

Practical Agent Toolkit is maintained as one repository. The main embedded
workflow is the read-only Keil handoff preflight; the existing local tools and
skills remain supported.

## Report something reproducible

Use the GitHub issue form. Include the tool and exact version/commit, OS and
Python/Node versions, what you expected and observed, and a minimal **synthetic**
input. For a Keil handoff, name the original toolchain (C51 or MDK), a path
shape, and the relevant small XML fields with private values replaced. Do not
upload proprietary firmware, class assignments, real invoices or recordings,
credentials, or the raw scan report if it contains private filenames.
A path warning is not proof of a compiler failure; say if you also tested a
clean build or only inspected files. Feature requests are welcome if you can
describe the real task and what is currently missing.

## Make a focused patch

Keep one change per pull request, preserve public command/JSON/exit-code
contracts or document migrations, explain why the change matters, and add a
regression case against the actual entry point. Run, as appropriate:

- Keil checker: `python -m unittest discover -s uv-handoff-check/tests -v`.
- Existing local tools: `python check.py`; optional offline UI:
  `python check.py --browser` with Playwright + Chromium installed.
- Skills: follow the pinned test dependency instructions in the README and run
  `python tests/check_agent_skills.py`.

For changes to packaging, install from a clean checkout into a disposable
environment and run `uvhandoff --version` and a real example. Report actual
results and skipped tests; never claim a Keil build unless it was run.
See [security guidance](SECURITY.md) for sensitive reports.

By submitting a contribution, you represent that you may distribute it under
this repository's [MIT license](LICENSE). Identify any third-party material
and its terms. Synthetic tests and public references are not user testimonials.
Do not file invented adoption, benchmark, or feedback claims.
