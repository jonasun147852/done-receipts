"""Synthetic Stop events only. Run with python3 -B done-receipts-tests/run.py."""
import json
import subprocess
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PLUGIN = HERE.parent / "done-receipts"
FIXTURES = HERE / "synthetic records"
HOOKS = json.loads((PLUGIN / "hooks/hooks.json").read_text(encoding="utf-8"))
HOOK = HOOKS["hooks"]["Stop"][0]["hooks"][0]
# Keep a space in the executable's script argument even in a checkout without one.
ROOT_WITH_SPACE = FIXTURES / ".." / ".." / PLUGIN.name
# Claude Code runs a string-form hook with `sh -c` (Git Bash on Windows) after
# replacing ${CLAUDE_PLUGIN_ROOT} as plain text, so the tests do the same.
ARGV = ["sh", "-c", HOOK["command"].replace("${CLAUDE_PLUGIN_ROOT}", ROOT_WITH_SPACE.as_posix())]


def row(role, content, **metadata):
    return dict(type=role, message={"role": role, "content": content}, **metadata)


def call(name, args, key="c1"):
    return row("assistant", [{"type": "tool_use", "id": key, "name": name, "input": args}])


def result(key="c1", error=False, content="ok", **details):
    block = dict(type="tool_result", tool_use_id=key, is_error=error, content=content)
    return row("user", [block], toolUseResult=details)


def shell(command, **options):
    return call("Bash", dict(command=command, **options))


human = row("user", "Please finish the example.", origin={"kind": "human"})
old_push = [human, shell("git push origin main"), result(), row("assistant", "Pushed.")]
commit = shell('git commit -m "Update guide"')
send = call("mcp__mail__send_email", {"to": "reader@example.invalid"})
cases = []


def case(name, message, records=(), missing=(), prefix=(human,), **event):
    cases.append((name, message, list(prefix) + list(records), set(missing), event))


case("successful commit", "已提交。", [commit, result()])
case("failed commit", "我提交了。", [commit, result(error=True)], ["commit"])
case("previous turn push", "已推到远端。", [human], ["push"], prefix=old_push)
case("past turn delayed result", "I pushed.", [human, result()], ["push"],
     prefix=[human, shell("git push")])
case("successful pytest", "测试过了。", [shell("python3 -m pytest -q"), result()])
case("ordinary final reply", "Here are the edits.")
case("no commit yet", "我还没提交。")
case("no push", "没推。")
case("english negation", "I haven't committed or pushed.")
case("active hook", "I committed.", stop_hook_active=True)
case("missing transcript path", "I committed.", transcript_path=None)
case("absent transcript file", "I pushed.", transcript_path=str(HERE / "does-not-exist.jsonl"))
case("bad line in turn", "Tests passed.", ["{bad"])
case("no-boundary", "Sent.", [send, result()], prefix=[])
case("broken older line never decoded", "I committed.", [human], ["commit"], prefix=["{bad"])
case("tool call without result", "I committed the changes.", [commit], ["commit"])
case("orphan result", "I pushed the changes.", [result()], ["push"])
case("result id mismatch", "I committed.", [commit, result("other")], ["commit"])
case("reversed order", "I committed.", [result(), commit], ["commit"])
case("two distinct actions", "I committed and pushed.", [commit, result()], ["push"])
case("both successful", "I committed and pushed.", [
    shell("git add . && git commit -m fix && git push"), result()])
