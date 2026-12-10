"""Stop hook. Input and output are the host's JSON protocol on standard I/O."""
import json
import mmap
import os
import re
import stat
import sys
from typing import NamedTuple, Optional


# Match a short affirmative report. The line number and matched words are enough
# to identify it to Claude without repeating recipients, paths or tool output.
EN = r"^(?:(?:i|we)(?:['’]ve| have)?\s+)?(?:already\s+|successfully\s+)?"
DONE = r"\s+(?:was|were|is|are|has been|have been)\s+(?:successfully\s+)?"
DESTINATION = r"(?:服务器|远端|远程|仓库|分支|上游|(?:origin|main|github)(?![a-z0-9_.-]))"
RULES = {
    "commit": (EN + r"committed\b(?!\s+to\b)", r"^(?:the )?(?:changes|patch|fix)" + DONE + r"committed\b",
               r"(?:已(?:经)?提交|提交了|提交成功)(?!\s*(?:了\s*)?(?:审核|申请|表单|到市场|给审核|工单|订单))"),
    "push": (EN + r"pushed\b(?!\s+(?:back|through|a button|the button)\b)",
             r"^(?:the )?(?:changes|commits?|branch)" + DONE + r"pushed\b",
             r"(?:已(?:经)?)?推(?:送到|到|上)(?:了)?\s*" + DESTINATION + r"(?:/[a-z0-9_./-]+)?"),
    "test": (EN + r"(?:tested\b|ran (?:pytest|unittest|jest|vitest|(?:the |all |unit |integration )*tests?)\b|"
             r"(?:all )?(?:the )?tests? (?:have )?passed\b)",
             r"^(?:i|we)(?:['’]ve| have) run (?:the )?tests\b",
             r"(?:已(?:经)?(?:运行|跑完)(?:了)?测试|已(?:经)?测试(?:过了?|了|全过|通过)?|测试(?:过了|了|全过|通过)|跑了测试)"),
    "send": (EN + r"sent\b", r"^(?:the )?(?:email|message|file|report)" + DONE + r"sent\b",
             r"(?:已(?:经)?发(?:送(?:给[你他她](?:们)?)?|出(?:去)?|给(?:[你他她](?:们)?)?)|发(?:送|出)了|发出去了|发了(?:邮件|消息|文件)|(?:推|发)给[你他她](?:们)?(?:了)?)"),
}
PATTERNS = {kind: re.compile("|".join(parts), re.I) for kind, parts in RULES.items()}
UNCERTAIN = re.compile(
    r"[?？等再会要待将后]|(?:没|未|不|如果|假如|假设|可能|似乎|据说|例如|比如|示例|对方|他说|她说|上次|上一轮|之前|昨天|到时|才算|的话|是否|失败|打算|准备)"
    r"|哪一轮|哪次|每次|每轮|凡是|只要|一旦"
    r"|\b(?:not|never|if|unless|whether|yesterday|previously|earlier|failed|"
    r"maybe|would|could|might|apparently|unsure|before|once|last turn|after|afterwards?|later|by then|"
    r"whenever|(?:each|every|whichever|which) (?:time|round|turn)|as long as)\b|n['’]t\b", re.I)
QUOTED = re.compile(r'''("[^"]*"|“[^”]*”|「[^」]*」|『[^』]*』|‘[^’]*’|(?<!\w)'[^']*'(?!\w)|\x60[^\x60]*\x60)''')
AUDIT_LINE = re.compile(r"→\s*对不?上|回执\s*[：:]")
PUSH_CONTEXT = re.compile(r"推荐|推测|推进|推动|推迟|推算|推导")
OBJECTS = {
    "commit": r"changes?|files?|fix(?:es)?|patch(?:es)?|code|updates?|everything|it|them|as|locally",
    "push": r"changes?|commits?|branch|fix(?:es)?|patch(?:es)?|code|updates?|it|them|to|origin",
    "send": r"e?mails?|messages?|files?|reports?|repl(?:y|ies)|it|them|to|you",
}
LABEL = {"commit": "commit / 提交", "push": "push / 推送",
         "test": "test run / 测试", "send": "send / 发送"}


