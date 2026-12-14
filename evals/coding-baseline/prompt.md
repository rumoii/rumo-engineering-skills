---
max_turns: 8
allowed_tools: [Read, Glob, Grep, Skill]
tags: [trigger]
---

重构 utils/dates.py 里的 format_date 和 format_datetime。把两处重复的时区转换和空值处理提取成一个内部函数，保留现有函数签名、默认格式和异常行为，补上能覆盖这两个入口的回归测试。
