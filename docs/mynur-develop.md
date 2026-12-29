# 用 MyNur 开发信号互动

当用户想生成信号游戏、用模拟输入调参数，或给自己的应用接入 MyNur 时使用。用用户的语言回答。作品目录名只能是以小写字母开头的 1–40 位小写英文、数字、下划线或连字符。标题可以用中文。

## 先做一个能打开的作品

1. 用 `mcp__mynur__list_templates` 查本机模板与场景。灯塔选 `lighthouse`，赛车选 `racer`。用户只想了解能力时，到此即可。
2. 用户明确要创建作品时，调用 `mcp__mynur__create_project`。示例参数为 `{"project_id":"harbor","template_id":"lighthouse","config":{"title":"星港灯塔","goal":5,"threshold":0.6,"palette":"aurora"}}`。另一种配色是 `sunset`。只传受支持的配置字段。重名会得到 `already_exists`，为新作另取短名，保留原作。
3. 调用 `mcp__mynur__validate_project`，参数只需 `{"project_id":"harbor"}`。校验失败时解释原因。修改过的作品适合离线使用，需要校验时另建一份原版。不要删除用户的作品。
4. 调用 `mcp__mynur__simulate_project`，例如 `{"project_id":"harbor","scenario":"mixed"}`。按需对照 `steady`、`poor_quality` 和 `dropout`。读实际返回的 `completed`、`stars`、`completed_at`。把结果说成合成试跑，不能声称已用设备或浏览器玩过。
5. 返回 `entry` 和打开方法。默认输出在用户主目录的 `MyNur/Projects`，可由宿主覆盖。双击作品的 `index.html` 即可离线玩。若未完成，统计非空有效分数，建议降低目标或阈值。重新创建时使用新目录名。

有效输入连续满 5 秒后每秒更新一次。只在 `state=ready` 且 `score >= threshold` 时得一颗星。质量差、断流时停止计分并重新积累。`goal` 为 1–20 的整数，`threshold` 在 0–1 之间。模拟带共 36 秒，获胜后返回的剩余帧不再计分。

## 写自己的应用

先看插件仓库中的 `examples/level_meter.py` 和 `examples/signal_control.py`。默认运行两者都是合成输入。给自定义程序传入单帧 `tick, state, valid, score`，用 `ready` 且 `valid=5` 的帧驱动显示。持续状态的控件应在中断、异常或退出时复位。

四个工具只处理模板和模拟输入。用户明确想用实时信号时，说明如何在本机运行 `python mynur_signal.py --list`，从 Studio 中亲自选择共享来源和 EEG 通道，再按仓库指南启动 `play_live.py` 或接入 `mynur_signal.frames`。不要自动发现设备、替用户开放共享或索取原始信号、设备标识和录制文件。不要把分数解释成注意力、精神状态或诊断。没有实时输入时清楚标识模拟状态。
