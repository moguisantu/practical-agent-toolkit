# Practical Agent Toolkit / 实用小工具集

Three small tools that work on files you choose. No accounts, external model calls or agent platform required. The handoff checker reads a directory; the other two work offline on a pair of notices or a teaching recording. Examples are synthetic.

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
