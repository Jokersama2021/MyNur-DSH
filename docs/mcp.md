# 在现有 AI 客户端里用 MyNur

[正式版 MCP 0.3.2](https://github.com/Jokersama2021/MyNur-DSH/releases/download/v0.3.2/MyNur-MCP-0.3.2.zip) · [核对过渡版作品](#兼容旧项目) · [English](#quick-start)

已经在 DeepSeek Harness 里装了 MyNur 插件就能使用全部八个工具。若要在 Codex 或其他支持本地 stdio 的客户端使用，请按下面的步骤接入。同一个客户端只需选一个入口。

## 1. 确认能运行

首次使用可选正式版。若 `server.py` 旁已有 `create.py` 和 `create_ssvep.py`，直接使用随包脚本即可。缺少脚本又需要创建副本，或正式版无法核对过渡版作品时，下载 [0.3.3-rc.1 固定源码 ZIP（c0cdede）](https://github.com/Jokersama2021/MyNur-DSH/archive/c0cdede4b522ad5708e8269b96d140665d43331d.zip)。

各版本分开解压，保留旧版文件。在所选版本的 `server.py` 所在目录打开终端，用 Python 3.10 或更高版本运行。无需再按包内旧链接下载源码。

```sh
python -I -B -X utf8 server.py --check
```

在 macOS 或 Linux 上可把 `python` 换成 `python3`。Windows 装了启动器时可用 `py -3`。看到 `OK · 8 tools · 3 prompts`，说明安装自检通过。`--check` 只测试临时样例，不会核对你的作品，也不需要客户端或设备。

**先离线做个作品也可以。** 正式版 MCP ZIP 不含创建脚本，可用[完整示例](https://github.com/Jokersama2021/MyNur-DSH/releases/download/v0.3.2/MyNur-SSVEP-0.3.2.zip)或继续第 2 步。若目录中已有创建脚本，在 `server.py` 旁选一条命令运行。`starter` 里只有模板。

```sh
python create_ssvep.py book --preset reader
python create.py harbor --template lighthouse
```

第一条生成翻页器。进入输出的 `main.py` 所在目录，运行 `python selftest.py`，通过后运行 `python main.py`。第二条生成灯塔游戏，双击输出的 `index.html`。重做时换个项目名，旧文件会保留。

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

生成器只把配置打印到终端，不改任何文件。配置含本机绝对路径，请勿公开粘贴。默认作品根目录是用户主目录中的 `MyNur/Projects`。如果作品放在别处，在 `--print-config` 命令末尾加 `--output-root "作品所在父目录的绝对路径"`。移动了解压目录或换了解释器，请重新生成配置。

如果第 1 步已经创建作品，客户端和创建脚本要用同一个根目录。比如 `Projects/book/main.py` 的根目录是 `Projects`，`project_id` 只填 `book`。创建脚本会读取 `MYNUR_HARNESS_OUTPUT`，`--print-config` 不读取它。用过这个变量时，请在打印配置时用 `--output-root` 明确指定同一目录。

**已有作品找不到时，先核对再新建。** 移动作品根目录后，更新客户端配置并重启，再用原短名核对。`index.html` 用 `validate_project`，`main.py` 和 `config.json` 用 `validate_ssvep_project`。网页作品的文件夹若改过名，请恢复原短名。同名目录即使为空也不会被覆盖。

## 3. 说一句，试一次

> 做个能前后翻页的小程序。先用模拟信号试一遍，断流时别翻页，并告诉我在哪里打开。

在 DSH 中直接用自然语言提问即可。支持 MCP 提示的客户端还可以直接选用以下例子。选中提示只会取回文字，待你发送请求后，客户端才可能调用创建工具。

| 提示 | 能看到什么 |
| --- | --- |
| `mynur_reader` | 默认为 10 Hz 上一页、12 Hz 下一页。当前配置经过正常、空闲、断流、双目标四项检查 |
| `mynur_game` | 做一款能直接在浏览器里玩的灯塔游戏，比较综合演示（`mixed`）和中途断流（`dropout`）的进度 |
| `mynur_experiment` | 用合成数据对照有无标记，查看按轮验证和离线拟合条件 |

进入 AI 返回的相对目录。网页作品双击 `index.html`。Python 作品先运行 `python selftest.py`，想逐帧查看合成判定可用 `python main.py --jsonl`。两者都跳过控制端。

`python main.py` 会执行控制端。自检通过后，若改过 `controls.py`，先在本机审阅，再决定是否运行。改参数用 `config.json`，换动作用 `controls.py`。

## 兼容旧项目

正式版 0.3.2 能核对下面这份源码新建的棋盘和翻页器。若旧作报 `core_changed`，先保留原件。

1. 用[固定源码 ZIP（c0cdede）](https://github.com/Jokersama2021/MyNur-DSH/archive/c0cdede4b522ad5708e8269b96d140665d43331d.zip)里的 `server.py` 按[第 2 步](#2-选择一个客户端)生成配置。备份原来的 `mynur` 条目，更新该条目后重启客户端。确认它指向新解压的脚本。若作品为 `Projects/book/config.json`，根目录选 `Projects`，短名填 `book`。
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
- `rehearse_experiment` 在内存中演练实验，无标记时不训练。合成的结果仅用于检查流程。

服务通过标准输入输出与客户端通信，不监听网络端口。客户端启动服务后，等待请求时没有欢迎文字属于正常现象。MyNur 工具不读生理记录、不执行作品脚本、不连接设备。AI 客户端本身可能把对话、工具参数和返回值发往模型服务，请用不含个人资料的项目短名、标题和命令。不要把原始数据或设备标识交给模型。

要接入自己的设备，请在本机按[采集与实验说明](https://github.com/Jokersama2021/MyNur-DSH/blob/v0.3.2/docs/ssvep.md)单独确认。网页游戏请按[连接说明](https://github.com/Jokersama2021/MyNur-DSH/blob/main/docs/connect.md)手动选择游戏、来源和通道。核对「改一局」飞车原件时，使用固定源码里的 `connect.py`。若要停用 MCP，请关闭客户端的 `mynur` 服务并移除对应配置。作品保留在本机。

## Quick start

For a first installation, extract the [stable 0.3.2 MCP ZIP](https://github.com/Jokersama2021/MyNur-DSH/releases/download/v0.3.2/MyNur-MCP-0.3.2.zip). If `create.py` and `create_ssvep.py` are already next to `server.py`, use them directly. If your ZIP lacks the scripts you need or 0.3.2 cannot validate an interim project, use the [pinned 0.3.3-rc.1 source ZIP (c0cdede)](https://github.com/Jokersama2021/MyNur-DSH/archive/c0cdede4b522ad5708e8269b96d140665d43331d.zip).

Extract each version into its own folder. Use the scripts in the folder you chose, even if the bundled guide links to an earlier archive.

Open a terminal next to the chosen `server.py`. Run `python -I -B -X utf8 server.py --check` with Python 3.10+. This checks temporary samples only. Run the same command with `--print-config codex` or `--print-config json` in place of `--check`. To use another projects folder, append `--output-root "absolute path to the parent folder"` to the configuration command. Back up the old entry, merge the displayed `mynur` entry and restart the client. Keep local paths private. If you already created a project, use the same root for the creation script and the client. The creation scripts honor `MYNUR_HARNESS_OUTPUT`, but `--print-config` needs an explicit `--output-root` to match a custom folder.

If a project goes missing after a move, update the root in the client, restart it and check the existing project before creating another. For `Projects/book/main.py`, use `Projects` as the root and `book` as the ID. Use `validate_ssvep_project` for Python projects and `validate_project` for `index.html` games. Keep each game folder’s original name.

Ask for a page turner and a synthetic check of idle, competing signals and connection loss. If prompted for settings, choose `preset=reader` and omit `config` to avoid sending prefilled grid values. The server provides eight tools. Clients that support MCP prompts also offer three starter prompts. In DSH, type your request directly. LSL access is a separate, explicit local step. The [guide](https://github.com/Jokersama2021/MyNur-DSH/blob/v0.3.2/docs/english.md) covers authoring and experiments.

The stable MCP ZIP omits both creation scripts. In a folder containing both creation scripts and `server.py`, run `python create_ssvep.py book --preset reader`. Open the folder containing the printed `main.py` path and run `python selftest.py`. Both this check and `python main.py --jsonl` skip the controller. Once the check passes, review any edits to `controls.py` before running `python main.py`, which executes the controller.

For a browser game, run `python create.py harbor` next to `server.py` and open the resulting `index.html`.

### Check an existing project

Stable 0.3.2 can check new grid and reader projects created by c0cdede. If you see `core_changed`, keep the original intact and follow the setup above using the pinned source. Confirm the client now uses the `server.py` from [c0cdede](https://github.com/Jokersama2021/MyNur-DSH/archive/c0cdede4b522ad5708e8269b96d140665d43331d.zip). For `Projects/book/config.json`, the output root is `Projects`. Replace `book` with your project ID.

> Call only MyNur's `validate_ssvep_project` with `{"project_id":"book"}`. Return valid, template_version, controller and any notice or error code. Leave the project untouched.

If validation fails, check the root and file differences before proceeding. A successful check covers the core and configuration only. It does not execute custom controls.

If the result includes both `valid=true` and `template_version=0.3.2-preview`, keep using the pinned version or make a copy for stable 0.3.2.

To make a copy, open a terminal next to `create_ssvep.py`. Follow the [PowerShell or shell examples above](#兼容旧项目). Set the root to your projects folder and run one command. Choose `reader` for the bundled page turner or `grid` for the board. For `controller=custom`, use `grid` with the original `--config` even for two targets. Otherwise the reader preset can fill in missing commands with `previous/next`. Check the frequencies and command order before bringing over your reviewed controls. The copy uses your configuration and the supplied controller. Review custom `controls.py` separately. Run `python selftest.py` inside the copy. Restore the stable client entry, restart the client and check `book_copy` or `compass_copy` with the same request.
