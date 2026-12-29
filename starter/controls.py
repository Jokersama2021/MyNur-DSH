# SPDX-License-Identifier: Apache-2.0
"""把已确认的指令接到自己的应用。入门时只需改这个文件。"""


class Control:
    """示例只更新终端里的棋子或文字，不发送按键、不控制硬件。"""

    def __init__(self, config):
        self.commands = tuple(config["commands"])
        self.current = None
        self.grid = config["adapter"] == "grid"
        self.x = self.y = 2
        if self.grid:
            print("起点   @ 是终端里的棋子，每次确认移动一格，不控制外设。")
            self._draw()
        else:
            print("输出   只显示指令文字，不执行系统命令。")

    def on_command(self, command):
        """替换这里的显示逻辑。持续选中同一目标时只会触发一次。"""
        if command not in self.commands:
            raise ValueError("指令不在 config.json 的 commands 中。")
        self.current = command
        if not self.grid:
            print(f"  输出   {command}", flush=True)
            return

        moves = {"left": (-1, 0), "right": (1, 0), "up": (0, -1), "down": (0, 1)}
        dx, dy = moves[command]
        self.x = max(0, min(4, self.x + dx))
        self.y = max(0, min(4, self.y + dy))
        print(f"  {command}   第 {self.y + 1} 行，第 {self.x + 1} 列")
        self._draw()

    def on_neutral(self):
        """待确认、信号中断或结束时停止动作。可以重复调用。"""
        self.current = None

    def close(self):
        """程序退出时释放应用资源。棋子保留在最后的位置。"""
        self.current = None

    def _draw(self):
        for row in range(5):
            cells = ["@ " if (col, row) == (self.x, self.y) else ". " for col in range(5)]
            print("    | " + "".join(cells) + "|", flush=True)
