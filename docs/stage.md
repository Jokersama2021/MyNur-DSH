# 把棋盘改成四页演讲排练台

试讲《纸桥挑战》时，想看一句提词，又不想丢掉当前页。下面只改两个文件。全程使用合成输入，画面是终端文字，无需硬件或第三方包。

在已解压的插件或源代码根目录，用 Python 3.10 或更高版本生成一个新项目，先看棋子走一圈。

```sh
python create_ssvep.py stage --output-root games
cd games/stage
python main.py
```

也可以把独立示例 ZIP 中的 `compass` 复制一份，改名为 `stage`。后续命令都在新项目目录里运行。若系统使用 `python3`，把命令中的 `python` 换成 `python3`。

## 1. 先改命令

把项目里的 `config.json` 换成下方内容。四个频率和四个命令按位置配对，连续三个窗口达标才发出命令。省略的参数沿用默认值。再运行 `python main.py`，现在可以看到四个英文命令。

```json
{
  "adapter": "console",
  "frequencies_hz": [9, 11, 13, 15],
  "commands": ["cue", "forward", "outline", "back"],
  "confirm_windows": 3
}
```

## 2. 让命令操作讲稿

把同一目录的 `controls.py` 换成下面的代码。每页依次写标题、讲稿和提词。页码只保存在本次运行的内存里。

确认一次就调用一次 `on_command`。切换、断流和退出时，`on_neutral` 可能重复调用，所以只在有活动命令时复位，不重置页码。退出时还会调用 `close`。

```python
# SPDX-License-Identifier: Apache-2.0
SLIDES = [
    ("预测", "平纸和折纸，哪座桥更能承重？", "先请大家举手投票。"),
    ("搭桥", "用两本书做桥墩，一张纸做桥面。", "记下两本书的间距。"),
    ("比较", "把纸折成手风琴形，再试一次。", "两次都把硬币放在桥中央。"),
    ("回顾", "哪次放的硬币更多？", "请一位同学对照开场的预测。"),
]


class Control:
    def __init__(self, config):
        if set(config["commands"]) != {"cue", "forward", "outline", "back"}:
            raise ValueError("请检查演讲台的四个命令。")
        self.page = 0
        self.active = None
        self.show()

    def show(self):
        title, text, _ = SLIDES[self.page]
        print(f"纸桥挑战  {self.page + 1}/{len(SLIDES)}  {title}  {text}")

    def on_command(self, command):
        self.active = command
        if command == "cue":
            print("提词  " + SLIDES[self.page][2])
        elif command == "outline":
            print("提纲  " + "  ".join(
                ("*" if i == self.page else "") + slide[0]
                for i, slide in enumerate(SLIDES)
            ))
        else:
            step = {"forward": 1, "back": -1}[command]
            self.page = max(0, min(self.page + step, len(SLIDES) - 1))
            self.show()

    def on_neutral(self):
        if self.active is not None:
            self.active = None
            print(f"待机  保留第 {self.page + 1} 页")

    def close(self):
        self.on_neutral()
```

## 3. 试讲和中断

```sh
python main.py
python main.py --scenario dropout
python main.py --scenario dropout --jsonl
```

第一次会看到开场提词、第二页讲稿、标出 `*搭桥` 的提纲，然后回到第一页。第二次在提词后中断，进入待机并保留第一页，恢复后重新积累样本、确认，再翻到第二页。

第三次只看判定，跳过讲稿。第 6 步发出 `cue`，第 7 步是 `held`，不会再发。第 8–10 步断流，第 16 步才发出 `forward`。试着把 `confirm_windows` 改成 `2`，再看看第一次命令提前到哪一步。
