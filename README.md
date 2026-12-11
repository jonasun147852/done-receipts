# done-receipts

A Claude Code and Cowork plugin that checks Claude's "I committed / pushed / tested / sent it" lines before a turn ends. If there's no successful action behind the claim in that turn, Claude is asked to do the work or correct the line.

The plugin lives in [done-receipts/](done-receipts/), and its [README](done-receipts/README.md) explains what it checks, what it reads and its limits. The full matching rules are in [RULES.md](done-receipts/RULES.md).

## Install

```text
/plugin marketplace add jonasun147852/done-receipts
/plugin install done-receipts@done-receipts
```

You'll need Python 3.8 or later. The hook tries `python3`, then `python`, then `py -3`, and uses the first one that runs.

## Tests

The tests feed the hook synthetic Stop events and transcripts, so they never read a real session.

```text
python3 -B tests/run.py
```

## License

Released under the MIT License, which you can read in full in [LICENSE](LICENSE).
