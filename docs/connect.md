# 用自己的游戏接入 MyNur Studio

**先离线玩。** 在工坊里改名字、得星门槛和通关目标，点「下载作品」。双击下载的 HTML 就能用合成分数试玩。想继续修改，回到工坊点「重新编辑」（0.3.2）或「打开作品」（0.3.3-rc.1），选下载的文件。窄窗口里的「打开作品」和「下载作品」会简写成「打开」和「下载」。全程不需要 Python 或设备。

## 选哪个连接器

已有 0.3.3-rc.1 连接包时，直接使用随包的 `connect.py` 即可。下表也列出正式版能打开的作品。

| 手里的游戏 | 选哪个版本 | 打开哪个文件 |
| --- | --- | --- |
| 工坊下载的作品 | [正式版 Connect 0.3.2](https://github.com/Jokersama2021/MyNur-DSH/releases/download/v0.3.2/MyNur-Connect-0.3.2.zip) | 下载的游戏 HTML |
| 正式版项目、示例包的 `harbor` 和 `speed`、「改一局」的灯塔 `tide` | Connect 0.3.2 或 0.3.3-rc.1 | 对应文件夹的 `index.html` |
| 「改一局」飞车原作，保留 84.00001% | Connect 0.3.3-rc.1 候选包或[固定源码 a036811](https://github.com/Jokersama2021/MyNur-DSH/archive/a036811605e8a824fb35edf710cbcfd987cd541e.zip) | `sprint/index.html` |

**正式版打不开飞车原作？** 改名或选整个目录都无效。要保留原门槛，解压上表中的候选包或源码，用该目录里的 `connect.py` [直接核对原作](#从终端核对作品)，无需再按包内旧链接下载源码。也可以另存一份 84% 的副本给正式版用。

1. 打开「改一局」解压目录里的 `Lab.html`。Connect 0.3.2 报错页的「打开作品工坊」会启动旧工坊，无法导入项目原件。
2. 点「打开作品」，选 `sprint/index.html`。确认接受 84% 后，点「使用副本」。
   若看到「替换草稿」，先点「保留草稿」，切到「逐光飞车」并点「下载作品」。在下载列表确认完成后，再点「打开作品」，选 `sprint/index.html`，点「替换草稿」。
3. 点「下载作品」保存 84% 副本。回到 Connect 0.3.2，点「选择游戏 HTML」，选刚下载的副本并核对标题和门槛。

**取整可能改变成绩。** 综合模拟中，飞车原作得 4 星，84% 副本在第 26 秒集齐 5 星。灯塔从 81.8% 变为 82% 后，达标时间从第 22 秒变为第 23 秒。

离线核对无需安装 DSH、配置 MCP 或登录模型。要接入设备，另行安装 [MyNur Studio](https://mynur.tech/download/)。

## Windows 第一次打开

1. 右键单击下载的 ZIP，选「全部解压」到新目录。打开能看到 `connect.py` 的那一层文件夹。
2. 已有游戏可跳过这一步。使用 Connect ZIP 时，双击随包的 `MyNur-Lab-*.html`，改好游戏后点「下载作品」，记下下载位置。连接包不含构建脚本。

   若使用上表的固定源码，可在源码根目录打开 PowerShell，运行 `py -3 -IBS tools/build_classroom.py --remix ./dist`，解压 `dist` 下的体验包获得 `Lab.html` 和两款原作。没有 `py` 时将 `py -3` 换成 `python`。已有同名 ZIP 时可改用 `./dist2`。正式版 0.3.2 源码不含 `--remix`。
3. 要核对作品或连接设备，请回到含 `connect.py` 的文件夹。在文件资源管理器地址栏输入 `powershell` 并按回车，逐行运行下面的命令。若双击脚本后窗口一闪就关，用这个方法就能看清提示。

```powershell
py -3 --version
py -3 .\connect.py --check
py -3 .\connect.py --gui
```

第一行应显示 Python 3.10 或更新版本。找不到 `py` 时，可以把这三行里的 `py -3` 换成 `python`。如果两个命令都不可用，仍可直接打开游戏离线玩。第二行显示 `MyNur Connect OK` 表示连接包自检通过，未检查设备或可选依赖。第三行打开选择窗口。只有图形窗口需要 Tk。没有 Tk 时可用下文的 `--inspect` 核对作品或 `--text` 连接。

还没有游戏？打开课堂包的 `Lab.html` 或连接包的 `MyNur-Lab-*.html`，点「下载作品」。回到 Connect，选择刚下载的 HTML。

在 MyNur Connect 窗口点「选择游戏 HTML」，核对游戏标题、门槛和目标。四组 36 秒合成预测显示第几秒集齐目标星数，未达标时显示所得星数。离线试玩请双击游戏 HTML。

**当前源码窗口**按游戏菜单显示场景。灯塔依次为「综合演示、稳定信号、质量较差、中途断流」，飞车为「混合信号、稳定信号、质量不佳、信号中断」。终端按「稳定、综合、质量异常、断流」排列。请按场景名核对。用 0.3.2 时，选好游戏后在核对区找「综合」，对应新版首行。

**看到「离线核对完成」时**，对照「所选文件」和配色。小窗口会先显示设置和合成结果，按 Page Down 或向下滚动可查看完整标题和文件名。这里只显示文件名，不显示父目录。同名时点「换个游戏」，从确认过的目录重选。点默认按钮「完成并关闭」即可。正式版 0.3.2 和早期候选版核对后直接关窗，无需点「查找 LSL 来源」。

| 遇到的情况 | 下一步 |
| --- | --- |
| 选到了工坊或课堂包里的 `00-Start.html`、`Replay.html` | 打开工坊，课堂包里叫 `Lab.html`。点「下载作品」后选新下载的 HTML。 |
| 文件改名了，或文件名里有一串数字、字母或 `(2)` | 可以直接选。文件移动或内容改变后请重选。 |
| 换文件后提示「未更换作品」 | 仍显示上次的作品，请点「换个游戏」重选。没有这个按钮时请重新选择游戏。 |
| 窗口放不下全部文字 | 两版均可用下方的终端命令核对。0.3.3-rc.1 也可以拉大窗口，或用滚轮、Page Up 和 Page Down 查看。 |
| 查找失败或没有来源 | 查找失败先检查可选依赖。没有来源时核对 Studio 的共享、来源 ID 和通道单位。点「重新查找」重试，或点「返回核对」回到离线结果。旧窗口用「查找 LSL 来源」重试。 |

## 从终端核对作品

在含 `connect.py` 的目录使用 Python 3.10 及以上版本。macOS 和 Linux 可以将 `python` 换成 `python3`。

```sh
python connect.py --check
python connect.py --inspect "我的游戏.html"
```

把第二行引号里的文件名换成**游戏**路径。跨目录时请用完整的本地路径，避免使用 `..`。也可以传入原项目目录。如果改过目录名，直接选择其中的 `index.html`。第一行只检查安装，第二行才会显示所选游戏的标题、门槛、目标和四组 36 秒合成结果。两步均不连接设备。在断流场景里，恢复后需要重新攒满五秒有效输入。

**查看副本所需的设置。** 若 `python connect.py --help` 列出 `--show-settings`，可用 `python connect.py --inspect "我的游戏.html" --show-settings`。该选项在默认报告后列出模板和配色，括号内是参数值。若原作门槛不是整数百分比，还会列出可直接复制的 `threshold`。旧版没有此选项时，可在工坊重新打开下载的作品确认配色。短名只取自文件，不能据此认定 MCP 或 DSH 中有对应项目。要另建副本，请看同版源码构建的 MCP 包的 `README.md` 中「只有工坊下载的 HTML」。

**离线试算。** 先运行 `python connect.py --help`，确认列出下面两个选项。固定源码 `a036811` 支持这两个选项，正式版 0.3.2 和早期候选版不支持。把 `作品.html` 换成游戏文件路径。

```sh
python connect.py --inspect "作品.html" --preview-threshold 0.84 --preview-goal 5
```

两个选项仅限 `--inspect`。门槛为 0–1（0.84 即 84%），目标为 1–20 的整数。省略一项就沿用原值。原报告后追加四组试算，不改作品，也不连接设备。当前源码在每行括号内列出原作结果。

上例同时指定了门槛和目标。若原作目标是 6 星，只把门槛调到 84%，「综合」得 5 星，仍未达标。目标改为 5 星时，第 26 秒达标。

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

如果没有图形窗口，运行 `python connect.py --text`，按提示拖入或粘贴作品路径。路径输错后，0.3.2 需重新运行命令，0.3.3-rc.1 可直接重输。看到合成结果后，只有输入 `1` 才会查找来源。空行或 `q` 可取消。也可用 `python connect.py --text "我的游戏.html"` 直接指定作品。终端模式不依赖 Tk。若查找失败或没有可用来源，终端模式会退出。排查后重新运行同一条命令即可。

用脚本传入作品路径时，优先把路径作为参数。0.3.3-rc.1 支持通过管道输入 UTF-8 路径，带或不带 BOM 均可。解码失败时会再按当前输入流的编码读取。

## 看懂游戏里的信号

- 每秒计算一次所选通道去均值后的均方根振幅。取连续五个有效值的平均，除以 50 µV，最高为 1。分数达到门槛才得星。动作或电极变化也可能影响分数，请勿把它解释为注意力或真实识别率。
- **信号短暂中断或读数异常**时暂停计分。连接还在，信号恢复后会自动预热。失联时不会切回模拟或自动改用其他来源。
- **连接断开**时，先检查 Studio 和通道。看到「连接已断开」就点「继续领航」或「继续比赛」。在 0.3.2 和旧源码 7884c8f 中，若信号一直未恢复且按钮仍显示「暂停领航」或「暂停比赛」，先点暂停，再点继续。继续会保留已有星数，连续 5 秒输入有效后才恢复计分。点「重新开始」会清零。
- **游戏中打开灯塔说明**会暂停领航。关闭说明后，若按钮显示「继续领航」，请点一下。0.3.2 和旧源码 7884c8f 在页面保持可见时会自动继续。
- 本机连接器只在回环地址提供临时页面。页面接收分数和窗口状态，原始样本、来源 ID 和通道名不随游戏帧发送。LSL 共享范围由发送端和网络设置决定。来源 ID、临时地址和记录请留在本机。
- 需要多目标控制时，请使用 [SSVEP 翻页器与四向控制项目](https://github.com/Jokersama2021/MyNur-DSH#直接用-python)。这两款网页游戏使用单通道振幅控制。

## English

If you already have Connect 0.3.3-rc.1, use its `connect.py` for all the games below. For stable games and Lab downloads, you can also use [Connect 0.3.2](https://github.com/Jokersama2021/MyNur-DSH/releases/download/v0.3.2/MyNur-Connect-0.3.2.zip). Select the game HTML or the project's `index.html`. The Remix lighthouse original (`tide`) works directly.

To keep the racer's exact **84.00001%** threshold, open `sprint/index.html` with Connect 0.3.3-rc.1. Use the candidate Connect ZIP if you have it, or extract the [pinned source ZIP (a036811)](https://github.com/Jokersama2021/MyNur-DSH/archive/a036811605e8a824fb35edf710cbcfd987cd541e.zip) and run the commands below from the extracted folder containing `connect.py`. Use that copy of the script even if the bundled guide links to an earlier archive.

Double-click a downloaded game to play it. To edit it again, open `MyNur-Lab-*.html` from the Connect ZIP, click 重新编辑 (0.3.2) or 打开作品 (0.3.3-rc.1) and select the game.

Only the source archive includes the build scripts. To build the examples from the pinned source, run `python -IBS tools/build_classroom.py --remix ./dist` and extract the resulting ZIP. Use a new output folder such as `./dist2` if that ZIP already exists. The 0.3.2 source does not have `--remix`.

Connect 0.3.2 rejects the original racer. The editor linked on its error screen cannot import project originals. To make an **84%** copy, open `Lab.html` in the extracted Remix folder.

1. Click 打开作品, select `sprint/index.html` and choose 使用副本 (Use copy).
2. If you see 替换草稿 (Replace draft) instead, click 保留草稿 (Keep draft). Switch to 逐光飞车 and click 下载作品. Confirm the download finished, then use 打开作品 to select `sprint/index.html` again and choose 替换草稿.
3. Click 下载作品 to save the 84% copy. Select that download in Connect and check the title and threshold.

In the mixed simulation, the original earns four stars while the 84% copy earns its fifth at 26 seconds. The lighthouse changes from 81.8% to 82%, moving the fifth star from 22 to 23 seconds.

On Windows, extract the entire ZIP and open PowerShell in the folder containing `connect.py`. This also keeps messages visible if double-clicking the script closes the window immediately. Run `py -3 --version`, `py -3 connect.py --check`, then `py -3 connect.py --gui`. Only the graphical window needs Tk. Without it, use `--inspect` to check the game or `--text` to connect. Quote each full path when running from another folder. Avoid `..` in the game path. If you renamed the project folder, select the `index.html` inside it. Use `--text` without a filename to paste a path. If the file is rejected, run the command again on 0.3.2 or enter another path on 0.3.3-rc.1. If the search fails or finds no usable source, text mode exits. Check sharing and the optional dependencies, then run the command again.

Need a game first? Open `Lab.html` from the Classroom ZIP or `MyNur-Lab-*.html` from the Connect ZIP. Click 下载作品 (Download game), then select the downloaded HTML in Connect.

In MyNur Connect, click 选择游戏 HTML and check the game title, threshold and goal. Each 36-second simulation shows when you reach the goal or how many stars you earn if you fall short. Double-click the game HTML to play offline.

**The current source build** uses the game menu labels for mixed, steady, poor quality and dropout. The lighthouse shows 综合演示, 稳定信号, 质量较差 and 中途断流. The racer shows 混合信号, 稳定信号, 质量不佳 and 信号中断. Terminal reports list 稳定 (steady) before 综合 (mixed), followed by 质量异常 and 断流. Match rows by name. In 0.3.2, look for 综合 in the results after selecting a game. It matches the first row in the new window.

**If you see 离线核对完成**, check 所选文件 (selected filename) and the palette. The window omits the parent folder. For identical filenames, use 换个游戏 (Change game) to select the file from the intended folder. 未更换作品 means the previous game is still selected. The default button 完成并关闭 (Finish and close) ends the check. On 0.3.2 and earlier candidate builds, close the window without clicking 查找 LSL 来源.

With Python 3.10+, run `python connect.py --check` to test the installation and `python connect.py --inspect "your-game.html"` to check your own game offline. Standalone games use simulated input.

**Check settings for a copy.** If `python connect.py --help` lists `--show-settings`, run `python connect.py --inspect "your-game.html" --show-settings`. This adds the template and palette to the default report, with parameter values in parentheses. For fractional percentages it also shows the original `threshold` to copy. On older versions without this option, reopen the downloaded game in the workshop to check its palette. The ID comes from the file alone. It cannot identify a matching MCP or DSH project. To make a copy, see “Only have a workshop HTML download?” in the matching MCP package’s `README.md`.

**Offline preview.** Run `python connect.py --help` first and check for both options below. The pinned source `a036811` supports both options. Version 0.3.2 and early candidate builds lack them. Replace `作品.html` with the path to your game.

```sh
python connect.py --inspect "作品.html" --preview-threshold 0.84 --preview-goal 5
```

Both options require `--inspect`. The threshold ranges from 0 to 1 (0.84 means 84%). The goal is an integer from 1 to 20. Omit either option to keep its original value. Four preview results follow the original report. The current source build shows the original result in parentheses on each preview line. The file stays unchanged and no device is contacted.

The example sets both options. With a six-star goal, changing only the threshold to 84% earns five stars in 综合 (Mixed), one short. With a five-star goal, the game finishes at 26 seconds.

For live input, install the optional requirements and a working liblsl. Verify the device and signal quality in Studio. Enable LSL only with permission on a trusted network. Run `python connect.py`, choose the game and click 查找 LSL 来源 (Find LSL sources). If the search fails, check the optional dependencies. If no source appears, check sharing, the source ID and channel units. Click 重新查找 (Retry) or 返回核对 (Back to offline results). Older windows use 查找 LSL 来源 to retry.

Verify the full source ID and EEG channel in Studio, then click 打开游戏 (Open game). Press Start in the game to receive input. Stop the connector before impedance tests and turn off sharing in Studio afterwards. The displayed score is a five-second amplitude measure. Keep the local URL and source ID private.

- **Brief signal gaps or poor readings** pause scoring. If the connection stays open, warm-up resumes automatically when the signal returns. The game never switches to simulated input or another source on its own.
- **Disconnected?** Check Studio and the channel. If you see 连接已断开, click 继续领航 or 继续比赛 (Resume). In 0.3.2 and the earlier build 7884c8f, if the signal stays down and the button still says 暂停领航 or 暂停比赛 (Pause), click it, then resume. Resume keeps your stars. Scoring needs five consecutive seconds of valid input again. Restart clears your stars.
- **Opening lighthouse help** pauses play. After closing it, click 继续领航 if shown. In 0.3.2 and the earlier build 7884c8f, play resumes automatically if the page stayed visible.
