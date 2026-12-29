# 用自己的游戏接入 MyNur Studio

**先离线玩。** 解压到新目录，双击 `MyNur-Lab-*.html`。选「星港灯塔」或「逐光飞车」，改名字、得星门槛或通关目标，再下载游戏。可以把游戏发给同学，也可以回工坊继续编辑。单独打开游戏文件只使用合成分数。没有设备的同学到这一步就能玩。

**已有游戏项目？** 用 DSH、MCP 或 Python 生成灯塔、飞车后，可以直接在连接器里选项目的 `index.html`。示例游戏包里的 `harbor` 和 `speed` 也适用。核对作品时不需要先在工坊转存。

**有设备再连接。** [下载独立连接包](https://github.com/Jokersama2021/MyNur-DSH/releases/download/v0.3.2/MyNur-Connect-0.3.2.zip)。连接器在你的电脑上运行。无需安装 DeepSeek Harness、配置 MCP 或登录模型。公开包不含 [MyNur Studio](https://mynur.tech/download/)。

## Windows 第一次打开

1. 右键单击连接包 ZIP，选「全部解压」。打开能看到 `connect.py` 和 `README.md` 的那一层文件夹。不要在压缩包预览里运行。
2. 已有游戏可跳过这一步。双击 `MyNur-Lab-*.html`，改好游戏后点「下载作品」，记下下载位置。双击下载的游戏就能用合成分数试玩，这一步不需要 Python。
3. 要核对作品或连接设备，请回到含 `connect.py` 的文件夹。在文件资源管理器地址栏输入 `powershell` 并按回车。逐行运行下面的命令。

```powershell
py -3 --version
py -3 .\connect.py --check
py -3 .\connect.py --gui
```

第一行应显示 Python 3.10 或更新版本。找不到 `py` 时，可以把这三行里的 `py -3` 换成 `python`。如果两个命令都不可用，仍可直接打开游戏离线玩。需要连接时，请先让电脑管理员准备带 Tk 的 Python。第二行显示 `MyNur Connect OK` 表示连接包自检通过，未检查设备或可选依赖。第三行打开选择窗口。

在窗口中点「选择游戏 HTML」，选刚才下载的游戏。先看标题和四组合成结果，核对完成可以直接关窗。换错文件时，旧作品仍显示在窗口里，点「换个游戏」重选。文件已移动或内容已变时，需要重新选择确认。

| 遇到的情况 | 下一步 |
| --- | --- |
| 选到了工坊或课堂包里的 `00-Start.html`、`Replay.html` | 打开工坊，课堂包里叫 `Lab.html`。点「下载作品」后选新下载的 HTML。 |
| 文件改名了，或文件名里有一串数字、字母或 `(2)` | 可以直接选。核对显示的标题、门槛和目标，避免选错副本。 |
| 窗口放不下全部文字 | 拉大窗口，或用滚轮、Page Up 和 Page Down 查看。用 Tab 切换控件，方向键选项，Enter 确认。 |
| 查找失败或没有来源 | 查找失败时先核对下面的可选依赖。没有来源时核对 Studio 的共享、来源 ID 和通道单位，然后点「查找 LSL 来源」重试。 |

## 从终端核对作品

在连接包目录使用 Python 3.10 及以上版本。macOS 和 Linux 可以将 `python` 换成 `python3`。

```sh
python connect.py --check
python connect.py --inspect "我的游戏.html"
```

把第二行引号里的文件名换成你下载的**游戏**路径。两步均不连接设备。也可选原版游戏的项目目录。检查会显示名字、目标和四组 36 秒合成结果。在断流场景里，恢复后需要重新攒满五秒有效输入。模拟中没有达标，可以先回到工坊调整目标再试。

从其他目录启动时，用双引号分别括住脚本和游戏的路径。比如，在同时包含「课堂 练习 (2)」和「我的作品」两个文件夹的上级目录中运行下面的命令。请换成自己的两个路径。

```powershell
py -3 ".\课堂 练习 (2)\connect.py" --inspect ".\我的作品\mynur-racer-1a23bc45 (2).html"
```

连接器会核对模板、参数和合成数据，再用本地模板重建游戏。文件改名没关系。工坊本身、用浏览器另存的网页、手动改过程序的文件或不同版本的模板可能无法使用。找不到原版时请重新导出。不要打开来源不明的网页或运行其中的代码。

## 本机连接

1. 确认获得使用许可，检查 Studio 的设备连接、信号质量和采集模式。只在可信网络上按需开启 LSL 共享。**测阻抗前先停止游戏连接**，测试波也可能得分。
2. 仅在需要真实信号时，才需在运行连接器的同一个 Python 环境里安装可选依赖，并确保 liblsl 可加载。使用独立的虚拟环境可以避免影响其他项目。连接器不会自动安装依赖。
3. 打开连接器，选择下载的游戏，核对标题和门槛。点击「查找 LSL 来源」。此时只查找来源和通道，不为游戏接收样本。
4. 在 Studio 对照完整的来源 ID 和 EEG 通道。只选择你有权使用的来源。同名、重复 ID 或来源不明时先停止，在发送端核对。开始前复查 ID 的等待时间为 1 秒，网络延迟或丢包时可能看不到所有来源。点「打开游戏」，**再在游戏内点开始**。保持连接器窗口打开。
5. 结束时点「停止连接」或在终端按回车，回到 Studio 关闭共享。关闭浏览器不会代替这两步。

在连接包目录手动执行。Windows 上如果前面用的是 `py -3`，下面两行也要把 `python` 换成 `py -3`。

```sh
python -m pip install -r requirements-live.txt
python connect.py
```

如果没有图形窗口，运行 `python connect.py --text`，按提示拖入或粘贴作品路径。输错后可再次输入。看到合成结果后，只有输入 `1` 才会查找来源。空行或 `q` 可取消。也可用 `python connect.py --text "我的游戏.html"` 直接指定作品。终端模式不依赖 Tk。

用脚本传入作品路径时，优先把路径作为参数。通过管道输入时请使用 UTF-8，带或不带 BOM 均可。连接器先按 UTF-8 读取路径，解码失败时再按当前输入流的编码读取。

## 看懂游戏里的信号

- 每秒计算一次所选通道去均值后的均方根振幅。取连续五个有效值的平均，除以 50 µV，最高为 1。分数达到门槛才得星。动作或电极变化也可能影响分数，请勿把它解释为注意力或真实识别率。
- 信号中断或读数异常会清空计分窗口。失联时不会切回模拟或自动改用其他来源。先检查 Studio 和通道，再重新开始。
- 本机连接器只在回环地址提供临时页面。页面接收分数和窗口状态，原始样本、来源 ID 和通道名不随游戏帧发送。LSL 共享范围由发送端和网络设置决定。来源 ID、临时地址和记录请留在本机。
- 需要多目标控制时，请使用 [SSVEP 翻页器与四向控制项目](https://github.com/Jokersama2021/MyNur-DSH#直接用-python)。这两款网页游戏使用单通道振幅控制。

## English

Have a lighthouse or racer project from DSH, MCP, Python or the example games ZIP? Select the original `index.html` in Connect. You can inspect the project directly without copying it through the Lab.

On Windows, extract the entire ZIP and open PowerShell in the folder containing `connect.py`. Run `py -3 --version`, `py -3 connect.py --check`, then `py -3 connect.py --gui`. Choose a downloaded game, even if renamed, instead of the Lab, a classroom page or the ZIP. Quote each full path when running from another folder. Use `--text` without a filename to paste a path and retry if necessary.

Unzip to a new folder. Open the Lab HTML, customize a game and download it. Standalone games use simulated input. With Python 3.10+, run `python connect.py --check` and `python connect.py --inspect "your-game.html"` for offline checks. For live input, install the optional requirements and a working liblsl. Verify the device and signal quality in Studio. Enable LSL only with permission on a trusted network. Run `python connect.py`, choose the exported game and explicitly select the exact source and EEG channel. The controls are in Chinese. Press Start in the game to receive input. Stop the connector before impedance tests and turn off sharing in Studio afterwards. The displayed score is a five-second amplitude measure. Keep the local URL and source ID private.
