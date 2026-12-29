# 从模拟控制到自己的实验

进入[生成项目](../starter/README.md)后，先运行 `python selftest.py`。若改过 `controls.py`，请先在本机审阅。审阅前可用 `python main.py --jsonl` 查看合成判定，跳过控制端。

使用原版或已审阅的控制端时，自检通过后可运行 `python main.py` 体验合成演示，无需硬件。实时控制还需另行确认设备连接、信号质量和外部实验时序。

**先比较，再决定是否修改。** 如果 DSH 或 MCP 的 `simulate_ssvep_project` 列出 `preview`，可用[同一组合成输入试算](mcp.md#3-说一句试一次)。把最低得分临时提高到 1，观察默认翻页器第 5 步的 `previous` 为什么消失。保留原配置，分开看两份自检。得分反映目标匹配程度，不能据此判断信号质量或真实准确率。

修改 `config.json` 后，运行 `python selftest.py --json`。总结果是 `passed`。分别查看 `scenarios` 下的 `expected`（预期动作）、`commands`（实际动作）和 `issues`（差异）。例如，空闲时程序就算没有报错，也不能发出翻页命令。这个检查不加载控制端代码。翻页器要在 `config.json` 中保留 `"adapter": "console"` 和 `"commands": ["previous", "next"]`。删掉 `commands` 后，自检可能按左右移动通过。核对 `sequence` 的实际命令是否仍是 `previous`、`next`。

## 先决定要改什么

- 做翻页器时，优先在源码根目录运行 `python create_ssvep.py book --preset reader --output-root ./games`，再进入 `games/book`。已有同名项目时换个短名，保留原来的 `controls.py`。新项目已配好[阅读器控制端](../examples/reader/controls.py)。
- 改参数只动 `config.json`。下面是翻页器的最简配置，缺省字段使用默认值。棋盘只换成这份配置会打印翻页命令，不会显示书页。
- 改软件只动 `controls.py`。新建一个 `Control(config)` 对象，在 `on_command(command)` 更新界面，在 `on_neutral()` 解除持续动作，在 `close()` 清理资源。退出、失联和释放时可能多次调用复位方法。
- 改范式先用 `experiment.py plan` 输出顺序，查看实际目标后，再写独立的实验呈现程序。现有模板不包含视觉刺激、硬件触发或系统级按键操作。

```json
{
  "adapter": "console",
  "channels": ["CH1", "CH2"],
  "frequencies_hz": [10, 12],
  "commands": ["previous", "next"]
}
```

| 参数 | 初始值 | 规则 |
| --- | --- | --- |
| `sample_rate_hz` | 250 | 100–2048 的整数，与真实流的标称采样率一致 |
| `channels` | CH1、CH2 | 1–8 个唯一的 EEG 标签，按列表顺序选通道，单位为 µV |
| `frequencies_hz` | 8、10、12、15 | 2–6 个目标，各 5–45 Hz。设置范围是示例程序的数学约束，不是视觉刺激建议 |
| `commands` | left、right、up、down | 与目标逐个对应。`grid` 只接受这四个方向，其他命令选 `console`。用 1–24 个小写英文字母、数字、`_` 或 `-`，首位须为字母。命令不能重复，避开 `neutral`、`idle` 和 `idles` |
| `window_s`、`step_s` | 2、0.5 | 窗长 1–4 秒，步长 0.1–1 秒。都必须对应整数个采样点 |
| `harmonics` | 2 | 1–3。参考频率及各次谐波须低于采样率的一半，彼此至少相隔 `1 / window_s` Hz |
| `min_score`、`min_margin` | 0.55、0.10 | 最高分和领先第二名的分差都须达到或超过各自门槛，取值大于 0 且不超过 1 |
| `confirm_windows` | 2 | 1–5 次连续达标才发出一次命令。持续选中不会连发 |

这些默认值用于合成演练。换设备或任务后要独立验证。默认的第 1 窗需要 500 个连续采样点，第 2 窗再增加 125 点，首次动作最早在第 5 步。信号失效会清空旧窗口。用 `python main.py --scenario dropout --jsonl` 查看判定，检查中断前后是否重新预热。没有动作时看 `uncertain` 和 `confirming`，先检查信号、频率和分差。

### 应用怎样接收命令

在项目目录中运行这个最短示例。`steps` 只产生合成样本。输入为时间在前的二维微伏数组，每次推入一步。若采样中断，要显式传入 `None`。

```python
from pathlib import Path

from ssvep.decision import Controller
from ssvep.settings import load_config
from ssvep.synthetic import steps

config = load_config(Path("config.json").read_text(encoding="utf-8"))
controller = Controller(config)
for rows in steps(config, "sequence"):
    frame = controller.push(rows)
    if frame["command"] is not None:
        print(frame["command"])
```

本例读取当前目录的配置。若要对调翻页的两个频率，把 `frequencies_hz` 改成 `[12, 10]`，保留 `commands` 的 `previous`、`next` 顺序。

完整的释放逻辑见 [main.py](../starter/main.py)。用不同的控制端可以得到游戏、阅读器或自己的界面。自定义代码应由开发者本地审阅并运行。DSH 的核对工具只比较已安装的内核及参数，试跑不会执行项目里的 Python 文件。

## 做一次可重复的实验

1. **先定标签。** 有已知目标时生成带标记计划。只观察波形特征时加 `--unmarked`，不会给样本猜标签，跳过验证和拟合。改配置后重建计划，按新计划重新生成试次。每次为 `--out` 选新文件名，后续命令也要引用对应的新文件。
2. **再试合成输入。** 每个试次由独立生成的合成信号经 CCA 计算出分数，程序只保存计划、来源和分数。它没有验证用户的设备或真实响应。
3. **按轮验证。** 至少 3 个完整轮次。每次只在其余轮次上计算每类中心，用留出的整轮测试。拒判计为错误。报告列出每折的计数、混淆矩阵、拒判数和各类别召回率。矩阵行为真实标签，列为预测标签。
4. **再全量拟合。** 模板要求总正确率至少 70%，且每类召回率至少 50%。这是示例门槛，不是科学结论。验证不通过、缺标签、跨轮重复向量、报告与当前配置或数据不一致时停止。模型仅用于离线预测，未自动接管实时控制。

```sh
python experiment.py plan --runs 3 --repeats 2 --seed 42 --out plan.json
python experiment.py simulate --plan plan.json --out synthetic.json
python experiment.py validate --data synthetic.json --out validation.json
python experiment.py fit --data synthetic.json --report validation.json --out model.json
```

**把验证结果和实际动作分开看。** `validate` 另列单窗映射一致率，以每个试次通过门槛的最高分目标对照计划标签，拒判计为未命中。如果两个频率接反，监督模型仍可能学会反向映射，而默认控制器会把上一页当成下一页。先核对目标频率、命令和试次顺序，再另测连续确认、断流和实际动作。

拟合通过后，按配置中的频率顺序为每个目标提供一个分数，选择对应的命令。

- 双目标翻页器用 `python experiment.py predict --model model.json --scores 0.1 0.8`。
- 四目标棋盘用 `python experiment.py predict --model model.json --scores 0.1 0.2 0.8 0.03`。

这些是各目标的分数，不是原始电压。预测只输出文字。模型摘要用于发现意外变化，不能证明试次来源或真实独立性。实际实验须自行保证各轮没有重复记录、重叠窗口或同一数据的变体，调参后另留独立数据评估。

## 接入已经准备好的实验

**只在正常采集时接收。** 阻抗测试波也可能命中目标。测阻抗前退出接收程序，恢复正常采集后再预检。部分版本的流没有模式标记，单靠分数和来源 ID 无法判断是否正在测阻抗。

首次查找来源前，在生成项目目录中激活虚拟环境，运行 `python -m pip install -r requirements-live.txt`，并确保能加载 liblsl。仅做合成演练可跳过。

在 `python main.py --list-sources` 的结果中核对实际采样率和通道名。示例默认 250 Hz。若来源显示 500 Hz，将 `sample_rate_hz` 改为 500。若为 125 Hz，步长 0.5 秒对应 62.5 点，可改为 0.2 秒，对应 25 点。

| 顺序 | 谁来做 | 通过条件 |
| --- | --- | --- |
| 1. 连接 | 操作者在 Studio | 设备已连接，采集模式、采样率和通道与计划相符 |
| 2. 检查信号 | 操作者在 Studio | 排查接触、掉线、饱和、工频和明显伪迹，确认允许采集和共享 |
| 3. 开启共享 | 操作者在可信网络 | 只分享必要的通道，在本机运行 `python main.py --list-sources` 核对来源 |
| 4. 接收预检 | 项目终端 | `python experiment.py check --source-id "SOURCE_ID"` 能收到一整窗连续、及时、数值合格的样本 |
| 5. 逐试次采集 | 操作者和外部范式 | 核对每一项外部目标后再确认。程序重新订阅并计算一窗分数，缺步、中断或取消不交付部分试次 |
| 6. 验证和拟合 | 项目终端 | 仅使用本批带标记试次及其通过验证的报告，不混用旧报告 |
| 7. 结束 | 操作者 | 停止订阅，关闭 Studio 的 LSL 共享，妥善保存或按需删除实验文件 |

`SOURCE_ID` 只在本机替换。接收器拒绝找不到或重复的来源 ID，并按通道名和采样率核对。不要把来源、参与者信息、试次、分数或模型传入对话。LSL 可能被同一网络中的其他接收器发现。

预检通过后，按当前配置新建带标记计划。若采样率、通道或其他配置改变，请重新预检、建计划并采集。每次使用新的输出文件名。

```sh
python experiment.py plan --out live-plan.json
python experiment.py collect --plan live-plan.json --source-id "SOURCE_ID" --out local.json
python experiment.py validate --data local.json --out local-validation.json
python experiment.py fit --data local.json --report local-validation.json --out local-model.json
```

本地输入标为 `local`，它也可能来自模拟发布器。程序不能从传输状态证明设备真实性。`collect` 是操作者逐次确认后取窗，重新发现和订阅会引入延迟。如果一批样本的起点早于本轮确认后的订阅请求，超出时钟舍入容差就停止采集。直接比较时间戳时允许一个浮点刻度，最多 1 微秒。涉及校时偏移时按原始读数的舍入误差计算。总刻度达到 1 微秒时，严格比较十进制读数。请检查来源的缓冲和校时，再按新计划重试。请在发送端核对每个来源的 ID。程序在接收前会用 1 秒复查一个 ID 是否有多个响应，网络延迟或丢包仍可能使来源未被发现。标签只表达计划目标，不能当作测得的刺激时间。

对于已有事件时标的记录，先在本地按正确时钟对齐，由调用方检查事件顺序和采样连续性，然后使用 `ssvep.collection.scores_from_epochs(plan, config, epochs)`。每一项须是一个完整采样窗，顺序与 `plan["trials"]` 一致。请查看 [LSL 的时间同步说明](https://labstreaminglayer.readthedocs.io/info/time_synchronization.html)。

如果只想实时运行免训练控制器，预检后用 `python main.py --live "SOURCE_ID"`。断流时停止动作，绝不替换为合成输入。按 Ctrl+C 退出。高采样率、长窗口、多通道和短步长组合需在目标机器实测处理延迟。

## 算法和边界

识别器去均值和线性趋势，按各个目标构造正弦、余弦及谐波参照，求多通道与参照空间的最大典型相关系数。方法背景见 [Lin 等人的论文](https://pubmed.ncbi.nlm.nih.gov/17152442/)。可选监督示例在这些特征上使用最近类中心，分组方式参见 [留一组验证](https://scikit-learn.org/stable/modules/generated/sklearn.model_selection.LeaveOneGroupOut.html)。实现仅使用 Python 标准库。

实时接收预检覆盖采样连续性、单位、平线及极端振幅等基本条件，不能替代设备检查。软件不输出视觉刺激，不控制外部硬件，也不能用来判断健康状况。
