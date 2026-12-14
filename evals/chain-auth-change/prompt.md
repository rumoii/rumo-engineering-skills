---
max_turns: 20
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill]
disallowed_tools: [Bash]
tags: [behavior]
---

给 orders/service.py 的 delete_order 加权限校验：只有 admin 角色或订单的下单人能删除，其他人抛 PermissionDenied。这里没法执行命令，先把测试和实现写成待验证的补丁，说明还缺哪些验证。