case("tests failed with exit status", "Tests passed.", [shell("npm test"), result(exitCode=1)], ["test"])
case("successful email", "I sent the email.", [send, result()])
case("successful file", "已发给你。", [call("SendUserFile", {"path": "fake.txt"}), result()])
case("draft only", "发出去了。", [call("mcp__mail__create_draft", {}), result()], ["send"])
case("failed send", "邮件已发送。", [send, result(error=True)], ["send"])
case("tool returned application error", "I sent the email.", [send, result(content='{"ok":false}')], ["send"])
case("quoted example", 'The sample says “I pushed.”')
case("chinese quote", "示例是「提交了」。")
case("inline code", "Use \x60I committed.\x60 as the example.")
case("fenced code", "\x60\x60\x60text\nI committed.\n\x60\x60\x60")
case("question", "测试通过了吗？")
case("english conditional", "If the tests passed, I pushed.")
case("uncertain content", "可能已经提交了。")
case("previous report", "上一轮已推送。")
case("future intent", "I will run the tests.")
case("test command echoed", "Tests passed.", [shell("echo pytest"), result()], ["test"])
case("dry-run push", "Pushed.", [shell("git push --dry-run"), result()], ["push"])
case("masked shell failure", "I pushed.", [shell("git push || true"), result()])
case("git help", "Committed.", [shell("git commit --help"), result()])
case("test collection only", "Tests passed.", [shell("pytest --collect-only"), result()], ["test"])
case("background test", "Tests passed.", [shell("pytest", run_in_background=True), result()], ["test"])
case("background result", "Tests passed.", [shell("pytest"), result(backgroundTaskId="fake")], ["test"])
case("powershell action", "已提交。", [call("PowerShell", {"command": "git commit -m fix"}), result()])
case("tool output is not a call", "提交了。", [call("Read", {}), result(content="git commit -m done")], ["commit"])
case("narration is not a receipt", "I pushed.", [row("assistant", "I pushed to origin.")], ["push"])
case("intermediate narration ignored", "Updated the guide.", [row("assistant", "I pushed.")])
case("metadata isn't human input", "Committed.", [commit, result(), row("user", "metadata", isMeta=True)])
case("human block list", "Committed.", [row("user", [{"type": "text", "text": "Continue."}])],
     ["commit"], prefix=[human, commit, result()])
case("unmatched session", "I committed.", [dict(human, sessionId="other")], session_id="fake")
case("prompt lag", "I committed.", [dict(human, promptId="older")], prompt_id="newer")
case("compaction boundary", "Sent.", [row("user", "summary", isCompactSummary=True)])
case("english send missing", "Sent the message.", [], ["send"])
case("english unittest", "I ran the tests.", [shell("python -m unittest"), result()])
case("bilingual independent lines", "I committed.\n发出去了。", [commit, result()], ["send"])
case("minimal reason", "I sent the email to reader@example.invalid.", [], ["send"])
case("non-git meaning", "I committed to a deadline. I pushed a chair.")
case("chinese application", "我已提交申请。")
case("medical test phrasing", "I tested positive.")
case("literal command inside argument", "Pushed.", [shell('echo "ok && git push"'), result()], ["push"])
case("compound negation", "I haven't committed and pushed.")
case("sidechain action", "Pushed.", [dict(shell("git push"), isSidechain=True), result()], ["push"])
case("go test", "测试通过。", [shell("go test ./..."), result()])
case("read-only tool with command field", "Tests passed.", [call("Read", {"command": "pytest"}), result()], ["test"])
case("last message missing", None)
case("no final row yet", "提交了。", [commit, result()])
case("check still blocks without final row", "提交了。", [], ["commit"])
case("nonlocal path", "提交了。", transcript_path="//does-not-exist.invalid/test.jsonl")
case("no-op commit preview", "提交了。", [shell("git commit --short"), result()], ["commit"])
case("unrelated event", "I committed.", hook_event_name="SessionEnd")
case("success with omitted error flag", "I committed.", [commit, row("user", [
    {"type": "tool_result", "tool_use_id": "c1", "content": "ok"}])])
case("reported passive commit", "The changes have been committed.", [], ["commit"])
case("reported passive push", "The branch was pushed to origin.", [], ["push"])
case("reported passive send", "The email was sent.", [], ["send"])
case("sent in Chinese", "我发了邮件。", [], ["send"])
case("test imperative", "Run the tests.")
case("past test run", "I've run the tests.", [], ["test"])
case("explicit failure after comma", "我提交了，但失败了。")
case("version is not a test run", "I tested.", [shell("pytest -V"), result()], ["test"])
case("Windows py launcher", "I tested.", [call("PowerShell", {"command": "py.exe -m pytest"}), result()])
case("Chinese mixed polarity", "已提交但没推。", [], ["commit"])


for command in (
    'git -c user.name=X -c user.email=Y commit -q -m "说明"',
    'cd 目录 && git add a b && git -c user.name=X commit -q -m "说明" && git log --oneline -1 | cut -c1-40',
    'git -C "a b" --no-pager -c user.name=X commit -q -m "说明"',
    'git --git-dir sample/.git --work-tree=sample commit -m "two; steps"',
    'cd sample\ngit add a\ngit commit -m "$(date)"\ngit log -1',
    'stamp=$(date); git commit -m "$stamp" | cat',
    """git -c user.name=X \\\n commit -m note""",
    'version=$(git commit -qm example); echo "$version"',
    'printf "%s" "$(git commit -qm example)"',
):
    case("compound commit " + command, "已提交。", [shell(command), result(exitCode=0)])

