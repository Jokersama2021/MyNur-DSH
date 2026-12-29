# MyNur for DeepSeek Harness

第一次做脑机游戏？先用合成信号试一局，再改成自己的作品。有设备时，Python 项目可以接收 [MyNur Studio](https://mynur.tech/download/) 共享的 EEG。

[下载离线作品工坊](https://github.com/Jokersama2021/MyNur-DSH/releases/download/v0.3.2/MyNur-Lab-0.3.2.html) · [安装 DSH 插件](#让-dsh-做一个翻页器) · [接入 Codex 等 MCP 客户端](docs/mcp.md) · [English](docs/english.md)

**上课先试这一局。** [下载离线课堂包](https://github.com/Jokersama2021/MyNur-DSH/releases/download/v0.3.2/MyNur-Classroom-0.3.2.zip)，完整解压后打开 `00-Start.html`。差一颗星时，门槛该往哪边调？三道题做完，直接打开工坊改游戏。老师可看 `Teacher.txt`，全程约 8–10 分钟。

使用当前源码？[构建课堂包，试一分钟](docs/develop.md#给班级分发)。拖动图表读分数，点题号回看。在工坊把目标从 5 星调到 6 星，点「对照四种信号」，比较「原来」和「现在」各需几秒通关。也可以在回放里跳到断流那一步。上面的 0.3.2 下载版不含这些新操作。

想把课堂、游戏和本机工具一起带走？用 Python 3.10+ 从源码[构建离线合集](docs/develop.md#离线合集)，完整解压后打开 `从这里开始.html`。0.3.2 没有这个合集，DSH 插件仍按下文单独安装。

**零基础也能改游戏。** 用浏览器打开下载的工坊，选「星港灯塔」或「逐光飞车」，起个名字，改改得星门槛。草稿不会自动保存。两款都改过，就分别点「下载作品」，离开前确认下载完成。下载的 HTML 可以发给同学玩，也能在工坊里重新打开继续改。无需登录、Python 或设备。

**有 MyNur 设备？** [下载 Connect 0.3.2](https://github.com/Jokersama2021/MyNur-DSH/releases/download/v0.3.2/MyNur-Connect-0.3.2.zip)，内含工坊。使用「改一局」飞车原作时，先[选择匹配的连接器](docs/connect.md#选哪个连接器)。运行 `python connect.py`，选游戏核对合成结果后即可关窗。要接入时才点「查找 LSL 来源」，核对 Studio 的共享来源和 EEG 通道。游戏内点开始才接收信号。

## 让 DSH 做一个翻页器

下载链接指向正式版 0.3.2。主分支为 0.3.3-rc.1 候选版，生成的棋盘和翻页器也能用正式版核对。过渡版作品遇到 `core_changed` 时，请保留原件并按[兼容说明](docs/mcp.md#兼容旧项目)核对。

安装 Python 3.10+ 和 [DeepSeek Harness](https://github.com/deepseek-ai/deepseek-harness)。运行下面的命令，再重启对应的 DSH 配置。SDK 用户将 `web` 换成 `sdk`。

```sh
dsh plugin --profile web add -w "https://github.com/Jokersama2021/MyNur-DSH/releases/download/v0.3.2/dsh-mynur-0.3.2.tgz"
```

也可以先下载插件，再在下载目录运行 `dsh plugin --profile web add ./dsh-mynur-0.3.2.tgz`。升级会保留原作品。0.2.0、0.2.1、0.3.0 和 0.3.1 的原版项目都可核对，合成试跑使用新版插件和旧配置。需要实时接收时，请使用新版以复核重复来源 ID。要更新作品内核，请另建项目，把 `config.json` 和已审阅的 `controls.py` 复制过去，保留原件。

在新对话中试试这句话。已有 `book` 时，复测只需请助手核对并试跑原作。要做新示例，请把下面的 `book` 换成未用过的短名。

> 用 MyNur 做一个双目标翻页器，目录名 book。10 Hz 上一页，12 Hz 下一页。先核对工程，再试正常输入、空闲、断流和两个目标同时出现，最后演练一次带标记的实验。

若 DSH 或 MCP 中的 `simulate_ssvep_project` 提供 `preview`，可接着问「临时把 `min_score` 调到 1，哪些合成命令变了？」试算不改原作，也不测真人表现。

按返回的入口进入 `main.py` 所在目录，默认示例是主目录下的 `MyNur/Projects/book`。先运行 `python selftest.py`。四项通过后可运行 `python main.py`。若 `controls.py` 有改动，请先审阅再运行。原版阅读器会从第 2 页翻到第 1 页，再返回第 2 页。所有示例默认只用合成信号。拿到工程后，离开 DSH 也能继续开发。

### 想从发现页安装

在实验性插件设置启用「自定义插件索引」，到「发现 → 添加索引源」粘贴下面的地址，搜索 `MyNur`。这个索引和上面的安装命令均指向正式版 0.3.2，需要 Git 和网络才能使用索引。任选一种安装方式即可。0.3.2 没有试算功能。使用候选版时，分别看游戏、动作自检和带标记实验的工具参数中是否有 `preview`。

```text
https://raw.githubusercontent.com/Jokersama2021/MyNur-DSH/refs/tags/market-v0.3.2/index.json
```

## 先看一次断流

下载[离线动作回放](https://github.com/Jokersama2021/MyNur-DSH/releases/download/v0.3.2/MyNur-Replay-0.3.2.html)，用浏览器打开。选「翻页器」和「中途断流」，用「下一步」看断流前后的变化。第 5 步翻回第一页，第 7 步丢失信号，页码保持不动。恢复后重新积满两秒窗口，再连续确认两次，第 14 步才翻到第二页。页面使用 Python 示例的合成判定，没有硬件连接。

## 换个项目

也可以直接解压[两个 Python 项目](https://github.com/Jokersama2021/MyNur-DSH/releases/download/v0.3.2/MyNur-SSVEP-0.3.2.zip)或[两款网页游戏](https://github.com/Jokersama2021/MyNur-DSH/releases/download/v0.3.2/MyNur-Games-0.3.2.zip)。

| 想做的事 | 模板 | 从哪里改 |
| --- | --- | --- |
| 让一个棋子朝四个方向移动 | `grid` | 修改 `config.json` 的目标与命令，或用 `controls.py` 接手动作 |
| 做课堂提词器 | `grid` 配 `console` | [只改两个文件做「纸桥挑战」](docs/stage.md) |
| 翻书、换页、切换面板 | `reader` | 改 [文字与翻页逻辑](examples/reader/controls.py) |
| 设计实验、查看验证结果 | 两款 Python 项目都提供 `experiment.py` | 选带标记或无标记、轮数和重复次数 |
| 直接玩一局 | `lighthouse`、`racer` | 解压游戏 ZIP，打开 `index.html`，不需要 Python |

| 星港灯塔 | 逐光飞车 |
| --- | --- |
| [![信号达标时帆船向灯塔前进](assets/lighthouse.png)](assets/lighthouse.png) | [![手动变道收集光晶](assets/racer.png)](assets/racer.png) |
| 点按海面或用方向键转动光束。试试「中途断流」。 | 点左右按钮或按 ←、→、A、D 变道。切到「模拟 · 信号中断」观察停车和恢复。 |

想比较同一个游戏在四种信号下的表现，可以把这句话发给装有 MyNur 的 DSH 或 MCP 客户端。

> 做一个灯塔游戏，目录名 nightport，门槛 85%，目标 5 星。先核对作品，再用综合演示、稳定信号、质量较差和中途断流四种合成信号试跑。告诉我每种场景得了几颗星，第几秒通关，没通关的还差几颗星。

在综合演示里，36 秒内只有 4 次有效分数达到 85%，还差 1 星。其余三种场景都在第 25 秒集齐 5 星。当前主分支支持[一次对照四种场景](docs/mcp.md)，正式版 0.3.2 和早期候选版可逐项试跑。

想改一下规则，可以接着问「先别保存。只把门槛改成 84%，综合演示会有什么变化？」支持 `preview` 的客户端能在不改动原作的情况下试算。这次在第 26 秒就能拿到第五颗星。

如果已有 `nightport`，做这个例子时请换个新短名，按返回的入口打开。只想复测旧作时，跳过创建，按作品原来的门槛解释结果。

## 直接用 Python

也可下载[开源代码](https://github.com/Jokersama2021/MyNur-DSH/archive/refs/tags/v0.3.2.zip)，解压后在根目录运行。不需要模型、账号或第三方依赖。部分系统要将 `python` 换成 `python3`。若 `games` 下已有同名项目，新建时请换短名，后续命令也要换成对应的目录。创建失败时先停下，避免误跑旧作。

```sh
python create_ssvep.py compass --output-root ./games
python games/compass/selftest.py
python games/compass/main.py
python create_ssvep.py book --preset reader --output-root ./games
python games/book/main.py --scenario dropout
```

**换应用时，先改配置和控制端。** 两个项目共用同一套接收、识别和失联复位代码。默认用典型相关分析（CCA）判断目标，不需要训练。另有可选的按轮验证和全量拟合演练。无标记数据不能用于监督训练。

[实验与设备接入](docs/ssvep.md) · [阅读器示例](examples/reader/README.md) · [游戏与接收器开发](docs/develop.md) · [DSH 工作流程](docs/mynur-develop.md)

## 哪些步骤会接收数据

- 插件的 8 个工具只创建和核对作品、演练合成输入。它们不连接设备，不运行用户的控制代码，也不读取录制。宿主可把对话、配置和工具结果交给所选模型，请勿填写身份信息或设备 ID。
- 真实输入需要用户另行启动本地程序并明确选择 LSL 来源。先在 Studio 核对设备、正常采集模式和信号，只在可信网络按需开启共享，结束后关闭。测阻抗前先停止接收，测试波也可能触发动作。
- 项目不生成闪烁刺激。演练结果只反映软件流程，不能据此推断真实控制效果、注意力或健康状况。

插件在 DSH 0.4.0-rc.1 上验证。卸载用 `dsh plugin --profile web remove dsh-mynur`，生成的作品仍留在本机。本仓库采用 [Apache-2.0](LICENSE)。MyNur Studio 和 Nur 独立发布，不包含在本插件授权内。
