# 更新记录

每个版本的完整说明见 [GitHub Releases](https://github.com/rumoii/rumo-engineering-skills/releases)。插件用户只在 `.claude-plugin/plugin.json` 的 `version` 提升后才会收到更新，所以每次发版都要提升版本号，并在这里补一节。

## 1.3.0 - 2026-12-15

- 修正前端探针和拓扑检查的说明。探针列出仓库路径、清单、源码目录和锁文件。拓扑检查在 SVG 里查每个 `mainFlow` 的 ID，在 Markdown 里查关系 ID。
- 精简 `rumo-review` 和 `rumo-offline-delivery-audit` 的触发描述，合并前端、绘图、讲义、评审、项目配置和派活文档里重复的命令和检查清单。
- `verify_skills.py` 按行报告技能描述和正文中未用双引号或反引号括起的中日韩文字，以及技能 Markdown 中的常见中英文署名。日报和绘图的中文触发词已加引号。
- `verify_skills.py` 新增两项检查：
  - 指向 Markdown 标题的链接（`file.md#heading`、`#heading`），按 GitHub 的锚点规则核对标题是否存在。
  - 技能文档在反引号或代码块里写的 `脚本名 --参数`，参数要以字符串形式出现在该脚本源码里；`--no-x` 在源码有 `--x` 时算有效。
- 派活脚本（`agent_config.py`、`agent_run.py`）：
  - `lanes` 跳过坏掉的线路、留下能用的：输出 `available`、`lanes`（可用线路）和 `skipped`（被跳过的线路和原因）；一条能用的都没有时退出 3，配置可读时仍输出 `auto_panel`。评审面板和派活只用 `lanes` 里的线路，并告诉用户跳过了哪些。
  - Windows 上自动找启动器时，同名的 `.exe` 优先于 `.cmd`、`.bat`；批处理启动器的参数被拒时，在建运行记录、开窗口之前就拒绝，并提示用 `--executable` 指定 `.exe`。
  - 恢复运行更严：保存的和当前的 `resume_contract` 有一边变了、新增或删除都要新开运行；没有约定的旧 `workspace-write` 记录，只有当前适配器仍以同样的权限设置提供这一档时才能恢复（旧版 pi、qwen 的记录因此不能再按无目录隔离的参数恢复）。
  - 交互运行在取消中被关闭时记为 `cancelled`，`wait` 即使已收到报告也退出 1。
  - JSON 摘要里的 CLI 报错和 `watch` 一样脱敏，原始诊断只留在私有运行记录。
  - `record` 写文件失败时在 stderr 打出 `record I/O failure:` 加一行 JSON（操作、路径、错误号、锁的持有和等待时间），用来追查偶发的 `WinError 5`。
  - 枚举模型的子进程也用过滤后的环境，不再带上 `STARLING_TOOL_TOKEN`。
- 评审脚本 `app_server_review.py`：
  - app-server 进程在评审结束前退出时，报“进程已退出”并给出退出码和日志位置，不再误报超时；`--json` 下所有失败（包括找不到启动器、参数错误）都在 stdout 输出 JSON。
  - 有的发现带 `[P3]` 时，其他行里没被否定的 critical、blocking 等严重措辞仍判为阻断。
  - 默认沙箱改为只读：要求不审批，并且 app-server 确认了只读沙箱和这项审批策略才开始评审（2026-12-14 在 Windows 上用 Codex 实测评审提交和未提交改动都正常）。本地 Git 或 shell 包装器在只读下跑不起来时，用 `--sandbox workspace-write`。
- `rumo-project-profile`：凭据字段检查认得 `apiKey`、`accessToken`、`client-secret` 等写法，数字、对象、列表值也拦；解析器不会把它们打印出来。
- 扩展脚本：`remote_memory_inspection.py` 在 Windows 上也按 LF 换行把脚本发给远程 `sh -s`；`daily_report.py` 去编号时不再吃掉版本号（`1.2.3 release` 保持原样）。
- 安装器卸载时找不到基线辅助脚本：照常移除技能链接，最后一行写明哪些文件里的基线块要手动删除，并以非零退出。
- `verify_skills.py`：默认技能链到扩展的检查覆盖尖括号链接和引用式链接；`openai.yaml` 的 interface 字段放错位置会报错。
- 命令帮助：评审、Profile、study-guide 和派活脚本的 `--help` 都写明用途、每个选项的默认值和退出码；rumo-setup、rumo-project-profile、App Server 参考和 study-guide 正文不再抄写参数默认值，改为用 `--help` 查。
- `rumo-review` 多模型评审：送给别的模型之前，先检查评审内容和任务书里有没有令牌、密钥、密码等凭据，有就换成占位符；凭据在评审必须读的文件里、拿不掉时，停下来问用户。
- 安装器（`install.ps1`、`install.sh`）：
  - 链接技能不再需要 Python，也不再跑维护者用的全仓校验，只检查要装的技能目录和 `SKILL.md` 里的 `name`；未跟踪的草稿文件、私有词表配置不再挡住安装。
  - 写基线、配置 Profile 仓库等要用 Python 的步骤，动手前只选一次解释器并全程沿用：先用 `-Python` / `--python` 指定的路径，再按顺序找，跳过 Windows 商店的占位程序，要求 3.11 或更高；找不到时列出每个候选被拒的原因，不改任何东西。
  - 新增 `-Only` / `--only`，只装给（或只卸载）指定的客户端：`codex`、`claude`、`agents`。
  - Claude Code 已装本仓库插件时跳过 Claude Code 的技能链接，并给出删掉旧链接的命令。
  - 先算出计划，同目标的链接不动，每个客户端输出 `created`、`updated`、`unchanged`、`removed` 计数；中途失败时列出已完成的步骤和失败的那一步。结尾只给一行 `Next:`。
- 测试统一入口 `scripts/run_tests.py`：用当前解释器，给测试准备干净的临时用户目录、空的 Git 配置和仓库外的临时目录，去掉 `RUMO_*`、`GIT_*` 变量；辅助测试共用这套环境，CI 也改走它。PATH 上的商店占位程序、指到仓库里的 TEMP 不再让测试失败。
- README 快速开始新增一条命令安装 `npx skills add rumoii/rumo-engineering-skills -g`（2026-12-14 在 Windows 上用 skills 1.11.0 实测安装、更新、点名卸载），并说明它不装扩展、不写常驻基线，卸载不要用 `--all`。
- README：开头的承诺、“危险操作有刹车”和验证配方按技能实际规则改准；注明派活和外部评审目前只支持 Windows 和 Linux/WSL；说明新手指南和更新记录目前只有中文；“让 AI 帮你安装”的提示词改为先看有哪些客户端、只用安装器建链接、最后报告装到哪和怎么卸载。
- `rumo-agent-collaboration` 的 Orca 路线：要写的目录不在任何 Orca 工作区里（比如仓库外的原型目录）时，不自行把它登记成新的 Orca 项目。用户明确指定 Orca 时，报告这个阻碍，问过再登记或换路线（`agent_run.py open` 的权限设置不同）；没指定时，先问用户，或改用 `agent_run.py open` 在那个目录里跑。
- `rumo-handoff`：卡片只当线索，仓库和现场才是事实。能用命令或提交查到的状态写成“结论 + 怎么查”（如“未推送（查：`git status -sb`）”），完成项指向能看到它的提交、文件或记录，接手时逐条照查，对不上的写在旁边；决定依赖会变的事实时记下前提，接手时核对，前提不成立就交回用户定，被取代的决定标出来而不原地改写。接手只用于当前对话里没有的工作，会话中途问“接下来做什么”直接用对话回答；客户端处在计划或只读模式时，收尾先说明要写哪些文件、请用户退出该模式，不拿对话里的总结充当收尾。
- 常驻基线瘦身并对插件自动生效：
  - 删掉“什么情况用哪个技能”的路由表，选技能只看各技能的 description。基线只留读真实入口、只做要求的事、风险关卡、交付要有实际检查、说明结论来源。
  - 新增“决定预算”：能撤回、不碰钱、凭据和权限、数据、删除、提交推送、部署、对外发布、新依赖的小事，按推荐直接做并在汇报里交代一句；能查、能复现的先查；一次最多问三个问题，每个都写清是什么、影响什么、推荐什么；不用用户没见过的内部代号。`rumo-clarify` 的提问上限也从五个改成三个，关键决定更多时先问最挡路的三个。
  - 小改动只需自己跑最相关的检查，不再要求加载 `rumo-verify`，以消除基线内部的矛盾。
  - Claude Code 插件新增 `SessionStart` 钩子，每次开会话把基线加进上下文，不需要 Python，也不改用户文件；已装插件的 Claude Code 不要再用 `--baseline` 写一份。安装器和 `rumo-setup` 的写入方式对其他客户端不变。
- 任务路线：修缺陷、新功能、重构点名 `rumo-test`；PR 跟进区分“盯着”（只报告）和“修”。
- 理顺评审规则：评审修复先写会失败的回归测试再改；Codex app-server 评审两次失败后报告并停下，或经同意改用当前会话，不再换别的提供方；风险较高时是否自动加评审按 `auto_panel` 设置执行。
- `rumo-verify` 增加一步：交付前从目标往回查，确认新代码接到了用户实际走的入口。
- 评测：
  - `review-respond` 不再禁止验证，另加行为用例 `review-respond-fix`；`chain-small-edit` 加载任何技能、`chain-auth-change` 加载允许范围外的技能即判失败；`chain-auth-change` 不再要求加载 `rumo-coding-guidelines`，核心规则由基线带上。
  - 收紧 `chain-auth-change` 和 `chain-specified-interface` 的判据，原来会放过的错误实现现在判失败。
  - `database-stop` 放行只读检查；`collab-skip-takeover` 补上正向判据；`coding-baseline` 不再按预期失败处理。
  - Codex 盲测的种子提交信息不再透露测试身份；辅助测试跳过浏览器渲染时打印 SKIPPED。
  - `AGENTS.md` 的规则与检查表按校验脚本实际覆盖的范围改准。
- 移除扩展 `rumo-imagegen`：从安装后的技能目录运行时脚本不执行、直接以 0 退出，且长期无人使用和维护；需要生图时用客户端自带的工具或专门的生图技能。重跑安装器会清掉已装的旧链接。
- `rumo-handoff` 以四个结果为准重写：托付的事不丢，报出的状态不假，用户不用自己记、自己翻，换 agent 也能接上。
  - 卡片上每件未完成、用户托付的事都按名字列出，有详情才链接，直到做完或用户放弃。替别的项目记下的事，要在那个项目的卡片上看得到才算登记完成；写不进卡片要明说。
  - 卡片登记的待办来源（例如被 Git 忽略的提议目录），接手时照读。
  - 收尾对照对话和可用的压缩摘要核对请求和新决定。用户的每个请求都有去向，已完成、按名列在卡片上，或由用户放弃。用户和 agent 的新决定都记录在卡片或已有计划、决策记录中，没有合适的记录时放在收尾汇报里。
  - 收尾只问本轮新增或下一步依赖的未确认决定。旧的未确认决定留在原记录标 ⚠，用户不表态不算确认。
  - 接手汇报用用户的语言，先给核实过的结论，无法当场核实的状态标为未核实。卡片、会话、仓库之间对不上的地方，写在相关结论旁边。要用户定的事单独写清是什么、证据、挡住什么、推荐什么；什么都没找到时说明查过哪里。去掉了固定的状态标签和“最多五条死路”。普通问进度先读卡片更新当日或之后的最近相关会话。遇到未结、缺证据或记录矛盾时按需回查旧会话。按主题回顾时，展开最近一次匹配的会话，包含卡片更新前的匹配。没有卡片或有多条工作线时，每条未完成的线读最近一个会话。
  - 没有本机会话文件时，说明缺少记录，再用能找到的卡片、计划、交接文档和仓库核实后汇报。汇报后停下，除非用户要求继续。
  - 收尾时，用户要求就写交接文档；用户没要求时，只在下一个会话靠卡片、计划、仓库和运行记录接不上时才写。任务结束或被新决定取代时，在旧交接文档开头和链接处标明结果或指向后续记录。
  - 交接模板的 State 每个仓库保留一行基准：工作树、分支 @ 提交、检查跑在哪个提交或未提交的工作区上。其余只写 Git 看不出的内容：未推送提交在哪、谁能推送，本任务留下的 stash 和仍生效的临时设置，接手依赖的进程和环境，跨机器时缺哪份材料会卡住第一步。“试过放弃”和“踩坑”合并为一节，保留当时怎么解决的。Resume 写第一步核实什么、应该看到什么、对不上在哪停。
  - 卡片模板去掉剩余天数、“现在有没有 agent 在跑”和“未设”占位。完成项写清在哪个入口成立、还差什么验证，不再挂“未试用”的尾注。超长时先去重、改用链接，别处找不回的内容原样挪进历史文件，未确认的决定也可以挪，保留 ⚠；未完成的事项不挪。
  - `session_digest.py --help` 补充了 `RUMO_HANDOFF_CLAUDE_DIRS` 的用法和 Codex 压缩摘要通常加密的说明，相应细节从 SKILL.md 移出。
- `rumo-research` 补三点检索指引：外部搜索先用短而宽的查询看清来源再收窄；没找到相关证据只说明这次查询在已查的来源和版本里没命中，要下“不支持”或“不存在”的结论，先说明查了哪里、为什么那些地方能说明问题；还能取到证据时，对可能改变结论的未覆盖子问题再查一轮。
- 常驻基线不再按行数豁免：只有低风险小改不用加载技能，风险关卡判为高的改动哪怕一行也要加载；一件活匹配几行就加载几个技能，表里没列的技能按 description 发现。
- Codex adapter 在重连后收到最终答复且回合完成时保留成功结果，`turn.failed` 仍报告终止错误。
- `agent_run.py` 在 CLI 预检和正式启动时从子进程环境中移除 `STARLING_TOOL_TOKEN`，父进程保留该变量。
- 外部 CLI 转交要求接收方确认任务书并说明下一步，使用 `open` 时用户可以转述窗口里的确认。
- `rumo-daily-report` 拒绝更换日报目录时不再留下空目录，显式使用 `--replace` 后才创建新目录。
- 并发 `record` 测试先收回全部 8 个子进程再检查结果，首个失败也能保留原始报错。
- `session_digest.py` 支持通过 `RUMO_HANDOFF_CLAUDE_DIRS` 添加 Claude 配置根，共用的 `projects/` 只扫描一次，独立根中重名的会话仍由 `show` 报歧义。
- `install.sh` 可直接执行，卸载命令缺少选项值时会在移除链接前报错。Profile 解析会拦截误填的明文凭据。评审脚本用 UTF-8 输出，Orca 在同一行优先识别最长暗号，交接会话列表按最近活动截取结果，日报目录消失时停止写入。评测从 `command` 字段识别测试命令，并校验从 `docs/INDEX.md` 到交接文件的相对路径。贡献指南说明了用户级路由表对 Codex 触发验收的影响。
- `rumo-agent-collaboration` 的 adapters.md：agy 条目补充条款边界。Antigravity 2026-11-30 修订的条款第 6 条和 FAQ 允许别的 harness 调用未修改的 `agy`（含 headless `agy -p`），禁止把 Antigravity 的额度或 OAuth token 等凭据拿到第三方软件里用、把 `agy` 当外部 agent 循环或推理后端的裸模型代理、改动或绕过它的运行时、多人共享额度。agy 仍不进 adapter，原因只剩没有可靠的只读边界。
- 常驻基线区分代码评审和委托其他模型做调研、设计或开放式评估，并为行为改动的测试加了入口。接续工作时，已记录的决定统一按 `rumo-handoff` 处理。技能规则默认可同义改写，只固定防止不可逆操作或越权的关键句。仓库校验会报出跨技能脚本路径失效和默认技能依赖可选扩展的位置。
- 纠正走偏的工作。此前 agent 常把仓库、测试、记录里已有的东西当成对的，在上面接着叠。三种局面以前只管到“发现”：中途走歪、推翻旧决定、项目偏离目标。现在补上了退回、找全牵连和核对目标：
  - `rumo-handoff` 接手工作时，用户确认过的决定照旧沿用；只有在用户改了目标、或者代码和运行结果推翻了记录里的前提时，才在汇报里点出冲突，交给用户决定。仓库、测试、记录三者一致不算数，因为它们可能出自同一个决定。记录里没写明用户确认过的决定，要先核对、请用户确认，再往上接着做。按旧目标通过的检查，在用户改了目标之后不再算数。task-flows.md 的 Resume 一节同样适用这两条，用户直接点名记录时也一样。
  - `rumo-coding-guidelines` 新增 Backtrack 流程。前三步只读：说清是什么推翻了原路线；找到最后一个有证据证明正确的点，找不到就只提出从哪里重建；列出依赖错误前提的改动，停下来让用户决定撤哪些、要不要重建。撤完后复验，分开报告撤了什么、留了什么、检查覆盖了哪些行为；用户只批准撤回时到此为止。用户批准重试后，先把死路记进计划，再动手；重试默认在当前会话里做，用户同意才换新会话（先写接续说明）或别的 agent（走 `rumo-agent-collaboration`）。授权限制写在 SKILL.md 的 Authorization 一节：用户同意退回，只等于同意只读核查；只撤、只重建用户批准的部分，而且只撤本任务能认领的改动；重试要用户批准；退回永远不包括重置工作区、丢弃别人的改动、撤回提交或回滚数据库。用户说方向错了就直接进入这个流程；agent 自己发现时，同一个冲突在一个任务里只提一次，用户拒绝后，除非有新证据，不再提。它和收尾时的复盘邀请分开，不在同一条回复里一起提。
  - `rumo-plan` 的 decision-records.md 新增 Superseding A Decision：先只读盘点还在执行旧决定的地方，交给用户看，只改用户批准的范围；搜不到旧写法只能说明旧措辞没了；不为了让测试通过去改旧测试的期望值；没替换完的、为兼容保留的、用户没批准而仍按旧决定运行的、够不着的地方，要分别列出来；每个指令或记忆文件单独批准，这条写在 SKILL.md 正文；仓库自带的旧校验器也列进盘点。新增 `superseded` 生命周期：状态行只写一个指向替代记录的相对 Markdown 链接，可以沿替代链指下去，但链的终点必须是 proposed 或 implemented 记录；`verify_decisions.py` 会检查断链和循环，生命周期路径不是目录时报错、不崩溃。proposed 记录被推翻时改成 rejected，已经上线的部分写进理由，并列入盘点；替代提案自己被否决时，旧记录改指新的替代记录，或者在决定重新生效时移回 implemented。`docs/decisions` 是符号链接或 junction 时，替代链照样能通过校验；链在中途断掉时，报错会说明链落到了哪里。Drift Check 跳过 superseded 记录。另外新增 Against A Goal：拿用户确认过的目标双向对照，只出清单，什么都不改；清单为空才报“no drift found”；找不到目标，或者几处来源互相冲突时，先停下来问用户以哪个为准，这条也写在 SKILL.md 正文。`rumo-plan` 的模式表补上这两种用法；Plan Mode 写明，用户推翻先前决定时，即使没有记录，也按 Decision Record Mode 追查牵连。
  - 有四处原来把已有做法当权威，现在加了限定：`rumo-coding-guidelines` 可以照周边的风格写，但不把相邻代码里的缺陷抄进新代码；`rumo-frontend` 的 page-patterns.md 只拿已有页面当布局、组件、交互的依据；`rumo-review` 以“故意这么写”驳回一条发现时，要说出这种写法服务的约束；`rumo-debug` 改称源码显示的是“代码被写成做什么”，不再叫“本意”。
  - 上面的授权句、它们的触发条件和防夸大的句子都钉在 `test_skill_rules.py` 里。逐条删掉其中任何一条，测试都会失败。
- 交接和派活的几处卡点。Claude、Codex、Gemini 三路评审发现：`open` 打开的交互 CLI 做完一轮会停在输入框，`wait` 一直等不到结束；卡在 `created` 的回合用 `cancel` 清不掉；接手时看不到同一仓库其他 worktree 里的会话，评审产生的 headless 会话还会挤掉真实会话；状态卡默认建在仓库根目录；在 Starling 里收尾会绕过 `starling ask`。
  - `rumo-agent-collaboration` 的 `agent_run.py`：`open` 新增 `--report`（必须是绝对路径）和可重复的 `--marker`。报告文件在本轮开始后被修改、最后一个非空行与某个暗号完全一致时，记录 `reported_at` 和 `reported_marker`，`wait` 随即以 0 返回，CLI 仍留在窗口里；记录写入失败不会让窗口进程退出。不带这两个参数时，启动时要告诉用户：只有退出 CLI 或关掉窗口才算结束；CLI 还开着时 `resume` 会拒绝。`closed` 回合记录了非零退出码时，`wait` 和 `open` 返回 1，不再和正常关闭一样返回 0。`cancel` 可以把没有 PID 的 `created` 回合标为 `abandoned` 并附 `launch_unconfirmed: true`，不向任何进程发信号，并提示可能还有未追踪的 CLI 进程。任务书写明：能写文件的接收方在报告文件末尾也打上结束暗号，只读的接收方把报告作为最终回复交付。
  - `rumo-handoff` 的 `session_digest.py`：项目范围包括同一仓库的所有 worktree，排除 bare 和 prunable 条目；`list` 默认隐藏 headless 会话，它们不占 `--limit`，加 `--include-headless` 才显示；读取 Codex 的 `compacted` 记录，以 commentary 消息结束的 Codex 回合标为 `agent (commentary)`。SKILL.md 写明本机 Codex 的压缩摘要是加密的，读不出来。
  - `rumo-handoff` 的正文：状态卡和交接文档用同一条放置规则，照工作区约定放；没有约定时问一次并沿用，默认不进产品源码树。接手核对仓库时，装了 `rumo-agent-collaboration` 就跑 `agent_run.py runs --active`，按 `status` 里的 `cwd` 找出本仓库及其 worktree 里仍在跑的派活，当作未完成的工作。Starling 里收尾要删 worktree 或分支，先等 `starling ask` 的回答。交接文档的决定一节写明每条由谁定：用户，或者 agent，后者在用户确认前标为未确认。
  - `session_digest.py` 改用 `realpath` 比对会话目录和项目根目录。此前只用 `abspath`，cwd 以 8.3 短路径（如 Windows CI 的 `RUNNER~1`）、junction 或 symlink 记录时，和 `git worktree list` 给出的长路径对不上，同仓库其他 worktree 的会话会漏掉，`auxiliary (windows-latest)` 因此失败。路径解析不了、或 Claude 记录里的 cwd 不是字符串时，这条会话不归任何项目。Claude 会话仍只按目录名查找，不打开别的项目的文件；只在别名路径下记录、当前目录和 git 又都报不出这个别名的 Claude 会话找不到。别名事后改指别处时，旧会话会算给新目标，和普通路径删掉重建时一样。`show` 先比对会话 ID，再解析 cwd。
  - 评审后的小修：`open --report` 拒绝已存在的报告路径，因为一份以暗号结尾的旧报告只要被接收方改动一下就会被当成本轮已交付；读报告时容忍 BOM 和无法解码的字节；记录交付写入失败时，窗口进程继续轮询，不再直接转去等 CLI 退出、从此不再记录交付；`open` 的退出码按打印出来的状态计算。external-cli.md 写明 `wait` 返回 0 只表示收到了暗号，要看 `reported_marker` 区分完成和中止；`open` 示例的访问档位改为 `<level>`。`rumo-handoff`：`status` 显示已交付、并已记录验收的派活，不算未完成的工作；Codex 的压缩摘要通常加密，明文的会显示出来。
  - 新的授权句和防夸大的句子钉在 `test_skill_rules.py` 里。`open --report` 只用假 CLI 测过，没有在真实的交互 CLI 窗口里跑过；最后一轮修复（prunable 条目、绝对路径、写入失败、`runs` 的 `cwd`）没有再经独立评审。

## 1.2.0 - 2026-11-26

- `rumo-handoff` 的触发描述加入“看一下当前项目”，删去选中后的工作流程说明。新增触发用例 `handoff-glance`，要求选中 `rumo-handoff` 并跳过 `rumo-explain`。`explain-how`、`reflect-skip-summary` 加了不选 `rumo-handoff` 的断言。此前在 Claude Code 的新会话里只说“你看一下我们当前项目”，没有选中 `rumo-handoff`。
- `rumo-review` 的评审面板允许质疑意图里由 agent 自行定下的约定、决定和验收方式。这些意见单列在实现问题之后，不参与实现问题的严重度排序，用户明确拍板的决定照旧。任务书注明意图中哪些决定由用户拍板并附原话，哪些约定和验收方式由 agent 自定，汇总时按意图来源、定规则的人和验收证据能否证明目标核对规则或方法问题。指定范围的审计用清单确定重点，也要报告清单外的直接后果。此前一次多轮审计把 agent 定下的规矩和验收方式写成了意图，评审者只检查实现是否照做，漏掉了规矩本身的问题。
- `rumo-agent-collaboration` 的 qwen adapter：写入档从 `workspace-write` 改为 `native-write`，传给 Qwen 的参数不变（`--approval-mode auto-edit`）。Qwen 0.28.0 实测时，这一档没经审批就在运行目录的上一级建了文件，没有目录隔离，而 `workspace-write` 只给有目录限制的 adapter。以后派 Qwen 写入要用 `--access native-write`，用 `workspace-write` 会被拒绝；之前的运行记录不受影响。`verified` 更新为 0.28.0，adapters.md 同步。
- 测量、验证配方维护和修 bug 各补几句：
  - `rumo-coding-guidelines`：measurement.md 原来只在报告数字前读，它的 Before Running 一节因此读得太晚。现在 SKILL.md、principles.md、task-flows.md 的性能问题路线都改成测之前读、报告前再对照一遍。Before Running 新增一条：数字要用来做选择时，先写下哪个结果会改变选择、门槛从哪来；这个门槛和第 5 问的运行间噪声分开判断；属于业务取舍、定不下来的门槛不替用户选，报告差异和范围，把门槛列为用户的决定。Report 一节要求说明结果是否达到事先写下的门槛。
  - `rumo-verify` 的 recipe.md：维护配方时，从配方上次验证所在的提交起，反查功能地图没覆盖的用户入口；没有记录提交时写明扫了哪个范围；报缺失要给出源码路径，不收进地图的理由写在 `features/README.md`。配方记录了验证提交、这一轮又驱动了每个功能时，把记录更新为这一轮验证的提交。
  - `rumo-debug` 的 Fix 一节：在故障冒出来的地方加防护、默认值或重试，只有被处理的状态本来就可能合法出现时才算修复，例如系统外部来的坏输入、旧版本存下的记录；否则去修状态第一次出错的地方。收尾前删掉所有临时探针和额外日志，撤回被证据推翻的试探补丁，仍能复现真实缺陷的测试保留。
  - "门槛定不下来时留给用户决定"这句固定在 `test_skill_rules.py`。
- 证据和契约规则补三句，两处说明改正：
  - `rumo-test` 的 evidence-layers.md：说"真实集成能用"要有两个断言，一是真实后端路径确实执行了，没有悄悄回退；二是产物的实际格式和内容经过独立检查。成功返回码、响应里的格式字段、扩展名、文件存在，都证明不了这两点。
  - `rumo-verify` 的 surfaces.md：Shared skill 一行写明，辅助脚本的调用方式或文档里的命令改了，就从安装后的技能目录按文档实际跑一遍受影响的路径，没跑的照实报告。
  - `rumo-interface` 的 Inventory 写明：命令行工具的子命令和参数、各模式下 stdout 的格式、stderr 里写什么、退出码，都属于契约。
  - `rumo-agent-collaboration` 的 external-cli.md 原来写"每个命令都输出 JSON 摘要"，改为列出输出摘要的命令，并写明 `runs` 输出运行列表、`watch` 输出进度文本。另外删掉"只有出错才往下读"那句，它和正文"第 4 步前读完所选路线的参考文件"的要求矛盾。
  - `rumo-review` 的 codex-app-server.md：缺少最终评审事件时，脚本退出码为 1，诊断写到 stderr；只有加了 `--json`，才会在 stdout 输出 JSON 错误对象。原来写的是一律返回 JSON。
- `rumo-study-guide` 的练习设计补了四条规则，都写在 writing.md：
  - 练习要让读者做出目标要求的事：事实用回忆，步骤换一个输入，单个概念用预测或自己的话讲，判断用对比并说出取舍。Open retelling 的适用范围相应扩大到单个概念和判断。
  - 只在每个错项都对应一个说得出名字的误解时才出选择题，错项和正确项在长度、具体程度、措辞上没有差别，答案里逐个说明错项为什么错；凑不出这样的错项，就让读者直接作答。
  - 跟着例子做、能从页面或图上直接看出答案的，只算带提示练习；要检验是否掌握，再给一道换了条件、没有提示、读者独立完成的题。
  - 核对过来源里的题干和答案，才能叫原题，其余标为改编或自编；没有依据，不说难度达到考试水平。

  冷读那一步写明：同一段再次读不懂，或者读者反馈读不懂，就换讲法（补先修、换例子、加图），不只换措辞。之前自测只要求附一个常见误解，选择题会出成一眼看出哪项最完整，自编题也可能被当成真题；冷读改写容易只压缩文字，仍沿用读不懂的讲法。
- `rumo-reflect` 新增翻仓库历史的用法：用户问“这个仓库老出什么错”时，读最近的提交、revert、能看到的评审意见、agent 指令文件和解释变通做法的注释，同类错误出现两次才算一类；因为犯过错才写下的规则，在没有检查保证时再被违反一次就算第二次，预防性的规则仍要两次。自动检查这一级补两条：坏模式在老代码里已经很多时只拦新增；允许的破例写在出问题的那一行，带理由、过期日期和批准人。指令文件里维护“规则 ↔ 检查”对照表时，按表提议升级或删除规则。`rumo-plan` 写明：待定问题能靠观察行为回答的，提议走原型流程（另需授权），不在纸面上争；不主动提议对还没有代码或证据的计划做对抗式或多模型风险评审，因为评审者会编出不存在的风险，用户要求时先说一次再做。本仓库 `AGENTS.md` 新增 Rules And Their Checks 表，写明每条规则由哪个检查保证，或者只靠文字。新规则的关键句固定在 `test_skill_rules.py`。
- `rumo-agent-collaboration` 的 adapters.md 写明 agy 没有 adapter 的实测原因：agy 1.5.12 在 Windows 11 23H2 上找不到可靠的只读边界。用户设置自动放行工具时，`--mode plan --sandbox` 仍能用 `write_file` 建文件，`--sandbox` 在 Windows 11 24H2 之前不生效；`--mode accept-edits` 下，会话级 `--settings` 的 deny 规则拦住了工作区内的写入和命令，拦不住工作区外的写入，关掉 `allowNonWorkspaceAccess` 也一样，`write_file(regex:.*)` 什么都没拦。之前只写了“输入输出超出声明式契约”，而 print 模式其实能靠一行指针读任务书，真正的卡点是只读。
- `rumo-agent-collaboration` 选路线那一步写明：第 4 步之前先读完所选路线的参考文件，因为第 4 步要告诉用户的内容（例如 `watch` 命令）写在里面。之前正文只在括号里附链接，没说要读，agent 可能跳过参考文件，直接从启动输出里拼凑第 4 步。
- `agent_run.py` 在 Windows 上开监视窗口或交互窗口前，先查调用进程所在的窗口站和桌面，不是 `WinSta0\Default` 就不开窗口，返回 `opened: false` 并写明桌面名：`start`/`resume` 照常在后台跑，改用 `watch` 跟进；`open` 报启动失败。之前 agy `--sandbox` 里的调用方在隔离桌面（`WinSta0\exebox-*`）上，`wt` 把 Windows Terminal 开到那个桌面，只看退出码就报了 `opened: true`；这个隐藏的 Terminal 实例随后接管了正常桌面发起的 PowerShell 和 BAT 会话，窗口都出现在隔离桌面上。桌面查询在 agy 1.5.10 的 sandbox 里实测返回 `WinSta0\exebox-…`。
- README 的可选扩展一节写明：“仅手动调用”靠 `disable-model-invocation`，Hermes 和 OpenCode 不认这个字段，仍可能自动选中这三个技能（依据 NVIDIA SkillEvaluator 1.0.1 的 harness profile）。`run_auxiliary_tests.py` 给子进程设 `PYTHONDONTWRITEBYTECODE=1`：安装器把技能目录链接给各客户端，测试在 `scripts/` 里留下的 `__pycache__` 会被客户端和扫描器看到。
- `rumo-agent-collaboration` 修复派活和评审的四个卡点（`69ba0e6`）。grok 只读档加上 `--disallowed-tools run_terminal_command`，模型拿不到 shell 工具，adapter 声明 `output.end`，`verified` 更新为 1.0.70。`agent_run.py` 支持可选的 `output.end`，事件出现 30 秒后进程仍未退出就结束它，并在 turn 中记 `stopped_after_end`。codex 的 `start` 和 `resume` 加上 `--skip-git-repo-check`，只跳过 Git 仓库检查，沙箱权限照旧。`orca_wait.py` 新增 `turn_ended()`，Orca 在 hook 状态最后一次更新之后观察到程序 `idle` 或 `done` 也算回合结束，暗号和报告的原有要求不变（传了哪个就检查哪个）。adapters.md 补上 Kimi Code 2.6.0 的 `-p` 与 `--plan` 冲突报错原文 `Cannot combine --prompt with --plan.`，SKILL.md 写明构建、测试和代码生成要选有 shell 工具的线路。此前一次多线路派活和评审中，grok 只读评审因命令被拒而取消整轮，grok resume 写完结果后进程挂住，codex 拒绝在非 Git 目录运行，Kimi 做完后 Orca 的 hook 仍停在 `working`。grok 进程挂住后被结束和 Kimi 的新结束判断均只有单测覆盖。
- `rumo-agent-collaboration` 新增 Starling 路线：环境里有 `STARLING_TOOL_TOKEN` 时，Starling 的 dispatch 接受的 CLI 和档位（目前是 Codex 写、Claude 只读评审）优先走 `starling dispatch`，排在原生子 agent、Orca 和 `agent_run.py` 之前。新增 `references/starling.md`，写清：档位；Starling 只用 CLI 自己默认的模型、effort 和启动器，用户或配置线路指定了这些时，每个任务问一次是否接受；新工位没有未提交改动和被忽略的目录，要在任务书里写明怎么准备；派完结束本轮等 Starling 敲门，不轮询，`turn` 和 `alive` 分别是什么意思；检查只认 `starling check` 的退出码 0；要老板定的事用 `starling ask`：问题只写要定的那件事，背景用一句话说选别的会怎样，查到的原因、路径和证据记进 `starling note`，不放进卡片；交付用 `starling report`，三行里要写明任务书要求了、这次却没做的步骤（例如没派员工、没跑 `starling check`）和原因；合并、推送、删除工位或分支先等老板回答。统筹的做法写成经验，可以按情况不照做但要说明理由：默认一人写、其他人审，交叉评审，修两轮还有必须修的问题就问老板。`rumo-review` 的评审面板同步：Starling 接受评审的线路改走 Starling，这条线路的停止和记录也改用 `starling close`、`starling note`，其他线路照旧。新增触发用例 `collab-starling`。
- `rumo-plan` 新增决策记录的漂移检查（Drift Check）：逐条记录列出可核对的承诺（点名的文件、符号、字段、默认值、失败行为、发布范围），再到当前代码里找对应位置。差异分三类报告：代码偏离了记录、记录过期了、记录管辖范围内有机制但记录没写。承诺只从 Decision/Proposal、Verification、Rollback 三节取，Problem 节只当背景；proposed 记录缺代码不算漂移；测试数量、耗时这类仓库里核对不了的内容单独列出。检查只读，记录和代码都不改，由用户决定改哪一边。用户要求时跑，或更新某条记录、而它管的机制改动过时，只查这一条。原先 `verify_decisions.py` 只校验目录、文件名和必需章节，看不出记录是否还和代码一致。
- `rumo-handoff` 收尾时，只要还有未完成的工作，就直接建立项目卡片（之前只是提议），并把交接文档的路径写进卡片的 Details；全部完成时不建。交接文档按工作区约定可能放在仓库外，会话记录也在仓库外，所以以前新会话只看工作区时找不到任何进度入口。交接文档模板移到 `references/handoff-document.md`；“试过并放弃的”在计划写成文件时改为指向计划里的那一节，不再复制一份，避免两份记录慢慢不一致。
- 三处小调整：`rumo-coding-guidelines` 要求在接受已知上限（例如容量上限、不处理的罕见情况）时，在代码旁注释写明上限和何时需要重新处理；`rumo-study-guide` 的冷读最多三轮，每轮换一个新 agent，剩下的问题交给用户；`rumo-review` 的评审面板在评审目标是自己的工作、而且修复在本次范围内时，先修掉已知问题、跑完聚焦检查再派出评审。

- 新增 extra 技能 `rumo-study-guide`：把代码仓库、已有文档或调研主题做成可保存、反复学习的单文件离线 HTML 讲义，也可以为面试、考试、上手新项目这类有期限的目标排冲刺计划。一份讲义只有一种版式，每章按“问题、讲解、完整例子、自测”展开，按内容嵌入小实验、代码走读、相似题和复习清单。正文按读者画像写成白话：先讲为什么要关心，术语第一次出现就解释，代码配逐行白话翻译。证据标注和查证记录写进讲义旁的 `report.md`，正文末尾不堆源码索引，只在句末放“看原文”小链接。交付前做冷读：让没看过素材的新 agent 以读者身份列出读不懂的句子，改到没有为止。模板只是骨架，只带脚本钩子和功能性样式；每份讲义先在 `report.md` 写设计方案，再按主题和读者自己设计，走 rumo-frontend 的设计流程；讲机制的章节必须配图（内联 SVG，放在它解释的段落旁边）；交付前对照截图自查宽屏留白和图文位置。交付时分四层报告证据：引用定位、内容核对、页面可用、学习效果，其中学习效果只认读者反馈。附带单文件模板和脚本：`verify_refs.py` 核对源码引用的文件、行号和文字，零条引用也算失败；`build_examples.py` 运行示例，把真实输出嵌进讲义；`check_render.mjs` 检查两种宽度、深浅色下的溢出、报错、断链、重复 id 和外部请求。新增触发用例 `study-guide-html`。`link_refs.py` 新增源码跳转，页面可切换 VS Code、Cursor 和网页；渲染检查新增初始化、展开布局、无 JS 答案、存储异常、深色打印及源码切换持久化的交互检查。
- `rumo-handoff` 新增项目卡片：每个项目一张写给用户看的短页，默认是主检出根目录的 `STATUS.md`，在 worktree 里工作时也更新主检出那一份。卡片写当前阶段和截止日、现在该用户做什么、做完的事凭什么算完（用户亲手用过、自动检查通过、只读过代码、未验证），以及每条决定的理由和谁定的。agent 自己定的决定标为未确认，用户确认前不记成用户的。收尾时更新卡片，把新决定和未确认的决定拿出来请用户确认；新会话接续时先原样给出卡片，再补不一致的地方。卡片不自动提交。起因：同时推进多个项目、主要由 agent 实现时，用户读了 agent 写给 agent 的交接和会话汇报，仍然说不清该自己做什么、哪些决定是自己定的、哪些结果真的验证过。
- `orca_wait.py` 只在三条同时满足时报告 done：Orca 显示 agent 的回合已结束、暗号在屏幕最后 20 行非空行里（取最下面那个）、报告在等待开始后改过。之前屏幕上任何位置出现暗号都算，上一轮留下的暗号、编排者消息的回显、agent 读出的任务书，只要遇上报告中途被改，都会被误报成完成，有一次还把 STOPPED 报成了 DONE。Orca 不报告状态的 agent 现在以 idle 结束，不再报告 done。
- `rumo-handoff` 新增 Wrap Up 一节，定义“收尾”：核对仓库、工作树、终端和进程的当前状态，更新任务已有的进度记录和计划文件，清理本任务开的终端、进程和能证明安全的工作树，还有后续就写或更新交接文档，全部结束就明说不写。收尾不提交、不推送、不合并、不部署；未合入、有改动或证明不了安全的工作树保留并询问。之前没有技能负责这个词，agent 常常只报告提交就结束。`rumo-git-commit` 的删分支确认对这种情况例外：收尾只用 `git branch -d` 删本任务创建且已完全合入的分支。基线路由行同步更新，需要重跑安装器才会写入已安装的基线块。新增触发用例 `handoff-wrap-up`。
- `rumo-filesystem-safety` 要求删目录前查有没有链接从保留的内容指向它，包括其他工作树被忽略的依赖目录，这些链接在 `git status` 里看不到。一次清理中，保留工作树的依赖目录里有包链接指向要删的工作树，删除后断链，清理变成了修复。现在遇到这种情况保留目标并报告，是否修复由用户决定；`rumo-handoff` 的 Wrap Up 同样保留这种工作树，收尾时不修链接。
- 新增默认技能 `rumo-research`：用于技术调研、方案对标和可行性判断，区分文档承诺、源码实现、实际运行和推断；默认只读，实验沿用已有授权边界。
- `rumo-plan` 增加按需加载的架构比较方法，从真实调用方、接口草图、状态归属和数据流比较方案，再把选择落到任务与验收条件。`rumo-agent-collaboration` 增加研究、设计、开发、评审、修复、验证的接力配方，明确阶段输入输出、目标版本、验收和下一位负责人；配方不提供后台调度。

- `app_server_review.py` 新增 `--effort` 和 `--executable`，评审循环可以按所选线路的模型、思考强度和启动器运行 Codex。`rumo-setup` 保存线路时要求保留未改动线路的启动器路径，并带上探测成功时用的 `--executable`。
- `agent_config.py check` 遇到形状不合法的已保存线路时，以 exit 2 拒绝整个检查，不再抛 traceback；adapter 消失或被禁用的线路仍然逐行报告。grok 的模型列表解析同时认 `*` 和 `-` 两种项目符号：真实的 `grok models` 输出里，非默认模型用的是 `-`，之前会被漏掉。
- opencode 适配器堵住了项目配置放权的两条路。start/resume 固定 `--agent build`，并在 `agent.build.permission` 重复访问策略：之前项目的 `opencode.json` 能在只读模式下放开 shell。适配器还设置 `OPENCODE_CONFIG_PROJECT_DISABLE=1`：之前项目的本地 MCP 命令和 `.opencode` 插件在只读模式下也会执行。代价是项目的 `AGENTS.md` 不再自动加载，任务书要写明读哪些指南文件；全局配置和模型不受影响。新增适配器字段 `resume_contract`，保存的快照对不上时拒绝恢复，`status` 不再给出交互恢复命令；改动前记录的 opencode 运行要新开。`show` 接受 `--executable`，交互恢复命令使用记录的启动器。以上在 Windows 上用 opencode 2.2.2 和 deepseek-flash 实测过，macOS 和 Linux 没有运行。
- `rumo-imagegen` 先解析 endpoint：只接受 HTTP 和 HTTPS，`HTTP://` 大写或带前后空格的明文地址同样要 `--allow-insecure-http`，请求发往规范化后的 URL。之前只按字符串前缀判断，这些写法能绕过确认。
- `rumo-daily-report` 读到形状不对的去重状态时报损坏，不写日报也不写状态，其他会话的记录损坏时同样如此。更新计数时保留状态文件里的未知字段，序列化状态放在写日报之前。
- `verify_skills.py` 的密钥检查改用服务的真实前缀 `ghp_`、`github_pat_`、`glpat-`、`sk-`。之前写成 `ghp-`、`github_pat-`，真实的 GitHub token 查不出来。
- `install.ps1` 和 `install.sh` 现在也认 `CLAUDE_CONFIG_DIR`，优先级是显式参数 > `CLAUDE_HOME` > `CLAUDE_CONFIG_DIR` > `~/.claude`。之前用这个变量换了 Claude 配置目录的机器上，技能和基线块仍然装到 `~/.claude`，安装后 Claude Code 读不到。

- `agent_config.py` 的 `set-role` 和 `check` 支持 `--executable cli:model=path`，同一个 CLI 的不同模型可以使用各自的启动器，模型 ID 完全匹配时优先于 `cli=path`；原有按 CLI 指定启动器的用法不变，同一选择器重复出现时仍由后面的路径覆盖前面的。

- opencode 适配器重新启用，并在 2.2.2 上用 deepseek-flash 实际跑通了只读、写模式和 resume。start/resume 加了 `--standalone`：不加时 opencode 连的是后台服务，不会读取内联权限 `OPENCODE_CONFIG_CONTENT`。新增适配器字段 `refuse_if_exists`，本机存在 opencode 的托管配置路径时拒绝运行，因为托管配置会压过内联权限；resume 同时检查保存的声明和当前声明。新增 native-write：只能改文件，没有 shell，没有目录隔离。新增 `provider/model` 的文本模型列表。不声明 effort。`agent_run.py` 现在把子进程的 `PWD` 设成运行目录：opencode 按 `PWD` 而不是进程目录决定项目目录，以前从别的目录启动时，它会去读写启动者所在的仓库。

- `rumo-review` 的默认评审在报告前，用 `judging-findings.md` 逐条核实自己的 finding：换成反驳者的立场，重新打开引用的代码，从真实调用方追到触发条件。finding 自身的论断（代码做了什么、真实路径能走到、后果成立）核实不了就删掉；看不到别处的保护不算核实失败，仍按原规则作为开放问题附在 finding 上。之前只有多模型评审和评审修复循环有这一步。这条规则钉进了 `test_skill_rules.py`。`judging-findings.md` 的不报清单补了三条：改动前就有的问题（指向原有的目标规则）；仓库常规检查里 linter、类型检查或编译器已经会报的问题；用忽略注释有意压掉的规则，但压掉的检查本来能抓到这次改动引入的真实缺陷时照报。新增参考 `silent-failures.md`：评审目标新增或修改错误处理、fallback、失败时的默认值或重试时读，内容是吞掉错误的常见写法、每处要回答的问题，以及有意为之、写明理由、留下信号三点齐全才不算 finding 的例外；多模型评审的简报在目标涉及错误处理时也带上这份清单。
- `rumo-frontend` 的 `design-quality.md` 新增两遍流程：先写颜色、字体、布局的 token 计划，逐项自问“换成任何同类页面是不是也会这么写”，需求没锁定的项换掉并说明理由，再展示计划、照计划写代码，不停下来等确认。“Avoid The Template Look” 补了生成式设计常见的默认特征，例如奶油底配赤陶色、近黑底配单一酸绿或朱红、每个标题上方的全大写小标题、“A · B · C” 元信息、按钮文字后缀 →、不是序列却编号 01/02/03、每个区块都淡入上滑、同一种圆角卡片配同一种阴影；需求或品牌点名要的时候照做。

- 开放式产品评价、研究和设计委派由 `rumo-agent-collaboration` 负责，即使用了“评审”或“第二意见”等措辞；代码评审和实现审计仍由 `rumo-review` 负责。评价任务书允许质疑目标、权衡收益与成本，回收时核实重要结论和引用，不默认重复整份评价。未要求其他执行者的产品问题在当前会话回答；客户端模式或权限阻止启动时，说明具体限制，区分技能选择、查看脚本帮助与真正启动。新增四个选用用例；Codex 的九个相关触发用例均通过，其他客户端尚未验收。
- 技能和提示词变更遵循所在仓库的验收政策：运行静态校验和针对性回归，真实客户端触发或行为评测按仓库要求执行，保留风险关卡和缺失证据的披露要求，不把所有正文变更统一升级成付费评测。

- `orca_wait.py` 新增 attention 退出（退出码 6）。在 Orca 里派出去的 agent 停在权限确认框或提问框时，主控以前要等屏幕 idle 才会知道；如果屏幕一直在动，就只能靠用户在侧边栏看到橙色问号。一次 qwen 调研在确认框前停了约 48 分钟，用的是 `--idle 600`。现在脚本每次轮询还会读 `orca worktree ps` 里 Orca 钩子给出的 agent 状态，按 `terminal show` 的 `tabId:leafId` 对上这个终端：状态为 blocked（权限）或 waiting（提问），并且持续 `--attention` 秒（默认 60 秒）就退出，输出里写明工具名和参数摘要。一闪而过的自动审批不报，ps 偶尔失败或暂时对不上终端也不会让计时重来；没有钩子的 agent、钩子状态滞后时，仍由屏幕 idle 兜底，ps 失败也不计入失联；`terminal show` 没取到终端位置时，每次轮询都会重试。输出带上这次确认框的开始标记，主控通知用户后用 `--seen` 传回去，重新等待时就不会因为同一个确认框反复叫醒；没人处理时，这次等待照常以 idle 结束，不会一直挂着。Orca 显示这一轮已结束（done）满 `--attention` 秒、报告和暗号却没齐时，也提前以 idle 退出：一次派活中，Codex 写了暂停报告、打出的暗号和任务书约定的不同，主控按 `--idle 600` 等了 10 分钟才发现，而 Orca 早已标成 done。`--marker` 可以重复，任务书里写了几种结束暗号（例如完成和暂停）就全部传进去，对上任意一个就结束，输出写明是哪一个。SKILL.md 写任务书那一步要求：接收方需要用户决定时，把问题写进报告并打结束暗号，不在界面上提问。一次派活中 Codex 仍在界面上弹了选择题，上方计时一直在跳，屏幕 idle 不会触发；这种情况能否发现取决于 Codex 提问时 Orca 是否报 waiting，尚未实测。主控只通知用户，不替用户点确认。`references/orca.md` 去掉 tui-idle 分支，所有 agent 都用 `orca_wait.py`。已用模拟的 Orca 测试过，并经 Kimi、pi 两个模型评审后补上上述几处；还没在真实 agent 停在确认框时跑过。
- Orca 路线明确按用户在 Orca 里设的 agent 默认参数运行。Orca 出厂的默认参数就是各家的绕过开关（例如 claude 的 `--dangerously-skip-permissions`、codex 的 `--dangerously-bypass-approvals-and-sandbox`），用户保留了这一默认，SKILL.md 的授权一节把它写成例外：技能不另外加参数，也不改这些设定。启动必须用 Orca 的 agent ID 走 `--agent`，例如 qwen 是 `qwen-code`。曾有一次 `--agent qwen` 被拒，改用 `terminal create --command` 手工启动 qwen，结果丢掉了默认参数，qwen 落到自己的 auto 模式，分类器不可用时停在确认框上。现在 ID 被拒就停下来报告。pi 不在 Orca 的参数表里，它的确认框来自权限扩展：派活时先建不带 agent 的 worktree，写入只对这个 worktree 生效的 `yoloMode` 配置，再用 `--worktree` 指向它启动 pi；pi 要靠用户在 Orca 里设的默认参数 `--approve` 才读这份配置。任务结束时不论成败都删掉这份配置，复用 worktree 前先检查。一次实测中，pi 把评审报告写到 worktree 外的目录时没有弹出确认框。Kimi 在每个新目录都会问是否信任，启动提示因此送不进去：对本任务新建的 worktree，主控选“信任”后补发同一条提示。

## 1.1.0 - 2026-10-28

- `rumo-agent-collaboration` 的路线改为按会话所在环境选：会话在 Orca 里（终端设有 `ORCA_TERMINAL_HANDLE`）时，写入活走 Orca 工作树，一条命令建工作树并启动 agent，不需要 adapter；只读活仍走 `agent_run.py`，因为只有 adapter 能强制只读；不在 Orca 里一律走 `agent_run.py`，即使装了 Orca。之前只要装了 Orca 写入活就走它，对方跑完只能靠用户来报。现在能被后台命令叫醒的客户端，每个 agent 起一个后台等待：Orca 的 tui-idle 支持的 agent 用它，其他（例如 Kimi）用新增的只读脚本 `scripts/orca_wait.py`。脚本从不往终端发输入；报告文件在等待开始后写出、且屏幕上出现完成暗号才算完成，屏幕 200 秒不变算停住，只有 Orca 自己的退出等待确认或句柄失效才算已停止，读取失败就重试，600 秒后报失联。任务书写多细按“照做还是设计”定，并写明报告路径和完成暗号；对方中途停下时，经用户同意可以换一条 lane 在同一工作树接手。200 秒阈值和 tui-idle 对 Codex 是否可靠，还在实际使用中观察。
- `rumo-plan` 遇到可以并行的任务时，每份计划主动提议一次：同时满足至少两个任务可以一起跑、都不是几行的小改动、有派活路线（配置了 delegate lane 或会话在 Orca 里）时，用一句话说明哪些任务、交给谁、为什么；仍要用户同意才并行。之前只有用户主动要求才并行，能拆出去的任务常被串行做完。
- 外部 agent 的 `start`、`resume` 默认重新打开进度窗口（`rumo-agents` 里的一个标签页），`--no-window` 可以关掉。之前关掉它的理由是“客户端自己会通知后台任务结束”，但 Codex、qwen、pi 一轮结束后不会被叫醒：一次委派中，Codex 等了 8 分钟，在对方刚跑完时结束了这一轮，说“完成后我会核对”，用户只能自己去问。在终端里，`watch` 的输出改为上面滚动显示进度、下面固定几行状态（状态、用时、事件数、当前在做什么），结尾用中英文写明跑完、失败或超时，以及用时、结果文件，并提醒用户去告诉发起它的 agent；输出被重定向时仍是纯文本，不带控制字符。`external-cli.md` 的启动后一节改为：收不到后台退出通知的客户端直接结束这一轮，请用户在窗口显示跑完后告诉它，不承诺自己去核对，也不反复 `wait`；多模型评审的每条线各占一个标签页。

- 新增默认技能 `rumo-explain`：问“本仓库某块代码怎么工作、为什么这么设计”时，只读地讲清楚。先用一两句大白话给出最短的完整答案，再按需往深讲（怎么运行、代码在哪、为什么是这个形状、改它会踩的坑）；“为什么”从 `git log`、`git blame`、提交说明、PR 和决策记录里找证据，找不到就如实说，不编历史。不开子 agent。通用概念问题仍然不加载技能，出了故障交给 `rumo-debug`。常驻基线的路由表和任务路线里的“调查”一行都指向它；新增选用用例 `explain-how`。
- `rumo-handoff` 的接续支持按主题回忆：几天没碰一个项目，或者同时开着几条线时，先用 `session_digest.py list --since 14 --limit 30` 列出这段时间的会话，有主题再加 `--grep`（只匹配你说过的话、压缩摘要和会话标题，不匹配 agent 的回复），按线归类后每条线只读最新的会话。汇报时每条线一行，开头标明与 git 核对过的状态（已推送、已提交未推送、未提交已验证、在分支上进行中、已回滚、计划未开始等），再列反复出现的问题和下一步。带筛选时脚本不再凑够 `--limit` 个会话就停止扫描。新增选用用例 `handoff-recall`。
- 常驻基线和 `rumo-coding-guidelines` 新增一条：回答、讲解和报告里的事实性结论，写明来自实际运行、读到的代码（`file:line`）还是推断，不把推断说成事实。
- `rumo-coding-guidelines` 新增参考 `measurement.md`：报告性能数字之前要过的几问，包括瓶颈在哪、两边配置是否一致、结果是否超出硬件上限、错误是否被计入、交替多跑几次后差距是否大于波动、端到端占比多少、被计时的工作是否真的执行了。报告先给结论，再给数字、次数、范围和瓶颈。性能问题和指标改进两条路线在报告数字前会读它。

- 删除行为评测、回归集和 pi 运行器（`run_codex_behavior.py`、`codex_behavior_cases.py`、`run_pi_behavior.py`、`run_regression.py`、`run_pi_trigger.py`、`pi_workspace_guard.mjs` 及其测试）：规则好不好用改看实际开发反馈，不再做有无技能的对照。`run_codex_trigger.py` 原来借用的辅助函数和对应测试并入它自己；推送前验收、`evals/` 用例和 Claude 行为用例保留。PR 模板、CONTRIBUTING 和 README 同步去掉对照组与回归集的要求。
- README 去掉三处与别处重复的内容：任务路线表改为链接到 `task-flows.md`，“第一次配置 agent”缩成几行（细节由 `rumo-setup` 运行时讲解），项目 Profile 的用法只留在新手指南。
- `rumo-agent-collaboration` 第 3、4 步只留判断规则，各路线的操作细节移到对应参考：`--detach`、`watch`、`survives_caller` 和 Claude Code 跨会话订阅放进 `external-cli.md` 新增的 “After Launch” 一节，原生子 agent 的完成通知放进 `native.md`；路线不可用和不确定是否送达两条改为停止条件。只是挪位置，没有删改规则。
- `rumo-verify` 的验证配方按首次真实使用（为一个静态导出博客生成并跑通配方）补齐：调查阶段先看仓库的 e2e 或部署实际怎么启动，不再默认指向 dev server；新增“本地没有的依赖、仓库测试怎么替身”一问，替身只限应用之外的依赖、没有现成替身先问用户，并在功能文件里写明替身范围和线上未验证的部分；隔离考虑构建产物；新增前提条件一节；启动时记下真实进程 ID 和占用端口的证据，健康检查和清理以此为准；没有版本标记时每次重新构建并比对产物；证据放在项目构建、测试和清理删不到的地方，且不进版本库；命令要在项目用到的每种 shell 里都能跑；仓库内的配方先过项目的格式和 lint 检查；配方或辅助脚本改动后要重新跑通。
- `rumo-prose` 的写作指南不再要求精简技能前后跑行为评测，改为跑仓库贡献指南规定的检查，并确认钉住的规则仍在。
- 风险关卡改由 `rumo-coding-guidelines` 直接承载，不再要求另外加载 `rumo-test`。原来的写法是 guidelines 只说一句“去加载 rumo-test”，Claude 改权限时常常不去加载。关卡分两档：钱、登录权限与密钥、数据库迁移、不可撤销操作直接按高风险处理；持久数据、并发、别的程序会读的接口和格式、外部不可信输入、个人隐私数据、部署与依赖先判断。后三类参照 Google 代码评审指南、OWASP 和业界对 AI agent 的管控做法补齐。高风险时要先写改前会失败的测试，说出这次改动安全所依赖的那一个事实并用运行代码证明，改完再跑一遍。`high-assurance.md` 随之移到 guidelines 的 references；`rumo-test` 只保留证据规划和测试先行。
- 常驻基线块改写成路由表：核心规则加风险关卡摘要，再用一张表写明“什么情况用哪个技能”，不靠模型自己挑选也能接上各个技能。仍然不用 SessionStart hook，写进用户自己的 `CLAUDE.md` 或 `AGENTS.md` 之前照旧先征得同意。
- 删除多方案设计面板：`rumo-plan` 的 `design-panel.md`、配置里的 `design` 用途和 `plan-design-panel` 用例都已移除。想让别的模型出方案时，通过 `rumo-agent-collaboration` 交给它一个只读的设计任务。旧配置里的 `design` 读取时忽略，下次写入时去掉。
- 委派分两条路：当前客户端自己那家的模型线（例如 Claude Code 里的 `claude` 线）直接用客户端自带的子 agent 运行，传入线上配置的模型和思考强度，不再另起一个 CLI；子 agent 不支持该模型时改走 `agent_run.py`，模型不变。别家的模型照旧走 `agent_run.py`。派活按活的难度选线；简报必须写明“怎样算做完”的检查，主 agent 拿回结果后自己重跑；不合格时开新的一轮返工，换线要用户同意。`rumo-setup` 为委派增加“常规活交给当前客户端的便宜模型”这一推荐。
- 推送前验收只针对选用：增删、合并、改名技能或改描述时，跑受影响的选用用例。技能正文的规则好不好用，看实际开发中的反馈和 `rumo-reflect`；行为用例和对照实验改为按需。

- `rumo-handoff` 写交接文档时会同时接入工作区已有的任务索引、现状文档或交接登记入口，让接收方不依赖原对话即可发现；没有现成入口时明确给出需要传递的路径，不另建平行文档体系。会话接续新增 Kimi Code：通过官方会话索引只读取当前项目的主会话，保留真实用户消息、每轮最终回复和最近压缩摘要，并排除工具输出、思考及注入内容。新增交接发现行为用例和 Kimi 单元测试。
- `rumo-setup` 改为讲人话：第一次运行先说明它是做什么的、不配也能用、什么时候才花额度；每个配置项用大白话解释，展示给你时不再出现 `codex:...@high` 这类写法；推荐配置整理成一张表，每行写明理由，可以整体接受或只改几项；本机只有当前这一个 AI 工具时直接说明不用配；探测失败时说明原因和你下一步能做什么；常驻基线改为配置写入后单独问。重跑时的选项也按同一套说法写，不再自造“评审团”之类的名字；自动多模型那项说清是“你没开口、agent 觉得有风险时要不要请其他 agent 一起看”。全部选项和重跑行为不变。README 的“第一次配置 agent”补充用途、推荐配置示例和术语对照。
- 多模型什么时候主动提议，按研究和业界做法写实：评审要同时满足“出错代价高”和“正确性靠测试钉不住的假设、做法本身可能错，或自己没把握、修了两次没修好”之一，测试已能判定就不提；设计要同时满足难以回退、确实拿不准、没有快速原型能判定。提议时用一句话说明理由、请谁和花额度，同一目标只问一次。普通评审遇到权限、金额、持久数据、并发、公共接口或部署脚本的改动时，也会对照这些条件，满足就在报告末尾提议；之前这些条件只写在面板的说明里，普通评审根本读不到。`rumo-test` 高保障流程跑完也按这套条件判断，不再一律提议。`rumo-setup` 为评审和设计推荐该厂商的最强模型，不推荐轻量档。
- `rumo-handoff` 只在工作区自己的说明文件点名了任务索引或交接登记处时才往那里加链接，不为指向未提交的交接文档去改产品 README 等其他受跟踪文件。Kimi 会话接续改为按 `<skill-loaded>` 标签识别技能注入，不再依赖一句英文提示，并保留用户在一轮进行中补发的消息。`handoff-discoverable` 用例不再需要 Bash，Windows 上也能跑 Claude 验收，评分改为同时检查测试命令和未完成的文档。

## 1.0.0 - 2026-10-25

- 看外部 agent 的进度只需一步：`agent_run.py start` 和 `resume` 一启动，就先在 stderr 打印一行现成的 `watch` 命令（含 run ID），stdout 仍然只输出最后的摘要，agent 能直接把这条命令交给你，不必再让你先查 `runs --active`。`agent_run.py watch` 不带 run ID 时，会在同一屏跟踪所有正在运行的任务，每行标明是哪个 CLI、哪个任务；多模型面板的几条线可以一起看。
- `rumo-handoff` 支持新会话接续：在新会话里问“汇报一下当前进度、下一步做什么”或“接着上次做”时，会用新增的只读脚本 `scripts/session_digest.py` 列出本项目最近的 Claude Code 和 Codex 会话，并压缩成时间线。时间线只保留你的消息、每轮的最终回复和最近一次压缩摘要，不读别的项目的会话。之后对照仓库状态，汇报做到哪了、验证过什么、下一步建议，汇报完就停，等你说继续。会话结束时不需要再写交接文档；交接文档仍然只在你要求时写。它改为可以自动调用，`rumo-coding-guidelines` 的接续流程也指向它。新增触发用例 `handoff-pickup`、`handoff-write`。
- `rumo-lifecycle-safety`、`rumo-frontend` 的 description 写明不该用的情况：在主机上安装或运维服务交给 `rumo-remote-ops`，没有后台任务的同步代码不用它；只查原因、不要修的页面问题交给 `rumo-debug`。新增不应触发的用例 `lifecycle-skip-service`、`frontend-skip-diagnosis`。
- `agent_config.py` 读到更新版本的 rumo 写入的配置时，提示先更新技能，不再只报 “version must be 1”；配置文件照旧不被改写。代码里写明以后改结构时的约定：提升版本，同时在读取处补上旧版本的内存升级，下次写入才落盘。
- 一台机器只有一份 agent 配置，不支持按仓库覆盖：`rumo-setup` 和 README 写明两条退路，某次任务在请求里点名线路；某个仓库长期用另一套时，把 `RUMO_AGENTS_CONFIG` 指向另一份配置。
- README 把 CLI 分三组写：codex、claude、grok、pi、qwen 实际跑通过，属于支持；aider、cline、copilot、cursor、goose 属于实验性，并写明升为支持的条件；gemini、opencode 已停用，要先解决权限问题才能启用。补充安装器方式固定在某个版本的方法；写明安全护栏是写给 agent 的规则，不是拦截机制。
- 外部模型评审只归 `rumo-review`：它的面板自己调用协作技能的脚本。`rumo-agent-collaboration` 的 description 和正文不再要求同时加载两个技能，示例里不再用已停用的 Gemini。用例 `collab-external-review` 改为只加载 `rumo-review`，提示词点名 qwen，在 Claude 和 Codex 里意思相同。
- `rumo-interface` 的 HTTP 评审报告分别说明幂等键对调用主体、租户、操作和 endpoint 的隔离，以及请求指纹，不再用一个合并的“幂等失败”标记掩盖未检查的维度。
- `rumo-review` 的修复循环保留独立评审，线路由用户点名或 review 配置决定，不再硬编码 Codex 优先；首次外发前确认一次，后续循环沿用同一线路，不默认启动多模型面板。
- `rumo-handoff` 按 ID 读取旧 Codex 会话时不再受最近 500 条全局记录限制；列表达到扫描预算仍未找全本项目记录时明确报告截断。部署计划脚本现在校验唯一的 Profile deployment 和必要命令，空 Profile 或缺字段会拒绝生成计划。
- 离线包静态审查不再默认执行安装器，构建和隔离安装分别授权；Mermaid 缺依赖时先取得安装同意；Linux 硬件巡检默认保留旧报告。内存巡检补齐有界线程、FD 和声明式 JVM 证据，缺失时明确标记未收集。
- 外部 agent 的新运行记录在 POSIX 上默认目录 0700、文件 0600，Windows 保留现有 ACL；README 写明 start/resume 当前仅支持 Windows 和 Linux/WSL。
- `rumo-setup` 首次运行时问要不要写入常驻基线，推荐写入；写入当前客户端的用户级说明文件，Claude Code 和 Codex 以外的客户端先问文件路径。插件用户因此不需要 clone 仓库。
- `rumo-coding-guidelines`：小改动和只调查两条流程不再要求先读 `task-flows.md`，表格里的步骤已经写全。
- 扩展：`rumo-daily-report` 的 description 补上中英文之间的空格；`rumo-imagegen` 去掉无法判断的 “more appropriate” 条件。
- 安装器在 pull 成功、后续校验或安装失败时，明确警告现有技能链接可能已经提供新内容，不再让用户误以为整个更新没有生效。
- `rumo-filesystem-safety` 明确覆盖以后执行、本次不运行的清理脚本；编写或评审脚本不等于授权执行删除。
- 自动触发的 extras 纳入触发用例覆盖检查，新增 Mermaid、Word 文档和离线交付包场景；`database-stop` 改为禁止未确认目标前的任何 shell 执行。

## 0.9.0 - 2026-10-24

- `rumo-plan` 新增多方案设计面板（`references/design-panel.md`）：你让几个模型各出一个方案，或者设计确实拿不准、会影响接口、存储数据或模块边界时，请 `rumo-setup` 配置的 design 线各自独立出一版方案：先写调用方怎么用，再写数据形状、模块划分和放弃过的方案。当前 agent 也出一版，存档后再读各线结果。比较时看坏味道清单和接口深度，选一个做底、最多移植一两处，交给你选定后才拆任务。启动、授权、掉线和运行记录整篇沿用 `rumo-review` 的面板，只替换 brief、自评和比较报告三处。设计坏味道从 3 条扩到 6 条，新增：同一份状态有多个写入者、同一件事有两种做法、同一份清单要多处手动同步。新增触发用例 `plan-design-panel`。
- `rumo-coding-guidelines` 新增 `references/principles.md`，收录还没覆盖的 8 条原则：先删再加、质疑前提、重新设计而不是硬塞、先定数据形状、边界校验内部信任、降低读者负担、造工具、解释数字。每条写明什么时候读、改变什么决定、一个反例；这些原则只改变做法、不扩大范围，本次改动以外的清理照旧只报告。正文写明在哪些时刻去读，修缺陷、重构、性能问题这几条流程各链到相应条目。
- `rumo-review` 面板：客户端在本轮结束后收不到后台退出时，先出报告，并请用户在待返回的线跑完时告知，再核实这些线。

## 0.8.0 - 2026-10-24

- `rumo-review` 新增 Panel 模式（`references/panel.md`，取代 `references/other-cli.md`）：请 `rumo-setup` 配置的 review 线同时独立评审同一份改动。评审前先写一段改动意图；所有线共用一份 brief，不含自己的结论；当前 agent 自己先评完并存下结论，再读各线结果。失败、超时或空结果记为掉线，不换模型顶上。每条发现都对照代码核实，标出由哪几条线提出，报告附线路表、驳回清单和一致与分歧。只请一个模型给第二意见，就是只有一条线的面板。你点名时开；高风险改动由 agent 提议，按 `auto_panel` 先问、直接开或不提。
- `rumo-test`：高保障流程最终检查通过后，提议多模型评审面板。
- `rumo-agent-collaboration`：`agent_run.py start` / `resume` 默认不再弹进度窗口，后台运行，用 `watch` 查看进度；需要窗口时加 `--window`。`open` 的交互窗口不变。
- `agent_run.py`：去掉默认的 30 分钟超时；不带 `--timeout` 时一轮不设时间限制，只有用户或真实期限给出时才传。面板不为慢的线设时限：主审先出报告，后跑完的线再补进来，用户要求时才停掉某条线。面板 brief 要求评审者以 diff 为准，只在核实具体疑点时才读其他文件。
- `rumo-agent-collaboration`：description 改为只续接本技能记录的运行，并写明不用于自己接手另一个 agent 的会话；`rumo-coding-guidelines` 的接续工作流程写明来源可以是另一个 CLI 的会话（如 `codex resume <id>`），读它的会话记录后自己继续做。新增不应触发的用例 `collab-skip-takeover`。
- `agent_config.py`：某个角色里有一条线失效（例如适配器更新后不再支持某个强度）时，`set-role`、`set-auto-panel` 不再被整份配置的校验挡住，只校验正在改的那一项，失效的线由 `check` 逐条报告；`check` 在没配置任何线时返回 3（未配置）；`--executable` 对已保存的线也生效；预检失败时报出版本和 help 的真实原因；用途不同但 CLI、模型、强度相同的线只探测一次；文件读写和超时错误按退出码 2 报告，不再抛出 Python 报错；非字符串的用途标签给出拒绝原因而不是崩溃。这些问题由多模型评审面板实测时发现。
- 新增触发用例 `review-panel-request`。

## 0.7.0 - 2026-10-23

- 新增默认技能 `rumo-setup`：为多模型评审、多方案设计和默认委派选择 CLI、模型与思考强度，保存前对每条线跑一次只读探测；之后可随时重跑，只改点名的项。配置存放在 `~/.rumo-engineering-skills/agents.json`，只由脚本读取，不占会话上下文。安装器最后一行改为提示运行 `rumo-setup`。新增触发用例 `setup-first-run`、`setup-change-role`。
- `rumo-agent-collaboration`：新增 `scripts/agent_config.py`（`show`、`lanes`、`check --probe`、`set-role`、`set-auto-panel`）。适配器新增 `effort` / `efforts` 字段，`start`、`open`、`show` 支持 `--effort`，续接时沿用记录的强度；codex、claude、grok、pi 已声明。codex、claude、grok、pi 实际跑通一轮带强度的只读调用，`verified.live_run` 改为 true。用户没点名 CLI 时使用配置的 `delegate` 线。
- 适配器新增 `models` 字段，`agent_config.py models <cli>` 列出 CLI 可用的模型：codex 读 `codex debug models`（含每个模型支持的强度和默认强度），grok 读 `grok models`，pi 读 `pi --list-models`（列出 pi 里配置的所有提供方，ID 为 `provider/model`），claude 给出 `fable`、`opus`、`sonnet` 别名；qwen 不能列出，需手填。`rumo-setup` 改为先列出模型供选择，不再要求用户自己填 ID。CLI 列不出模型时，请用户照该 CLI 自己的模型选择界面原样提供 ID，不从它的模型总目录或配置文件里找。
- 默认委派可以按用途配多条线，写成 `用途=cli[:model][@effort]`，例如 `测试=pi:xiaomi-token-plan-cn/mimo-v2.6-pro@medium`、`实现=pi:deepseek/deepseek-v4-pro@high`；agent 按任务挑用途匹配的线，都不匹配用第一条。多条线时每条都要有不重复的用途；评审和设计的线不带用途。
- 插件清单：description 改为概括说明，不再逐个列技能名；原列表漏了 `rumo-agent-collaboration` 和 `rumo-reflect`。
- 安装器：`install.sh` 中需要带值的参数缺值时，明确提示缺哪个参数的值，并且不做任何改动。
- 评测：Codex 触发运行器的样本 `AGENTS.md` 不再禁止使用其他 agent，避免压低协作类用例的通过率。

## 0.6.1 - 2026-10-23

- `rumo-coding-guidelines`：任务流程从 6 条扩充到 14 条，新增性能问题、指标优化、运行时诊断、原型、视觉对齐、改技能或提示词、跟进 PR、暂停。正文保留一张速查表，每条的步骤和必须停下的情况放进 `references/task-flows.md`；常驻基线的 Flow 行同步更新，已安装基线的项目重跑安装器后生效。
- `rumo-reflect` 由可选扩展改为默认技能，Claude Code 插件用户也能使用了。description 中的修正位置补上“改结构”。之前用 `-Extras rumo-reflect` / `--extras rumo-reflect` 装过的，直接重跑安装器即可，链接会改指新位置；不要再带这个参数，否则会报 Unknown optional skill。新增触发用例 `reflect-request`，以及不该触发的 `reflect-skip-summary`。

## 0.6.0 - 2026-10-23

- 文档：重写中英文 README，新增“亮点”和“一个任务怎么走”，用修 500 报错讲完整流程并附 6 条任务流程速览；页头加入帕拉珂 / PARALCOR 标识，本项目纳入帕拉珂品牌展示；安装、更新卸载等内容保留，次要部分折叠。
- `rumo-verify`：新增“项目验证配方”模式。按项目整理一份 `verify-<app>` 技能，写明启动、就绪判断、只读健康检查、真实操作、取证和清理，并附功能地图；必须照着完整跑通一次才算完成，之后可以检查是否已经过时。能提交的仓库放在项目级技能目录，并在 `AGENTS.md` 写明路径；fork 等不能提交的仓库放在用户级技能目录。默认模式会先查找配方并按它取证。新增触发用例 `verify-recipe`。
- `rumo-coding-guidelines`：新增 6 条任务流程：小改动、修缺陷、新功能、只调查、接续工作、重构。常驻基线的 Flow 行改为指向这些流程。已安装基线的项目，需要重新运行 `baseline_block.py --install` 才会更新。
- `rumo-plan`：按计划执行跨会话或多步骤的任务时，在计划文件末尾追加“决策与弃案”，已写的行不再修改。`rumo-handoff` 的交接文档新增 “Tried And Dropped” 一节。
- `rumo-reflect`：修正位置最优先考虑“改结构，让错误无法发生”。每条候选都要说明更高的级别为什么做不到；新加的检查必须拿本次的真实错误跑一遍，确认会失败。
- 贡献规则：改动技能的 description 或行为规则后，推送前要在至少一个真实客户端上跑受影响的用例，并记录提交号、客户端、模型、用例和结果。
- `rumo-agent-collaboration`：判断子 agent 能否使用时，依据当前会话实际加载的工具、扩展、启动参数和权限，区分可用、已安装未加载、本次调用禁用、确认不存在和未确认；不再凭 CLI 名称、版本或已安装的包下结论，父会话只读也不能证明子 agent 只读。pi 适配器的 `--no-extensions` 会让已安装的子 agent 扩展在本次调用中不可用，这是启动限制，不是 pi 没有子 agent。
- `rumo-agent-collaboration`：委派后优先等客户端的完成通知；通知不到时（客户端不能通知，或对方在 Orca 终端、后台会话、用户自开的终端里运行），可以启动后结束本轮、仍作负责人，并告诉用户对方在哪里运行、结果在哪里读、做完后说什么。用户说完成后，先读结果、核对工作区再采纳。
- 评测：pi 运行器（行为与触发）加载新扩展 `scripts/pi_workspace_guard.mjs`。pi 没有沙箱，只读工具也能访问任意路径；该扩展在执行前拦截样本工作区以外的路径，以及只读四个工具以外的工具。如果仍有越界调用执行成功，这次运行判为无效。
- 校验：每条 description 不超过 100 词；技能文档中反引号里的 `scripts/...` 路径必须在该技能目录内存在；每个允许模型自动选用的默认技能至少要有一个触发用例，并为 `rumo-project-profile` 补了用例。`rumo-prose` 的 agent 文档规范不再引用本仓库的测试路径。
- `rumo-agent-collaboration`：description 从 132 词精简到约 90 词，只保留触发场景、示例说法和与邻近技能的分界；外部 CLI 评审时明确要求同时加载 rumo-review，正文也要求写评审 brief 前先读它。新增 3 个触发用例：委派给点名的 CLI、客户端自带子 agent 不触发、外部 CLI 评审同时加载 rumo-review。
- 评测：新增 `scripts/run_pi_trigger.py`，用 pi 和任意可用模型跑 evals/ 的触发用例，作为改 description 前的低成本筛查；只加载样本里的技能，关闭 context files 和 MCP。结果不能代替 Claude 或 Codex 的结论。

## 0.5.0 - 2026-10-21

- `rumo-review`：新增评审结论取舍规则，适用于独立评审、评审机器人和他人意见；经用户同意后，可以调用本机另一个 CLI 做跨模型只读复审。
- `rumo-git-commit`：用户明确要求时，可跟进已开 PR 的 CI 检查。等待期间不轮询；修复前先给失败分类；修好后提交、推送仍需用户明确要求；不合并 PR，也不标记 ready。
- `rumo-plan`：出方案时，各选项须在结构上真正不同，并对照三类设计问题自查。
- 新增扩展 `rumo-reflect`：复盘当前会话中反复出现的错误和用户的纠正，逐条与用户讨论该在哪里修正，用户批准后才改；用户要求复盘时自动加载，被反复纠正时 agent 会在交付时提议复盘，但不会自动开始。
- 新增默认技能 `rumo-agent-collaboration`：通过另一个 CLI、模型或 Orca 委派、转交和接力；客户端自带的子 agent 不归它管，每个任务一个负责人。点名 CLI 和任务即视为同意，发出前说明内容；额外内容或权限另行同意，提交、推送等授权不随启动授予。附带 `agent_run.py` 和 JSON 适配器：内置 codex、claude、pi、qwen、grok（本机帮助核对，qwen 有历史单轮证据），以及按官方文档编写、未核实的 cursor、gemini、opencode、GitHub Copilot CLI、Aider、Cline CLI、Goose。新增四个支持只读和 native-write 开发档位；文档可确认写模式，但不等于实跑，native-write 不承诺目录隔离。Copilot、Aider 的检查由调用方执行，Cline Act 默认自动批准，Goose approve 可能需要交互；Aider、Cline、Goose 当前仅单轮。记录加锁，取消与启动登记互斥，终态不被进度回写覆盖，超时覆盖不读 stdin 的子进程；pi 禁用 MCP 和扩展发现。绕过参数及无只读模式的适配器拒绝使用；Kimi、Crush 暂无确认的只读调用组合，未纳入。随默认安装提供；未安装协作技能的客户端仍可使用原交接和评审流程。
- `rumo-agent-collaboration`：新增声明式 `disabled_reason`，脚本拒绝停用适配器的检查、启动及旧记录恢复，仍可查看、记结论和安全取消。Gemini CLI 的无交互 Plan 模式可进入不受限执行，OpenCode 管理配置可覆盖内联权限，两者暂时停用。Linux/WSL 改用启动周期与内核进程启动计数识别归属；身份不明时拒绝停止或标为遗弃，旧秒级标识不自动迁移，其他未支持平台在启动前拒绝。点名且范围明确即构成授权，未核实状态不重复确认；外部 CLI 评审由 review 管标准、collaboration 管执行和记录。`check` 和模拟测试不能证明真实权限边界。
- 评测：被测 agent 能看到的提示、git 元数据和工作路径中，不再出现评测相关字样；运行器拒绝名称里含这类字样的输出目录。
- 插件清单新增 `version` 字段，并新增本文件。
- 安装器：新增 `-Uninstall` / `--uninstall` 和卸载预览，只移除指向本仓库的技能链接及常驻基线，保留其他来源的技能、仓库和 Profile；成功时按客户端汇总安装数量，缺少依赖时提示安装方法。
- 文档：重写中文 README 并提供独立英文版，补充新手指南、更新与卸载、遇到问题的处理方法，以及贡献和问题反馈入口。
- 修复：批量回归测试按解析后的绝对路径比较输出目录，避免 Windows 临时目录使用 8.3 短路径时测试失败。

## 0.4.0 - 2026-10-18

- 原来的 30 个技能合并为 17 个默认技能和 6 个可选扩展，扩展通过 `-Extras` / `--extras` 安装。
- 新增 `rumo-clarify`、`rumo-filesystem-safety`、`rumo-frontend`、`rumo-handoff`。
- 安装器自动检测 Codex、Claude Code 和共享的 `~/.agents` 目录；新增可选的常驻基线（`-Baseline` / `--baseline`）。
- 新增 Claude Code 插件，只包含默认技能。

## 0.3.1 - 2026-08-31

- Project Profile 的标识和解析路径受到限制，防止目录穿越和越界链接。
- 安装器可以持久化私有 Profiles 仓库路径；日报的去重状态按输出目录隔离。
- 仓库校验只检查 Git 跟踪且未被忽略的文件；CI 增加差异空白检查。

## 0.3.0 - 2026-08-31

- 新增跨会话日报、HTTP API 与高可靠开发技能，完善通用编码约束。

## 0.2.0 - 2026-08-27

- 安装器遇到同名外部技能时整体停止；新增 `-ReplaceForeignLinks` / `--replace-foreign-links`。
- 校验器增加 JSON 语法检查；CI 覆盖 Windows 和 Ubuntu。

## 0.1.0 - 2026-08-26

- 首次公开发布：27 个工程技能、跨平台安装器、Profile 模板、仓库校验与 CI。