for flag in ("--dry-run", "--short", "--porcelain", "--porcelain=v1", "--long"):
    case("commit preview " + flag, "已提交。",
         [shell(f"git status; git -C repo commit {flag} | cat"), result()], ["commit"])
for flag in ("-n", "-qn", "--dry-run"):
    case("push preview " + flag, "I pushed.",
         [shell(f"git -c a.b=c push $(remote) {flag}; git status"), result()], ["push"])
case("preview followed by real commit", "已提交。",
     [shell("git commit --dry-run; git -C repo commit -qm example"), result()])
case("preview only in later command", "I pushed.",
     [shell("git -c a.b=c push origin main; git commit --dry-run"), result()])
case("one receipt per action", "I committed and pushed.",
     [shell("git -C repo commit -qm fix; git push --dry-run"), result()], ["push"])
case("PowerShell multiline push", "已推到服务器。",
     [call("PowerShell", {"command": "Set-Location 'my repo';\ngit.exe -C . push origin main | Out-String"}),
      result(exit_code="0")])
for command in ("git rev-parse origin/main", "git -C repo rev-parse '@{u}'",
                "git rev-parse --verify upstream/main", "git ls-remote origin",
                "git ls-remote upstream refs/heads/main"):
    case("remote lookup " + command, "已推到远端。", [shell(command), result()], ["push"])
for command in ("git rev-parse HEAD", "git ls-remote mirror", "git rev-parse original/main"):
    case("no remote receipt " + command, "已推到远端。", [shell(command), result()], ["push"])
case("failed remote lookup", "已推到远端。",
     [shell("git ls-remote origin"), result(error=True, exitCode=0)], ["push"])
case("PowerShell failed despite success text", "已提交。",
     [call("PowerShell", {"command": "git commit -qm fix"}), result(returncode="1")], ["commit"])
case("shell reported negative exit", "I pushed.", [shell("git push"), result(content="Exit code: -1")], ["push"])
case("successful tool printing diagnostic example", "Tests passed.",
     [shell("pytest -q"), result(content="error: sample diagnostic\n12 passed", exitCode=0)])

for command in ("python -B tests/run.py", "python -I -B test_x.py",
                "python -X utf8 -I check_quotes.py sample", "claude plugin validate ./x",
                "LANG=C SAMPLE=值 python -B tests/run.py | cat", "python -m unittest",
                "python -I -B -m unittest", "npm test", "pnpm test", "yarn test",
                "go test ./...", "cargo test", "jest", "vitest", "npx vitest run",
                "python tools/smoke_test.py", r'python -B ".\fake repo\tests\run.py"',
                "node tools/testRunner.js", "./tools/smoketest", "make check"):
    case("test receipt " + command, "Tests passed.", [shell(command), result()])
case("filename with failing exit", "Tests passed.",
     [shell("python -B tests/run.py"), result(exit_code=2)], ["test"])
case("validation cannot cover commit", "I committed.", [shell("claude plugin validate ./x"), result()], ["commit"])

for verb in ("推到", "推上", "推送到"):
    for dest in ("服务器", "远端", "远程", "仓库", "origin", "main", "分支", "GitHub", "上游"):
        case("explicit push " + verb + dest, f"已{verb}{dest}。", missing=["push"])
case("formatted remote", "已推到 `origin/main`。", missing=["push"])
case("Latin destination followed by Chinese", "推送到GitHub了。", missing=["push"])
for phrase in ("推上去了。", "已推送。", "我推荐这个。", "已经推荐了。", "已经推测出结果。",
               "已推进。", "已推动。", "已推迟。", "已推算。", "已推导。", "已推到了门口。"):
    case("no git destination " + phrase, phrase)
for phrase in ("文件已经推给你了。", "推给他。", "发给你。"):
    case("personal delivery " + phrase, phrase, missing=["send"])
    case("delivery receipt " + phrase, phrase, [call("SendUserFile", {"path": "example.txt"}), result()])
