# Security and privacy

The shipped tools are local utilities, not isolation sandboxes. Review scripts
before running them, use a stable unpacked directory or sanitized synthetic
input, and avoid granting unnecessary device, credential, or filesystem access.
The Keil checker reads XML and package metadata only; it intentionally does not
execute a compiler or build commands. Reports can still contain sensitive
relative names and target identifiers.

Do not post secrets, personal files, confidential firmware or actionable
vulnerability details in public issues. Revoke any exposed credential.
If GitHub's Security tab offers private vulnerability reporting, use it;
otherwise request a verified private contact from the maintainer without
disclosing the sensitive details publicly. No dedicated security mailbox or
response SLA is currently promised. Ordinary, non-sensitive defects can be
reported with a minimal synthetic input via [Issues](https://github.com/moguisantu/practical-agent-toolkit/issues).

Describe the supported version and the smallest reproducing input. Include
what the tool reads, writes, or displays, and distinguish an observed problem
from a hypothesized risk. Do not use other people's private input to test it.