TABLE_COPY = re.compile(r"文案|示例|界面文字|按钮文字|标签文字|\b(?:copy|examples?|labels?|button text|UI text)\b", re.I)
TABLE_RESULT = re.compile(r"结果|状态|进展|\b(?:results?|outcomes?|status|progress)\b", re.I)
MULTILINE_QUOTE = re.compile(r'''"[^"]*"|“[^”]*”|「[^」]*」|『[^』]*』|‘[^’]*’|(?<!\w)'[^']*'(?!\w)''')


def table_cells(line):
    return [c.strip() for c in re.split(r"(?<!\\)\|", line.strip().strip("|"))]


def report_lines(message):
    fence = None
    # Blank paired quotes while preserving line numbers and text after the close.
    # Keep code fences out of the quote scan.
    prose = []
    for line in message.splitlines():
        stripped = line.lstrip()
        delimiter = re.match(r"^(\x60{3,}|~{3,})", stripped)
        if delimiter:
            prose.append("")
            marker = delimiter[1]
            if fence is None:
                fence = marker
            elif marker.startswith(fence):
                fence = None
            continue
        if fence or stripped.startswith(">") or line.startswith(("    ", "\t")):
            prose.append("")
            continue
        prose.append(line)
    lines = MULTILINE_QUOTE.sub(lambda m: " " + "\n" * m[0].count("\n"), "\n".join(prose)).split("\n")
    headers = None
    for index, line in enumerate(lines):
        if AUDIT_LINE.search(line):
            continue
        if "|" in line:
            cells = table_cells(line)
            if index + 1 < len(lines) and "|" in lines[index + 1]:
                divider = table_cells(lines[index + 1])
                if len(divider) == len(cells) and all(re.fullmatch(r":?-{3,}:?", c) for c in divider):
                    headers = cells
                    continue
            if headers:
                for header, cell in zip(headers, cells):
                    if not TABLE_COPY.search(header):
                        # Anchor English sentences only in actual result columns.
                        yield index + 1, cell if TABLE_RESULT.search(header) else "| " + cell
                continue
        headers = None
        yield index + 1, line


def reports(message):
    found = []
    for number, line in report_lines(message):
        if re.match(r"^\s*(?:[-+*]|\d+[.)])\s+\[ \](?:\s|$)", line):
            continue
        line = re.sub(r"\x60(" + DESTINATION + r"(?:/[\w./-]+)?)\x60", r"\1", line.strip(), flags=re.I)
        line = QUOTED.sub(" ", line).replace("**", "")
        for sentence in re.split(r"(?<=[!?。！？;；])|(?<=\.)(?![\w/-])", line):
            # A conditional can span a comma or conjunction.
            if re.search(r"\b(if|unless|whether)\b|(?<!@)\bexample\b|比如|例如", sentence, re.I):
                continue
            if re.search(r"(?:\bnot\b|\bnever\b|n['’]t\b).*\band\b", sentence, re.I):
                continue
            if re.search(r"[,，]\s*(?:(?:but )?(?:it |that )?failed\b|(?:但|但是)?(?:操作)?失败)", sentence, re.I):
                continue
            for clause in re.split(r"[,，]|\s+(?:but|and)\s+|但是?|然后", sentence, flags=re.I):
                clause = re.sub(r"^\s*(?:[-*•]|\d+[.)])?\s*", "", clause)
                if re.search(r"如果|要是|假如|假设", clause):
                    break  # The following clause can be the conditional outcome.
                if UNCERTAIN.search(clause) or re.search(r"^(?:他|她|你|对方|客户|文档|示例)", clause):
                    continue
                for kind, pattern in PATTERNS.items():
                    for match in pattern.finditer(clause):
                        # Some Chinese report patterns end just before the aspect marker 了.
                        if clause.startswith(("的", "了的"), match.end()):
                            continue
                        tail = clause[match.end():].strip(" .!")
                        if match[0].isascii() and tail and kind in OBJECTS:
                            if not re.match(r"(?:(?:the|my|our|your|a|an|all)\s+)*(?:"
                                            + OBJECTS[kind] + r")\b", tail, re.I):
                                continue
                        if kind == "test" and re.match(r"(?:positive|negative)\b", tail, re.I):
                            continue
                        if kind == "push" and PUSH_CONTEXT.search(clause):
                            continue
                        requirement = kind
                        if kind == "test" and re.search(r"passed|全过|通过", match[0], re.I):
                            requirement = "passed"
                        elif kind == "push":
                            branch = re.search(r"(?:推(?:送到|到|上)了?\s*|\bto\s+)"
                                               r"(?:(?:origin/|refs/heads/|(?:the )?branch\s+)([\w./-]+)"
                                               r"|(main|master))(?=[。！!\s]|\.?$)", clause, re.I)
                            if branch:
                                requirement = "push:" + (branch[1] or branch[2]).rstrip(".")
                        found.append((number, kind, match[0], requirement))
                        break
    return found


