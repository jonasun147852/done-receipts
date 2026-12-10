# Privacy

done-receipts runs entirely on your computer as a Claude Code or Cowork Stop hook.

- It doesn't collect, store or send any data. It has no network access and makes no requests.
- It doesn't write files or keep logs.
- When Claude's final reply contains a completion claim, it reads the current turn of the local session transcript that the host passes to it, in memory, to look for matching tool actions. It stops reading at your last message.
- The only thing it returns is a short note to Claude naming the unsupported claim and its line number. That note never includes tool output or recipient addresses.

Questions or concerns: https://github.com/jonasun147852/done-receipts/issues
