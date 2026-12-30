# MyNur 课堂工作台 · Classroom workspace

对应产品源码 [82f3514d](https://github.com/Jokersama2021/MyNur-DSH/commit/82f3514da2ba127083b6ba7264d407afe2550bee)，候选版 0.3.3-rc.1。所有练习都用合成信号，无需账号或设备。讲义、图解与演示结果固定在这一版课堂内容。这里不包含已安装的插件或个人作业。

## 上手速查 · Quick start

请从下方链接单独下载速查页。课堂 ZIP 不含这两份 PDF。中文在第 1 页，英文在第 2 页，按需打印一页即可。

Download these guides separately using the links below. The classroom ZIPs omit both PDFs. Print page 1 for Chinese or page 2 for English.

- [记录单保存与续填 · Save and reopen a worksheet](Worksheet-Quick-Start.pdf) — 学生可直接使用，不含答案。For students, without answers.
- [核对已有作品 · Check an existing project](Project-Check-Quick-Start.pdf) — 选对游戏或 SSVEP 项目目录，或者单独检查工坊导出的 HTML。Choose a game or SSVEP folder, or inspect a single HTML file.

## 直接投屏与打印 · Ready-to-use PDFs

点开文件即可预览或下载，无需 Python。向全班投屏请选择第一行。先写下预测，再用下方互动练习验证。

Open a PDF to preview or download it. No installation is needed. Project the questions and let students record predictions before testing them in the interactive lesson.

| 用途 · Use | 中文 | English | 打印 · Print |
| --- | --- | --- | --- |
| 投屏，不含答案 · Project without answers | [五道提问](Teacher/Questions-zh.pdf) | [Five questions](Teacher/Questions-en.pdf) | A4 横向 · Landscape |
| 学生填写 · Students | [空白预测记录单](Student/预测记录单.pdf) | [Blank worksheet](Student/Student-Worksheet.pdf) | A4 纵向 · Portrait |

**教师备课专用，首页含答案。** [打开 12 页教师讲义](Teacher/MyNur-教师讲义.pdf)。请先切换到上方的五道提问，再分享屏幕。

**Teacher only.** The Chinese handout above includes results on the first page. Switch to the questions before sharing your screen.

## 生成互动课堂材料

在仓库根目录用 Python 3.10 或更高版本运行。请给输出目录取个新名字，不要提前创建。路径含空格时请加引号，例如 `"dist/课堂 2"`。请先构建再打开页面，源码目录里不放生成的 ZIP 和游戏运行文件。

若 Windows 上的 `python` 打开商店，请在 PowerShell 中把命令开头的 `python` 换成 `& '已安装的 python.exe 完整路径'`，保留原参数。

```sh
python -B teaching/build.py dist/lesson
```

如果想在本机直接试课，用下面这条命令。它仍会生成两份 ZIP，还会在新目录里放好可直接打开的页面。

```sh
python -B teaching/build.py dist/preview --unpack
```

构建不会自动启动浏览器。请在 `dist/preview` 下打开 `Student/00-Open.html` 或 `Teacher/Start-Teacher.html`。

1. 只把 `MyNur-Student-Kit-82f3514d.zip` 发给学生。完整解压后打开 `00-Open.html`，先开一份记录单，再做练习。再次点入口会打开空白页，作答请切回原标签页。
2. 教师完整解压 `MyNur-Handouts-82f3514d.zip`，打开 `Start-Teacher.html`。投屏前点「只投问题」。方向键翻页，B 暂时黑屏。也可选用五题中英文 PDF。
3. 先猜 83% 和 84% 各能拿几颗星，再玩两局「综合演示」。讲义与图解含答案，分发前请核对文件名。

### 给学生发哪一份？

在工作台最外层点「保存学生练习包」，或在教师首页点「保存学生包」。两处下载的是同一份 `MyNur-Student-Kit-82f3514d.zip`。发给学生前，确认解压后能看到 `00-Open.html`。

`Offline/从这里开始.html` 中的「下载学生包」提供另一套基础练习 `MyNur-Students-0.3.3-rc.1.zip`，其中没有本课的预测记录单和两局灯塔。

### 课后续填记录单

学生在 HTML 记录单中点「保存草稿」，确认浏览器已下载 JSON 后再关闭。下次打开记录单，点「打开草稿」选回这份文件。如果当前页有作答，需要先确认替换。继续编辑前可撤销导入。草稿限 512 KB，不会自动保存。请勿填写个人信息或转发草稿。打印或另存 PDF 时选全部页面，并关闭页眉页脚。PDF 仅供阅读和打印。

## 可选的完整工作台

需要 DSH 和 MCP 工具时，在同一份源码的根目录运行下面的命令。需要本机已安装 npm。脚本会在私有临时目录中把插件文件副本的权限统一为 `0644`，离线运行 `npm pack --ignore-scripts` 并核对 SHA-256。不会修改源码权限、安装插件或向市场提交内容。

```sh
python -B teaching/build.py dist/workspace --pack-plugin --unpack
```

直接打开 `dist/workspace/00-Start.html`。也可将 `MyNur-Workspace-82f3514d.zip` 完整解压到新目录，打开最外层的 `00-Start.html`。接入工具前请读 `Offline/本机接入.txt`。

已有插件包时，将 `--pack-plugin` 换成 `--plugin dsh-mynur-0.3.3-rc.1.tgz`。与 `build.py` 中的哈希一致时无需 npm。若仅因源码权限较严而产生差异，脚本会用本机 npm 从源码重建并比对，只分发与原哈希完全一致的包。原文件保留不动。其他内容差异会中止构建。

若构建失败，请核对源码版本和 npm 环境。已实测 Node.js 22.24.0 和 npm 10.9.9。只需课堂材料时，去掉插件参数即可生成学生包和教师包。每个 ZIP 都有独立的 SHA-256 清单。

### 核对自己的作品

完整工作台首页展开「核对已有作品」。按文件夹类型选择游戏或 SSVEP，填作品短名。页面只在本地生成核对请求。检查文字，再复制到已经接入 MyNur 的客户端。若复制受限，可选中请求手动复制。

只拿到工坊导出的单个 HTML 时，选「单个 HTML」，按说明用 Connect 离线核对。不要从文件名猜项目短名。

## English

Run the first command from the repository root with Python 3.10 or later. Choose a folder that does not exist yet. Put paths with spaces in quotes, for example `"dist/My Lesson"`. If `python` opens the Microsoft Store, replace it in PowerShell with `& 'full path to your installed python.exe'` and keep all arguments. Distribute only the student ZIP. Extract the entire archive and open `00-Open.html`. Keep one worksheet tab open while trying the activities. Reopening the link starts a blank copy.

**Which ZIP should I share?** Choose **Save the student ZIP** on the outer workspace page or **Save student kit** on the teacher page. Both give you `MyNur-Student-Kit-82f3514d.zip`. Check for `00-Open.html` after extraction. The separate `MyNur-Students-0.3.3-rc.1.zip` in `Offline` contains basic activities and omits this lesson’s worksheet and both Lighthouse rounds.

**Resume later.** In the HTML worksheet, select **Save draft**. Check for the downloaded JSON file before closing. Use **Open draft** to continue. Replacing existing answers requires confirmation. You can undo the import until your next edit. Drafts have a 512 KB limit. There is no autosave. Leave out personal details and keep drafts private. Print all pages with headers and footers off. PDFs cannot be imported.

Teachers open `Start-Teacher.html` in the extracted handouts, choose English and select **Present questions** before sharing their screen. Use the arrow keys to navigate and B to blank the screen. The two question PDFs are also safe to project. The illustrated guide and teacher handout include answers.

Add `--unpack` to open `Student/00-Open.html` and `Teacher/Start-Teacher.html` directly in the new output folder. The ZIPs are still included.

For the full workspace, run `python -B teaching/build.py dist/workspace --pack-plugin --unpack`. This runs npm offline on private copies with mode `0644`, leaving source permissions intact. Open `dist/workspace/00-Start.html` or extract the entire `MyNur-Workspace-82f3514d.zip` and open the outermost `00-Start.html`. Read the bilingual setup guide in the Offline folder before configuring a client. Setup is optional and no hardware is used for this lesson.

If you already have the plugin, replace `--pack-plugin` with `--plugin dsh-mynur-0.3.3-rc.1.tgz`. An exact SHA-256 match needs no npm. For restricted read permissions, the builder can compare the supplied archive with an offline rebuild from source. Only the pinned bytes are distributed. Other content changes fail the build. The tested versions are Node.js 22.24.0 and npm 10.9.9. Omit both plugin options to build the handouts alone.

Open **Check an existing project** on the workspace home page. Choose the folder type and enter its short ID. This prepares text locally. Check the request and copy it to your configured MyNur client. If you have a standalone Workshop file, choose **One HTML file** for offline Connect instructions.

The games, guide and handouts use the repository's [license](../LICENSE) and [notice](../NOTICE).

## 离线回归 · Offline checks

在仓库根目录运行。浏览器检查需本机已有 Node.js、可由脚本加载的 `playwright-core` 和 Chrome 或 Edge。将示例中的浏览器路径换成本机可执行文件的完整路径。以下示例假定完整工作台已解压至 `dist/workspace`。

Run from the repository root. Browser checks use a locally available Node.js, `playwright-core` and a Chromium browser. Replace the example executable path. Use an extracted workspace for both checks, or run the worksheet check alone with an extracted student folder.

```sh
python -B -m unittest discover -s teaching
node teaching/check-worksheet.mjs dist/workspace/Student "C:/Program Files/Google/Chrome/Application/chrome.exe"
node teaching/check-review.mjs dist/workspace "C:/Program Files/Google/Chrome/Application/chrome.exe"
```
