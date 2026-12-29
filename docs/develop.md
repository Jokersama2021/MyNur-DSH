# 从一局游戏到自己的程序

所有示例都在仓库根目录运行。Python 3.10+ 即可生成、校验和模拟。命令行、可选实时接收器和 DSH 宿主是三个不同入口，安装组合包不会自动启用实时接收。

## 调整第一局

```sh
python create.py dawn --template lighthouse --title 破晓 --palette sunset --threshold 0.6 --goal 5 --output-root ./games
```

打开 `games/dawn/index.html`。切换场景会从头开始。灯塔先比较「稳定信号」与「中途断流」。赛车对应「模拟 · 稳定信号」与「模拟 · 信号中断」。默认规则下，前四秒不显示分数，第五秒首次计分。在第 8、9 秒断流的场景中，下一次可计分的窗口最早在第 14 秒形成。

| 参数 | 支持的值 |
| --- | --- |
| `project_id` | 首字符为小写英文，之后可用小写英文、数字、`_` 和 `-`。最多 40 个字符，避开 Windows 设备名 |
| `template_id` | `lighthouse` 或 `racer` |
| `config.title` | 1–32 个字符，至少包含一个可见字符，不能含控制字符或格式控制符 |
| `config.threshold` | 0 到 1，默认 0.6。分数等于阈值也计分 |
| `config.goal` | 1 到 20 的整数，默认 5 |
| `config.palette` | `aurora` 或 `sunset` |

36 秒的合成输入有四种。`mixed` 包含质量异常和断流，`steady` 没有中断，`poor_quality` 和 `dropout` 分别单独演示这两种异常。默认配置依次在第 22、9、17、17 秒集满五颗星。模拟器返回完整 36 帧，计分在首次完成时停止。高阈值可能令目标无法达成。

### 用 Python 生成并试跑

```python
from pathlib import Path
from projects import run_tool, ToolError

root = Path.home() / "MyNur" / "Projects"
project = {"project_id": "evening"}
try:
    run_tool(root, "create_project", {
        **project, "template_id": "racer",
        "config": {"title": "晚风赛道", "threshold": 0.6, "goal": 5}
    })
except ToolError as error:
    if error.code != "already_exists":
        raise
    print("保留同名作品，下面验证并模拟已有内容")

print(run_tool(root, "validate_project", project)["valid"])
for scene in ("steady", "mixed", "poor_quality", "dropout"):
    result = run_tool(root, "simulate_project", {**project, "scenario": scene})
    print(scene, result["stars"], result["completed_at"])
```

`create_project` 只在选定根目录下新建作品，禁止覆盖。`validate_project` 和 `simulate_project` 比较已安装的模板、作品参数与预设帧，不运行外来脚本。手动编辑过或跨模板版本的 HTML 仍可独立打开，但严格校验可能失败。要自定义玩法，请在自己的仓库内改 `templates/` 的 HTML，保留唯一的 `__MYNUR_DATA__` 占位符，用新名字生成作品。调整计分规则时，同步修改 `signals.py` 的 `simulate` 和模板，并比较两条路径的结果。

## 让信号控制自己的界面

```python
from signals import timeline
from examples.signal_control import run_control

def draw(level):
    print("亮度", round(level * 100))

def clear():
    print("灯灭")

run_control(timeline("mixed"), draw, clear, turn_on=0.80, turn_off=0.65)
```

`draw` 只接收 0 到 1 的数字。可把函数体换成游戏里的光照、动画或音量显示。达到开启阈值才点亮，回落到关闭阈值才关闭，中间区间延续当前开关状态。`clear` 可被连续调用，应当能重复执行。漏帧、异常和退出都会触发复位。这个例子不控制实际设备。

按帧开发时，消费的数据只有四个字段。

```json
{"tick":5,"state":"ready","valid":5,"score":0.822}
```

- `tick` 从 1 开始。`valid` 是有效秒数，最多 5。
- `warming`、`poor_quality`、`dropout` 的 `score` 为 `null`。只有 `ready` 时拿分数驱动控件。不要沿用中断前的值或把空值当成零。
- 这是 `mixed` 的一帧合成示例，真实接入不保证相同数值。模拟的 36 秒会快速迭代；做动画时由渲染循环按每秒一帧播放。
- 自己已有采样数组时，为每个输入流建一个转换器并跨批次复用。每批约一秒，单通道，单位 µV，样点时间与 `now` 用同一秒制时钟。出现间隙时继续报告空批次。每批重建会让五秒窗口一直处于预热。

