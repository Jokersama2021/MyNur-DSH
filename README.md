# MyNur for DeepSeek Harness

用一句话生成一款能离线玩的信号游戏。先用合成信号调试，再按需连接 MyNur Studio 共享的 EEG 通道。想写自己的应用，也可以直接导入 Python 模块。

[English](docs/english.md) · [下载插件](https://github.com/Jokersama2021/MyNur-DSH/releases/download/v0.1.0/dsh-mynur-0.1.0.tgz) · [直接玩两个示例](https://github.com/Jokersama2021/MyNur-DSH/releases/download/v0.1.0/MyNur-Games-0.1.0.zip) · [开发指南](docs/develop.md) · [MyNur Studio](https://mynur.tech/download/)

| 星港灯塔 | 逐光飞车 |
| --- | --- |
| [![星港灯塔，信号达标时帆船向灯塔前进](assets/lighthouse.png)](assets/lighthouse.png) | [![逐光飞车，手动变道收集光晶](assets/racer.png)](assets/racer.png) |
| 点按海面或按方向键转动光束。信号达标，帆船向港口前进。 | 用方向键或 A、D 变道。信号负责集星，玩家控制赛车收集光晶。 |

## 先玩一局

下载 [游戏示例 ZIP](https://github.com/Jokersama2021/MyNur-DSH/releases/download/v0.1.0/MyNur-Games-0.1.0.zip)，解压后打开任意一款游戏的 `index.html`。不需要账号、硬件或 Python。

第一次选「稳定信号」，再试「中途断流」。留意分数何时消失，恢复后需要几秒才能再次计分。默认目标为五颗星，启动时要先积累五秒有效输入。

## 在 DSH 里创建游戏

准备好 [DeepSeek Harness](https://github.com/deepseek-ai/deepseek-harness) 和 Python 3.10 或更高版本。下载 [dsh-mynur-0.1.0.tgz](https://github.com/Jokersama2021/MyNur-DSH/releases/download/v0.1.0/dsh-mynur-0.1.0.tgz)，在下载目录中运行下面的命令，然后重新启动对应的 DSH。插件只需 Python 标准库即可生成作品。

```sh
dsh plugin --profile web add ./dsh-mynur-0.1.0.tgz
```

使用 SDK 的开发者可将 `web` 换成 `sdk`。已在 DSH 0.4.0-rc.1 中验证。

也可以通过发现页安装。打开「插件 → 实验性插件」，启用「自定义插件索引」，在「发现 → 添加索引源」粘贴下面的地址，再搜索 `MyNur`。这是项目维护的独立索引，固定到 0.1.0。此方式需要 Git 和网络，和上面的本地安装方式任选一种即可。

```text
https://raw.githubusercontent.com/Jokersama2021/MyNur-DSH/refs/tags/market-v0.1.0/index.json
```

安装后在新对话里试试这句话。

> 用 MyNur 做一个叫「晚潮」的灯塔游戏，目录名 nightport，用日落配色。目标五颗星，阈值 60%。创建后校验，再用稳定和断流两种输入分别试跑，告诉我到港时间。

正常情况下，`steady` 在第 9 秒达标，`dropout` 在第 17 秒达标。打开主目录中的 `MyNur/Projects/nightport/index.html` 就能玩。同名作品会保留，请给新作品换个目录名。

在支持技能的 DSH 配置中，`mynur-develop` 会引导模型选模板、验证和调试。即使宿主没有技能服务，四个本地工具也可单独调用。

| 工具 | 做什么 |
| --- | --- |
| `mcp__mynur__list_templates` | 列出模板、默认参数和模拟场景 |
| `mcp__mynur__create_project` | 创建一份单文件 HTML 游戏 |
| `mcp__mynur__validate_project` | 比对已安装模板与合成数据，不执行作品 |
| `mcp__mynur__simulate_project` | 返回每秒的模拟状态、星数和首次完成时间 |

## 写自己的应用

下载[开源代码](https://github.com/Jokersama2021/MyNur-DSH/archive/refs/tags/v0.1.0.zip)，解压后在项目根目录运行。下面以 `python` 表示 Python 3，部分系统的命令是 `python3`。

```sh
python create.py harbor --output-root ./games
python create.py speed --template racer --palette sunset --output-root ./games
python examples/level_meter.py
python examples/signal_control.py
```

电平表把有效分数显示成条形图。虚拟提示灯在 80% 时点亮，降至 65% 时关闭，信号中断时立即熄灭。替换 [adjust 和 reset 回调](examples/signal_control.py) 就能控制自己的界面。示例不会操作实际灯光或音响。

[接入实时 LSL 信号、修改模板、运行测试 →](docs/develop.md)

## 数据与边界

- 游戏文件内置合成输入。四个 DSH 工具不会连接设备或读取真实录制。宿主可将对话、作品标题和工具结果交给配置的模型，避免在标题或提示词中填写个人数据。
- 实时模式需另外启动本地程序，明确选择来源和 EEG 通道。Studio 的 LSL 共享可能允许同一网络内的接收端发现信号。仅在可信网络按需开启，结束后关闭共享。
- 实时分数来自单通道振幅，眨眼、动作和干扰均可能改变数值。它不能衡量注意力或情绪，不能用于诊断。
- 卸载插件用 `dsh plugin --profile web remove dsh-mynur`，已生成的作品保持原样。

本项目是独立的社区插件，遵循 [Apache-2.0](LICENSE)。MyNur Studio 和 Nur 分别发布，未包含在本仓库的授权内。
