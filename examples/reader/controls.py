# SPDX-License-Identifier: Apache-2.0
"""把 previous 和 next 两个确认事件接到终端里的三页小书。"""


TITLE = "雨夜书店"
START_PAGE = 2  # 合成演示会先翻回第一页，再向后翻一页。
# 每一页由标题和正文组成。换成自己的内容即可。
PAGES = (
    ("晚灯", "阿棠每天关店后，都会让橱窗里的小灯多亮十分钟。"),
    ("来客", "这晚下着雨。最后一位客人踮起后脚，用爪子敲了敲玻璃门。"),
    ("新店员", "第二天，柜台上多了一张名牌。橘子，负责趴在摊开的书上。"),
)
MOVES = {"previous": -1, "next": 1}


class Control:
    def __init__(self, config):
        if config["commands"] != list(MOVES) or config["adapter"] != "console":
            raise ValueError("读卡需要 previous 和 next 两个命令，请一并复制示例的 config.json。")
        if not PAGES:
            raise ValueError("请在 controls.py 的 PAGES 中至少保留一页。")
        self.page = max(1, min(START_PAGE, len(PAGES)))
        self._held = None
        self._closed = False
        print("翻页   previous 上一页    next 下一页")
        self._show()
        self._standby()

    def _show(self):
        title, text = PAGES[self.page - 1]
        back = "上一页（不可用）" if self.page == 1 else "上一页"
        forward = "下一页（不可用）" if self.page == len(PAGES) else "下一页"
        print(f"\n《{TITLE}》  第 {self.page} 页 / 共 {len(PAGES)} 页    {title}")
        print(f"  {text}")
        print(f"  {back}    |    {forward}", flush=True)

    def _standby(self):
        print(f"  待机，停在第 {self.page} 页。", flush=True)

    def on_command(self, command):
        """同一指令持续选中时只翻一页，首尾不循环。"""
        if self._closed:
            return
        if not isinstance(command, str) or command not in MOVES:
            raise ValueError("读卡只支持 previous 和 next。")
        if command == self._held:
            return
        self._held = command
        target = self.page + MOVES[command]
        if target < 1 or target > len(PAGES):
            print("  已到第一页。" if target < 1 else "  已到最后一页。", flush=True)
            return
        self.page = target
        self._show()

    def on_neutral(self):
        """未确认或信号中断时保留阅读位置，只在进入待机时提示一次。"""
        if self._held is not None:
            self._held = None
            self._standby()

    def close(self):
        self._held = None
        self._closed = True
