# 我的 SSVEP 项目

先看当前文件夹。和 `main.py` 一起能看到 `config.json` 和 `ssvep/`，就可以在这里打开终端，直接运行下面的命令。需要 Python 3.10 或更高版本，部分系统把 `python` 写成 `python3`。默认离线运行，无需账号、DSH 或设备。

**如果你打开的是安装包里的 `starter`**，这里放的是模板。回到上一级，在 `server.py` 旁运行 `python create_ssvep.py compass`。进入命令输出的 `main.py` 所在文件夹后再自检。已有 DSH 或 MCP 项目也可以直接进入它的目录。无需另装名为 `ssvep` 的包。

## 先走通一个动作

先运行 `python selftest.py`。想逐帧查看合成判定，可运行 `python main.py --jsonl`。这两条命令都会跳过控制端。

下面的演示会执行 `controls.py`。如果有人改过这个文件，请先审阅代码。确认可信后再运行。

```sh
python main.py
python main.py --scenario dropout
```

四向示例里，`@` 会向左、右、上、下各走一步。翻页示例从第 2 页翻到第 1 页再返回。`dropout` 演示中断后清空历史窗口，`idle` 演示无目标，`ambiguous` 演示两个目标竞争。改过 `config.json` 后再跑 `python selftest.py`。四项都按当前配置判定。未通过时会展示预期动作、实际动作和排查建议，退出码为 1。`python selftest.py --json` 可读取结构化报告。自检不运行 `controls.py`，也不能证明真实设备能识别。

如果修改后不能启动，先运行 `python selftest.py`。JSON 语法错误会提示行号和列号，请检查该位置及其上一行的引号、逗号和括号。参数不合要求时，按提示修改对应字段，再次自检。

- 想换频率或通道，编辑 `config.json`，频率与命令按位置配对。网格只接受 `left`、`right`、`up`、`down`。翻页器请保留 `"adapter": "console"` 和 `"commands": ["previous", "next"]`。若删掉命令，自检可能按默认的左右移动通过，翻页器却收不到翻页指令。
- 如果要交换翻页频率，改 `frequencies_hz` 为 `[12, 10]`，保留 `previous`、`next` 的顺序。
- 想换游戏或软件，编辑 `controls.py` 中的 `Control`。`on_command(command)` 只在确认时触发一次，`on_neutral()` 负责释放持续动作，可重复调用，`close()` 负责退出清理。自定义控制端会在运行时执行，只运行自己信任的文件。

## 练习一次带标记的实验

默认控制器直接比较典型相关分析（CCA）得分，免训练即可试跑。下面是独立的监督学习示例。每一步都会创建新文件，重做时换一个文件名。项目配置在 `config.json`。实验输入输出路径相对启动命令时的目录。

```sh
python experiment.py plan --out plan.json
python experiment.py simulate --plan plan.json --out trials.json
python experiment.py validate --data trials.json --out validation.json
python experiment.py fit --data trials.json --report validation.json --out model.json
```

默认三轮，每轮每个目标一次。每次留出完整一轮做验证，其他轮次用于训练。每次试验保存目标序号和各频率的 CCA 得分。特征、标签和模型都可能包含个人信息，请留在本机。未通过验证时停止，改过配置、数据或报告后须重新核对。`fit` 只保存离线示例模型，`main.py` 仍使用免训练 CCA。

`validate` 还会单独显示单窗映射一致率。即使分类验证通过，也要核对每个目标频率和命令是否接对。正式接入前另测持续选中、断流和恢复。

四目标默认项目可以用 `python experiment.py predict --model model.json --scores 0.1 0.2 0.8 0.03` 试一次预测。翻页项目改用两个数，例如 `--scores 0.1 0.8`。输入是按配置顺序排列的分数。此命令只打印结果，不控制设备。

只想练习不打标的采集时，运行以下两行。数据没有目标标签，不能用来做监督训练。

```sh
python experiment.py plan --unmarked --out unmarked.json
python experiment.py simulate --plan unmarked.json --out features.json
```

## 有设备后再接入

1. 在 Studio 中确认设备连接、采集模式、信号质量和通道。先解决断流、饱和或接触问题。只使用正常采集。阻抗测试波也能触发动作，测阻抗前先停止接收。
2. 经授权后，在可信网络开启 LSL 共享。按需在本机虚拟环境运行 `python -m pip install -r requirements-live.txt`，还需可用的 liblsl。运行 `python main.py --list-sources`，在本机核实唯一的来源 ID。接收前会再次查找 1 秒。多个相同 ID 的来源在这段时间内响应时会停止，但查找无法覆盖迟到或不可达的来源。按实际采样率和 EEG 通道名修改 `config.json`。例如来源为 500 Hz 时将默认的 250 改成 500。不要把 ID、记录或试次文件发给模型。
3. 将下方 `SOURCE_ID` 换为本机实际值。检查只确认接收和一窗数值，不能证明电极接触良好或目标识别有效。来源唯一且能识别时，采样率或通道不匹配可能会给出本机配置建议。先核对接线，再自行修改、复查并重新生成计划。程序不会自动改文件。
4. 任选实时控制或按计划采集。采集时需操作者逐项确认，确认后才开始接收该试次的新窗口。若扣除时钟舍入容差（最多 1 微秒）后，起点仍早于本轮订阅请求，整次采集会停止，不写部分结果。按 Ctrl+C 退出。结束后在 Studio 关闭共享。

```sh
python experiment.py check --source-id "SOURCE_ID"
python main.py --live "SOURCE_ID"
python experiment.py collect --source-id "SOURCE_ID" --plan plan.json --out local-trials.json
```

采集需自行准备外部实验范式。这里的标签记录计划目标，不测量刺激起点，不生成视觉闪烁，也不向设备写触发码。需要精确对齐时，请使用独立校时和事件记录，并用 `ssvep.collection.scores_from_epochs` 输入已对齐的完整窗口。请勿把合成演练分数当作真实准确率或医学依据。

[开发指南](https://github.com/Jokersama2021/MyNur-DSH/blob/v0.3.2/docs/ssvep.md) · [Apache-2.0 许可](https://github.com/Jokersama2021/MyNur-DSH/blob/v0.3.2/LICENSE)
