# MyNur for DeepSeek Harness

Build standalone SSVEP control apps or two offline signal games. This community plugin uses synthetic input by default.

Downloads on this page use stable 0.3.2. It can check grid and reader projects created by the current 0.3.3-rc.1 source build. If an interim project returns `core_changed`, keep the original and [check it with the pinned source](mcp.md#check-an-existing-project).

[Offline game editor](https://github.com/Jokersama2021/MyNur-DSH/releases/download/v0.3.2/MyNur-Lab-0.3.2.html) · [MCP for Codex and other clients](mcp.md#quick-start) · [Download the plugin](https://github.com/Jokersama2021/MyNur-DSH/releases/download/v0.3.2/dsh-mynur-0.3.2.tgz) · [Play the games](https://github.com/Jokersama2021/MyNur-DSH/releases/download/v0.3.2/MyNur-Games-0.3.2.zip) · [中文](../README.md)

For a guided lesson in Chinese, [download the offline classroom kit](https://github.com/Jokersama2021/MyNur-DSH/releases/download/v0.3.2/MyNur-Classroom-0.3.2.zip). Extract the entire folder and open `00-Start.html`. The three short challenges include a teacher guide, an editor and a signal replay.

If you [build the classroom kit from the current source](develop.md#给班级分发), open `Lab.html` and raise the goal by one star. Click 对照四种信号 (Compare four signals). Switch between 原来 (Starting settings) and 现在 (Current) to see how long each signal takes to reach the goal. If the editor rounded the threshold on import, the starting settings are those of the rounded copy. The comparison leaves your draft and the game in progress unchanged. The 0.3.2 download does not have this comparison.

**Already have `MyNur-Offline-<version>.zip`?** Extract it fully and open `从这里开始.html` (Start here). On 动手体验 (Play), expand **English** for a browser-only walkthrough. Try the questions first, then expand **Lesson answers** to check your reasoning. Click 开始三道挑战 to open `Classroom/00-Start.html`.

<details>
<summary>Lesson answers</summary>

1. Each bar represents one second. Click a bar to inspect the score. Press − once to lower the threshold to 84% and earn star five at second 26. Click 挑战更早通关.
2. Find the highest whole percentage that earns five stars by second 22. At 81.8%, the score clears 81% but falls short of 82%. Set 81% and click 最后一题.
3. At second 15 the signal drops out. Even at 0%, a missing score earns no star. Choose 不能得星, then 用 81% 打开作品工坊 to edit your first game.

</details>

Under 教学资料 (Teaching materials), share only 学生包 with students. Keep the full collection and the classroom ZIP with `Teacher.txt` for yourself. Before sharing a printout, disable browser headers and footers and check that no local path appears.

The six-star chart on the home page is a separate preview. Choose a percentage and follow the link below the chart to try both games with six stars. In 综合演示 (Mixed), 83% earns all six at second 26. At 84% you get only five. The regular 作品工坊 link starts with 60% and five stars.

To build this kit from source, run `python -IBS tools/build_offline.py ./dist` with Python 3.10+ at the source root. The kit is unavailable in 0.3.2. Install the DSH plugin separately if needed.

Open the editor in your browser, choose a game and change its title (作品标题) or threshold (得星门槛). Drafts aren't saved automatically. Click 下载作品 (下载 on a narrow screen) to download the current game. If available, 核对下载 shows the latest request for each draft. Check the browser’s downloads to confirm the file was saved. If you edit both games, download each separately before leaving.

Double-click the downloaded HTML to play offline. To edit it again, return to the editor, click 重新编辑 (0.3.2) or 打开作品 (打开 on a narrow screen in 0.3.3-rc.1) and select the downloaded file. If you see 替换草稿, choose 保留草稿 (Keep draft) and download your edits first. Reopen the file and choose 替换草稿 (Replace draft) when ready. The editor uses Chinese labels and simulated input. No Python or hardware is required.

**Windows, offline kit only.** Under 开发工具 (Developer tools), extract the ZIP you need into a new folder. Use PowerShell and Python 3.10+. No client is required.

- **Check an existing game.** In the folder with Connect’s `connect.py`, use the last example (手里只有从工坊下载的 HTML). Replace the path inside the quotes with the full path to your game. For a project folder ending in `(2)`, point to its `index.html`. Keep `--inspect` with either version. Omit `--show-settings` on 0.3.2 and keep it on 0.3.3-rc.1. Don’t guess an MCP project ID from the filename.
- **New game project?** In the folder with MCP’s `server.py`, run command 1 (self-check, expect `OK`). If `harbor6` is taken, enter an unused name such as `harbor7` in 示例短名 (Example project ID). Only the examples in steps 2 and 3 change. The page does not check availability, create files or rename them. Run command 2. If it succeeds, open `index.html` at the path shown. Send step 3 only to an optional client, with `我的 作品` as its projects folder.

For an optional local LSL connection, [download Connect 0.3.2](https://github.com/Jokersama2021/MyNur-DSH/releases/download/v0.3.2/MyNur-Connect-0.3.2.zip) for stable games and exported copies. To keep the Remix racer's original 84.00001% threshold, [choose Connect 0.3.3-rc.1](connect.md#english). You can stop after the offline check. Use 完成并关闭 (Finish and close) if shown. For live input, click 查找 LSL 来源 and select the exact source and EEG channel. Signal reception starts when you press Start in the game.

## Play or generate

Extract the games ZIP and open either `index.html`. In the lighthouse game, move the beam with a tap or the arrow keys. In the racer, use Left/Right or A/D to collect crystals. The signal earns stars in both games. The games have a Chinese interface.

To use the plugin, install Python 3.10+ and [DeepSeek Harness](https://github.com/deepseek-ai/deepseek-harness). Tested with DSH 0.4.0-rc.1.

Alternatively, enable custom plugin indexes in the experimental plugin settings. Add the following project-maintained index in Discover and search for `MyNur`. This option requires Git and network access and pins version 0.3.2. The stable release has no previews. With a candidate build, check each tool for `preview` before comparing game rules, SSVEP actions or marked experiments.

```text
https://raw.githubusercontent.com/Jokersama2021/MyNur-DSH/refs/tags/market-v0.3.2/index.json
```

For a local install, run this command from the download directory and restart the same profile. Substitute `sdk` for `web` if needed.

```sh
dsh plugin --profile web add ./dsh-mynur-0.3.2.tgz
```

Try asking DSH to do the following.

> Use MyNur to create a lighthouse game in a folder named nightport. Use the sunset palette, an 85% threshold and a five-star goal. Validate it, then compare the mixed, steady, poor quality and dropout simulations. Report the stars and winning time for each. If a run falls short, tell me how many stars it missed.

In the mixed simulation, four valid scores reach 85% in 36 seconds, leaving you one star short. The other three runs finish at second 25. The DSH plugin and MCP server on the current main branch can [compare all four scenarios](mcp.md#quick-start) in one call. Version 0.3.2 and earlier candidates run them separately.

Try asking “What happens in the mixed scenario at 84%? Keep my original unchanged.” If the tool offers `preview`, the trial reaches five stars at second 26. The saved game still uses 85%.

Each returned `entry` is relative to your MyNur output folder, normally `~/MyNur/Projects/`. If `nightport` already exists, choose an unused name for the new game. Double-click `index.html` in the returned folder (`nightport` in this example). To retest an existing game, skip creation and use its saved threshold. The optional `mynur-develop` skill guides the host through eight tools under `mcp__mynur__`. They list templates, create an offline project, validate saved content against installed templates and simulate synthetic input. No hardware or account is required to run the standalone games.

If needed, set `MYNUR_HARNESS_PYTHON` to the absolute path of a local Python executable, such as `python.exe` on Windows. A folder or command line such as `py -3` won’t work. For a custom output folder, set `MYNUR_HARNESS_OUTPUT` to its absolute path. Restart DSH after changing either setting. Uninstall with `dsh plugin --profile web remove dsh-mynur`. The projects remain on disk.

**Existing project missing or different?** Two output folders can contain the same short name. Check the saved settings before simulating. On a mismatch or `not_found`, pause and check the project folder name and its parent locally. In DSH, an explicit `outputRoot` overrides `MYNUR_HARNESS_OUTPUT`. For direct MCP, check `--output-root`. If you change that setting, restart the same host. Validate the original short name again without creating a project.

## Build a standalone SSVEP project

Try this in DSH. If `book` already exists, ask to validate and simulate it without creating anything. For a new example, replace `book` below with an unused name.

> Make a MyNur two-target reader in a folder named book. Use 10 Hz for previous and 12 Hz for next. Check the project, try normal input and a dropout, then rehearse a marked experiment.

If `simulate_ssvep_project` offers `preview` in DSH or MCP, ask “Which synthetic commands change if I temporarily set `min_score` to 1?” This leaves the original untouched and does not measure human performance.

Open a terminal in the folder containing the returned `main.py`, normally `~/MyNur/Projects/book/` for this example. You can also [download the standalone examples](https://github.com/Jokersama2021/MyNur-DSH/releases/download/v0.3.2/MyNur-SSVEP-0.3.2.zip), extract the ZIP into a fresh folder and open a terminal in `book`. To create the reader from source instead, run these commands from the repository root. If `games/book` exists, choose a new name in both commands. Stop if creation fails.

```sh
python create_ssvep.py book --preset reader --output-root ./games
cd games/book
```

From the folder containing `main.py`, run this offline rehearsal with Python 3.10+. All scripts use UTF-8. The terminal interface and MCP tool descriptions are in Chinese. Use a new filename for each `--out` and update later commands to match. The scripts refuse to overwrite files.

If `controls.py` has been customized, review it locally before running `python main.py` or using live control. Until then, use `python selftest.py` or `python main.py --jsonl` for synthetic checks. Both skip the controller.

```sh
python selftest.py
python main.py
python main.py --scenario dropout --jsonl
python experiment.py plan --out plan.json
python experiment.py simulate --plan plan.json --out synthetic.json
python experiment.py validate --data synthetic.json --out report.json
python experiment.py fit --data synthetic.json --report report.json --out model.json
python experiment.py predict --model model.json --scores 0.1 0.8
```

Change target frequencies and channel labels in `config.json`. Replace the callbacks in `controls.py` to implement different actions. Use `--preset grid` for four directions. The four SSVEP tools are `create_ssvep_project`, `validate_ssvep_project`, `simulate_ssvep_project` and `rehearse_experiment`. They use installed code only. They never execute edited controls or read recordings.

Run `python selftest.py` after editing a configuration. It checks the current settings against four synthetic scenarios and exits with code 1 if any check fails. Use `--json` to inspect expected and actual commands. For the same check over MCP, pass `scenario=all` to `simulate_ssvep_project` and inspect `assessment.passed`. A successful tool call alone tells you only that the check ran. For the reader, keep `"adapter": "console"` and `"commands": ["previous", "next"]` in `config.json`. If you delete `commands`, a standalone self-test can pass with the default `left` and `right` actions.

The baseline uses training-free canonical correlation analysis. A separate nearest-centroid example requires marked trials from at least three runs. Each fold holds out an entire run. Abstentions count as errors. The demo requires 70% overall accuracy and at least 50% recall per class. A matching passing report is required to fit on all trials. The model is for offline predictions only. Synthetic scores do not establish real performance. A plan made with `--unmarked` cannot be used for supervised learning.

### Optional live input for the reader

1. In your reader folder, run `python -m pip install -r requirements-live.txt`. Make sure Python can load [liblsl](https://github.com/sccn/liblsl/releases).
2. Verify the connection and signal quality in Studio. Use normal acquisition only. With permission, share the required EEG channels via LSL on a trusted network. The default reader uses `CH1` and `CH2`.
3. Run `python main.py --list-sources`. Match `sample_rate_hz` and `channels` in `config.json` to your source. Replace `SOURCE_ID` below with its exact, unique ID.
4. Run `python experiment.py check --source-id "SOURCE_ID"`. This checks one received window. It cannot assess electrode contact. If the check fails, review the local suggestions, correct the settings and check again.

After a successful check, run `python main.py --live "SOURCE_ID"` for training-free control. To collect trial scores instead, create a fresh plan with the current settings. A plan made before a configuration change will fail validation.

```sh
python experiment.py plan --out live-plan.json
python experiment.py collect --plan live-plan.json --source-id "SOURCE_ID" --out local.json
```

Trial prompts request operator confirmation and reopen the subscription. Collection rejects samples predating the request, allowing for clock rounding of at most one microsecond. Labels represent planned targets. No stimulus is displayed and no onset is measured. For previously synchronized windows see `ssvep.collection.scores_from_epochs`. Stop the receiver before impedance checks. Turn off sharing afterwards. Keep IDs, trial features and models local.

## Build an amplitude-based app

Open a terminal at the repository root for these examples. Python's standard library is enough.

```sh
python create.py harbor --output-root ./games --threshold 0.4
python create.py track --template racer --palette sunset --output-root ./games
python examples/level_meter.py
python examples/signal_control.py
```

Replace the two callbacks below with your own UI code. The lamp has separate activation and release thresholds to limit flicker.

```python
from signals import timeline
from examples.signal_control import run_control

run_control(timeline("mixed"), lambda x: print(f"Level {x:.0%}"), lambda: print("Off"))
```

Every frame carries `tick`, `state`, `valid` and `score`. Use the normalized level only for `ready` frames with five valid seconds. Warming, poor quality and dropout produce a null score. Clear persistent controls when input is invalid or stops.

A [guided example](stage.md) in Chinese turns the grid into a classroom prompt deck by changing only `config.json` and `controls.py`.

## Verify the mapping

The offline classifier can learn reversed labels. Compare the single-window CCA mapping with the planned targets separately, including abstentions. For the reader, swap `frequencies_hz` to `[12, 10]` to reverse the mapping. Keep `commands` in the order `previous`, `next`.

The [offline replay](https://github.com/Jokersama2021/MyNur-DSH/releases/download/v0.3.2/MyNur-Replay-0.3.2.html) shows the synthetic decisions step by step. Download and open it locally. It does not read EEG or send commands.

The plugin can check intact 0.2.0, 0.2.1, 0.3.0 and 0.3.1 projects. Rehearsals use the current plugin with your saved configuration. To update the standalone code, create a separate project and copy your configuration and reviewed controller into it. Keep the original intact.

## Optional live input

These commands use one EEG channel for the browser game. Run them from the repository root after [creating `games/harbor`](#build-an-amplitude-based-app). For the reader, follow the [SSVEP instructions](#optional-live-input-for-the-reader).

Use normal acquisition only. Stop the receiver before impedance checks. A test signal can also trigger an action.

In [Studio](https://mynur.tech/download/), use a simulated device first and explicitly share one EEG channel via LSL. Only share on a trusted network with permission. Install the optional dependencies and a compatible [liblsl](https://github.com/sccn/liblsl/releases) if your platform requires it. Replace the placeholders with the exact ID and channel displayed locally.

```sh
python -m pip install -r requirements-live.txt
python mynur_signal.py --list
python play_live.py ./games/harbor --source-id "SOURCE_ID" --channel "CH1"
```

For Python integration use `mynur_signal.frames(source_id, channel)` with `contextlib.closing`. Keep callbacks short. The local game launcher serves only the verified game on loopback. LSL itself can be visible on the local network. Press Ctrl+C to quit and turn off sharing in Studio. The eight DSH tools never read live EEG. Your host may send prompts, titles and tool outputs to its configured model.

Live levels average five consecutive one-second, mean-centered RMS values, scaled by 50 µV and capped at 1. Movement and noise affect the result. Use this for interaction only. It cannot establish attention, emotions or a medical diagnosis.

The [Apache 2.0 license](../LICENSE) covers the contents of this plugin repository. MyNur Studio and Nur are distributed separately.
