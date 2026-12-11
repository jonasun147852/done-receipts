# done-receipts

Claude sometimes ends a turn by saying it committed, pushed, ran the tests or sent something. done-receipts checks that claim against what actually ran in that turn. If there's no successful action behind it, Claude can't stop yet. It's told which line has no receipt, and it either does the work or rewrites the line to say what really happened.

It's a single Stop hook. It doesn't call a model, write files or use the network.

## What it checks

| Claim in the final reply | Receipt it looks for in the current turn |
| --- | --- |
| Committed / 已提交 | A successful shell call that runs `git commit`, with no git error in its output |
| Pushed / 已推到远端 | A successful `git push` with no rejection or error in its output |
| Tests passed / 测试过了 | A test runner or test script that finished without a failure summary |
| Sent / 发出去了 | A successful call to a sending tool, such as an email or message tool |

It reads English and Chinese. Questions, negations, quotes, plans ("I'll commit after review") and unchecked to-do items don't count as claims. When it can't tell, it lets Claude stop. We'd rather miss a claim than block an honest one.

The full matching rules are in [RULES.md](RULES.md).

## Examples

| Final reply | What ran this turn | Result |
| --- | --- | --- |
| 已提交。 | `git commit -m "Update guide"` succeeded | Stops normally |
| I pushed the changes. | The only push was in an earlier turn | Asked to fix the push line |
| Tests passed. | `python3 -m unittest` passed | Stops normally |
| I sent the email. | Only a draft was created | Asked to fix the send line |

## Install

In Claude Code, add this repository as a marketplace, then install the plugin:

```text
/plugin marketplace add jonasun147852/done-receipts
/plugin install done-receipts@done-receipts
```

It needs Python 3.8 or later. The hook tries `python3`, then `python`, then `py -3`, and uses the first one that actually runs, so the Microsoft Store placeholder for `python3` on Windows doesn't stop it. On Windows it runs through Git Bash, which Git for Windows installs. If no Python is found, the check is skipped and Claude stops normally.

It runs in Claude Code and Cowork. Hooks don't run in claude.ai chat, so it does nothing there.

## What it reads, and what it doesn't

The hook gets the final reply from the Stop event. Only if that reply contains a completion claim does it open the session's local transcript file. It reads backwards from the end to your last message, so it only sees the current turn. There it looks at tool names, commands, success flags and error text.

It doesn't keep logs, write files, send anything anywhere, call a model, read memory, or open your project files or attachments. The message it returns to Claude holds the matched words and line numbers only, never tool output or recipient addresses.

If the transcript is missing, malformed or too large, it lets Claude stop and says nothing.

## Limits

A receipt shows that an action of the right kind succeeded in this turn. It doesn't prove a particular commit hash, branch, test count, or that an email reached the inbox. Unusual wording can slip past. A failure that's hidden behind `|| true` and prints no error will pass.

## Support

Open an issue at https://github.com/jonasun147852/done-receipts/issues.

## License

MIT. See [LICENSE](LICENSE).