```python
from mynur_signal import SignalConverter

def levels(rate_hz, batches):
    converter = SignalConverter(rate_hz)
    for samples_uv, timestamps, now in batches:
        yield converter.update(samples_uv, timestamps, now=now)
```

要区分多个目标和命令，请改用 [SSVEP 模板](ssvep.md)。这一节的单通道电平示例只测振幅。

## 接入 Studio

希望按界面选择时，先看[独立游戏连接包](connect.md)。在单独解压的 Connect 包或完整源码中，进入含 `connect.py` 的目录。运行 `python connect.py --inspect "我的游戏.html"` 可以离线核对工坊下载的游戏，改过文件名也可以。连接时，程序核对模板和参数后重新渲染，不会执行输入文件自带的程序。下方命令适合直接在源码目录操作。

1. 用 [MyNur Studio](https://mynur.tech/download/) 选择模拟设备开始采集，先在可信网络里手动开启 LSL 转发。仅勾选要分享的 EEG 通道。使用真实设备时，请先取得被采集人的授权。
2. 在独立的 Python 环境安装可选依赖。需要可加载的 liblsl，部分系统需单独安装匹配架构的 [liblsl](https://github.com/sccn/liblsl/releases)，可设置 `PYLSL_LIB` 为本机库的完整文件路径。
3. 在本机运行以下命令，使用列出的 `source_id` 和 `channels`。把 `SOURCE_ID` 和 `CH1` 换成本机的值，保留引号。参数中的空格可能被拆开，错误信息也可能带有部分标识。分享诊断前请先移除设备标识和本机路径。

```sh
python -m pip install -r requirements-live.txt
python mynur_signal.py --list
python mynur_signal.py --source-id "SOURCE_ID" --channel "CH1"
```

最后一条命令每秒打印一帧 JSON。用 Ctrl+C 结束，再按需运行游戏或自己的程序。

```sh
python create.py harbor_live --threshold 0.4 --output-root ./games
python play_live.py ./games/harbor_live --source-id "SOURCE_ID" --channel "CH1"
# 如果已有工坊导出的 HTML，也可以直接指定它
python play_live.py "我的游戏.html" --source-id "SOURCE_ID" --channel "CH1"
```

请先在发送端确认来源 ID 各不相同。开始接收前会再次查找指定 ID，在 1 秒发现期内有多个同 ID 的来源响应时会停止。未响应的设备可能无法被发现。

启动器校验作品后，仅在本机回环地址提供游戏页面。按开始键才订阅信号，暂停后再继续会重新预热。停止接收后在终端按 Ctrl+C 退出，并在 Studio 中关闭共享。**回环仅适用于游戏网页，LSL 转发本身可能对局域网可见。** 启动器不把实时帧传给 DSH。直接双击同一个 HTML 仍为离线模式。

自己的程序可复用上面的 `draw` 和 `clear`，把模拟序列换成实时迭代器。

```python
from contextlib import closing
from mynur_signal import frames

with closing(frames("SOURCE_ID", "CH1")) as stream:
    run_control(stream, draw, clear, turn_on=0.5, turn_off=0.35)
```

请保持回调简短，耗时操作放到工作队列。支持用 `threading.Event` 作为 `frames` 的 `stop` 参数。连接中断或循环结束时释放资源，再次连接须重新选择来源。通道按标签查找，拒绝重复的来源 ID，忽略重复标签、IMU、触发列以及非微伏通道。旧版通用流名仅作兼容，请自行核对来源。

### 分数含义

实时算法按秒去均值并计算 RMS。连续五个通过质量检查的一秒段取 RMS 均值，除以 50 µV 后截到 1。平线、过大振幅或尖峰会重置；过期、不连续、样点不足的窗口同样失效。游戏只有在有效分数达到阈值时才加星。阈值 0.4 是演示参数。振幅易受动作与环境干扰，不能反推出心理状态。

## 宿主安装与排错

- 已有 DSH 时，在插件所在的配置中安装。`dsh --profile web --dump-config` 的本地输出应包含 `mynur-games`。重启同一配置再查看工具。不要公开完整配置。
- 源码、配置和管道输出统一使用 UTF-8。调用方用 `subprocess.run` 捕获重定向输出时，请指定 `encoding="utf-8"`。
- 默认启动 `python3`，Windows 优先使用 `py -3`，找不到启动器时尝试 `python.exe`。可在开启 DSH 前设置 `MYNUR_HARNESS_PYTHON` 为解释器文件的绝对路径（例如指向 `python.exe`，不要填目录或 `py -3`），`MYNUR_HARNESS_OUTPUT` 为独立本地输出目录的绝对路径。宿主配置 `python` 与 `outputRoot` 优先。不用这两项时请省略，显式填写空值会报错。`list_templates` 如返回 `output_root_error`，先核对目录并重启对应的宿主配置。`server.py --check` 只检查隔离临时目录。
- 输出目录不接受软链接、Windows 重解析点或 UNC 路径。Windows 保留设备名、末尾句点或空格请换名。
- 看不到输入时，先确认 Studio 开启了正确的通道，接收环境能加载 liblsl，再用 `--list` 核对源。多个同名流请检查唯一 ID。真实输入中断时不会自动换成模拟输入。

## 验证改动

在隔离的测试环境中用合成样例验收，不复用个人配置、作品或设备。以下命令从源码根目录运行，Windows 可将 `python` 换成 `py -3`，macOS 和 Linux 可换成 `python3`。

```sh
python -I -B -X utf8 -m unittest discover -s tests
node --test tests/harness-paths.mjs
npm pack --ignore-scripts
python -IBS tools/build_examples.py ./dist/examples
python -IBS tools/build_connect.py ./dist
python -IBS tools/build_mcp.py ./dist
```

`build_examples.py` 生成 Games 和 SSVEP，要求 `./dist/examples` 尚不存在。加上 Connect、MCP 和下文的 Classroom、Students、Remix，共 7 个 ZIP。请选择支持不覆盖同名文件的本地文件系统，macOS 和 Linux 还需支持硬链接。目录或文件重名、空间不足时，保留已有文件，解决问题后将整批输出改到新目录再构建，不要分发未完成的一批。

分别解压 Connect 和 MCP，在各自目录运行 `python -IBS connect.py --check` 和 `python -IBS server.py --check`。另可在带 Tk 的隔离图形桌面从源码根目录运行 `python -IBS tests/check_picker.py`。它会打开真实选择器窗口，常规单元测试不会运行这一项。

Connect 自检会核对整个 `live.js`。修改接收器后，请先审阅变更，再以 LF 换行计算 SHA-256，同步更新 `play_live.py` 中的 `_BRIDGE_SHA256`。混用不同版本或脚本不完整时，连接器会在查找来源前停止。

### 离线合集

要一次带走全部七份 ZIP，在含构建脚本的源码根目录运行 `python -IBS tools/build_offline.py ./dist`。只需 Python 3.10+，无需 npm。完整解压 `MyNur-Offline-<version>.zip`，打开 `从这里开始.html`。课堂、工坊和回放三页可直接打开。按需解压课堂、学生、改作、成品游戏、SSVEP、Connect 或 MCP 包。校验清单见 `SHA256SUMS.txt`。合集不含 DSH 插件，0.3.2 未提供合集。

在首页试试三档门槛。「把 83% 和 6 星带到工坊」会同时设置灯塔和飞车，门槛随你选的档位变化。普通「作品工坊」入口仍从 60%、5 星开始。课堂练习只带入 5 星。工坊内点「恢复默认」可回到 60%、5 星，继续改动前能点「撤销」。

从首页进入工坊或回放，浏览器能核实来路时会显示「返回首页」，窄屏可能只有左箭头。没有按钮时可用浏览器后退。首页用当前标签页的历史记录保留试算档位和展开的说明，浏览器禁用该功能时可能要重新选择。

若 `harbor6` 已被占用，请在首页「开发工具」的「示例短名」中换一个名字，例如 `harbor7`。这只更新第 2、3 步的命令、路径和请求，不查重，也不创建或重命名文件。第 2 步创建成功后，按页面显示的路径打开 `index.html`。

用 Connect 核对已有作品时，若项目文件夹名以 `(2)` 结尾，请直接选里面的 `index.html`。合集示例中的 `--show-settings` 适用于候选版 0.3.3-rc.1，正式版 0.3.2 请去掉该参数，保留 `--inspect`。

### 给班级分发

在源码目录中运行这两条命令，只需 Python 3.10 或更新版本。

```sh
python -IBS tools/build_classroom.py ./dist/class
python -IBS tools/build_classroom.py --students ./dist/class
```

教师保留 `MyNur-Classroom-*.zip`，把 `MyNur-Students-*.zip` 发给学生。学生包省去教师讲义，三个互动页面和教师包一致。完整解压后，用浏览器打开 `00-Start.html`。两份压缩包都可离线使用，构建时遇到同名文件会停止。

用当前源码构建后，可先花一分钟试试这三个页面。「回到第 26 秒」、撤销重置和回放关键步是新版操作。

1. 打开 `00-Start.html`，点柱子或在图上拖动，再点「回到第 26 秒」。查看分数不改星数。按一次减号，门槛从 85% 降到 84%，第 26 秒刚好拿到第五颗星。
2. 点「用 84% 打开作品工坊」，再点「恢复默认」。在继续修改前点「撤销」，检查门槛是否回到 84%。设置变化会重新开局。把目标调到 6 星，点「对照四种信号」。84% 时，综合演示最多 5 星，稳定信号在第 24 秒集齐 6 星。点「原来」和「现在」可比较两套规则，只看对照不会改动草稿。
3. 打开 `Replay.html`，选「翻页器」和「中途断流」。依次跳到第 5、7、14 步，观察页码。点「对比得分线 1」，对照原设置已发的两条指令和试算的零条。可以跳到首次不同的一步。画面和指令顺序仍按原设置显示。屏幕太小无法同时显示对比和暂停按钮时，展开对比会暂停播放。

从源码根目录运行 `node tests/replay-player.mjs "/path/to/classroom/Replay.html"`，将参数换成解压后的回放文件，即可离线核对回放状态和播放提示。

课堂回放先用完整精度做出判定，再把合成得分保留到小数点后 10 位，按这些分数计算展示用的分差。这样可以消除不同平台数学库带来的末位差异。需要和示例的 `main.py --jsonl` 逐帧核对时，省略 `--portable`，保留原始分数。

单独生成工坊、课堂回放和完整精度的合成数据时，可以直接写入新目录。Windows PowerShell 5.1 的 `>` 会转换文本编码，用 `--output-dir` 可以保留原始 UTF-8 字节。

```sh
python -IBS tools/build_lab.py --output-dir ./dist/pages
python -IBS tools/replay_frames.py --html --portable --output-dir ./dist/pages
python -IBS tools/replay_frames.py --output-dir ./dist/pages
```

这三条命令依次生成 `Lab.html`、`Replay.html` 和 `replay.json`。旧版 PowerShell 可能把屏幕上打印的中文路径显示为乱码，文件仍按指定路径保存。已有同名文件时会停止。省略 `--output-dir` 时，程序将内容写入标准输出。若使用早期源码，没有这个选项，可以直接从课堂包取出两个网页。

开发者可选做浏览器回归。测试机需已装 Chrome，Node.js 能加载 `playwright-core`。前四条命令用含 `从这里开始.html` 的合集目录，其余用课堂包目录或对应文件。第二个参数是浏览器程序路径。

```sh
node tests/check-start.mjs "/path/to/offline" "/path/to/chrome"
node tests/check-copy.mjs "/path/to/offline" "/path/to/chrome"
node tests/check-start-history.mjs "/path/to/offline" "/path/to/chrome"
node tests/check-start-handoff.mjs "/path/to/offline" "/path/to/chrome"
node tests/check_workshop.mjs "/path/to/classroom" "/path/to/chrome"
node tests/check-signals.mjs "/path/to/classroom" "/path/to/chrome"
node tests/check-download-history.mjs "/path/to/classroom" "/path/to/chrome"
node tests/check-lesson-display.mjs "/path/to/classroom" "/path/to/chrome"
node tests/check-workshop-touch.mjs "/path/to/classroom" "/path/to/chrome"
node tests/check-range-touch.mjs "/path/to/classroom" "/path/to/chrome"
node tests/check-workshop-pointer.mjs "/path/to/classroom" "/path/to/chrome"
node tests/check-button-repeat.mjs "/path/to/classroom" "/path/to/chrome"
node tests/check-lesson-touch.mjs "/path/to/classroom" "/path/to/chrome"
node tests/check-lesson-review.mjs "/path/to/classroom" "/path/to/chrome"
node tests/check-lesson-return.mjs "/path/to/classroom" "/path/to/chrome"
node tests/replay-player.mjs "/path/to/classroom/Replay.html" "/path/to/chrome"
node tests/check-replay-pause.mjs "/path/to/classroom/Replay.html" "/path/to/chrome"
```

### 用网页工坊改一份项目

在源码目录运行 `python -IBS tools/build_classroom.py --remix ./dist/class` 可以单独生成「改一局」体验包。完整解压 `MyNur-Remix-*.zip`，打开「先读我.txt」。两人一组，先试玩潮汐灯塔和落日冲线，再预测只改门槛会怎样。两个示例和工坊都能离线打开。

用本分支源码构建课堂包，解压后打开 `Lab.html`。点「打开作品」，选灯塔或飞车项目的 `index.html`。这一步也适用于 DSH、MCP 和 Python 生成的原版游戏。已发布的 0.3.2 工坊只支持重新打开工坊下载的作品。

工坊核对原版模板和合成数据，只复制标题、主题、门槛和目标星数。滑杆每格为 1%。遇到小数门槛，工坊会先列出转换前后的合成试跑结果。例如目标为 5 星时，原作 81.8% 在第 22 秒达标，副本 82% 在第 23 秒达标。确认后才会转换，取消会保留当前草稿。下载的 HTML 是独立副本，不含原项目短名，也不会改动项目里的文件。若需沿用原门槛，可以直接用连接器打开原版项目。

「核对下载」列出两款游戏当前的设置和各自最近请求下载时的设置。它只记本页的草稿，无法确认文件已保存。重新打开作品后该草稿从头记录。窄屏上「打开作品」和「下载作品」简写为「打开」和「下载」。

两款游戏的草稿只保留在当前页面。刷新或关闭前，请分别下载改过的游戏，并在浏览器的下载列表确认完成。当前开发版在任一草稿有改动时会请求浏览器显示离页提醒。浏览器可能不显示提醒，也可能在下载后仍提醒，因为工坊无法确认文件是否已保存。使用正式版 0.3.2 或旧源码 `7884c8f` 时，请勿依赖离页提醒。

旧版生成的 HTML 可能把 84.00001% 显示为 84%。以 5 星为例，综合信号第 26 秒正好是 84%，门槛为 84% 能集齐，84.00001% 则整局只有 4 星。用 [Connect 0.3.3-rc.1](connect.md#选哪个连接器) 的 `--inspect` 可核对原门槛，原文件保持不变。正式版 0.3.2 能核对工坊导出的整数门槛副本，但无法读取「改一局」中的飞车原件。

### 检查 DSH 加载

使用已备好 `@deepseek-ai/dsh` 和配套 Cordis、工具与 MCP 组件的独立测试宿主。把上面 `npm pack` 生成的 `.tgz` 解压到新目录。第一参数是测试宿主的 npm 项目目录，第二参数是解包后含 `index.js` 的 `package` 目录。省略第二参数只会检查源码。给 `harness-smoke.mjs` 加第三个参数时，使用同一次构建的 MCP 解压目录。测试会在临时目录中从 DSH 创建游戏、从 MCP 创建翻页器，交叉核对模拟和试算结果，检查原件不变。省略第三个参数时仅检查 DSH。测试无需模型推理。

```sh
node tests/harness-smoke.mjs "/path/to/host" "/path/to/unpacked/package" "/path/to/unpacked/MCP"
node tests/harness-skill.mjs "/path/to/host" "/path/to/unpacked/package"
```

[返回首页](../README.md)
