# 在现有 AI 客户端里用 MyNur

[下载独立 MCP 包](https://github.com/Jokersama2021/MyNur-DSH/releases/download/v0.3.2/MyNur-MCP-0.3.2.zip) · [English](#quick-start) · [示例与源码](https://github.com/Jokersama2021/MyNur-DSH)

已经在 DeepSeek Harness 里装了 MyNur 插件就能使用全部八个工具。若要在 Codex 或其他支持本地 stdio 的客户端使用，请按下面的步骤接入。同一个客户端只需选一个入口。

## 1. 确认能运行

把 ZIP 解压到一个新的、打算保留的本机目录。在包含 `server.py` 的目录打开终端。请使用 Python 3.10 或更高版本。离线试跑只需 Python 标准库。

```sh
python -I -B -X utf8 server.py --check
```

在 macOS 或 Linux 上可以把 `python` 换成 `python3`。Windows 装了启动器时可用 `py -3`。看到 `OK · 8 tools · 3 prompts`，说明四种模板和合成输入可用。这一步只创建临时作品，还没有连接 AI 客户端或设备。

**先离线做个作品也可以。** `starter` 存放模板。若解压后在 `server.py` 旁能看到 `create_ssvep.py`，从这一层选一条运行。原版 0.3.2 MCP 下载包没有这两个创建脚本，可以直接用[完整示例](https://github.com/Jokersama2021/MyNur-DSH/releases/download/v0.3.2/MyNur-SSVEP-0.3.2.zip)或继续第 2 步。

```sh
python create_ssvep.py book --preset reader
python create.py harbor --template lighthouse
```

第一条生成翻页器。进入输出的 `main.py` 所在目录，运行 `python selftest.py`，通过后运行 `python main.py`。第二条生成灯塔游戏，双击输出的 `index.html`。重做时换个项目名，旧文件会保留。

### 兼容旧项目

本版新建的棋盘和翻页器也能用正式版 0.3.2 核对。旧版报 `core_changed` 时，请保留原目录，用本版 MCP 再核对一次。若仍然未通过，请排查文件差异，避免混用脚本。

如果核对通过并提示「过渡版项目」，可以继续用本版打开它。要给正式版 0.3.2 使用，请在含 `create_ssvep.py` 的目录打开 PowerShell，按实际路径和项目名修改下列命令。先设置作品根目录，再选翻页器或棋盘这一行。没有 `py` 启动器时，将 `py -3` 换成 `python`。

```powershell
$root = "$HOME\MyNur\Projects"
py -3 .\create_ssvep.py book_copy --preset reader --config "$root\book\config.json" --output-root "$root"
py -3 .\create_ssvep.py compass_copy --preset grid --config "$root\compass\config.json" --output-root "$root"
```

副本使用原配置和随包提供的控制端。自定义的 `controls.py` 留在原目录，请先审阅再单独迁移。在新副本中运行 `py -3 selftest.py` 检查合成结果。macOS 和 Linux 可以用下面的命令创建翻页器副本。

```sh
root="$HOME/MyNur/Projects"
python3 create_ssvep.py book_copy --preset reader --config "$root/book/config.json" --output-root "$root"
```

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

生成器只把配置打印到终端，不改任何文件。配置含本机绝对路径，请勿公开粘贴。默认作品目录是用户主目录中的 `MyNur/Projects`。可在上述命令末尾加 `--output-root "作品目录的绝对路径"`。选一个独立的普通目录。移动了解压目录或换了解释器，请重新生成配置。

## 3. 说一句，试一次

> 做个能前后翻页的小程序。先用模拟信号试一遍，断流时别翻页，并告诉我在哪里打开。

支持 MCP 提示的客户端还可以直接选用以下例子。选中提示只会取回文字，待你发送请求后，客户端才可能调用创建工具。

| 提示 | 能看到什么 |
| --- | --- |
| `mynur_reader` | 默认为 10 Hz 上一页、12 Hz 下一页。当前配置经过正常、空闲、断流、双目标四项检查 |
| `mynur_game` | 做一款能直接在浏览器里玩的灯塔游戏，比较综合演示（`mixed`）和中途断流（`dropout`）的进度 |
| `mynur_experiment` | 用合成数据对照有无标记，查看按轮验证和离线拟合条件 |

进入 AI 返回的相对目录。网页作品双击 `index.html`。Python 作品先运行 `python selftest.py`，再运行 `python main.py`。自己改过控制端时，先审阅 `controls.py`。自检只测试判定逻辑。需要更改参数时只改 `config.json`，换动作时改 `controls.py`。保留旧作，另起短名即可重做。

## 工具的分工

- `list_templates` 列出预设和合成场景。
- `create_project`、`validate_project`、`simulate_project` 创建、核对和演练网页游戏。
- `create_ssvep_project`、`validate_ssvep_project`、`simulate_ssvep_project` 创建和检查 Python 控制项目。`scenario=all` 时要看 `assessment.passed` 和每个场景的 `issues`，不能用调用成功代替自检通过。
- `rehearse_experiment` 在内存中演练实验，无标记时不训练。合成的结果仅用于检查流程。

服务通过标准输入输出与客户端通信，不监听网络端口。客户端启动服务后，等待请求时没有欢迎文字属于正常现象。MyNur 工具不读生理记录、不执行作品脚本、不连接设备。AI 客户端本身可能把对话、工具参数和返回值发往模型服务，请用不含个人资料的项目短名、标题和命令。不要把原始数据或设备标识交给模型。

要接入自己的设备，请在本机按[采集与实验说明](https://github.com/Jokersama2021/MyNur-DSH/blob/v0.3.2/docs/ssvep.md)单独确认。需要网页游戏实时接入时，另行下载 [MyNur Connect](https://github.com/Jokersama2021/MyNur-DSH/releases/download/v0.3.2/MyNur-Connect-0.3.2.zip)，按[连接说明](https://github.com/Jokersama2021/MyNur-DSH/blob/v0.3.2/docs/connect.md)手动选择游戏、来源和通道。若要停用 MCP，请关闭客户端的 `mynur` 服务并移除对应配置。作品保留在本机。

## Quick start

Stable 0.3.2 can check new grid and reader projects created by this build. If it returns `core_changed`, keep the project intact and validate it with this build. Only if it passes and identifies the interim template, create a separate copy for stable 0.3.2 using the original `config.json` and matching preset. The copy uses the supplied controller. Review custom `controls.py` changes before migrating them.

Extract the [standalone ZIP](https://github.com/Jokersama2021/MyNur-DSH/releases/download/v0.3.2/MyNur-MCP-0.3.2.zip) and open a terminal next to `server.py`. Run `python -I -B -X utf8 server.py --check` with Python 3.10+. Run the same command with `--print-config codex` or `--print-config json` in place of `--check`. Merge the displayed server entry into the corresponding client configuration and restart the client. Neither command changes client settings. Keep the absolute paths private.

Ask for a page turner and a synthetic check of idle, competing signals and connection loss. Expect eight tools and three starter prompts. LSL access is a separate, explicit local step. The [guide](https://github.com/Jokersama2021/MyNur-DSH/blob/v0.3.2/docs/english.md) covers authoring and experiments.

The `starter` directory contains source templates. In builds with local creators next to `server.py`, run `python create_ssvep.py book --preset reader` and open the printed project folder. It contains `config.json` and `ssvep/`. Run `python selftest.py` there, followed by `python main.py`. For a browser game, run `python create.py harbor` next to `server.py` and open the resulting `index.html`.