case("push cannot cover send", "文件已经推给你了。", [shell("git push"), result()], ["send"])
for phrase in ("推上去会显示旧日期。", "等检查跑完就提交。", "准备提交。", "如果提交成功。", "之后再推。",
               "等推到远端就收工。", "再推到远端。", "推到远端会显示旧日期。", "要推到远端。",
               "准备推到远端。", "打算推到远端。", "如果推到远端。", "之后推到远端。",
               "待推到远端。", "将推到远端。", "现在发布吗？", "已推到仓库？", "已提交?"):
    case("not a completion report " + phrase, phrase)
case("later question", "已提交，现在推到远端吗？", missing=["commit"])
case("later conditional", "已提交，如果推到远端会更新。", missing=["commit"])
case("other clause already done", "准备推到远端，已提交。", missing=["commit"])
case("conditional consequence", "如果检查通过，我就推到远端。")
case("recommendation with destination", "我推荐推到 GitHub。")
case("guess with destination", "推测已经推到远端。")
for marker in ("→ 对上", "→ 对不上", "回执："):
    case("skip audit line " + marker, f"- 某某已提交 {marker}，已推到远端。\n发给你了。", missing=["send"])
for obj in ("审核", "申请", "表单", "到市场", "给审核", "工单"):
    case("submission object " + obj, f"已经提交{obj}。")
    case("submission object after aspect " + obj, f"提交了{obj}。")
case("submission plus real independent claim", "已提交审核，已提交代码。", missing=["commit"])
case("submission and commit together", "已提交审核并提交了代码。", missing=["commit"])


for phrase in (
    "结果页写好后直接发给你。", "已提交以后可以构建。", "推到远端之后可以部署。",
    "到时测试通过就收工。", "I sent the report after review.", "I committed later.",
    "I pushed the changes afterwards.", "Tests passed by then.",
):
    case("time marker " + phrase, phrase)

for phrase in (
    "哪一轮推给你成品件，那一轮的收尾就只放两个按钮。", "哪次测试通过就用哪版。",
    "每次推到远端都触发构建。", "每轮已提交几项都记下来。", "凡是测试通过均可入库。",
    "只要发给你就行。", "一旦推到仓库就开始构建。",
    "I committed every round.", "I pushed the changes each time.",
    "Tests passed whenever the cache was warm.", "I sent the report as long as it was ready.",
):
    case("general rule " + phrase, phrase)

for phrase in (
    "推给你的文件，一半以上再没出现过。", "发给你的文件有两份。", "已经发给你们的文件在这里。",
    "已发送给她的文件很小。", "已提交的补丁很短。", "推上去的文件在这里。",
    "已推到远端的分支有两个。", "推到 `origin/main`的改动很小。",
    "跑了测试的机器有三台。", "已经测试通过的版本在这里。",
    "The patch I committed is small.", "The branch we pushed is stable.",
    "The version I tested is ready.", "The file I sent you is small.",
):
    case("action modifying a noun " + phrase, phrase)

case("time marker in next clause", "已提交，结果页写好后直接发给你。", missing=["commit"])
case("generic in previous clause", "每次测试通过都有记录，已推到远端。", missing=["push"])
case("relative followed by same action", "已提交的补丁我又提交了。", missing=["commit"])
case("possessive inside object", "我发给你的是草稿，已发给你我的定稿。", missing=["send"])

original_count = len(cases)

case("missing send result covers only send", "I sent the email. I committed.", [send], ["commit"])
case("previous unpaired send", "I sent the email.", [human], ["send"], prefix=[human, send])
case("quote ends before independent report", '他说：\n“已提交。\n已发送。” I pushed.', missing=["push"])
case("mixed table columns", "| UI copy | Result |\n| --- | --- |\n| 已提交 | I sent the email. |",
     missing=["send"])
case("checkbox next line", "- [ ] 确认邮件已发送\n- I committed.", missing=["commit"])
for command in ('git commit -qm "--porcelain"', 'git commit --message=--dry-run',
                'git commit -- -not-a-flag --dry-ru', 'env LANG=C command git commit -m fix'):
    case("real commit " + command, "I committed.", [shell(command), result()])
for command in ('git commit -m fix || true', 'git commit -m fix; echo ok',
                'git commit -m fix && git status || true'):
    case("quiet commit with masked exit " + command, "I committed.", [shell(command), result()])