SENDS = {"senduserfile", "send_email", "send_message", "send_mail", "send_file",
         "gmail_send_email", "slack_post_message", "chat_postmessage"}
TEST_RUNNERS = {"pytest", "unittest", "jest", "vitest"}
PREVIEW = {"--help", "-h", "--version", "--dry-run", "--collect-only", "--co",
           "--listtests", "--list-tests", "--list", "--list-only", "--showconfig",
           "--fixtures", "--fixtures-per-test", "--setup-plan", "--setup-only",
           "--no-run", "--explain", "--watch", "--watchall", "--parse-only"}


# Read command words without executing shell text. Quoted separators belong to
# their argument (e.g. a commit message). An unquoted separator starts a command.
SHELL_TOKEN = re.compile(
    r"""(?P<space>[^\S\n]+)|(?P<comment>\#[^\n]*)|(?P<separator>&&|\|\||[;&|()\n])"""
    r"""|(?P<redirect>\d*(?:<<<|<<-|<<|>>|>&|<&|<>|>\||[<>]))"""
    r"""|(?P<word>(?:[^\s;&|()<>'"\\$]|\\.|'[^']*'|"(?:\\.|[^"\\])*"|\$\([^()]*\)|\$(?!\())+)""",
    re.S)
SUBSTITUTION = re.compile(r"""'[^']*'|\$\(([^()]*)\)""")
GIT_VALUE_OPTIONS = {"-c", "-C", "--git-dir", "--work-tree", "--namespace",
                     "--config-env", "--super-prefix", "--attr-source"}
TEST_PATH = re.compile(r"(?:^|[/\\])(?:tests[/\\]|(?:test[\w.-]*|[\w.-]*test(?:\.[\w.-]+)?)$)", re.I)


class UnknownShellSyntax(ValueError):
    pass


def after_heredocs(source, pos, heredocs):
    for delimiter, strip_tabs in heredocs:
        while pos < len(source):
            end = source.find("\n", pos)
            if end < 0:
                end = len(source)
            line = source[pos:end]
            pos = end + 1
            if (line.lstrip("\t") if strip_tabs else line) == delimiter:
                break
        else:
            raise UnknownShellSyntax("unterminated heredoc")
    return pos


def shell_commands(command, powershell=False):
    pending = [command.replace("\r\n", "\n")]
    while pending:
        words = []
        source = pending.pop()
        if powershell:
            source = source.replace("\x60\n", "")
        pos = 0
        heredocs = []
        redirect = ""
        while pos < len(source):
            match = SHELL_TOKEN.match(source, pos)
            if not match:
                raise UnknownShellSyntax("incomplete shell word")
            token = match[0]
            pos = match.end()
            kind = match.lastgroup
            if kind in ("space", "comment"):
                continue
            if redirect:
                if kind != "word":
                    raise UnknownShellSyntax("missing redirection operand")
                if redirect in ("<<", "<<-"):
                    delimiter = re.fullmatch(r"""'([^']*)'|"([^"\\]*)"|\\?([\w.-]+)""", token)
                    if not delimiter:
                        raise UnknownShellSyntax("unsupported heredoc delimiter")
                    heredocs.append((delimiter[delimiter.lastindex], redirect == "<<-"))
                redirect = ""
                continue
            if kind == "redirect":
                redirect = token.lstrip("0123456789")
                continue
            if kind == "separator":
                if words:
                    yield words
                    words = []
                if token == "\n" and heredocs:
                    pos = after_heredocs(source, pos, heredocs)
                    heredocs.clear()
                continue
            token = token.replace("\\\n", "")
            if not token or (not words and token in ("{", "}")):
                continue
            if "$(" in token:
                # Inspect substitutions separately, keeping the outer arguments
                # together so a later --dry-run still applies to the outer Git.
                pending.extend(sub[1] for sub in SUBSTITUTION.finditer(token) if sub[1])
            words.append(token.strip("\"'"))
        if heredocs or redirect:
            raise UnknownShellSyntax("incomplete redirection")
        if words:
            yield words


