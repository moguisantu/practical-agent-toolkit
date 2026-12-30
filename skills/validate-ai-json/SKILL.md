---
name: validate-ai-json
description: Check JSON returned by an LLM or tool before using it in a workflow. Detect duplicate keys, nonfinite numbers, truncated responses, trailing prose, Markdown wrappers and JSON Schema 2020-12 mismatches offline. Return a safe JSON Pointer or syntax position and a correction prompt, without changing data. 校验大模型结构化输出，定位字段类型、缺项或 JSON 格式错误，不猜值、不修写原文。
license: MIT
---

# Validate AI JSON / 校验 AI 输出的 JSON

Use the local checker when a model returns a receipt, extraction result or tool argument that *looks* like JSON but may break the next step. It reads its inputs and prints one report; it never runs their contents or calls another model.

**Quick start** (from this skill directory, Python 3.10+):

```sh
python scripts/validate.py examples/wrong-type.json --schema examples/receipt.schema.json
python scripts/validate.py examples/valid.json --schema examples/receipt.schema.json
```

The first exits **1**: the supplied contract expects an integer at `/items/0/quantity`. The script does not turn `"2"` into `2`. The second exits **0** with `"checked":"syntax_and_schema"`. To check syntax without dependencies use `python scripts/validate.py response.json`; use `-` instead of the filename for piped UTF-8. On Windows, `py -3` can replace `python`; reading the file directly avoids terminal encoding changes.

**When a user asks for validation:**

1. Use the exact original response and the **user's trusted local schema** if supplied. Do not derive a contract from one output and call it validation. Syntax-only is not schema validation, and neither proves a fact is true or an action is authorized.
2. For schema mode, the environment needs the version in `requirements.txt`. Install into an appropriate environment only if authorized; for offline setup use predownloaded compatible wheels (including dependencies) with `python -m pip install --no-index --find-links WHEEL_DIRECTORY -r requirements.txt`. Validation itself needs no network.
3. Report the first failing constraint or 1-based syntax line/column. A JSON Pointer of `""` means the root; `pathRedacted: true` means it names only the nearest safe ancestor. The optional `missingPointer` names the expected **absent** member. Share the report, not the original payload. The supplied correction prompt is text to review/copy, **not** an instruction to transmit anything or retry automatically.
4. Keep the original. Do not silently pick the last duplicate, invent missing fields or coerce a type. If asked to accept a fenced block, add `--unwrap-fence` for **one complete, standalone** JSON fence only. Extra prose and multiple blocks still fail. `unwrappedFence` on success documents that the original was not bare JSON.

**中文速读：** 有 Schema 就按调用方的契约校验；没有就只说“语法通过”。例如小票数量是字符串但契约要求整数，报告会指出 `/items/0/quantity`，不会替你改数据。退出码 **0**＝按所选模式通过，**1**＝格式或契约不符合，**2**＝未完成校验（依赖、资源上限、Schema 或文件问题），不要把 2 当作通过。修正提示不会自动发送给模型。需要检查多处错误时，先在数据源修正首处、再验证。

For exact limits, privacy behavior, supported references and the official specification links, see [validation profile](references/profile.md). To run the synthetic tests with the optional dependency installed: `python -B -m unittest discover -s tests -v`.
