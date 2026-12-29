# 在现有 AI 客户端里用 MyNur

[正式版 MCP 0.3.2](https://github.com/Jokersama2021/MyNur-DSH/releases/download/v0.3.2/MyNur-MCP-0.3.2.zip) · [核对过渡版作品](#兼容旧项目) · [English](#quick-start)

DeepSeek Harness（DSH）加载 MyNur 插件后可用八个工具。若技能可见却找不到 `mcp__mynur__list_templates`，请确认 DSH 使用 Python 3.10+。可将插件设置 `python` 或环境变量 `MYNUR_HARNESS_PYTHON` 指向本机已有、可信的解释器文件绝对路径，不附加参数，然后重启 DSH。

若要在 Codex 或其他支持本地 stdio 的客户端使用，请按下面的步骤接入。同一个客户端只需选一个入口。

## 1. 确认能运行

首次使用可选正式版。若 `server.py` 旁已有 `create.py` 和 `create_ssvep.py`，直接使用随包脚本即可。若要试算游戏、SSVEP 动作或带标记实验、补齐创建副本所需的脚本或核对过渡版作品，可下载 [0.3.3-rc.1 固定源码 ZIP（a036811）](https://github.com/Jokersama2021/MyNur-DSH/archive/a036811605e8a824fb35edf710cbcfd987cd541e.zip)。

各版本分开解压，保留旧版文件。在所选版本的 `server.py` 所在目录打开终端，用 Python 3.10 或更高版本运行。无需再按包内旧链接下载源码。

```sh
python -I -B -X utf8 server.py --check
```

在 macOS 或 Linux 上可把 `python` 换成 `python3`。Windows 装了启动器时可用 `py -3`。看到 `OK · 8 tools · 3 prompts`，说明安装自检通过。`--check` 只测试临时项目，不检查你的输出根目录或作品，也不需要客户端或设备。

**离线看三组对照。** 先运行 `python server.py --help`。仅当列出 `--report` 时，运行 `python server.py --check --report text` 看原作和试算，或用 `python server.py --check --report json` 读取 `comparisons`。示例故意提高门槛，灯塔只得 4/5 星、翻页器仅空闲和双目标两项符合预期（2/4 项，均无命令）、实验拒判 6/6 次都是预期结果。安装自检仍应显示 `OK`（JSON 为 `ok=true`）。

**更新后先确认试算入口。** 固定源码 `a036811` 支持游戏、SSVEP 动作和带标记实验三种试算，但没有 `--report`。同为 `0.3.3-rc.1` 的不同构建可能支持不同参数。用新目录里的 `server.py` 重新生成配置，保留原作品根目录。重启客户端或重载 DSH 插件，再看当前工具列表，分别检查 `simulate_project`、`simulate_ssvep_project` 和 `rehearse_experiment` 有没有 `preview`。若看到 `simulation_unavailable`，请把完整包解压到新目录，更新入口并重连。

**先离线做个作品也可以。** 正式版 MCP ZIP 不含创建脚本，可用[完整示例](https://github.com/Jokersama2021/MyNur-DSH/releases/download/v0.3.2/MyNur-SSVEP-0.3.2.zip)或继续第 2 步。已有作品可跳过创建。若随包提供创建脚本，可在 `server.py` 旁选一条命令新建。`starter` 里只有模板。

默认输出根目录是主目录下的 `MyNur/Projects`。比如 `Projects/book/main.py` 的根目录是 `Projects`，短名 `project_id` 是 `book`。

创建脚本可用 `--output-root ./games`。使用环境变量 `MYNUR_HARNESS_OUTPUT` 时，固定源码 `a036811` 要求填写本地绝对路径。旧脚本可能按启动目录解析相对值。创建失败时先停止，保留已生成的目录。解决问题后换新短名重试，后续命令也用新短名。

```sh
python create_ssvep.py book --preset reader
python create.py harbor --template lighthouse
```

创建脚本打印完整路径。翻页器请进入 `main.py` 所在目录，运行 `python selftest.py`，使用原版控制端时，自检通过后可运行 `python main.py`。灯塔游戏双击 `index.html`。另做一份请换短名。

## 2. 选择一个客户端

**Codex** 用户请回到解压包中含 `server.py` 的目录，运行下列命令。

```sh
python -I -B -X utf8 server.py --print-config codex
```

把输出的 `[mcp_servers.mynur]` 一节加入 [Codex 配置文件](https://developers.openai.com/codex/mcp/)，默认位置是 `~/.codex/config.toml`。已有同名配置时只更新这一节。不要覆盖其他设置。重新打开客户端，在 MCP 列表里确认 `mynur` 有八个工具。

**支持 mcpServers JSON 的客户端** 使用下面的命令。把输出里的 `mynur` 条目合入已有的 `mcpServers`。如果界面把命令和参数分开，请将 `command` 填入可执行文件栏，`args` 每项单独填入参数栏，保留带空格的路径为一项。

```sh
python -I -B -X utf8 server.py --print-config json
```

生成器只打印配置，不改文件。配置含本机绝对路径，请勿公开粘贴。Windows PowerShell 5.1 的 `>` 可能把配置写成 UTF-16LE。请从终端复制需要的条目，按客户端要求用 UTF-8 保存。`--print-config` 不读取 `MYNUR_HARNESS_OUTPUT`。若用过自定义根目录，请在打印配置的命令末尾加 `--output-root "作品所在父目录的绝对路径"`，与创建脚本保持一致。移动了解压目录或换了解释器，请重新生成配置。

先让客户端调用 `list_templates`。旧版可能不检查输出目录，未返回 `output_root_error` 也不能保证目录可写。若返回这个字段，即使能看到模板，也先别新建。按提示修正输出根目录，重启客户端后再查一次。

作品在 `Projects/harbor/index.html` 时，输出根目录填 `Projects` 的完整路径。只有工坊下载的 HTML，可以双击试玩或用 Connect 离线核对。拿到课堂 ZIP，请完整解压后打开 `00-Start.html`。这两种文件都不用填进输出目录设置。

**忘了短名？** 在本机打开当前 `outputRoot` 或 `--output-root` 指定的文件夹。只告诉助手选中作品的文件夹短名和类型即可。不要发送路径或目录清单。`list_templates` 列出的是示例，无法查找已保存的作品。

**核对的是哪一份？** 不同输出目录下可能有同名作品。请对照原作的标题、门槛和目标星数，或翻页器的参数。若试跑返回的原作设置与上次核对不同，先确认目录和作品，再重新核对。

**已有作品报 `not_found` 时，不要同名新建。** 若把 `Projects/book` 设成输出根目录，请改回上一级 `Projects`。移动作品后也要更新根目录。重启客户端，再用原短名核对。`index.html` 用 `validate_project`，`main.py` 和 `config.json` 用 `validate_ssvep_project`。网页作品的文件夹若改过名，请恢复原短名。同名目录即使为空也不会被覆盖。

## 3. 说一句，试一次

已有翻页器时，把 `book` 换成作品短名。新建可选下表的 `mynur_reader`。

> 核对已有的翻页器 book，告诉我从哪里打开。用同一组合成输入比较原设置与最低得分临时调到 1 后的结果。分别列出四项自检和判定出的命令。若不支持试算，只查原作。不要改文件、运行控制端或连接设备。

只有 `simulate_ssvep_project` 列出 `preview` 时才试算，例如 `{"project_id":"book","scenario":"all","preview":{"min_score":1}}`。只可调整最低得分 `min_score` 和最小领先分差 `min_margin`，均大于 0 且不超过 1。未填项沿用原值，省略 `preview` 或将它设为 `{}` 只查原作。

分别看原作的 `assessment.passed` 和试算的 `preview.assessment.passed`。默认翻页器四项通过。最低得分调到 1 后，正常和断流场景都没有判定出预期命令，试算未通过。合成命令不会真的翻页。

**试算带标记实验。** 仅当 `rehearse_experiment` 列出 `preview` 时，用 `{"project_id":"book","markers":true,"preview":{"min_score":1}}`。只可试改 `min_score`、`min_margin`（均大于 0 且不超过 1）。空对象 `{}` 等同省略。

两边用同一种子分别生成相同的合成试次。比较 `validation` 和 `preview.validation` 的按轮验证结果。另看 `mapping_diagnostic` 核对单窗目标与标签的对应关系，它不验证连续动作。仅原作验证通过后在内存拟合最终模型，试算始终 `fit=false`。两边都不保存模型或改写项目。

在 DSH 中直接用自然语言提问即可。下列三个 MCP 提示都请求新建项目。复测已有作品请用上面的说法。选中提示只会取回文字，待你发送请求后，客户端才可能调用创建工具。

| 提示 | 能看到什么 |
| --- | --- |
| `mynur_reader` | 默认为 10 Hz 上一页、12 Hz 下一页。当前配置经过正常、空闲、断流、双目标四项检查 |
| `mynur_game` | 做一款灯塔游戏，比较综合演示（`mixed`）和中途断流（`dropout`）等场景的星数和通关时间 |
| `mynur_experiment` | 用合成数据对照有无标记，查看按轮验证和离线拟合条件 |

**只有工坊下载的 HTML？** 保留原件，用 Connect 的 `--inspect` 核对。不要按文件名或报告里的短名查项目，以免选错同名旧作。若 `python connect.py --help` 列出 `--show-settings`，可用 `python connect.py --inspect "游戏.html" --show-settings` 查看模板和配色。旧版没有此选项时，在工坊点「打开作品」（0.3.2 点「重新编辑」）确认极光（`aurora`）或晚霞（`sunset`）。核对失败或设置不明时先停下。

想在 DSH 或 MCP 继续，先在本机确认输出根目录、新短名和设置，再请助手用 `create_project` 另建副本。指定 `template_id`（灯塔 `lighthouse`、飞车 `racer`），在 `config` 中填原 `title`、`palette`、`threshold` 和 `goal`（83% 和 6 星填 `0.83` 和 `6`）。若报告另列原作的 `threshold`，请直接复制该数值，避免从百分数换算时损失精度。重名时停下，确认另一个短名再试。创建后用 `validate_project` 按新短名逐项核对。

下文用默认灯塔项目 `harbor` 举例。复测已有游戏时，把每处 `harbor` 换成实际短名，不要重新创建。

> 先核对游戏 harbor，再比较综合演示、稳定信号、质量较差和中途断流。每种合成场景拿了几颗星？第几秒通关？没通关就写未通关。

先看 `tools/list` 中 `simulate_project` 的 `scenario` 枚举。若有 `all`，用 `{"project_id":"harbor","scenario":"all"}` 一次对照。按 `results` 下的 `mixed`、`steady`、`poor_quality`、`dropout` 读取 `stars`、`completed`、`completed_at`（未通关为 `null`）。汇总不含 `frames`。若看不到 `all`（如正式版 0.3.2 和早期候选版），请逐项调用。单项返回 36 帧，默认 `mixed`。

**只试算，不改作品。** 若宿主列出 `simulate_project` 的 `preview` 参数，沿用刚核对的短名试算 `{"project_id":"harbor","scenario":"mixed","preview":{"threshold":0.84}}`。综合演示中，默认灯塔原作（60%）第 22 秒集齐 5 星，试算 84% 时第 26 秒集齐。已有作品以实际返回结果为准。可改 `threshold` 或 `goal`，未填项沿用原值。顶层始终是原作。单场看 `preview` 下的 `threshold`、`goal`、`stars`、`completed`、`completed_at`，四场看 `preview.results`。试算不写文件。旧版无此参数时不能试算。

**把试算另存为新游戏。** 确认一个未占用的短名，再请助手这样做。

> 把刚才的游戏试算另存为 harbor2。沿用核对返回的 `template_id` 和完整 `config`，只把门槛和星数换成 `preview.threshold`、`preview.goal` 的原始数值。新建后请核对副本，告诉我入口和保留的设置。保留原件。

把 `harbor2` 换成你确认的短名。只给门槛和星数可能丢失原来的标题和配色，省去飞车的 `template_id` 还会得到默认的灯塔。

从输出根目录按工具返回的相对路径打开作品。网页游戏双击 `index.html` 试玩。改标题时保留原件，有两种做法。

- 先核对项目，沿用原模板和其他设置，用新短名另建一份，**保留原门槛精度**。
- 要**另存单个 HTML**，打开候选版 Connect 的 `MyNur-Lab-*.html` 或候选课堂包的 `Lab.html`，点「打开作品」，选原项目的 `index.html`。窄窗口下「打开作品」和「下载作品」简写为「打开」和「下载」。若提示门槛取整，确认接受后再继续。改好标题，点「下载作品」。0.3.2 工坊只能重新编辑工坊导出的作品。

Python 作品先运行 `python selftest.py`，想逐帧查看合成判定可用 `python main.py --jsonl`。两者都跳过控制端。

`python main.py` 会执行控制端。自检通过后，若改过 `controls.py`，先在本机审阅，再决定是否运行。改参数用 `config.json`，换动作用 `controls.py`。

## 兼容旧项目

正式版 0.3.2 能核对下面这份源码新建的棋盘和翻页器。若旧作报 `core_changed`，先保留原件。

1. 用[固定源码 ZIP（a036811）](https://github.com/Jokersama2021/MyNur-DSH/archive/a036811605e8a824fb35edf710cbcfd987cd541e.zip)里的 `server.py` 按[第 2 步](#2-选择一个客户端)生成配置。备份原来的 `mynur` 条目，更新该条目后重启客户端。确认它指向新解压的脚本。若作品为 `Projects/book/config.json`，根目录选 `Projects`，短名填 `book`。
2. 将下面这句里的 `book` 换成作品短名，发给客户端。棋盘示例用 `compass`。只填短名，不发路径或文件。

   > 只调用 MyNur 的 `validate_ssvep_project`，参数为 `{"project_id":"book"}`。返回 valid、template_version、controller 和提示，失败时给出错误码。不要执行作品或改文件。

3. 若核对失败，先检查根目录和文件差异，不要拼接不同版本的脚本。`valid=true` 只确认内核和配置，未运行控制代码。只有同时看到 `template_version=0.3.2-preview`，并且要交给正式版 0.3.2 使用，才需要下一步。

若 `controller=custom`，先选下面的 `--preset grid`，即使用两目标也一样。这样会按原配置读取命令，避免 `reader` 为省略的 `commands` 补上 `previous/next`。核对副本的频率、命令及顺序后，再迁移审阅过的控制端。

**另建兼容副本。** 在所选版本的 `create_ssvep.py` 所在目录打开终端。将根目录和短名换成实际值。Windows PowerShell 先设置 `$root`，再选翻页器或棋盘的一行。没有 `py` 启动器时，把 `py -3` 换成 `python`。

```powershell
$root = "$HOME\MyNur\Projects"
py -3 .\create_ssvep.py book_copy --preset reader --config "$root\book\config.json" --output-root "$root"
py -3 .\create_ssvep.py compass_copy --preset grid --config "$root\compass\config.json" --output-root "$root"
```

macOS 和 Linux 同样先设置根目录，再选一行。

```sh
root="$HOME/MyNur/Projects"
python3 create_ssvep.py book_copy --preset reader --config "$root/book/config.json" --output-root "$root"
python3 create_ssvep.py compass_copy --preset grid --config "$root/compass/config.json" --output-root "$root"
```

进入新目录运行 `python selftest.py`。副本使用原配置和随包提供的控制端。原件、自定义 `controls.py` 都留在原处，审阅后再迁移。若要确认旧版兼容性，恢复正式版的客户端配置并重启，用同一条核对请求检查 `book_copy` 或 `compass_copy`。

## 工具的分工

- `list_templates` 列出预设和合成场景。
- `create_project`、`validate_project`、`simulate_project` 创建、核对和演练网页游戏。
- `create_ssvep_project`、`validate_ssvep_project`、`simulate_ssvep_project` 创建和检查 Python 控制项目。翻页器选 `preset=reader` 并省略 `config` 即可使用默认设置。若表单预填了棋盘参数，请清除这些值。`scenario=all` 时要看 `assessment.passed` 和每个场景的 `issues`，不能用调用成功代替自检通过。
- `rehearse_experiment` 在内存中演练实验，无标记时不训练，也不能试改门槛。合成的结果仅用于检查流程。

服务通过标准输入输出与客户端通信，不监听网络端口。客户端启动服务后，等待请求时没有欢迎文字属于正常现象。MyNur 工具不读生理记录、不执行作品脚本、不连接设备。AI 客户端本身可能把对话、工具参数和返回值发往模型服务，请用不含个人资料的项目短名、标题和命令。不要把原始数据或设备标识交给模型。

要接入自己的设备，请在本机按[采集与实验说明](https://github.com/Jokersama2021/MyNur-DSH/blob/v0.3.2/docs/ssvep.md)单独确认。网页游戏请按[连接说明](https://github.com/Jokersama2021/MyNur-DSH/blob/main/docs/connect.md)手动选择游戏、来源和通道。核对「改一局」飞车原件时，使用固定源码里的 `connect.py`。若要停用 MCP，请关闭客户端的 `mynur` 服务并移除对应配置。作品保留在本机。

## Quick start

If the DSH skill appears but `mcp__mynur__list_templates` is missing, check that DSH uses Python 3.10+. Set the plugin’s `python` option or `MYNUR_HARNESS_PYTHON` to the absolute path of a trusted local Python executable. Leave out arguments and restart DSH.

For a first installation, extract the [stable 0.3.2 MCP ZIP](https://github.com/Jokersama2021/MyNur-DSH/releases/download/v0.3.2/MyNur-MCP-0.3.2.zip). If `create.py` and `create_ssvep.py` are already next to `server.py`, use them directly. For all three previews, missing creation scripts or support for interim projects, use the [pinned 0.3.3-rc.1 source ZIP (a036811)](https://github.com/Jokersama2021/MyNur-DSH/archive/a036811605e8a824fb35edf710cbcfd987cd541e.zip).

Extract each version into its own folder. Use the scripts in the folder you chose, even if the bundled guide links to an earlier archive.

Open a terminal next to the chosen `server.py`. Run `python -I -B -X utf8 server.py --check` with Python 3.10+. This tests temporary projects only and skips your output root and projects.

**Compare three offline examples.** Run `python server.py --help` first. Only if it lists `--report`, use `python server.py --check --report text` for a readable comparison or `python server.py --check --report json` for structured `comparisons`. The preview deliberately raises the thresholds. Expect 4/5 stars, 2/4 reader checks passing (idle and ambiguous input both correctly produce no commands) and 6/6 experiment trials rejected. The installation check should still show `OK` (`ok=true` in JSON).

To configure the client, run `python -I -B -X utf8 server.py --print-config codex` or replace `codex` with `json`. The default output root is `~/MyNur/Projects`. To use another projects folder, append `--output-root "absolute path to the parent folder"` to the configuration command. Back up the old entry, merge the displayed `mynur` entry and restart the client. Keep local paths private. Windows PowerShell 5.1 can write UTF-16LE when you redirect output with `>`. Copy the displayed entry and save the configuration in the encoding your client requires, typically UTF-8. If you already created a project, use the same root for the creation script and the client. The creation scripts honor `MYNUR_HARNESS_OUTPUT`, but `--print-config` needs an explicit `--output-root` to match a custom folder.

**After updating**, restart your MCP client or reload the DSH plugin. The pinned source `a036811` supports previews for games, SSVEP commands and marked experiments. It lacks `--report`. Builds labeled `0.3.3-rc.1` can offer different options. Check the connected tool list for `preview` on `simulate_project`, `simulate_ssvep_project` and `rehearse_experiment` separately. If a call returns `simulation_unavailable`, extract the complete package into a fresh folder, update the entry point, keep the same projects folder and reconnect.

Ask the client to call `list_templates`. Older versions may skip the output check. An absent `output_root_error` does not guarantee write access. If it appears, even alongside a list of templates, correct the output root, restart the client and check again before creating anything.

For `Projects/harbor/index.html`, set the output root to the full path of `Projects`. A downloaded workshop game or a classroom ZIP needs no output folder. Double-click the game to play or check it offline with Connect. For the classroom ZIP, extract all files and open `00-Start.html`.

**Forgot the project ID?** Open the configured `outputRoot` or `--output-root` locally. Share only the folder name and type of the project you want to open. Keep paths and directory listings private. `list_templates` shows examples and cannot find saved work.

If you get `not_found`, avoid creating another project with the same name. For `Projects/book/main.py`, set the output root to `Projects`, one level above `book`. Update the root after a move, too. Restart the client and check the original ID (`book`). Use `validate_ssvep_project` for Python projects and `validate_project` for `index.html` games. Keep each game folder’s original name.

> Validate the existing reader book and tell me where to open it. Use the same synthetic inputs to compare the saved settings with a temporary minimum score of 1. Report the four checks and commands for each. If preview is unavailable, check only the original. Leave files unchanged, skip the controller and use no device.

Only try `{"project_id":"book","scenario":"all","preview":{"min_score":1}}` if `simulate_ssvep_project` lists `preview`. It accepts `min_score` (minimum score) and `min_margin` (minimum lead over the runner-up), both greater than 0 and at most 1. Omitted settings keep their saved values. Omitting `preview` or setting it to `{}` checks only the original.

Read `assessment.passed` and `preview.assessment.passed` separately. The default reader passes all four checks. At a minimum score of 1, the preview misses the expected commands in the sequence and dropout checks. Synthetic commands do not turn real pages.

**Preview a marked experiment.** Only if `rehearse_experiment` lists `preview`, try `{"project_id":"book","markers":true,"preview":{"min_score":1}}`. Only `min_score` and `min_margin` are adjustable, both greater than 0 and at most 1. An empty `{}` skips the preview. Unmarked experiments skip training and cannot preview changes.

Both runs independently generate identical synthetic trials from the same seed. Compare `validation` and `preview.validation` across held-out runs. Check `mapping_diagnostic` separately for single-window agreement with labels. It does not test command sequences. Only the original can fit a final model in memory after passing validation. The preview always reports `fit=false`. Neither saves a model or changes the project.

For a new reader, ask for a page turner. If prompted for settings, choose `preset=reader` and omit `config` to avoid sending prefilled grid values. The server provides eight tools. Clients that support MCP prompts also offer three starter prompts. In DSH, type your request directly. LSL access is a separate, explicit local step. The [guide](https://github.com/Jokersama2021/MyNur-DSH/blob/v0.3.2/docs/english.md) covers authoring and experiments.

The creation scripts accept `--output-root ./games`. When using `MYNUR_HARNESS_OUTPUT`, the pinned source `a036811` requires an absolute local path. Older scripts may resolve relative values from the working directory. If creation fails, stop and keep any folder it created. Fix the cause, then retry with a new project ID and use it in later commands.

The stable MCP ZIP omits both creation scripts. Skip creation for existing projects. If your folder includes the scripts, create a reader with `python create_ssvep.py book --preset reader` next to `server.py`. Open the folder containing `main.py` at the printed path and run `python selftest.py`. Both this check and `python main.py --jsonl` skip the controller. Once the check passes, review any edits to `controls.py` before running `python main.py`, which executes the controller.

For a new browser game, use `python create.py harbor` in the same folder. Creation scripts print full paths. Resolve tool entries such as `harbor/index.html` from the output root. Double-click `index.html` to play. To change the title while keeping the original, choose one of these options.

- **Keep the exact threshold.** Validate the project and create a copy with a new ID, keeping the template and other settings.
- **Save a standalone HTML file.** Open `MyNur-Lab-*.html` from the candidate Connect ZIP or `Lab.html` from the candidate classroom kit. Click 打开作品 and select the project’s `index.html`. In narrow windows the buttons read 打开 (Open) and 下载 (Download). If prompted, review the rounded threshold before accepting. Edit the title and click 下载作品. The 0.3.2 editor only reopens editor exports.

**Only have a workshop HTML download?** Keep it and check it with Connect’s `--inspect`. Looking up the filename or reported ID may select another project. If `python connect.py --help` lists `--show-settings`, run `python connect.py --inspect "your-game.html" --show-settings` to see the template and palette. On older versions without this option, use 打开作品 (重新编辑 in 0.3.2) in the workshop to confirm 极光 (`aurora`) or 晚霞 (`sunset`). Stop if verification fails or any setting is unclear.

To continue in DSH or MCP, confirm the local output root, a new ID and the settings before asking the assistant to make a copy with `create_project`. Specify `template_id` (`lighthouse` or `racer`) and the original `config` fields `title`, `palette`, `threshold` and `goal` (use `0.83` and `6` for 83% and six stars). If the report shows the original `threshold`, copy it directly to preserve its precision. If the ID is taken, stop and confirm a different one. Check every setting with `validate_project` on the new ID.

The example below uses a default lighthouse game named `harbor`. To retest a saved game, replace every `harbor` with its ID and skip creation.

> Validate the game harbor, then compare mixed, steady, poor quality and dropout simulations. Report stars and the first winning second for each, or say the goal was missed.

Check the `scenario` enum for `simulate_project` in `tools/list`. If it includes `all`, send `{"project_id":"harbor","scenario":"all"}`. Each entry under `results` (`mixed`, `steady`, `poor_quality`, `dropout`) gives `stars`, `completed` and `completed_at` (`null` if unfinished). The summary omits `frames`. If `all` is absent, as in 0.3.2 and earlier candidates, request each scenario separately. A single run returns 36 frames and defaults to `mixed`.

**Preview without saving.** If `simulate_project` offers `preview`, use the same ID you just validated in `{"project_id":"harbor","scenario":"mixed","preview":{"threshold":0.84}}`. In the mixed simulation, the default lighthouse earns its fifth star at 22 seconds with the saved 60% threshold and at 26 seconds in the 84% preview. For your own game, use the returned results. Change `threshold` or `goal` temporarily. Omitted settings stay unchanged. Top-level results describe the original. For one scenario, `preview` gives `threshold`, `goal`, `stars`, `completed` and `completed_at`. For all four, read `preview.results`. No files change. Hosts without this parameter cannot preview changes.

**Save the preview as a new game.** Choose an unused ID and replace `harbor2` below.

> Save the game preview as harbor2. Use the validated original’s `template_id` and full `config`. Replace only the threshold and goal with the exact values from `preview.threshold` and `preview.goal`. Validate the new copy and tell me its entry and settings. Keep the original.

Passing only the threshold and goal can lose the original title and palette. Omitting `template_id` for a racer creates a lighthouse game.

### Check an existing project

Stable 0.3.2 can check new grid and reader projects created by a036811. If you see `core_changed`, keep the original intact and follow the setup above using the pinned source. Confirm the client now uses the `server.py` from [a036811](https://github.com/Jokersama2021/MyNur-DSH/archive/a036811605e8a824fb35edf710cbcfd987cd541e.zip). For `Projects/book/config.json`, the output root is `Projects`. Replace `book` with your project ID.

> Call only MyNur's `validate_ssvep_project` with `{"project_id":"book"}`. Return valid, template_version, controller and any notice or error code. Leave the project untouched.

If validation fails, check the root and file differences before proceeding. A successful check covers the core and configuration only. It does not execute custom controls.

If the result includes both `valid=true` and `template_version=0.3.2-preview`, keep using the pinned version or make a copy for stable 0.3.2.

To make a copy, open a terminal next to `create_ssvep.py`. Follow the [PowerShell or shell examples above](#兼容旧项目). Set the root to your projects folder and run one command. Choose `reader` for the bundled page turner or `grid` for the board. For `controller=custom`, use `grid` with the original `--config` even for two targets. Otherwise the reader preset can fill in missing commands with `previous/next`. Check the frequencies and command order before bringing over your reviewed controls. The copy uses your configuration and the supplied controller. Review custom `controls.py` separately. Run `python selftest.py` inside the copy. Restore the stable client entry, restart the client and check `book_copy` or `compass_copy` with the same request.
