# done-receipts matching rules

This page lists exactly what the Stop hook treats as a claim and what it accepts as a receipt. The short version is in [README.md](README.md).

## What counts as a receipt

The hook pairs tool calls and results by ID within the current turn. It examines Bash and PowerShell command text, including multiline commands, pipelines, command substitutions, environment assignments and commands joined by `&&` or `;`. For a background shell command, it pairs the launch ID with a later TaskOutput call for that ID and requires a completed status and exit code zero. For delegated work, a successful Agent result with a child ID and completed status lets a claim about the requested action pass. The parent can't establish the child's individual tool actions from that result.

| Report | What supplies a receipt |
| --- | --- |
| Commit | A successful shell call containing `git commit`, with no explicit failure in its output. Failure messages include `nothing to commit`, `no changes added to commit`, `Author identity unknown`, `error:`, `fatal:`, `Aborting commit` and commit-hook failures. Quiet commits and multiline messages count. Preview flags such as `--dry-run`, `--dry-ru`, `--short`, `--porcelain` and `--long` exclude the command. A message supplied to `-m` can contain any of these words. |
| Push | A successful shell call containing `git push` without a preview flag, and no `rejected`, `error:`, `fatal:` or `failed to push` in its output. If the command and Git's update line agree on an explicit destination, a claim such as “已推到 main” must match it. Implicit upstreams and ambiguous output retain the general push receipt. Read-only queries such as `git rev-parse origin/main` and `git ls-remote origin` supply no push receipt. |
| Test | Runners such as pytest, unittest, npm/pnpm/yarn test, go test, cargo test, jest and vitest. The hook also recognizes test script paths and project validation commands such as `python -I -B test_x.py`, `python -X utf8 -I check_quotes.py` and `claude plugin validate ./x`. Viewing a test file, requesting a runner version or collecting tests alone supplies no receipt. A failure summary such as `FAILED (failures=1)` supports “I ran the tests”. “Tests passed” requires a successful result without a recognized outstanding failure summary. |
| Send | A successful named sending tool such as SendUserFile, send_email, send_message or slack_post_message. If a matching call is present and its result has yet to arrive, the hook allows stopping with the outcome unknown. A missing call or an explicit failure still triggers the check. |

The hook checks the exit status and output of the whole call, including commands joined by `||` or `;`. A later command can therefore supply a failure diagnostic, and a masked failure can pass if it produces no diagnostic. The shell reader skips heredoc bodies and allows Git claims when it can't split the command reliably. A particular commit hash, remote update, test count or inbox delivery needs separate verification.

Chinese push reports need a destination after 推到, 推上 or 推送到. Recognized destinations are 服务器, 远端, 远程, 仓库, origin, main, 分支, GitHub and 上游. “已推到远端” triggers a push check. “文件已经推给你了”, “推给他” and “发给你” trigger a send check. Words such as 推荐, 推测, 推进, 推动, 推迟, 推算 and 推导 don't trigger a push check. Submitting a review, application, form, marketplace listing or ticket (提交审核、提交申请、提交表单、提交到市场、提交给审核、提交工单) doesn't trigger a commit check.

Questions, negations, quotations and conditional or future clauses usually pass. Paired quotations can span several lines. Unchecked Markdown tasks and columns labeled as UI copy or examples are skipped. Result columns can contain ordinary completion claims. For all four actions, the hook skips a clause containing 等、再、会、要、准备、打算、如果、待、将、后 (including 以后 and 之后) or 到时. It also skips clauses containing 哪一轮、哪次、每次、每轮、凡是、只要 or 一旦. English markers include “after”, “by then”, “every round” and “whenever”. These are literal matches, so even a past-tense clause like “I sent the report after lunch” passes.

An action immediately followed by 的 can describe a noun. For example, “推给你的文件” passes. In “已提交的补丁我又提交了”, the second 提交了 still needs a receipt. An independent completed claim in another clause can also trigger a check. The hook skips a whole audit line containing “→ 对上”, “→ 对不上” or “回执：”. If blocked, describe the specific result accurately. If Claude continues after a Stop hook, this hook lets that continuation finish.