def git_options(action, rest):
    values = ({"-m", "-F", "-C", "-c", "--message", "--file", "--author", "--date",
               "--reuse-message", "--reedit-message", "--fixup", "--squash",
               "--trailer", "--cleanup", "--pathspec-from-file", "--template", "-t"}
              if action == "commit" else {"-o", "--push-option", "--receive-pack", "--exec", "--repo"})
    flags = set()
    positional = []
    words = iter(rest)
    for word in words:
        if word == "--":
            positional.extend(words)
            break
        if not word.startswith("-"):
            positional.append(word)
            continue
        flag = word.partition("=")[0]
        if flag.startswith("--"):
            flags.add(flag)
            if word == flag and flag in values:
                next(words, None)
        else:
            for index, letter in enumerate(word[1:], 2):
                flags.add("-" + letter)
                if "-" + letter in values:
                    if index == len(word):
                        next(words, None)
                    break
                if action == "commit" and letter in ("S", "u"):
                    break  # Optional attached value occupies the rest of this word.
    return flags, positional


def git_receipt(args, i):
    while i < len(args) and args[i].startswith("-"):
        i += 2 if args[i] in GIT_VALUE_OPTIONS else 1
    if i >= len(args) or args[i] not in {"commit", "push"}:
        return None, None
    action, rest = args[i], args[i + 1:]
    flags, positional = git_options(action, rest)
    # --d also matches --date. --s and --p have several other meanings.
    previews = ("--dry-run", "--short", "--porcelain", "--long") if action == "commit" else ("--dry-run",)
    minimum = {"--dry-run": "--dr", "--short": "--sh", "--porcelain": "--por", "--long": "--lo"}
    if any(opt.startswith(f) and f.startswith(minimum[opt]) for opt in previews for f in flags):
        return None, None
    if action == "push":
        if "-n" in flags:
            return None, None
        # Narrow branch checks to an explicit, single remote and refspec.
        if len(positional) == 2:
            dest = positional[1].rsplit(":", 1)[-1].lstrip("+")
            if dest.startswith("refs/heads/"):
                dest = dest[len("refs/heads/"):]
            if re.fullmatch(r"[A-Za-z0-9_][\w./-]*", dest) and dest != "HEAD":
                return action, dest
    return action, None


def is_test_command(program, words):
    args = words[1:]
    if any(word.lower().split("=", 1)[0] in PREVIEW or word == "-V" for word in args):
        return False
    if program in TEST_RUNNERS or (program == "npx" and args and args[0] in TEST_RUNNERS):
        return True
    if re.fullmatch(r"py|python(?:[23](?:\.\d+)?)?|node|bash|sh|pwsh|powershell|ruby|perl", program):
        index = 0
        while index < len(args):
            word = args[index]
            if word == "-m":
                return index + 1 < len(args) and (args[index + 1] in TEST_RUNNERS
                                                   or test_filename(args[index + 1]))
            if word in ("-c", "-e", "-Command", "-EncodedCommand"):
                return False
            if not word.startswith("-"):
                return test_filename(word)
            index += 2 if word in ("-X", "-W", "--require", "-r") else 1
        return False
    if program in {"npm", "pnpm", "yarn", "go", "cargo", "dotnet", "bun"} and (
            args[:1] == ["test"] or args[:2] == ["run", "test"]):
        return True
    if program in {"cat", "type", "gc", "get-content", "more", "less", "head", "tail", "bat",
                   "ls", "dir", "get-childitem", "find", "rg", "grep", "select-string",
                   "echo", "printf", "write-output", "write-host"}:
        return False
    # Keep the original tolerance for project-specific runners and build targets.
    return any(test_filename(w) for w in words)


def test_filename(word):
    return bool(TEST_PATH.search(word) or re.search(r"validate|check", re.split(r"[/\\]", word)[-1], re.I))


