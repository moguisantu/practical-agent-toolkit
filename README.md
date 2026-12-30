# Practical Agent Toolkit / 实用小工具集

Three portable Agent Skills and three small local-first tools that work on files you choose. No accounts, external model calls or agent platform required. The tools include a project handoff checker, notice comparison and teaching-recording review. The installable skills cover receipts, document revisions and support logs. Examples are synthetic.

## Agent Skills / 可安装技能（MIT）

Portable [Agent Skills](https://agentskills.io/specification) for recurring practical tasks. Each skill includes its instructions, standalone scripts, MIT notice and runnable synthetic tests. No built-in cloud integration or account access.

| Skill | Real use case / 实际场景 | Example request / 示例 |
| --- | --- | --- |
| [Reconcile receipts](skills/reconcile-receipts/SKILL.md) | Receipt reconciliation, expense report matching, duplicate/ambiguous card charges, currency and receipt totals / 收据报销对账、同额消费与小票金额核算 | “Match my receipts with this posted card statement and show unresolved items.” / “核对这两份流水，列出没对上的收据。” |
| [Document revision diff](skills/document-revision-diff/SKILL.md) | Compare two PDF, DOCX, Markdown or text versions; quote deadlines, amounts and obligations with source locations / 课件大纲、手册、新旧政策和条款差异 | “Compare the old and new syllabus and quote what changed with page or line evidence.” / “这两个版本改了哪些截止日期和金额？” |
| [Redact support logs](skills/redact-support-logs/SKILL.md) | Privacy-preserving diagnostic outline from curl/HTTP, SSH and Python tracebacks; omit unknown text, not a general anonymizer / 日志脱敏、排错分享前隐藏凭据 | “Make a local diagnostic outline from these SSH errors before I share my bug report.” / “帮我把日志整理成不暴露令牌和路径的排错摘要。” |

### Install / 安装

Review the entire skill directory before installing or executing scripts. GitHub CLI's skill commands are preview features (2.90.0+; local installation tested with 2.108.0). To preview and install **one** skill into a Codex project, run inside your own Git project:

```sh
gh skill preview moguisantu/practical-agent-toolkit reconcile-receipts
gh skill install moguisantu/practical-agent-toolkit reconcile-receipts --agent codex --scope project
```

Replace `reconcile-receipts` with either of the other two exact skill names. For reproducible installation, use the desired repository commit SHA as an explicit `--pin` value. Alternatively, download the source archive, inspect and copy the **whole** chosen `skills/<name>/` directory to your project's `.agents/skills/<name>/` (or `~/.agents/skills/<name>/` for personal use). Do not overwrite an existing skill without review. In Codex, invoke `$reconcile-receipts` explicitly if it is not selected automatically. Other hosts have their own installation paths; consult their docs. A plain checkout in `skills/` is not itself an installed Codex skill.

中文：安装前阅读整个技能目录；在自己的 Git 项目内运行安装命令，或下载后复制选中的完整技能目录到项目的 `.agents/skills/`。不要只复制 SKILL.md，因为会漏掉本地代码。重新载入后可用 `$技能英文名` 显式调用。无需上传个人收据、私密文档或原始日志到公开仓库。

Sources: [GitHub CLI skill installation](https://cli.github.com/manual/gh_skill_install), [Codex skill locations and invocation](https://learn.chatgpt.com/docs/build-skills). GitHub source is public; availability in an agent's local picker depends on installation. This project does not guarantee search indexing, automatic selection, or package-directory placement.

### Verify / 验收

Run from the repository root (Python 3.10+, plus optional `pypdf` for selectable-text PDF tests):

```sh
python tests/check_agent_skills.py
```

This validates the shipped frontmatter, checks standalone MIT notices and relative references, copies each skill into an isolated project skill directory, and runs its unit and CLI tests. PDF extraction requires `pypdf` separately; scanned pages and OCR are intentionally out of scope. The CI also runs PDF tests with the pinned optional reader on Python 3.13. No real receipts, documents, logs or credentials are bundled. Automated checks do not certify an agent's future reasoning, document completeness, reconciliation correctness for unreviewed data, or the safety of publishing a redacted file.

## Three local tools / 原有三个离线工具

| Pick a tool | What you get | What it does **not** do |
| --- | --- | --- |
| [Notice Diff / 通知对照台](notice-diff/README.md) | Paste two short, labeled Chinese notices. See old/new values with the source phrases; unclear updates are held for review. | Does not read group chats or write to a real calendar. A matching title does not establish event identity. |
| [Math Listening Review / 听题](math-listening-review/README.md) | Turn a timed SRT, PCM WAV and optional cue-aligned transcript into an offline listening queue. Jump straight to a sentence with a possible negative-sign or terminology change. | Does not generate or transcribe audio, judge pronunciation, or certify that an unflagged phrase is correct. |
| [UV Handoff Check / Keil 工程交接体检](uv-handoff-check/README.md) | Scan an unpacked `.uvprojx` project for missing files, mismatched path case and conflicting output directories. | Does not compile, check vendor packs or prove that firmware will run. |

### Try it / 马上试用

* **通知**：双击 [通知对照台.html](notice-diff/通知对照台.html)，点「载入示例」再点「核对变化」。演示会找出读书会从 12 月 30 日晚改到 31 日晚，并保留原句。普通口语或身份不明确时，可能只能得到「待确认」。
* **数学配音**：在 `math-listening-review/` 运行下面两行，打开输出的 `review.html`，选择同一份 WAV。夹具是静音，只演示时间定位；听审真人配音时换成自己的 WAV、字幕和口播转写。
* **Keil**：从仓库根目录运行下面最后一行。示例的工程文件名拼错、启动文件遗漏等问题会按目标列出；样例非可烧录固件。

```sh
# From math-listening-review/: make a synthetic timed sample, then a local report
python fixture.py demo-input
python review.py demo-input/fixture.srt demo-input/fixture.wav demo-output --side demo-input/side.json
# From the repository root: investigate deliberately incomplete project contents
python uv-handoff-check/uvhandoff.py uv-handoff-check/examples/bad --json
```

The last command intentionally reports issues (exit 1). For a clean example, replace `bad` with `good`. For command-line notice comparison: `node notice-diff/scripts/compare.js notice-diff/example.json`.

### Check the release / 怎么复验

Use Python 3.10+ and Node.js 18+. From the repository root run **`python check.py`**. It exercises all three real CLI entry points and component regression suites using temporary, synthetic inputs. No pip/npm downloads or network needed. Optional: `python check.py --browser` also checks the two HTML interfaces using locally installed Python Playwright and Chromium; set `CHROMIUM_EXECUTABLE` if needed.

The CI entry point `python tests/test_check_output.py` runs that same full check with a simulated Windows code-page-1252 output pipe and verifies the Chinese text survives as UTF-8. 旧编码终端的验收覆盖真实子工具输出，不会把汉字改成问号。

### Privacy, status & license / 隐私、状态与授权

实验性工具，不代表已验证真实用户需求。选择的通知、字幕和工程名有可能出现在导出的报告中；**本地生成不代表适合公开转发**。本仓不包含真实通知、录音、用户生成的报告、实验室代码或第三方固件。示例 WAV 由脚本临时生成，不随仓库分发。

Maintainer: [moguisantu](https://github.com/moguisantu). Developed and tested with AI assistance. Original code and documentation are [MIT](LICENSE). The optional ttsproof JSON interface is independent; see [attribution and scope](THIRD_PARTY.md). No official affiliation with any referenced project or vendor.
