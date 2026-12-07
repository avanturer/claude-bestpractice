<div align="center">

# claude-bestpractice

**为同时运行多个 Claude Code 会话的产品开发提供记忆、协同与强制约束。**

[![version](https://img.shields.io/badge/version-2.32.2-black)](https://github.com/avanturer/claude-bestpractice/releases)
[![tests](https://img.shields.io/badge/tests-3017%20passing-2ea44f)](#已验证)
[![doctor](https://img.shields.io/badge/doctor-36%20checks-2ea44f)](#已验证)
[![python](https://img.shields.io/badge/python-3.10%2B-blue)](#运行要求)
[![dependencies](https://img.shields.io/badge/dependencies-none-blue)](#运行要求)
[![context](https://img.shields.io/badge/常驻上下文-247%20tokens-blue)](#运行要求)
[![license](https://img.shields.io/badge/license-MIT-lightgrey)](../LICENSE)

[English](../README.md) · [Русский](README.ru.md) · **中文**

</div>

---

已经在 Claude Code 会话里——最短的路径，不需要终端：

```
/plugin marketplace add avanturer/claude-bestpractice
/plugin install bestpractice
```

从终端出发，同样的事情：

```sh
claude plugin marketplace add avanturer/claude-bestpractice
claude plugin install bestpractice@claude-bestpractice
```

如果第一行走到 `git@github.com:` 并因为没有 SSH key 而停下，就把 URL 直接传进去，不要用简写。
这不是假设：在一次真实安装里，简写在一台没有 key 的机器上解析成了 SSH。

```sh
claude plugin marketplace add https://github.com/avanturer/claude-bestpractice
```

这条修不了的情况：你自己 git 配置里全局的 `url.git@github.com:.insteadOf
https://github.com/` 会把这个 URL 一并改写。用 `git config --get-regexp '^url\.'` 查。

或者用这条——它会在注册任何东西**之前**先在你的机器上验证每个 gate：

```sh
curl -fsSL https://raw.githubusercontent.com/avanturer/claude-bestpractice/HEAD/install.sh | bash
```

这两条路径并不等价，差别在你使用的第一天就会遇到：

|  | `claude plugin install` | `install.sh` |
|---|---|---|
| gate 在会话中生效 | 是 | 是 |
| `claude-bp` 在**你自己的终端**里可用 | 否 | 是（软链到 `~/.local/bin`）|
| 注册前先跑 doctor | 否 | 是 |

Claude Code 会自动把插件的 `bin/` 加进 Bash 工具的 PATH，所以走 marketplace 路径时，
下面这些命令在**会话内**可用，在你自己的 shell 里则是 `command not found`。

push gate 并不等这两条命令。在没有 `pre-push` 钩子的仓库里启动的第一个会话会装上它，
并在 board 上说一声；之后就不再出声。`claude-bp-ci off` 可以移除它（在你自己的终端里运行，
或者在你说出 `pre_push off` 之后由会话运行），而且这个决定会保留下来——下一个会话不会把它
装回去。它自己装上而不等命令，是因为「只在有人想起来执行时才生效」
的 gate 正是这个项目要替代的东西。验证过程发现的就是这种情况：安装显示 `✓ enabled`，
而 push 路径上什么都没有。

之后在任意仓库中——在终端里运行，或者让 Claude 替你运行：

```sh
claude-bp init      # 能从代码推导的自动推导，推导不出的才来问你
claude-bp status    # 一次看全
```

安装器在注册任何东西**之前**先跑 doctor，只要有一个 gate 没有真正触发就拒绝安装。
悄无声息什么都不做的 gate，比没有 gate 更糟。

---

## 问题

你几乎完全通过 Claude 来构建产品。三到八个会话同时运行在各自的 worktree 里，
而你几乎不看 diff。出错的地方是被测量出来的，不是猜的：

| | |
|---|---|
| 智能体说"完成了"，代码却跑不通 | 提交率 **0.97**，而测试验证通过率只有 **0.65**。两种不同的防护提示词让这个差距移动了 **零** |
| 去改它根本没被要求碰的正确代码 | 在四个前沿模型上有 **60–90 %** 的运行如此，而正确做法是不动手 |
| 会话越长，规则越失效 | 违规率 0 % → 一次压缩后 **30 %** → 四次压缩后 **78 %** |
| 规则太多反而全面崩塌 | 10 条规则时 **93.8 %** 完全遵守 → 20 条降到 **75 %** → 40 条 **23.8 %** → 80 条 **0 %** |
| 过期的上下文比没有上下文更糟 | 仅用过期检索时，**15/17** 个样本产生了调用已废弃 API 的代码；完全不检索则是 **0/17** |

每个数字的来源见 [`EVIDENCE.md`](EVIDENCE.md)。

## 一句话设计原则

**凡是重要的，都不去"请求"模型。** 每一条必须成立的规则都由 harness 或 git 强制执行；
模型的上下文里只留下少数程序无法检查的东西。

---

## 你会得到什么

### 不会腐烂的记忆

三层结构，按*各自会因为什么而变成假的*来划分。

| 层 | 内容 | 为什么它保持为真 |
|---|---|---|
| **Derived（推导层）** | 符号图、测试结果、健康指标 | 从代码重新生成，并盖上来源 commit 的戳。过期的产物是一次构建失败，而不是一个自信的错误答案 |
| **Decided（已决层）** | 产品、非目标、实体、术语表、决策 | 不可变。一条决策是历史事实——只能由后来一条点名它的记录作废，绝不通过改写历史 |
| **Ephemeral（临时层）** | 会话、租约、认领、配额 | 按会话隔离，进 gitignore，带 TTL，会被回收 |

每一条断言都携带它所描述代码的 **git blob 哈希**——绝不用 mtime，因为 worktree 检出会把
mtime 整体重置。当断言的对象被改写时，该断言会被抑制并计数，而不是被悄悄删除。

每个实体都写明其规范标识符和所在文件。一次重命名会**让校验失败**，而不是留下一份
描述着已不存在之物的记忆。

插件自己的日志只保留还能被读到的内容。日志超过一定大小后，PR 日志压缩为每个分支一行，未关闭
事项只保留看板能显示的那些；关于克隆中已不存在的分支的事项不再显示，分支的绿色与运行记录随
分支一起删除。

### 会话彼此可见

```
OTHER LIVE SESSIONS (2) — a file one holds is refused to a session in the same tree; written in another tree, it is a merge to come. SendMessage reaches each by the name its row starts with:
  - ledger-export-3c (a3f81c22) on feat/export [ledger-export] active 40s ago
      touched: src/billing.js, src/csv.js
      holds: src/billing.js
      task: 0006 Add CSV export to src/billing.js
  - invoice-rounding-7d (b7d29e01) on fix/rounding [invoice-rounding] active 2m ago
      touched: src/invoice.js
      task: 0004 Fix rounding in invoice totals

IN FLIGHT:
  - 0004 Fix rounding in invoice totals [active in invoice-rounding-7d (b7d29e01), seen 2m ago]
  - 0006 Add CSV export to src/billing.js [active in ledger-export-3c (a3f81c22), seen 40s ago]
NEXT:
  - 0005 Add client search
(12 done)

health: 3 live session(s), 1 reaped, 4 open item(s), 1 stale (suppressed)
```

去编辑另一个存活会话正持有的文件会被**拒绝**，并指名持有者。崩溃会话的租约和认领由
回收器释放——就在持有它们的那个 worktree 里——而不是永远挂在"进行中"。

一个克隆的所有 worktree 共用一个 stash 列表，最上面那条属于最后一次 stash 的那棵树。对另一个
分支 stash 的条目执行 `git stash pop`、`drop`、`clear` 和 `branch` 会被**拒绝**，并提示
`git stash apply`：把工作带进来，同时把条目留给创建它的那棵树。MCP 服务器提供的写文件工具——
参考 filesystem 服务器的、Serena 的——会被当作它实际就是的 `Write` 来审查，并保留它自己的权限提示。

各会话的 Stop 闸门启动的测试套件**轮流运行**：同时运行的数量以机器一半的 CPU、每个按
`witness_cpus` 计为上限，每个都固定在自己的 CPU 上。以前六到十二个会话在一台 24 线程的机器上
同时结束、一起启动，单独能通过的测试在负载下被记为失败。

分支的工作已按祖先、补丁或内容进入主干（squash 合并留下的正是这种状态）的 worktree，会被看板
列为已完成；需要时，`claude-bp sweep` 以同样的方式、同样的证据删除它们，并说明保留每一棵的原因。worktree 删除后，仍在
其中运行的进程——开发服务器、Metro、uvicorn——会在删除它的数据库之前被停止，删除记录会列出它们。
在主 checkout 中启动的会话，会在其中没有其他会话时把它快进到它落后的主干，免得有人读到主干已替换的代码。

`worktree-create` 为一个对话自己的代理创建的工作树，Claude Code 从不删除。当闸门放行一次完成、且该对话
已没有代理仍在工作时，它会删除其中无人停留、`git status` 为空、分支的工作已在主干中的那些——方式相同：
不加 `--force`，分支只在有证据时删除；`remove_finished_trees` 也会一并关闭这一项。

会话启动的后台会话（`claude --bg`）结束后也会一直留在 `claude agents` 和 VS Code 的 Sessions 面板里。
会话启动时，本仓库中已完成（`done`）或从未收到提示、且结束超过两小时的后台会话，会交给 Claude Code
自己的 `claude rm <id>`，在一个无人等待的进程里逐个执行：对话仍保留在 `claude --resume` 中；有未推送
工作或仍被连接的会话由 Claude Code 保留，启动六小时后才会再问一次。阻塞、运行中和失败的会话保持不动。
`claude-bp sweep` 立即执行同样的操作，并逐个说明删除了什么、保留了什么及原因；
`{"remove_finished_background_sessions": false}` 关闭启动时的这一部分。

每个会话都以 `SendMessage` 寻址它的名字出现：在看板上、在 `claude-bp status` 里、作为
卡片的持有者、在拉取请求那一行，以及每一条把一个会话指向另一个会话的拒绝里。名字在每次
会话启动时向 Claude Code 询问一次（`claude agents --json`），绝不在每次工具调用时询问；
`/clear` 或 `/resume` 在仍在运行的 CLI 里留下的旧对话会被回收，而不是被列为存活。

安静下来的会话**不会**被当成死亡。按沉默回收意味着：创始人思考十五分钟回来，会话里
所有 gate 都已经不再强制任何东西。现在判定死亡需要进程真的消失，或其 pid 被复用。

**看板不用问也看得到。** 钩子模块会在输入框下方保留一行：还有几个其他会话存活、哪些拉取请求在等你的
`+merge`、有几个被阻塞、测试套件是否为红；`/sessions` 会打开一个面板，每个会话（连同它的卡片和分支）、
每个拉取请求和红色的套件各占一行。它在每一轮结束时和每分钟重新读取一次，在终端和 VS Code 中都会显示，
并且从不进入请求，因此不花任何 token。会话是否存活按其进程判断，与回收时的判断方式相同。

### 能够合并的工作台账

`.claude/claude-bestpractice/plan/{next,doing,done}/` —— 一个任务一个文件，状态由目录编码，
所以状态转移就是一次 `git mv`。五个 worktree 产生五次干净的新增，而不是同一个 JSON
里五段互相冲突的 hunk。ID 的分配会参照所有兄弟 worktree，因为 worktree 在文件被提交
之前就已经共享同一个命名空间。

卡片在工作开始之前打开，并**由这份工作的交付来关闭**——两端都不会来问你。只要看板上没有
任何"进行中"，本轮的第一次写入就会被拒绝；`git merge`、`rebase`、`cherry-pick`、`revert`
和 `am` 同样如此——它们不写任何文件，因此从前绕过了所有依据写入目标判断的规则。另一端：
本插件放行的合并会关闭那些文件被这次合并带走的卡片；而当工作已经进入基础分支、卡片却仍
然开着时，结束本轮会被拒绝，并指明 `done` 与 `pause`。把基础分支并进来（`git merge
origin/main`）依然自由：那是本插件自己要求的一步。你接受合并时就已经接受了这份工作，再
为看板问你一次，正是这一切要消除的打断。

### 伪造"完成"的代价很高

Stop gate **丢弃智能体的自述文字**，自己去运行你的测试套件。它不做的事情是：把这当成
证明。诚实的说法值得直接写出来，因为六轮对抗式验证把先前那个说法拆开了四次：

> **智能体写你的代码、你的测试、你的测试命令和你的构建文件。任何读取 runner 输出的
> 检查，读到的都是智能体能写的东西。** 这个 gate 把一次假绿灯的代价从一行提高到若干
> 个有意为之的步骤，并为每一步留下持久记录。它并不能让假绿灯变得不可能。

被击穿的顺序是这样的：先是信任产物文件（手写 XML 就赢了），然后是退出码（Makefile
配方前加一个 `-`），然后是 "N failed" 这几个字（不打印就是了），然后是 "N passed"
这个计数（`@echo '2 passed in 0.03s'`）。每一次修复都只是把伪造往下挪一层，而不是挪
出去。

所以现在有一个信号取自这个循环之外：gate **自己去数你源码树里的测试声明**并做比较。
一次只执行了树中所声明的一小部分的运行，会被记为"未经验证"而不是绿色；而一棵掉了测试
的树无法清掉红色套件的记录——"删掉那个失败的测试"正是一个会拦人的 gate 最容易诱导出
的动作，而它此前是最便宜的出路。要挪动这个数字就得写真正的测试，这个代价本插件很乐意
收取。当 gate 亲自驱动 runner 时，只数这个 runner 会运行的测试：pytest 的运行只按 Python
测试来衡量，从不按旁边的 Vitest 套件。它通过时会清除它自己那次红色运行的记录；而 gate 驱动的
任何运行都没跑到的其他语言的测试，会让这一轮保持"未经验证"，判定会点名它们。

**一个仓库里有两个项目，就有两个测试套件。** `.claude/claude-bestpractice/config.json` 里的
`test_commands` 把路径映射到命令，自带 runner 的子项目无需声明也会被识别，而一轮改动只由它
的 diff 真正触及的那些套件来判定——只改移动端的分支不再因为一个它从未碰过的后端测试被拒，
真正覆盖了这次改动的 jest 运行也算数。被自动识别的套件必须自己声明了测试才算套件，而
`detect_suites off` 可以把这种推断整个关掉。当 gate 亲自驱动 pytest 时，每个测试都在 pytest
自己会为它读取的那份配置下运行——`backend/pyproject.toml` 的读法与 `cd backend && pytest`
相同——而绝不会读取仓库之外的文件。随后，在完全相同的这棵树上已经观察到的失败会
被重新援引而不是重新运行：同一次拒绝只花一秒，而不是再跑一遍整个套件。此后写下的一份
套件通过的报告会让它重新运行；报告本身什么也不清除。

**只有本插件亲眼看到的运行才能清除红色套件。** 会话自己 shell 里的 `pytest` 不算，无论它
打印什么；每一次因红色套件而起的拒绝都会说明这一点，并点名算数的那次运行：`claude-bp verify`
立即执行它——如果你声明过自己的 `test_command` 或该套件在 `test_commands` 里的条目，就完全
按你写的方式运行，否则就是 gate 对该套件自己的运行。它通过时，在同样的测试数量检查下清除
记录，而且只在通过能清除记录的地方才运行：没有记录时不运行，另一个分支留在这棵树里的记录
也不在这里运行——要把这棵树切回那个分支再清除，而它也不妨碍这棵树当前所在的分支：既不挡它的
pull request，也不挡它的合并。已经不存在、或自变红以来丢掉了测试的套件，
任何运行都清除不了；拒绝信息会如实说明，并把决定留给你。你的 `test_command` 也为 gate 仅仅
推断出来的套件负责，就像在任何推断之前那样。Stop gate 在判定一轮结束时仍然亲自驱动
runner：你的配方是会话可以编辑的文件。

**机器繁忙不等于代码坏了。** 在 gate 自己的 pytest 运行中以 ERROR 结束的测试——坏在
setup、teardown 或收集阶段，且没有任何断言失败——会被单独再跑一次；届时通过的会被点名，
不算作代码失败。失败的断言绝不会被问第二次。因为与所用数据库或服务的连接断开或被拒绝而以
ERROR 结束、再跑一次仍然如此的测试，对代码既不算失败也不算通过：不记红也不记绿，这次结束标为
UNVERIFIED，由你的 `+merge` 决定。红色的运行会点名第一个出错的测试，并把报告
保存在 `.claude/claude-bestpractice/test-reports/` 下，不进入 git。gate 启动的每个套件最多
使用 `witness_cpus` 个 CPU——除非你另有指定，默认为四个（`0` 表示全部）——这样一次 Stop
就不会在机器上其他会话跑各自套件时，为每个核心启动一个 jest worker。

它也会升级而不是把人卡死：连续四次被拦截之后，它记录一次"未经验证的完成"并放行该轮，
因为一个永远挡住创始人工作流的 gate，就是一个会被卸载的 gate。

**暂停不是完成。** 在工作完成之前让会话停下，它会把自己的卡片暂停，并以你的原话作为阻塞原因；
这一轮就此结束：不运行测试套件，不记录"未经验证的完成"，也不要求再领一张卡片。原话必须是你的：
阻塞原因若没有引用你的任何一条消息，就按完成来评判，拒绝信息会说明原因——除非闸门已经连续两次拒绝了
这个会话：被仓库之外的事情卡住的会话仍然可以结束。暂停的卡片写明
这是什么工作、在等什么。卡片被重新领取、工作完成时，才会再次要求测试套件；合并仍然需要一次绿色的运行。

**暂停会保留它停下的代理。** 在暂停期间继续运行的代理会继续消耗 token，它的报告还会唤醒会话接着干；
停掉后重新启动的代理则要从头再读一遍。所以，若暂停时仍有代理在工作，这次暂停会被拒绝一次，并指明
`TaskStop`；会话在暂停时停下的每个代理都会写在这张卡片上：它的 id 和它被派去做的事。重新领取卡片时会列出它们，
向该 id 发送 `SendMessage` 即可让代理带着自己的上下文继续。每次暂停只问一次，所以若你要求让代理做完，这一轮仍会结束。

**等待自己的代理也不是完成。** Claude Code 默认在后台运行派出的代理，把工作交给三个代理的会话会结束
这一轮来等它们的报告。只要其中还有一个在工作——子代理、workflow、云端会话——闸门就不会在它们正在写的
文件上运行测试套件，不记录未经验证的完成，不要求 PR，并保留卡片、租约和它们所在的工作树。其他会话应得
的检查照常进行，报告回来之后的那次完成会被完整评判。后台 shell、monitor 或 teammate 不算：一直开着的
dev 服务器永远不会回报，而 Claude Code 会把空闲 teammate 的条目一直标为 running。

### 三件需要你亲口许可的事

有些操作无法通过重跑来撤销，而且再多的绿色也不能说明那正是你想要的。每一件都在等待**你
自己**消息里的一个字面量——由读取你消息的那个钩子读到——并且**用过即失效**，绝不会变成长
期授权。

| 你输入 | 允许的操作 | 次数 |
| --- | --- | --- |
| `+merge` | 合并本对话已打开的 PR，以及自你上一条消息以来本对话按编号向你提到或展示的 PR（草稿除外）| 每个一次；两者都没有时，则下一次合并 |
| `+release` | 发布到生产环境 | 一次发布 |
| `+migration` | 迁移中的破坏性 DDL | 一次迁移 |

还有一个词不授权任何事：`+nopr` 表示此聊天所在的分支不需要拉取请求，Stop 门在那里不再要求。
聊天之后切换到的分支仍会被要求，之后你的 `+merge` 无需其他任何东西。它的读法与上面三个相同。

**写在消息里任何位置，想写几个就写几个。** 可以在句子里、单独一行，或一次写多个：

```
看着不错，发吧 +merge +release
```

在表示拒绝、推迟或附加条件的分句里、在问句里、在引用里，这个词都不算数：「不要合并，我没说过 +merge」「CI 变绿后 +merge」「可以 +merge 吗？」以及反引号里的 `` `+merge` `` 都不授权，而「+merge，但不要发布」授权合并。

因冲突或检查而失败的合并会为重试保留你的这句话：只有在合并真正完成之后，它才会被用掉，PR 和它的卡片才会关闭；`--auto` 会用掉这句话，但 PR 保持打开，直到它进入主干，通过 GitHub 工具开启的自动合并也一样。执行合并的那一行只合并一个 PR——按编号、按链接或不写——其余命令只能用 `&&` 连接：一行里两次合并、写在循环里或 `sh -c` 后面的合并、管道接到 `tail` 的合并都会被拒绝，并把这次合并单独写成一条命令。你的这句话没有覆盖的合并，闸门会列出它覆盖了哪些 PR，以及这一个为什么不在其中；当你在这个对话里说的那句话已经用完时，闸门会说它用在了哪些 PR 上，而不是指向另一个对话的那句话。堆叠中的某个 PR，在它下面的分支合并并被删除时被 GitHub 关闭，随后以同一分支、同一提交向另一分支重新打开——这仍是你看过的那份工作，这句话覆盖它。一个分支若没有任何自己的东西——每个提交都已在主干里（按补丁或按内容），或在另一个 PR 的分支上，比如集成分支——就不会被要求开 PR。

**在 GitHub 上合并的 PR，按 GitHub 写入主干历史的编号结清**：squash 是 `标题 (#N)`，合并提交是
`Merge pull request #N`——因此仍检出在某处的 squash 分支不再被列为待合并。没有钩子听到编号的 PR
（被 Claude Code 放到后台的 `gh pr create`）会在该分支的 Stop 时向 GitHub 询问。

发布是根据一行命令实际运行的程序来识别的：`vercel --prod`、`fly deploy`、`eas update --channel production`，或名字里带 deploy 且指明生产环境的脚本。项目自己的发布方式两者都不提，所以请在 `config.json` 里按该行运行它时的名字声明它，即 make 目标或脚本：`"release_commands": ["mobile-ota", "deploy_standalone.sh"]`。这样它也会等待 `+release`。

脱离上下文读到的令牌，无法与"被谈论的令牌"区分开来，这个缝隙曾经走错方向："我没说过
`+merge`"——一句拒绝——却批准了合并，两个未经批准的 PR 因此进入了会触发部署的主干。所以由词周围的分句决定它是否算数。前缀是符号
而非英文单词 "ok"，因为闸门不应取决于你此刻用哪种语言书写。会话写下
的任何内容都无法代替这些词：只有你自己的发言才能到达记录它们的钩子。这正是关键所在——
守卫不可逆操作的闸门，不该由它所守卫的那一方来打开。会话自己能发起的轮次也一样：它排定的提示
（`CronCreate`、`/loop`）或发给另一个会话的消息，会作为一轮到达这个钩子，所以带有你的词或闸门开关的
这类文本在发出之前就会被拒绝。写在反引号里的词只是被提及，而不是被给出，可以通过。

### 机械地抓住垃圾代码——在你的仓库里

针对本回合新增的行，提交审查会标记十三类问题。七类是垃圾代码：吞掉的异常、裸 `except`、调试残留、
被关掉的验证、被跳过或被聚焦（only）的测试、shell 注入与 SQL 拼接。六类是把红色测试套件伪装成绿色的
手法：不可能失败的测试命令（`|| true`、`--passWithNoTests`、`-DskipTests`）、对任何东西都返回 True 的
`__eq__`，以及只在测试文件中检查的：退出进程的测试、改写结果的钩子、不可能失败的断言、在断言之前就
返回的测试。另外还有任何形似凭据的东西。已经存在的匹配会被忽略，所以不会拿别人的历史向你收费。

它**报告**，不拦截。因为风格问题就拒绝提交的审查器，一周之内就会被关掉，而关掉的审查器
什么都抓不到。

### 更严的那些规则，属于本项目自己

`Args:` / `Returns:` / `:param:` 直接禁止，因为类型已经说明了这些；签名变了而文档字符串
没变会让构建失败；只有一个调用方的抽象、没有消费者的兼容层、重复代码块与未使用的参数——
永久预算为零；复杂度和长度走棘轮，只降不升。

**这些作用于本仓库，而不是你的仓库。** 它们在 `tools/` 里，由本项目自己的 `make check`
强制执行。它们放在这里是为了被阅读、与你即将安装的源码对照、并在你愿意时被复制——不是因为
你的代码可以豁免，而是因为一个把作者的风格强加给你的构建的插件，第一天就会被卸载。

> 如果你正准备写一句注释来说明某个值是什么，那就改写一个类型。

### 没有阶段

没有哪道闸门等仓库「成熟」才生效。每道闸门读取它自己的事实：迁移目录下文件里的破坏性 DDL
需要 `+migration`，提升到生产的命令需要 `+release`，安全网卡片只在它所守护的东西存在于仓库中
时才会建立（决策 0143）。提交的干净检出由你的 CI 在 pull request 上运行。


### 检查在本地跑，不花别人的机时

你的第一个会话就会装上一个 **pre-push 钩子**，在任何东西离开这台机器之前先跑你自己的
`make check`，或者你项目自己的测试命令。免费，而且时机对：它拦下这次 push，而不是事后
给你发一封邮件。

如果 push 时那个命令的运行器不在，钩子会**拒绝**，而不是一路掉到一个欢快的零退出码：
这个项目是有测试的，那么「报告已检查、实则一行都没跑」的 push 是唯一比红色更糟的结果。
完全没有测试的仓库是另一回事，会被放行——因为并没有什么检查被跳过。

之所以把它设为默认，是因为托管机时是计费的，而这种工作方式消耗它的速度和一个小团队一样：
三到八个会话整天在推送，账单却只有一份。

随附的 GitHub Actions 工作流**由一个仓库变量把守**，在你主动开启之前不花一分钱：

```sh
claude-bp-ci status     # 什么在哪里跑
claude-bp-ci github     # 打开托管 CI（通过 gh 设置该变量）
claude-bp-ci off        # 移除 pre-push 钩子
```

两者可以并存：pre-push 钩子只约束装了它的机器，所以一个别人也会推送的仓库仍然需要托管
运行。想单次绕过就用 `git push --no-verify`——那是一个有痕迹的、刻意的动作，而被悄悄跳过
的托管运行没有痕迹。

### 少把上下文窗口花在噪音上

**长结果以它真正说的内容送达模型。** 成功的测试、构建或安装，若输出 6000 个字符以上，会以摘要交给模型：运行器的汇总、每一行像错误或警告的内容、开头和结尾，以及完整输出的路径——完整输出保存在 `.claude/claude-bestpractice/out/`，不进 git。一个真实项目里 10,153 个测试全部通过的 `pytest -v` 输出 2.5 MB，送达模型时是 2600 个字符，包含结论和十条警告。你要求读取的内容和失败的命令保持原样。

**搜索服务器随插件提供。** Parallel 和 Exa 无需密钥，用哪一个由你的规则决定，而不是插件。任何看起来像凭据的查询都会在发出前被拒绝。查询会发送给 Parallel（[隐私政策](https://parallel.ai/privacy-policy)）和 Exa（[隐私政策](https://exa.ai/privacy-policy)）。

**压缩会保留你说过的话。** 压缩前保存上下文窗口的那个钩子会告诉摘要要保留什么：你的请求和决定、每个 `+merge` 及其范围、进行中的卡片（本会话的卡片带编号、标题和完成条件）、失败的测试、仍在运行的代理和已保存输出的路径；把之前的摘要合并进来，而不是原样照抄；并丢弃可以重新读取的日志。摘要本身不是任何人的话：它复述的 `+merge` 不授予任何东西，因为 Claude Code 写入摘要所用的那条记录永远不会被当作你的消息来读。

**会话能找到彼此。** 当一个会话列出可以发消息的代理时，仓库里的每个其他会话都会附上它的卡片、分支和工作树，消息因此发给负责那项工作的会话。以低于 `subagent_min_model`（`sonnet`）的级别启动的子代理会以该级别运行。fork 不需要指定级别：无论调用里写了什么，Claude Code 都在会话自己的模型上运行它。子代理的简报会写明启动它的会话正在处理的卡片：编号、完成条件和文件；超出这些文件写下的文件会在收尾时记到它的卡片上。

每一项都是你说出来的开关：`compress_output off`、`subagent_min_model off`。

### 它会接管与它冲突的东西

`claude-bp adopt` 会找出争抢本插件所拥有事件的其他工具，把它们的 hook 条目移入一个
带标记的区块并留下备份，然后明确告诉你该禁用哪些竞争插件。可用 `--restore` 撤销。
它绝不会悄悄删除别的工具的配置。

---

## 命令

| | |
|---|---|
| `claude-bp status` | 会话、计划、知识、记忆健康度、每个技能被读取的次数、冲突、下一步动作 |
| `claude-bp init` | 从你的代码推导出知识层 |
| `claude-bp adopt` | 接管被其他工具争抢的事件 |
| `claude-bp sweep` | 删除无人使用、工作已进入主干的 worktree |
| `claude-bp safetynet` | `make ci` 应带的每一项安全网（semgrep、gitleaks、401 测试、迁移往返、smoke、e2e、截图）：此处是否适用、是否已有、为它建的卡片 |
| `claude-bp spend` | 根据会话记录统计本仓库各会话的 token 花在了哪里，以及给上下文设上限后还会剩下多少 |
| `claude-bp verify` | 在插件看得到的地方执行能清除红色套件记录的那次运行：如果你声明了测试命令，就用你自己的 |
| `claude-bp freeze` | 在写代码之前按 blob 冻结卡片的验收测试；测试必须先失败。之后的写入不再被拒绝：合并时由审查者阅读对冻结测试、主干已有测试或运行器配置段的任何修改，被削弱的测试会阻止合并 |
| `claude-bp database` | 为这个 worktree 创建它自己的数据库（如果服务器上还没有；需要 `psql`，否则用 `worktree_setup`） |
| `claude-bp database --orphans` | 列出服务器上本克隆为已删除的 worktree 记录过的数据库，并给出每个的 `drop database` 语句；另行列出仅按本克隆命名方式命名、本地无记录的数据库（同名克隆在同一服务器上也这样命名），不给删除语句；自身不删除任何数据库。没有 `psql` 时，`--python <解释器>` 通过该解释器的 `psycopg` 或 `psycopg2` 列出，并直接给出指向装有驱动的 virtualenv 的命令 |
| `claude-bp rules` | 每个指令文件在每一轮中的开销（你的、`~/.claude/rules`、按加载部分计算的 MEMORY.md），以及作用范围的问题；`--since <commit>` 列出每一行消失或移动的内容，`--probe` 让无头会话验证每条限定范围的规则是否真的加载 |
| `claude-bp set` | 修改你用自己的话要求过的 gate 开关 |
| `claude-bp profile [lite\|full]` | 显示或切换本克隆的 profile：lite 保留编排，去掉耗时的部分 |
| `claude-bp policy` | 告诉 auto mode 这个仓库是什么；指出已经不再生效的规则 |
| `claude-bp statusline` | 让会话看到账号自身用量上限的桥梁 |
| `claude-bp doctor` | 通过尝试一个已知的坏动作来证明每个 gate 有效 |
| `claude-bp-plan` | 工作台账：`add`、`list`、`claim`、`done` |
| `claude-bp-ingest` | 把生产环境错误净化成智能体当作数据读取的文件（`.claude/signals/`） |
| `claude-bp-knowledge` | 校验已决层，刷新其索引；`decision "<标题>"` 以克隆计数器给出的下一个编号写一条新记录 |
| `claude-bp-reindex` | 丢弃并重建所有推导内容 |
| `claude-bp-ci` | 检查在哪里跑：默认本地 pre-push，托管 CI 按需开启 |
| `claude-bp-attempt` | 死路台账：试过什么、为什么没成 |
| `claude-bp-options` | 把决策记成一次按指标打分的方案比较 |
| `claude-bp-ship` | 这条分支交付了什么，写给不读代码的人（`--pr` 直接开 PR）|
| `claude-bp-report` | 本仓库里这个插件的缺陷；`defect "…"` 记录一次拦错的门禁 |

在会话中：`/bestpractice:status` · `/bestpractice:plan` · `/bestpractice:review`

每个项目的主会话都运行插件的 **Orchestrator** 输出样式（`plugin/output-styles/orchestrator.md`，强制启用，
保留编码指令）：主会话负责主导与整合，具体工作交给 planner、implementer、independent reviewer、`Explore`
和 web-researcher（决策 0198）。每次请求约 570 tokens，与 400 的上限分开计算。

## 各个 Gate

| Gate | 事件 | 失败姿态 | 作用 |
|---|---|---|---|
| `setup` | Setup | 失败放行 | 推导知识层，创建计划 |
| `session-start` | SessionStart | 失败放行 | 回收死会话，注册自身，注入看板 + 计划 |
| `prompt-capture` | UserPromptSubmit | 失败放行 | 逐字记录任务。**不注入任何东西** |
| `pre-tool` | PreToolUse | **失败拦截**，无法启动时也拦截（`onFailure`） | 调用上限、循环打断、写入前密钥扫描、租约、迁移与部署管控、排定的提示或消息中不得有创始人的词 |
| `worktree-create` | WorktreeCreate | **失败拦截**：给出路径，或以 exit 2 说明原因 | 命名、同一克隆内逐个创建、播种信任、推导私有端口与数据库 |
| `subagent-brief` | SubagentStart | 失败放行 | 如何委派、运行 git 与回复，卡片，以及交给制作或评判工作的子智能体的创始人原话（不给 Explore；lite 下不给 Plan） |
| `checkpoint` | PreCompact | 失败放行 | 抽取式检查点，零模型调用，密钥已清洗；告诉摘要要保留什么。**从不拒绝压缩** —— 该事件上的拒绝只有创始人看得到，模型看不到（决策 0021） |
| `evidence-gate` | Stop | **失败拦截** | 测试证据；会话写下而它自己的卡片都没有列出的文件会记到它的卡片上；就只有这个上下文窗口知道的东西索要一次记录；收走已完成的 worktree；会话自己的代理还在工作时等待 |
| `pr-opened` | PostToolUse `.*(create\|update\|merge)_pull_request`，以及运行 `gh pr` 的 `Bash` | 失败放行 | 登记刚打开的 pull request 并记下它的编号，让合并门区分自己的和别人的；通过工具关闭的会被结清；合并真正完成后才收尾 |

十一个条目（`pr-opened` 占三个：两个 PostToolUse 匹配器和 PostToolBatch），自设上限是十二个。常驻上下文 **约 247 tokens**，上限 400 ——
大约是 200k 窗口的 0.1 %。

---

## 已验证

```
make check    # lint · docs gate · slop gate · polyglot gate · knowledge · 3017 个测试 · 36 项 doctor 检查 · budget
```

doctor 通过**真的去做那件坏事**来证明 gate 有效，而不是把配置读回来对一遍——
读回配置无法察觉语义上的变化。开发过程中出现的十七个真实 bug 全都无法靠阅读代码发现，
只有执行才抓得到，其中包括一个死锁：evidence gate 要求一份测试产物，然后又因为会话
产出了它而把会话拦下。

测试套件包含一整条项目生命周期，全程通过真实的 gate 可执行文件驱动：接管一个从未见过
的仓库、做计划、泄露一个凭据、一次范围越界、一次测试失败、一次绿色收尾，以及第二个
会话读取这段历史。

## 升级

```sh
claude plugin marketplace update claude-bestpractice
claude plugin update bestpractice@claude-bestpractice
```

然后**重启 Claude Code**。更新会落到一个新目录里，而所有已经在运行的会话在重启之前
都还在执行旧的那份副本——CLI 只说一次 `Restart to apply changes.`，之后再也不提。
正在运行被取代副本的会话现在会自己在 board 上说出来，这也是你唯一能发现它的地方。

第二条命令用的是**带限定**的 `name@marketplace` 形式。`install` 曾接受短名，`update` 却不接受：
在插件已安装且已启用的情况下，短名曾返回 `Plugin "claude-bestpractice" not found`，
读起来像是安装坏了，而不是参数写错了。已在真实安装上把 1.0.1 升到 1.0.2 验证过。
2.1.289 也接受短名；带限定的形式在两种情况下都能用。

**版本字符串就是更新的键，值得知道这一点，因为它会悄悄把你冻住。**
`claude plugin update` 只比较已安装版本和 marketplace 上的版本，然后就停下。
这是实测出来的，不是推断的：一个本地 marketplace、一次安装、改一个文件但不动版本号，然后

```
$ claude plugin update claude-bestpractice@claude-bestpractice
claude-bestpractice is already at the latest version (1.0.0).
```

改动根本没有进到缓存里。「已是最新」和「永久搁浅」之间没有任何可观察的差别——两者都打一个勾。
所以现在，`plugin/` 下的改动如果没有提升版本号，就会**让本项目自己的构建失败**，
由 `tools/check_shipped.py` 把关。这个 gate 存在的理由是：另一种结果是修复永远到不了需要它的人手里。

升级不会动你的状态，这同样是验证过而不是假设的：在 1.0.1 下写的一条计划任务，升级后仍在原处、仍可读。
它存在于你的仓库和 git 公共目录里，而不在插件缓存里——被版本号替换掉的正是后者。

用 `install.sh` 装的？再运行一次即可。克隆只是源码：Claude Code 运行的是它插件缓存里的副本，所以在克隆里 `git pull` 只会更新终端命令，每个会话的门仍在跑旧代码。安装脚本会拉取、运行 doctor 并刷新那份副本。

### 从 1.x 升到 2.0：只需安装一次

Claude Code 2.1.289 保留了所有以 `claude-` 开头的插件名，所以 2.0.0 去掉了插件名里的
`claude-`：现在叫 `bestpractice`（决策 0029）。marketplace 的 `renames` 映射会自动把你的设置
迁到新 id 上；以新 id 安装这一步需要你自己做，只做一次：

```sh
claude plugin marketplace update claude-bestpractice
claude plugin install bestpractice@claude-bestpractice
```

如果当初是用 `--scope project` 安装的，第二行也加上它。在 2.1.289 上实测：第二行执行之前，
`claude plugin list` 显示什么都没安装，`claude plugin update` 回答 "not installed"，而这段时间里插件的代码
一行都不会运行，没有任何东西会提醒你。`install.sh` 会做这两步，并先移除旧 id。你的状态、`claude-bp`
命令和两个关闭开关都原样保留；会话内的命令现在是 `/bestpractice:…`。

## 运行要求

Python 3.10+ 和 git。**没有任何其他依赖，这是硬约束**——这些 hook 在每一次工具调用时
都会运行，所以依赖树意味着延迟、额外的失败模式，以及一个供应链攻击面，而这个组件的
全部职责恰恰就是可信。此约束在 CI 中强制执行。

已在 Python 3.10、3.11 和 3.13 上测试。`claude plugin validate --strict` 在
Claude Code 2.1.330 上通过，并且 `make check` 每次运行都会重新询问 CLI（`tools/check_manifests.py`）。

在任何较新的 Claude Code 上都能工作；有两项功能需要版本下限，而且两者都是**静默**失效的，
所以在此写明：

| 需要 | 为什么是这个版本 |
|---|---|
| **2.1.243** — 实时看板 | 收件箱套接字自 2.1.224 起才存在，但 2.1.232 对套接字目录的加固**在 user namespace 和 rootless 容器内**静默关闭了跨会话消息，直到 2.1.243 修复。问题正在于「静默」：插件看起来装好了，却什么都不说。 |
| **2.1.246** — worktree | 在此之前，后台会话的保留清理可能删除你自己在 `.claude/worktrees/` 下创建的 worktree——只要有一条过期的后台会话记录指向它。本插件恰好把工作树放在该目录，因为那是进入时唯一不需要确认的位置。 |

### 它会在你的仓库里留下什么，以及该怎么处理

两个目录，区别很重要：

**`.claude/claude-bestpractice/` —— 提交它。** 决策、走过的死路、各道闸门读取的配置。任务看板也放在这里，并且有意**不**被 git 跟踪——它的卡片由这个克隆里的每个会话写入，跟踪它们会把十几个分支的看板文件塞进同一个 `git status`（决策 0018）。它被有意放在
仓库内部，因为它必须跟着分支走：在 `feat/billing` 上做出的决策就是关于 `feat/billing`
的，而一个切分支就丢失的任务清单比没有更糟。每个条目一个文件，所以五个 worktree 产生
五次干净的 add，而不是同一个 JSON 大对象里五段互相冲突的改动。里面没有任何逐次变化的
内容，所以它不会在每次 gate 触发时都冒出来变成一个 diff。

**`.git/claude-bestpractice/` —— 不用管，git 本来就看不见它。** 活跃会话、文件租约、循环计数器、
测试回执。它放在 git 公共目录里，因为那是唯一一个被同一个克隆的所有 worktree 共享、对
git 不可见、能扛过分支切换、并随克隆一起消亡的位置。它完全可重建：`claude-bp-reindex`
会从已提交的那一半重新生成它，而这条路径是被测试过的，不是假设的。

两者都不需要你手动编辑。如果想彻底清除，删掉这两个目录并卸载插件即可——你机器上别的
东西一律未被触碰。

### 上下文成本

Claude Code 的 `/plugin` 面板现在会显示每个插件每轮向上下文窗口添加多少内容，所以这是
一个可以横向比较的数字，而不是一句需要你相信的说法。

claude-bestpractice 的常驻上下文为 **约 247 tokens**，分布在三个组件上，自设上限为 400。
超出时 `make check` 直接让构建失败；而这条上限是靠精简描述守住的，不是靠抬高门槛——
已经这样做过两次。

其余一切都按需加载：skill 只在触发时加载，board 只在会话开始时加载，工作台账只在被
问到时加载。这个预算之所以存在，是因为成本会明明白白出现在你自己的用量视图里，而收益
是反事实的、看不见的——这笔交易理应由创始人自己来审。

它随附的两个搜索服务器单独计算，因为它们是工具而不是文本：在没有自行连接 Parallel 的 Search MCP 和 Exa 的项目里，大约 780 个令牌的工具名和说明；在已经连接的项目里为零，此时使用项目自己的那一份。作为回报，一次 2.5 MB 的测试通过输出只花 2600 个字符，而不是整个窗口。

---

## 如何关掉

每个 gate 都会在自己的拒绝里写出对应的开关，而一行就能让整个插件停下来——在下一次工具调用
时生效，不需要重启：

```
enabled off          # 然后：claude-bp set enabled off
pre_push off         # 然后：claude-bp-ci off   （只关 pre-push 钩子）
```

或者在项目的 `.claude/settings.json` 里，用 harness 自己的那条记录：

```json
{"enabledPlugins": {"bestpractice@claude-bestpractice": false}}
```

2.0.0 之前的键（前面多一个 `claude-`）依然有效。

两者都只属于创始人：会话自己去动会被拒绝，并被告知去请他们说出那一行。一个没有门的 gate
会连插件一起被卸掉，而被卸掉的 gate 什么都保障不了。

## 它刻意不是什么

- **不是记忆引擎。** harness 负责存取记忆，本插件负责策展。
- **不是代码审查器。** 已有多条一方审查路径；选一条并集成即可。
- **不是任务管理器。** 账本是唯一的看板；harness 自带的任务工具不被使用，也不做镜像。
- **不面向团队。** 每一个取舍都假定只有一个所有者、没有审查者。

## 它无法强制的四件事

先说清楚，因为这个领域的默认状态是虚假的安全感。

1. **测试语义。** 没有任何匹配器能区分正当的 skip 和作弊。
2. **品味。** 没有任何匹配器能区分好设计和坏设计。
3. **`claude --bare`。** 它会同时丢弃 managed hook 和插件 hook。这正是仓库层——
   真正的 git hook、CI、分支保护——存在的理由。
4. **拥有 root 的人。** 这是设计使然。

---

## 文档

| | |
|---|---|
| [`DESIGN.md`](DESIGN.md) | 论点、架构、记忆模型、存储基底、验证方式 |
| [`ENFORCEMENT.md`](ENFORCEMENT.md) | 强制 vs 建议、十条规则的预算、哪些约束根本立不住 |
| [`ECONOMICS.md`](ECONOMICS.md) | token 预算、prompt cache 不变式、限流下的准入控制 |
| [`EVIDENCE.md`](EVIDENCE.md) | 每一条量化断言及其来源与证据等级 |
| [`LIMITS.md`](LIMITS.md) | **一次假绿灯现在要付出什么** —— 八轮攻击，以及至今仍然奏效的那些 |
| [`ROADMAP.md`](ROADMAP.md) | 已交付的内容，以及只有执行才发现的那些 bug |

MIT。