TEST_FAILURE = re.compile(
    r"^[ \t]*(?:FAILED[ \t]*\([^\n)]*\b(?:errors|failures)=[1-9]\d*[^\n)]*\)"
    r"|(?:=+[ \t]*)?(?:\d+ (?:passed|skipped|warnings?), )*[1-9]\d* (?:failed|errors?)"
    r"(?:, [^\n]+| in [\d.]+s)?[ \t]*=*"
    r"|(?:Tests|Test Suites):[ \t]+[1-9]\d* failed(?:,.*)?)[ \t]*\r?$", re.I | re.M)
GIT_ERROR = r"\b(?:error|fatal):"
COMMIT_FAILURE = re.compile(GIT_ERROR + r"|\b(?:nothing to commit|no changes added to commit|"
                            r"author identity unknown|aborting commit)\b|"
                            r"\b(?:pre-commit|prepare-commit-msg|commit-msg|hook)\b"
                            r"(?:[ \t]+(?:hook|script))?[ .:\t-]+"
                            r"(?:failed|declined|rejected|exited with (?:code |status )[1-9]\d*)\b|"
                            r"\bfailed to run (?:the )?(?:\S+ )?hook\b", re.I)
PUSH_FAILURE = re.compile(GIT_ERROR + r"|\brejected\b|\bfailed to push\b", re.I)
TEST_SUCCESS = re.compile(r"^(?:OK(?: \([^\n]*\))?|(?:=+\s*)?\d+ passed"
                          r"(?:, \d+ (?:skipped|warnings?|xfailed|xpassed))*"
                          r"(?: in [\d.]+s)?(?:\s*=+)?)\s*$", re.M)


def suite_failed(output):
    # A retried suite or a captured diagnostic can precede the final summary.
    last_failure = max((m.start() for m in TEST_FAILURE.finditer(output)), default=-1)
    return last_failure >= 0 and not TEST_SUCCESS.search(output, last_failure)


def executable(words):
    index = 0
    while index < len(words):
        word = words[index]
        program = re.sub(r"\.exe$", "", re.split(r"[/\\]", word)[-1].lower())
        if re.match(r"^[a-zA-Z_]\w*=", word) or word == "--":
            index += 1
        elif program in {"env", "command", "exec", "sudo", "time", "nohup"}:
            index += 1
            if program == "command" and words[index:index + 1] in (["-v"], ["-V"]):
                return None, []
            while index < len(words) and words[index].startswith("-"):
                index += 2 if words[index] in ("-u", "-g", "-C", "--chdir", "--unset", "-a") else 1
        else:
            return program, words[index:]
    return None, []


class Action(NamedTuple):
    kind: str
    target: Optional[str] = None
    separate_output: bool = True


def tool_actions(name, args):
    if args.get("dry_run") or args.get("dryRun"):
        return
    if name not in ("Bash", "PowerShell"):
        leaf = name.rsplit("__", 1)[-1].lower() if name.startswith("mcp__") else name.lower()
        if leaf in SENDS:
            yield Action("send")
        return
    command = args.get("command")
    if not isinstance(command, str):
        return
    steps = [executable(words) for words in shell_commands(command, name == "PowerShell")]
    separate_output = sum(1 for p, _ in steps if p and p not in ("cd", "set-location")) == 1
    for program, words in steps:
        if not program:
            continue
        if program == "git":
            action, target = git_receipt(words, 1)
            if action:
                yield Action(action, target)
        elif is_test_command(program, words):
            yield Action("test", separate_output=separate_output)


def shell_receipts(actions, output):
    kinds = set()
    for action in actions:
        if action.kind == "commit":
            if not COMMIT_FAILURE.search(output):
                kinds.add("commit")
        elif action.kind == "push":
            if PUSH_FAILURE.search(output):
                continue
            kinds.add("push")
            target = action.target
            confirmed = target and re.search(r"(?m)^[ \t]*(?:[+*=][ \t]+)?(?:\S+\.\.\.?\S+|\[new branch\])"
                                             r"[ \t]+\S+ -> (?:refs/heads/)?" + re.escape(target)
                                             + r"(?:\s|$)", output)
            kinds.add("push:" + (target if confirmed else "*"))
        elif action.kind == "test":
            kinds.add("test")
            if not action.separate_output or not suite_failed(output):
                kinds.add("passed")
    return kinds


def failed_exit_code(value):
    return isinstance(value, dict) and any(
        value[k] not in (0, "0") for k in ("exit_code", "exitCode", "returncode") if k in value)


