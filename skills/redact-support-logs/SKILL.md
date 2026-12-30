---
name: redact-support-logs
description: "Create a local redacted diagnostic outline before attaching curl/HTTP logs, OpenSSH errors, or a Python traceback to a bug report or support ticket. Use for 日志脱敏、SSH 报错打码、共享日志前隐藏令牌. Preserve event order without copying free text; not for raw HAR, repository secret scanning, or faithful scrubbing of arbitrary logs."
license: MIT
---

# Redact support logs

When someone asks “Can I post this error without exposing the token?”, make a **new diagnostic outline**, not a modified original. The outline can show that two requests used the same route and got different results without revealing the route, user, cookie, or response body.

**Requirements:** Python 3.10+ (standard library only) and a trusted local filesystem supporting hard links.

## Run locally

1. Locate the **smallest relevant UTF-8 text excerpt**, already authorized by the user. Prefer a path on their own device. Do not ask them to paste a raw log into a chat, upload it, run a remote service, or share screenshots. If only cloud execution is available and the raw log is local, give the command to run locally.
2. Choose an **unused** output filename in a private, trusted directory (not a shared or cloud-synced folder). The source should be a stable export, not a live production log. Do not use an untrusted or publicly writable path.
3. Run the bundled script with the path to this installed skill:
   
   ```sh
   python3 "/path/to/redact-support-logs/scripts/redact.py" "./support.log" --out "./support-outline.txt"
   ```
   
   On Windows use `py -3` instead of `python3`. The command does not install dependencies, print the log, upload anything or replace an existing file. An unsupported format, blocked path, malformed encoded block/terminal styling, invalid arguments, or exceeded limit returns a nonzero exit code. Do not fall back to forwarding the raw file.
4. Review **only the new file** locally. Check the sequence against what the reporter wants to disclose. If the output is insufficient, ask which **non-sensitive fact** is needed (e.g., whether authentication failed before the request), not for the original log. Do not send or publish either file without separate authorization.

## Read the result

Input line numbers and omitted spans refer to the source excerpt. HTTP method/status, repeated route and traceback file aliases, selected SSH stage labels, and allowlisted Python exception classes may be retained. All aliases reset each run. Timestamps, paths, hostnames, free-form messages, response bodies, and Python source line numbers are **not copied**. Unknown text is omitted even when it appears harmless. Ambiguous protocol-like text inside an active traceback is withheld. A chain marker needs an observed preceding exception rather than an isolated message.

Example: two `GET`s against the same path with different query strings in a supported access log might produce:

```text
L1 | HTTP GET route-1 -> 401
L2 | credential/config field omitted
L3 | HTTP GET route-1 -> 200
```

That is a useful authentication timeline, **not proof of the root cause**, and not a claim that the original contained no other credentials. The remaining status codes, order, counts and repeated relationships can themselves be sensitive. Never promise anonymization or that a given file is safe to post.

See [coverage and alternatives](references/coverage.md) for accepted formats, refusals, and when a native exporter or secret scanner is a better fit.
