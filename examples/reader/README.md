# 《雨夜书店》双目标翻页

用两个目标读三页小故事。10 Hz 对应 `previous`，翻到上一页。12 Hz 对应 `next`，翻到下一页。默认演示只用合成数据，在终端显示文字，无需设备，也没有闪烁画面。

## 跑一次

在仓库根目录运行下面两行。

```sh
python create_ssvep.py my-reader --preset reader --output-root ./games
python games/my-reader/main.py
```

书从第 2 页打开。演示先翻到第 1 页，再回到第 2 页。持续选中只翻一次，首页和末页不能再往外翻。

想看中断时会怎样，可以运行 `python games/my-reader/main.py --scenario dropout`。待机时会保留第 1 页，重新确认后才翻页。

## 换成自己的书

已有生成项目时，先备份原来的 `config.json` 和 `controls.py`，再把本目录下这两个文件复制到 `main.py` 旁边。改过参数后，进入项目目录，依次运行 `python selftest.py` 和 `python main.py`，重新检查效果。

`config.json` 按顺序配对频率和命令。打开生成项目里的 `controls.py`，改 `TITLE` 和 `PAGES` 就能换书。想看故事结尾，把 `START_PAGE` 改为 `3` 再运行。要改变翻页方式，改 `on_command` 即可。

也可以用 `python create_ssvep.py my-reader --config examples/reader/config.json --output-root ./games` 只导入参数。此时终端只显示命令，把本目录的 `controls.py` 复制到新项目中才会显示书页。