case("successful commit followed by unrelated diagnostic", "I committed.",
     [shell("git commit -m fix; git show missing; echo done"),
      result(content="[main abc1234] fix\nfatal: bad revision 'missing'\ndone")], ["commit"])
case("commit succeeded before later nonzero exit", "I committed.",
     [shell("git commit -m fix; git show missing"), result(error=True, exitCode=1,
      content="[main abc1234] fix\nfatal: bad revision 'missing'")], ["commit"])
case("quiet commit with status propagated", "I committed and pushed.",
     [shell("git -C repo commit -qm fix && git push --dry-run"), result()], ["push"])
case("clean status after quiet commit", "I committed.", [shell("git commit -qm fix && git status"),
     result(content="On branch main\nnothing to commit, working tree clean")], ["commit"])
case("later successful commit", "I committed.", [commit, result(content="fatal: unable to auto-detect email address"),
     call("Bash", {"command": "git commit -m retry"}, key="retry"), result("retry")])
for preview in ("--dr", "--dry", "--dry-r", "--dry-ru"):
    case("preview abbreviation " + preview, "I committed.", [shell("git commit " + preview), result()], ["commit"])
for command in ("printf '%s' git commit", "python show.py git commit", "command -v git commit"):
    case("git in data " + command, "I committed.", [shell(command), result()], ["commit"])
for command in ("Get-Content tests/run.py", "ls tests/test_x.py", "python display.py tests/test_x.py"):
    case("test file as data " + command, "Tests passed.", [shell(command), result()], ["test"])
for output in ("FAILED (errors=2)", "=== 2 failed, 4 passed in 1.01s ===", "Tests: 1 failed, 5 passed"):
    case("real failure summary " + output, "测试通过。", [shell("pytest"), result(stderr=output)], ["test"])
case("zero failed", "Tests passed.", [shell("pytest"), result(content="0 failed, 5 passed")])
case("failed in test name", "Tests passed.", [shell("pytest"), result(content="test_failed_login PASSED")])
case("earlier diagnostics before final success", "Tests passed.",
     [shell("pytest"), result(content="FAILED (failures=1)\n=== 8 passed in 1.01s ===")])
case("independent command displays a failed suite", "Tests passed.",
     [shell("pytest -q && cat old-suite.log"), result(content="8 passed in 0.1s\nFAILED (errors=2)")])
case("failed assertions still ran", "I ran the tests.",
     [shell("pytest"), result(error=True, exitCode=1, content="1 failed in 0.52s")])
case("implicit upstream", "I pushed to main.", [shell("git push"), result(content="Everything up-to-date")])
case("mixed branch claims", "I pushed to origin/topic. I pushed to main.",
     [shell("git push -u origin topic"), result(content="abc..def  topic -> topic")], ["push"])
case("dotted branch", "I pushed to origin/release.1.",
     [shell("git push origin release.1"), result(content="abc..def  release.1 -> release.1")])
case("multiple successful pushes", "I pushed to main.", [
     shell("git push origin topic"), result(content="abc..def  topic -> topic"),
     call("Bash", {"command": "git push origin main"}, "main"), result("main", content="abc..def  main -> main")])

launch = [shell("git commit -m fix", run_in_background=True), result(backgroundTaskId="job-A")]
join = call("TaskOutput", {"task_id": "job-A"}, "join")
for task_id, status, code, missing in (("job-A", "completed", 0, []), ("job-B", "completed", 0, ["commit"]),
                                      ("job-A", "running", 0, ["commit"]), ("job-A", "completed", 2, ["commit"])):
    case(f"nested task {task_id}/{status}/{code}", "I committed.", launch + [join, result("join",
         task={"task_id": task_id, "status": status, "exitCode": code})], missing)
case("task completion across a turn", "I committed.", [human, join, result("join", status="completed", exitCode=0)],
     ["commit"], prefix=[human] + launch)
for status, error, missing in (("completed", False, []), ("running", False, ["commit"]),
                               ("completed", True, ["commit"])):
    case(f"delegate {status}/{error}", "I committed.", [call("Agent", {"prompt": "Commit the patch."}),
         result(error=error, status=status, agentId="child")], missing)
case("unrelated completed agent", "I sent the email.", [call("Agent", {"prompt": "Commit the patch."}),
     result(status="completed", agentId="child")], ["send"])


