# Accepted evidence / 证据格式

## 1. A captured command receipt

Pass a previously recorded JSON object with exactly these six fields. The example below is synthetic; replace IDs with the commit and tree recorded **at test time**, not values copied from the later audit.

```json
{"format":"test-receipt/v1","commit":"1111111111111111111111111111111111111111",
 "tree":"2222222222222222222222222222222222222222",
 "argv":["python","-m","pytest","-q"],"state":"completed","exit_code":0}
```

- Record argv as separate arguments; `["pytest -q"]` does not match `["pytest","-q"]`. Do not record credentials in arguments. The report compares arguments without echoing them.
- A completed command needs an integer exit code from 0 through 255. Other states are `skipped`, `not-run`, and `unknown`; their exit code must be JSON `null`.
- Use the actual checked-out commit and root tree captured by the original runner. If the checkout was dirty or the runner did not capture what it tested, do not reconstruct a matching record after the fact. No record is a valid input.
- A matching record only means its fields agree, not that its author actually ran the tests, ran in a clean checkout, used the intended dependencies or executed any test cases. The local SHA-256 identifies the supplied file, not its author.
- A nonzero exit is reported as such, not automatically “assertion failed”; for example, [pytest exit code 5 means no tests collected](https://docs.pytest.org/en/stable/reference/exit-codes.html).

## 2. GitHub Actions run export

Accepts native JSON containing `headSha,status,conclusion,jobs` from [gh run view](https://cli.github.com/manual/gh_run_view). Obtain an explicit, already authorized export from the operator when one is unavailable. Example of the **operator's optional export** (networked, not run by this skill):

```sh
gh run view RUN_ID --repo OWNER/REPO --json headSha,status,conclusion,jobs > run.json
```

Select job and step by exact name; a missing or ambiguous name (including an unavailable/null step list) is unknown, not skipped. A nonterminal status carrying a terminal conclusion is reported as unknown with its scope in `state_conflicts`; a rerun or stale export can mix attempts, so the independent workflow/job/step labels are not collapsed into a test verdict. The JSON file is an unsigned local export: the tool does not authenticate GitHub, read tokens or inspect the workflow contents. It compares the **run's associated head**, not the tested checkout. GitHub [documents why PR workflows often check out a synthetic merge commit](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#how-the-merge-branch-affects-your-workflow). A green job alone cannot establish a step's state, actual command or exit code.

## 3. Output and scope

| CLI exit | Meaning |
|---|---|
| 0 | Valid receipt, exact commit + root tree, optional argv matched, reported exit zero. Not “tests proven”. |
| 1 | Audit returned JSON with evidence missing, inconclusive, different, skipped, or nonzero. All CI-export-only reports are in this category because the tested checkout is unverified. |
| 2 | Input or local comparison unavailable/invalid; no valid audit result. |

`changes` contains A/D/M/T and path classes, not hunk content, blame, or test coverage. Matching revisions with no file differences are valid. Dirty worktrees, staged changes, untracked files, submodule contents and rename similarity are not inspected. Use a stable full standalone clone with real `.git` and `.git/objects` directories. Bare repositories, linked worktrees, alternate object stores, object-store symlinks/special files, and object-store filesystem crossings are refused. The metadata-only object-store walk is capped at 1,000,000 entries and eight directory levels. Missing needed Git objects refuse the comparison; this does not rehash every object, run fsck, or prove the clone is complete. IDs must be full lowercase commit IDs (not tags or branch names). 2 MiB maximum for a local regular JSON input with a canonical non-symlink path; 8 MiB of streamed Git output and 30 seconds per Git invocation. Argument errors never echo argument values. Never attach a raw report publicly without reviewing filenames for sensitive information.

**怎么读结果：** `reported-exit-zero` 只是文件声称退出码为 0；`not-run` 是文件明确记载未运行；`unknown` 是缺证。即使哈希和命令完全匹配，也不能证明人或 CI 真的执行过，更不能证明代码安全或测到了全部改动。若报告的是 merge 提交，不要直接换成分支 head 重写记录，应该保留原始证据并分别核对。

Git comparison uses [git diff-tree’s NUL-terminated raw output](https://git-scm.com/docs/git-diff-tree). Temporary Git metadata isolates the local object store from the user's Git config; the repository is not modified. The object-store path check is not a sandbox or race-proof against a concurrently modified repository, so do not use a hostile or actively mutating clone. Skill structure follows [Agent Skills](https://agentskills.io/specification).
