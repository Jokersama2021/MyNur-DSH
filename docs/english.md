# MyNur for DeepSeek Harness

Build two offline signal games and use the same frame format in your own Python apps. This community plugin uses synthetic input by default.

[Download the plugin](https://github.com/Jokersama2021/MyNur-DSH/releases/download/v0.1.0/dsh-mynur-0.1.0.tgz) · [Play the games](https://github.com/Jokersama2021/MyNur-DSH/releases/download/v0.1.0/MyNur-Games-0.1.0.zip) · [中文](../README.md)

## Play or generate

Extract the games ZIP and open either `index.html`. In the lighthouse game, move the beam with a tap or the arrow keys. In the racer, use Left/Right or A/D to collect crystals. The signal earns stars in both games. The games have a Chinese interface.

To use the plugin, install Python 3.10+ and [DeepSeek Harness](https://github.com/deepseek-ai/deepseek-harness). Tested with DSH 0.4.0-rc.1.

Alternatively, enable custom plugin indexes in the experimental plugin settings. Add the following project-maintained index in Discover and search for `MyNur`. This option requires Git and network access and pins version 0.1.0.

```text
https://raw.githubusercontent.com/Jokersama2021/MyNur-DSH/refs/tags/market-v0.1.0/index.json
```

For a local install, run this command from the download directory and restart the same profile. Substitute `sdk` for `web` if needed.

```sh
dsh plugin --profile web add ./dsh-mynur-0.1.0.tgz
```

Try asking DSH to do the following.

> Use MyNur to create a lighthouse game named nightport. Use the sunset palette, five stars and a threshold of 0.6. Validate it and compare the steady and dropout simulations.

Open `~/MyNur/Projects/nightport/index.html`. The default configuration reaches the goal after nine seconds of steady input and seventeen seconds with a simulated dropout. Existing projects are never overwritten. The optional `mynur-develop` skill guides the host through four tools under `mcp__mynur__`. They list templates, create an offline project, validate saved content against installed templates and simulate synthetic input. No hardware or account is required to run the standalone games.

Set `MYNUR_HARNESS_PYTHON` to an absolute interpreter path or `MYNUR_HARNESS_OUTPUT` to an absolute output directory before starting DSH if needed. Uninstall with `dsh plugin --profile web remove dsh-mynur`. The projects remain on disk.

## Build an app

From a source checkout, try these examples. Python's standard library is enough.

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

## Optional live input

In [Studio](https://mynur.tech/download/), use a simulated device first and explicitly share one EEG channel via LSL. Only share on a trusted network with permission. Install the optional dependencies and a compatible [liblsl](https://github.com/sccn/liblsl/releases) if your platform requires it. Replace the placeholders with the exact ID and channel displayed locally.

```sh
python -m pip install -r requirements-live.txt
python mynur_signal.py --list
python play_live.py ./games/harbor --source-id "SOURCE_ID" --channel "CH1"
```

For Python integration use `mynur_signal.frames(source_id, channel)` with `contextlib.closing`. Keep callbacks short. The local game launcher serves only the verified game on loopback. LSL itself can be visible on the local network. Press Ctrl+C to quit and turn off sharing in Studio. The four DSH tools never read live EEG. Your host may send prompts, titles and tool outputs to its configured model.

Live levels average five consecutive one-second, mean-centered RMS values, scaled by 50 µV and capped at 1. Movement and noise affect the result. Use this for interaction only. It cannot establish attention, emotions or a medical diagnosis.

The [Apache 2.0 license](../LICENSE) covers the contents of this plugin repository. MyNur Studio and Nur are distributed separately.