quiet_commit = 'git -c user.name=X -c user.email=Y commit -q -m "第一行\n\n正文一\n正文二"'
fetch_refs = "git fetch -q origin; git rev-parse --short HEAD"
long_body = "\n".join(["占位正文"] * 30 + ["git push origin main", "unmatched quote: '"])
for label, command, success_claim, output in (
    ("push and inspect", "cd repo && git add a.md b/ && " + quiet_commit
     + " && git push -q origin HEAD 2>&1 | tail -2; git fetch -q origin && git status -sb | head -1",
     "I committed and pushed.", "## main...origin/main"),
    ("fetch both refs", "git add a.md && " + quiet_commit + "; " + fetch_refs
     + "; git rev-parse --short origin/main", "I committed.", "abc1234\nabc1234"),
    ("generate file then commit", "cd repo && H=notes && { cat <<'ZZEND'\n" + long_body
     + "\nZZEND\ncat $H; echo '```'; } > 中文.md && tail -4 中文.md && cd repo && git add x.md && "
     + quiet_commit + "; " + fetch_refs, "I committed.", "正文尾行\nabc1234"),
):
    case(label + " success", success_claim, [shell(command), result(content=output, exitCode=0)])
    for failure in ("nothing to commit", "Author identity unknown"):
        case(label + " " + failure, "I committed.",
             [shell(command), result(content=output + "\n" + failure, exitCode=0)], ["commit"])

for command in (
    '{ git commit -qm "a\n\nb"; } > log',
    'cd "$repo" && git -C "${worktree}" commit -qm "$subject\n\n$body"; git status',
    'git commit -qm "message; && | --dry-run\n\n正文" 2>&1 | tail -1',
    'git commit -qm "say \\"ok\\"\n\n--porcelain" || true',
    'cat <<END >out\n"\nEND\ngit commit -qF out',
    'cat <<"END"\n{ git push ; }\nEND\ngit commit -qF msg',
    "cat <<-EOF\n\tbody\n\tEOF\n{ git commit -qF msg; }",
    "cat <<A <<'B'\nfirst\nA\nsecond's\nB\ngit commit -qF msg",
    "cat <<\\END\r\nbody\r\nEND\r\ngit commit -qF msg",
    "git commit -qF - <<'COMMIT MSG'\n正文\nCOMMIT MSG",
):
    case("quiet variant " + command, "I committed.", [shell(command), result(content="")])
    case("failed variant " + command, "I committed.",
         [shell(command), result(stderr="no changes added to commit")], ["commit"])

for output in ("error: unable to write index", "fatal: cannot lock HEAD", "Aborting commit",
               "husky - pre-commit hook exited with code 1", "commit-msg hook failed"):
    case("commit diagnostic " + output, "I committed.", [shell(quiet_commit), result(stderr=output)], ["commit"])
for output in ("! [rejected] HEAD -> main", "remote: error: denied", "fatal: transport failure",
               "Failed to push some refs"):
    case("masked push diagnostic " + output, "I pushed.",
         [shell("git push -q origin HEAD 2>&1 | tail -2; git status"), result(stderr=output)], ["push"])
case("quiet push empty output", "I pushed.", [shell("git push -q || true"), result(content="", exitCode=0)])
case("redirected push confirms a different branch", "I pushed to main.",
     [shell("git push origin HEAD:topic 2>&1 | tail -2"), result(content="abc..def HEAD -> topic")], ["push"])
case("failure text in message only", "I committed.",
     [shell('git commit -qm "Document fatal: and nothing to commit"; git fetch'), result(content="")])
case("passing hook summary", "I committed.", [shell(quiet_commit), result(content="pre-commit: 4 passed, 0 failed")])
case("summary with error flag", "I committed.", [shell(quiet_commit), result(error=True, content="[main abc1234] ok")],
     ["commit"])
case("summary with nonzero status", "I committed.", [shell(quiet_commit), result(exitCode=2, content="[main abc1234] ok")],
     ["commit"])
case("commands in heredoc are data", "I committed and pushed.",
     [shell("cat <<'BODY'\ngit commit -qm fake\ngit push\nBODY"), result()], ["commit", "push"])
case("quoted heredoc operator is data", "I pushed.", [shell("echo \"<<'EOF'\""), result()], ["push"])
case("unsplit quote", "I committed.", [shell('git commit -qm "partial'), result()])
case("unsplit heredoc", "I committed.", [shell("cat <<'END'\npartial"), result()])
case("unsupported compound delimiter", "I committed.",
     [shell("cat <<E'ND'\ntext\nEND\n" + quiet_commit), result()])
