# SPDX-License-Identifier: Apache-2.0
"""Build the two offline example ZIPs in a new directory, with no Git or DSH access."""

import argparse
from io import BytesIO
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile, ZipInfo, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from projects import ToolError, run_tool
from ssvep_projects import run_ssvep_tool
from tools.build_mcp import (
    BundleError, _bundle_error, _configure_output, _output_directory, _publish_archive, _read, _version,
)


GAMES = """星港灯塔和逐光飞车

解压后分别打开 harbor/index.html 和 speed/index.html，无需安装、登录或联网。
灯塔用方向键或点海面转动光束。赛车用左右键或 A、D 变道，收集光晶。
先选「稳定信号」，再试灯塔的「中途断流」和赛车的「模拟 · 信号中断」。
连续收到五秒有效输入才开始计分。星星由合成信号驱动，不代表个人状态。

Open harbor/index.html or speed/index.html. Steer with arrow keys or tap.
Both games run offline in Chinese with synthetic input. No hardware required.
"""

SSVEP = """四向移动和双目标翻页

请先解压。任选 compass（棋盘）或 book（雨夜书店），在该目录打开终端，依次运行
python selftest.py
python main.py
python main.py --scenario dropout

使用 Python 3.10 或更新版本。部分系统需将 python 换成 python3。
无需安装 DSH。默认只用合成信号，不打开网络或设备，不显示闪烁图案。
改 config.json 换参数，改 controls.py 换动作。两个目录里的 README.md 都有实验步骤。

Extract the ZIP, open a terminal in compass or book, then run the commands above.
Standalone Python 3.10+ examples with synthetic input and a Chinese terminal UI.
See docs/english.md in the source repository for the experiment walkthrough.
"""


def archive(directory, note):
    data = BytesIO()
    with ZipFile(data, "w") as output:
        def add(name, data):
            info = ZipInfo(name)  # stable timestamp across rebuilds
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            output.writestr(info, data, compress_type=ZIP_DEFLATED)

        add("README.txt", note.encode("utf-8-sig"))
        for item in sorted(directory.rglob("*")):
            if item.is_file():
                add(item.relative_to(directory).as_posix(), item.read_bytes())
    with ZipFile(data) as check:
        if check.testzip() is not None:
            raise BadZipFile("Example archive failed verification.")
    return data.getvalue()


def build(output):
    version = _version()
    # Source previews may be built before a release tag exists.
    ref = "main" if "-" in version else "v" + version
    footer = f"\nhttps://github.com/Jokersama2021/MyNur-DSH/tree/{ref}\n"
    with TemporaryDirectory() as folder:
        games = Path(folder).resolve() / "games"
        apps = games.parent / "apps"
        for name, style, palette in (("harbor", "lighthouse", "aurora"), ("speed", "racer", "sunset")):
            run_tool(games, "create_project", {
                "project_id": name, "template_id": style, "config": {"palette": palette},
            })
            run_tool(games, "validate_project", {"project_id": name})
        for filename in ("LICENSE", "NOTICE"):
            (games / filename).write_bytes(_read(filename))
        for name, preset in (("compass", "grid"), ("book", "reader")):
            run_ssvep_tool(apps, "create_ssvep_project", {"project_id": name, "preset": preset})
            run_ssvep_tool(apps, "validate_ssvep_project", {"project_id": name})
        game_zip = archive(games, GAMES + footer)
        app_zip = archive(apps, SSVEP + footer)

    directory = _output_directory(output, fresh=True)
    try:
        _publish_archive(directory / f"MyNur-Games-{version}.zip", game_zip)
        _publish_archive(directory / f"MyNur-SSVEP-{version}.zip", app_zip)
    except (OSError, ValueError) as error:
        raise BundleError(f"{_bundle_error(error)} 示例包未全部生成，请勿交付本批文件。保留已有文件，换一个新目录重试。") from None


if __name__ == "__main__":
    _configure_output()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="new directory for both archives")
    args = parser.parse_args()
    try:
        build(args.output)
    except (OSError, ValueError, BadZipFile, ToolError) as error:
        parser.error(_bundle_error(error))