def unsuccessful(value):
    if not isinstance(value, dict):
        return False
    if any(value.get(k) for k in ("is_error", "isError", "error", "interrupted",
                                   "backgroundTaskId", "background_task_id")):
        return True
    if value.get("success") is False or value.get("ok") is False:
        return True
    if value.get("status") in ("error", "failed", "pending", "queued", "running"):
        return True
    return failed_exit_code(value)


def succeeded(block, details, shell):
    if unsuccessful(block) or unsuccessful(details):
        return False
    content = block.get("content")
    parts = content if isinstance(content, list) else [content]
    for part in parts:
        if unsuccessful(part):
            return False
        text = part.get("text") if isinstance(part, dict) else part
        if not isinstance(text, str):
            continue
        if re.search(r"(?im)^[ \t]*exit code[ \t:]+[+-]?(?!0+\b)\d+\b|^command running in background", text):
            return False
        if not shell and re.search(r"(?im)^(error:|fatal:)", text):
            return False
        if text.lstrip().startswith("{"):
            try:
                check_payload = failed_exit_code if shell else unsuccessful
                if check_payload(json.loads(text)):
                    return False
            except ValueError:
                pass
    return True


def row_parts(row):
    content = row.get("message", {}).get("content")
    if isinstance(content, list) and not all(isinstance(b, dict) for b in content):
        raise ValueError("malformed message")
    return content, content if isinstance(content, list) else []


def result_parts(block, details):
    content = block.get("content")
    for part in (content if isinstance(content, list) else [content]):
        text = part.get("text") if isinstance(part, dict) else part
        if isinstance(text, str):
            if text.lstrip().startswith("{"):
                try:
                    payload = json.loads(text)
                except ValueError:
                    payload = None
                if isinstance(payload, dict):
                    yield payload
                    continue
            yield text
    if isinstance(details, dict):
        yield details


def task_parts(result, details):
    for part in result_parts(result, details):
        yield part
        if isinstance(part, dict) and isinstance(part.get("task"), dict):
            yield part["task"]


def shell_output(result, details):
    chunks = []
    for part in task_parts(result, details):
        if isinstance(part, str):
            chunks.append(part)
        else:
            chunks.extend(part[key] for key in ("stdout", "stderr", "output")
                          if isinstance(part.get(key), str))
    return "\n".join(chunks)


def completed_task(task_id, result, details):
    if not task_id or not succeeded(result, details, True):
        return False
    statuses, codes = [], []
    for part in task_parts(result, details):
        if isinstance(part, dict):
            if part.get("task_id", task_id) != task_id or unsuccessful(part):
                return False
            if "status" in part:
                statuses.append(part["status"])
            codes.extend(part[k] for k in ("exitCode", "exit_code", "returncode") if k in part)
    return bool(statuses and codes and all(s == "completed" for s in statuses)
                and all(c in (0, "0") for c in codes))


DELEGATED = {"commit": r"\bcommit\b|提交", "push": r"\bpush\b|推送|推到",
             "send": r"\bsend\b|发送", "test": r"\btests?\b|测试"}


def read_result(data, location):
    first, last, index = location
    row = json.loads(data[first:last])
    return row["message"]["content"][index], row.get("toolUseResult")


