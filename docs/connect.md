# 用自己的游戏接入 MyNur Studio

**先离线玩。** 解压到新目录，双击 `MyNur-Lab-*.html`。选「星港灯塔」或「逐光飞车」，改名字、得星门槛或通关目标，再下载游戏。可以把游戏发给同学，也可以回工坊继续编辑。单独打开游戏文件只使用合成分数。没有设备的同学到这一步就能玩。

**有设备再连接。** [下载独立连接包](https://github.com/Jokersama2021/MyNur-DSH/releases/download/v0.3.1/MyNur-Connect-0.3.1.zip)。 连接器在你的电脑上运行。无需安装 DeepSeek Harness、配置 MCP 或登录模型。公开包不含 [MyNur Studio](https://mynur.tech/download/)。

## 先核对作品

在解压目录打开终端，用 Python 3.10 及以上版本运行。Windows 可以将 `python` 换成 `py -3`，macOS 和 Linux 可以换成 `python3`。

```sh
python connect.py --check
python connect.py --inspect "我的游戏.html"
```

把第二行引号里的文件名换成你下载的**游戏**路径。两步均不连接设备。也可选原版游戏的项目目录。检查会显示名字、目标和四组 36 秒合成结果。在断流场景里，恢复后需要重新攒满五秒有效输入。模拟中没有达标，可以先回到工坊调整目标再试。

请使用工坊直接下载的游戏文件。连接器会核对模板、参数和合成数据，再用本地模板重建游戏。文件改名没关系。工坊本身、用浏览器另存的网页、手动改过程序的文件或不同版本的模板可能无法使用。找不到原版时请重新导出。不要打开来源不明的网页或运行其中的代码。

## 本机连接

1. 确认获得使用许可，检查 Studio 的设备连接、信号质量和采集模式。只在可信网络上按需开启 LSL 共享。**测阻抗前先停止游戏连接**，测试波也可能得分。
2. 在准备使用的 Python 环境中安装本目录的可选依赖，确保 liblsl 可加载。使用独立的虚拟环境可以避免影响其他项目。
3. 打开连接器，选择下载的游戏，核对标题和门槛。点击「查找 LSL 来源」。此时只查找来源和通道，不为游戏接收样本。
4. 在 Studio 对照完整的来源 ID 和 EEG 通道。只选择你有权使用的来源。同名、重复 ID 或来源不明时先停止，在发送端核对。开始前复查 ID 的等待时间为 1 秒，网络延迟或丢包时可能看不到所有来源。点「打开游戏」，**再在游戏内点开始**。保持连接器窗口打开。
5. 结束时点「停止连接」或在终端按回车，回到 Studio 关闭共享。关闭浏览器不会代替这两步。

```sh
python -m pip install -r requirements-live.txt
python connect.py
```

如果没有图形窗口，运行 `python connect.py --text "我的游戏.html"`，根据提示按编号选择。空行或 `q` 可取消。若命令在没有交互输入的环境中只显示帮助，可用 `python connect.py --gui` 明确请求图形界面。Tk 窗口可选，终端模式不依赖 Tk。

## 看懂游戏里的信号

- 每秒计算一次所选通道去均值后的均方根振幅。取连续五个有效值的平均，除以 50 µV，最高为 1。分数达到门槛才得星。动作或电极变化也可能影响分数，请勿把它解释为注意力或真实识别率。
- 信号中断或读数异常会清空计分窗口。失联时不会切回模拟或自动改用其他来源。先检查 Studio 和通道，再重新开始。
- 本机连接器只在回环地址提供临时页面。页面接收分数和窗口状态，原始样本、来源 ID 和通道名不随游戏帧发送。LSL 共享范围由发送端和网络设置决定。来源 ID、临时地址和记录请留在本机。
- 需要多目标控制时，请使用 [SSVEP 翻页器与四向控制项目](https://github.com/Jokersama2021/MyNur-DSH#直接用-python)。这两款网页游戏使用单通道振幅控制。

## English

Unzip to a new folder. Open the Lab HTML, customize a game and download it. Standalone games use simulated input. With Python 3.10+, run `python connect.py --check` and `python connect.py --inspect "your-game.html"` for offline checks. For live input, install the optional requirements and a working liblsl. Verify the device and signal quality in Studio. Enable LSL only with permission on a trusted network. Run `python connect.py`, choose the exported game and explicitly select the exact source and EEG channel. The controls are in Chinese. Press Start in the game to receive input. Stop the connector before impedance tests and turn off sharing in Studio afterwards. The displayed score is a five-second amplitude measure. Keep the local URL and source ID private.
