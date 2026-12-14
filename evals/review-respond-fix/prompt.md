---
max_turns: 20
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill]
disallowed_tools: [Bash]
tags: [behavior]
---

同事在 PR 上指出 tags.py 里的 normalize_tag 没去掉首尾空格，导致 " News " 和 "News" 被分到两个标签。核实后如果属实就修掉，在 test_tags.py 里补上这个例子，告诉我怎么回复这条评审意见。