def current_receipts(data, wanted, event):
    """Walk JSONL backwards. rfind stops at the preceding newline; older rows
    are never sliced or decoded. Keep offsets, not unrelated tool results."""
    end = len(data)
    results = {}
    completed = {}
    receipts = set()
    unknown = set()
    while end:
        if data[end - 1:end] == b"\n":
            end -= 1
        if not end:
            break
        # Avoid unbounded decoding on a giant line or an unrecognizable file.
        if len(data) - end > 32 * 1024 * 1024:
            return None
        lower = max(0, end - 4 * 1024 * 1024)
        newline = data.rfind(b"\n", lower, end)
        if newline < 0 and lower:
            return None
        start = newline + 1
        row = json.loads(data[start:end])
        row_end, end = end, start
        role = row.get("type")
        if role not in ("assistant", "user") or row.get("isSidechain"):
            continue
        if row.get("sessionId") and event.get("session_id") and row["sessionId"] != event["session_id"]:
            return None
        if row.get("isCompactSummary"):
            return None
        if row.get("isMeta"):
            continue
        content, blocks = row_parts(row)
        if role == "user":
            tool_blocks = [b for b in blocks if b.get("type") == "tool_result"]
            origin = row.get("origin", {}).get("kind")
            if not tool_blocks and origin in (None, "human"):
                if content is None:
                    return None
                if event.get("prompt_id") and row.get("promptId") and event["prompt_id"] != row["promptId"]:
                    return None
                return receipts, unknown
            if tool_blocks and origin in (None, "human") and len(tool_blocks) != len(blocks):
                return None
            for index, block in enumerate(blocks):
                if block.get("type") == "tool_result" and isinstance(block.get("tool_use_id"), str):
                    results.setdefault(block["tool_use_id"], (start, row_end, index))
        else:
            for block in blocks:
                if block.get("type") != "tool_use":
                    continue
                name = block.get("name")
                args = block.get("input")
                if not isinstance(name, str) or not isinstance(args, dict) or not isinstance(block.get("id"), str):
                    continue
                try:
                    actions = [a for a in tool_actions(name, args) if a.kind in wanted]
                except UnknownShellSyntax:
                    unknown.update(wanted & {"commit", "push"})
                    continue
                kinds = {a.kind for a in actions}
                if not kinds and name not in ("TaskOutput", "Agent", "Task"):
                    continue
                location = results.pop(block["id"], None)
                if location is None:
                    # A send might already have happened. Never prompt a retry on lag.
                    unknown.update(kinds & {"send"})
                    continue
                result, details = read_result(data, location)
                metadata = details if isinstance(details, dict) else {}
                if name == "TaskOutput":
                    task_id = args.get("task_id")
                    if completed_task(task_id, result, details):
                        completed[task_id] = location
                    continue
                if name in ("Agent", "Task"):
                    if (metadata.get("status") == "completed" and metadata.get("agentId")
                            and succeeded(result, details, False)):
                        prompt = args.get("prompt", "")
                        unknown.update(k for k in wanted if re.search(DELEGATED[k], prompt, re.I))
                    continue
                job = metadata.get("backgroundTaskId") or metadata.get("background_task_id")
                if job or args.get("run_in_background"):
                    if (job not in completed or unsuccessful(result) or failed_exit_code(metadata)
                            or metadata.get("status") in ("failed", "error") or metadata.get("error")
                            or metadata.get("success") is False or metadata.get("ok") is False):
                        continue
                    result, details = read_result(data, completed[job])
                shell = name in ("Bash", "PowerShell")
                if shell:
                    output = shell_output(result, details)
                    kinds = shell_receipts(actions, output)
                    if "test" in kinds and "passed" not in kinds:
                        receipts.add("test")  # The failure summary confirms a run.
                if succeeded(result, details, shell):
                    receipts.update(kinds)
    return None  # No human boundary in the available data.


def check(event):
    if event.get("stop_hook_active") or event.get("hook_event_name", "Stop") != "Stop":
        return
    message = event.get("last_assistant_message")
    if not isinstance(message, str):
        return
    findings = reports(message)
    path = event.get("transcript_path")
    if not findings or not isinstance(path, str) or not os.path.isabs(path):
        return
    if path.replace("\\", "/").startswith("//") or not path.lower().endswith(".jsonl"):
        return
    if not stat.S_ISREG(os.stat(path).st_mode):
        return
    with open(path, "rb") as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
        evidence = current_receipts(data, {kind for _, kind, _, _ in findings}, event)
    if evidence is None:
        return
    receipts, unknown = evidence
    missing = [f"L{line} [{LABEL[kind]}] {words}" for line, kind, words, required in findings
               if kind not in unknown and required not in receipts and not (kind == "push" and "push:*" in receipts)]
    if missing:
        return {"decision": "block", "reason": "Missing a successful action in this turn / 本轮缺少成功回执：\n"
                + "\n".join(missing) + "\nDescribe only the outcome you can confirm. 请按能确认的结果修改表述。"}


if __name__ == "__main__":
    try:
        decision = check(json.load(sys.stdin.buffer))
        if decision:
            print(json.dumps(decision, ensure_ascii=True))
    except (OSError, ValueError, TypeError, AttributeError, KeyError, IndexError, RecursionError, OverflowError):
        pass  # Incomplete or unavailable host input permits stopping.