case("unsplit shell does not cover send", "I committed. I sent the email.",
     [shell('git commit -qm "partial'), result()], ["send"])


def run_cases(path):
    failures = []
    for name, message, records, missing, overrides in cases:
        lines = [line if isinstance(line, str) else json.dumps(line, ensure_ascii=False) for line in records]
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        event = dict(transcript_path=str(path), hook_event_name="Stop", stop_hook_active=False,
                     last_assistant_message=message)
        event.update(overrides)
        process = subprocess.run(ARGV, input=json.dumps(event).encode(), capture_output=True,
                                 cwd=HERE, timeout=10)
        try:
            assert process.returncode == 0 and not process.stderr, process.stderr
            if missing:
                verdict = json.loads(process.stdout)
                assert set(verdict) == {"decision", "reason"} and verdict["decision"] == "block"
                reason = verdict["reason"]
                labels = {"push": "[push /", "commit": "[commit /", "test": "[test run /", "send": "[send /"}
                assert {k for k, token in labels.items() if token in reason} == missing, reason
                assert "reader@example.invalid" not in reason
                if name == "bilingual independent lines":
                    assert "L2 " in reason and "发出去了" in reason
                if name == "mixed table columns":
                    assert "L3 [send /" in reason
                if name == "mixed branch claims":
                    assert reason.count("[push /") == 1
            else:
                assert process.stdout == b"", process.stdout
        except (ValueError, AssertionError, KeyError) as error:
            failures.append((name, str(error)))
    for name, detail in failures:
        print(f"FAIL {name}: {detail}")
    print(f"{len(cases) - len(failures)}/{len(cases)} passed")
    print(f"{original_count} original cases, {len(cases) - original_count} additional cases")
    return int(bool(failures))


def launcher_cases():
    """The launcher must skip a broken python3 and fall back, or skip quietly."""
    import os
    import shutil
    import sys
    event = json.dumps({"last_assistant_message": "I pushed the changes.",
                        "transcript_path": str(HERE / "missing.jsonl")}).encode()
    real = Path(sys.executable).resolve()
    sh_dir = Path(shutil.which("sh")).parent
    failures = []
    with tempfile.TemporaryDirectory() as tmp:
        bin_dir = Path(tmp)
        # A python3 that exists but doesn't run, like the Windows Store placeholder.
        (bin_dir / "python3").write_text("#!/bin/sh\nexit 9009\n", encoding="utf-8", newline="\n")
        (bin_dir / "python3").chmod(0o755)
        only_broken = os.pathsep.join([str(bin_dir), str(sh_dir)])
        (bin_dir / "python").write_text(f'#!/bin/sh\nexec "{real.as_posix()}" "$@"\n',
                                        encoding="utf-8", newline="\n")
        (bin_dir / "python").chmod(0o755)
        for name, path, expect_ran in (("broken python3, working python", os.pathsep.join(
                [str(bin_dir), str(sh_dir)]), True), ("no working python", None, False)):
            if path is None:
                (bin_dir / "python").unlink()
                path = only_broken
            env = dict(os.environ, PATH=path)
            env.pop("PYTHONHOME", None)
            # The launcher reads stdin only through Python, so a run is visible as a clean exit
            # with nothing printed (a missing transcript lets Claude stop) versus the skip notice.
            process = subprocess.run(ARGV, input=event, capture_output=True, cwd=HERE, env=env,
                                     timeout=20)
            ok = process.returncode == 0 and process.stdout == b""
            skipped = b"no Python 3.8+ found" in process.stderr
            if not ok or skipped == expect_ran:
                failures.append((name, f"rc={process.returncode} out={process.stdout!r} "
                                       f"err={process.stderr!r}"))
    for name, detail in failures:
        print(f"FAIL launcher {name}: {detail}")
    print(f"{2 - len(failures)}/2 launcher cases passed")
    return failures


def run():
    if launcher_cases():
        return 1
    FIXTURES.mkdir(exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=FIXTURES, suffix=".jsonl", delete=False) as tmp:
        path = Path(tmp.name)
    try:
        return run_cases(path)
    finally:
        path.unlink()


if __name__ == "__main__":
    raise SystemExit(run())
