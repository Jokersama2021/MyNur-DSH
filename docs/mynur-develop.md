# 用 MyNur 做脑机游戏和应用

当用户想开发、改造或试跑 MyNur 项目时，优先复用以下模板。按用户的语言回答，用实际工具结果说明已完成和待完成的步骤。询问原理时只解释，不创建文件。

## 先选项目

若技能可见却找不到 `mcp__mynur__list_templates`，先说明工具尚不可用。请用户确认 DSH 使用 Python 3.10+，可将插件设置 `python` 或环境变量 `MYNUR_HARNESS_PYTHON` 指向本机已有、可信的解释器文件绝对路径，不附加参数，重启 DSH 后再查。

调用 `mcp__mynur__list_templates`。正常时没有 `output_root_error`。若有，即使列出了模板也不要新建。请用户按提示修正输出根目录，重启对应的 DSH 配置，再次核对。`server.py --check` 只测试临时项目。

笼统的「做一个脑机控制项目」默认选 `grid`，明确是合成数据。想要打开浏览器就能玩，选 `lighthouse`。不要猜设备型号、通道、来源 ID 或训练效果。

| 用户想要 | 入口 | 最少改什么 |
| --- | --- | --- |
| 多目标识别、SSVEP、方向控制 | `create_ssvep_project`，`preset=grid` | `config.json` 中的频率、命令和窗口 |
| 上一页、下一页、软件控制 | `create_ssvep_project`，`preset=reader` | `controls.py` 的文字和动作 |
| 非方向自定义命令 | `create_ssvep_project`，`preset=grid`，`config.adapter=console` | 配对等长的 `frequencies_hz` 和 `commands`，再接应用回调。可参考[课堂提词器](stage.md) |
| 星港灯塔、逐光飞车 | `create_project`，`template_id=lighthouse` 或 `racer` | 标题、配色、星数、阈值 |

作品短名 `project_id` 以小写字母开头，限 1–40 位小写英文、数字、下划线或连字符。不要使用路径、设备名、身份信息。已有作品直接核对，跳过创建。遇 `already_exists` 保留原作，仅在需要新建时另取短名。输出根目录默认为用户主目录下的 `MyNur/Projects`，宿主可以覆盖。说明工具返回的 `entry` 相对于输出根目录，不猜绝对路径。忘记短名时，请用户在本机查看当前作品根目录，只提供所选文件夹的短名和类型。`list_templates` 的示例不能用来推断已有作品。

已有作品报 `not_found` 时，先停止创建。请用户核对输出根目录和原短名。若误选 `Projects/book`，将根目录改回上一级 `Projects`，重启对应的 DSH 配置后用 `book` 重新核对，避免在原作内再建同名目录。

## SSVEP 固定流程

首次创建时，从 `list_templates` 返回的 `ssvep.create_examples` 中选 `grid` 或 `reader`，把对应对象直接作为创建参数，按需换掉 `project_id`。`ssvep.defaults` 仅适用于棋盘。翻页器省略 `config` 即可，默认是 10 Hz 上一页、12 Hz 下一页。若需交换翻页方向，改 `frequencies_hz` 为 `[12,10]`，保留 `commands` 的 `previous`、`next` 顺序。

自定义命令用小写英文字母开头，限 1–24 个小写英文字母、数字、`_` 或 `-`。每个命令须唯一，避开 `neutral`、`idle`、`idles`。中文按钮文字写在 `controls.py` 中。

创建工具会保留同名目录。已有项目要改参数或动作，须在本地编辑 `config.json` 或 `controls.py`，再用原短名核对和合成试跑。要保留原版，可换短名新建并填写希望沿用的配置。新建不会复制原项目改过的控制端。

`template_version` 表示当前工具匹配到的模板版本。多个版本可能共用一套内核，不可据此推断创建日期。若核对通过并提示过渡版，仅在用户需要兼容正式版 0.3.2 时才建议按原配置另建副本。

1. 用户要求创建时，用 `mcp__mynur__create_ssvep_project`。翻页示例给 `{"project_id":"book","preset":"reader"}`。四向示例给 `{"project_id":"maze","preset":"grid"}`。默认窗口 2 秒，步长 0.5 秒，连续确认两次。优先调整参数或替换控制端，保留采集、识别、断流复位和验证流程。需要辨认新范式时先明确目标和标签，不虚构算法。
2. 用 `mcp__mynur__validate_ssvep_project` 和 `{"project_id":"book"}` 核对参数与内核。若失败，解释错误并停止。`controller=custom` 表示控制端由用户修改，不能声称已验证其行为。对比 `template_version` 与试跑的 `simulation_version`。若版本不同，说明只使用旧配置和当前插件进行演练，不能声称验证了旧内核的运行结果。不得执行未知的控制端。不要把插件系统的命令或文件操作绑定给脑电动作。
3. 用 `mcp__mynur__simulate_ssvep_project` 和 `{"project_id":"book","scenario":"all"}` 一次检查当前配置的 `sequence`、`idle`、`dropout` 和 `ambiguous`。必须读取 `assessment.passed`。`ok=true` 只说明工具运行完成。原作未通过时，查看 `assessment.scenarios` 中各项的 `expected`、`commands` 和 `issues`，说明哪一项的判定命令与预期不同，停止自动推进实验。若用户明确要求诊断已有项目，可继续只读对照，仍须先通过项目核对。需要细看时用单个场景查看 `actions`、`states` 和 `steps`。只报告合成判定的命令，不声称已实际翻页。持续选中只触发一次，断流后必须重新积满窗口。请用户核对频率、门槛和领先分差，不要擅自降低阈值。

   用户要比较门槛时，确认宿主为 `simulate_ssvep_project` 列出 `preview`，再用 `{"project_id":"book","scenario":"all","preview":{"min_score":1}}` 试算。只接受 `min_score` 和 `min_margin`，均大于 0 且不超过 1。未填项沿用原值，省略 `preview` 或将它设为 `{}` 只返回原作。顶层是原作，`preview` 给出两个生效门槛和同一组合成输入的结果。四项对照分别读 `assessment.passed` 与 `preview.assessment.passed`，单项对照两处的命令和状态。试算失败不代表原作失败。旧版不支持时说明未试算，不改文件或另建项目代试。
4. 做实验时，用 `mcp__mynur__rehearse_experiment` 和 `{"project_id":"book","markers":true}` 演练带标签路径。默认各目标每轮一次，共三轮。每次整轮留出验证，拒判计为错误。单独说明 `mapping_diagnostic` 中单窗最高分与计划标签的匹配数、总数和拒判数。即使离线分类通过也要核对每个动作。仅原作 `validation.passed` 为真时在内存全量拟合。`markers=false` 时只提取特征，`validation=null`，不会训练。常规 CCA 直接比较参考信号，无需训练。绝不把合成结果说成真实准确率、已采集、已保存模型或已验证硬件。

   仅在带标记且宿主为 `rehearse_experiment` 列出 `preview` 时试算，例如 `{"project_id":"book","markers":true,"preview":{"min_score":1}}`。门槛范围和空对象规则同上。不支持时说明未试算，不改文件代试。两边用同一种子独立生成相同的合成试次。分别读 `validation` 和 `preview.validation`，对照 `min_accuracy` 和 `min_recall`，按 `classes` 顺序报告召回率和 `abstentions_by_class`。区分动作自检、单窗映射和按轮验证。试算分支始终 `fit=false`，两边都不保存模型或改写作品。
5. 请用户在生成目录运行 `python selftest.py`。若 `controller=custom`，先说明 `notice` 中的提示。若控制端为空，保留作品，从备份恢复后再试。请用户先在本机审阅 `controls.py`。审阅前只做自检或用 `python main.py --jsonl` 查看合成判定，两者都跳过控制端。使用原版或已审阅的控制端时，自检通过后可运行 `python main.py`。本机实验流程见项目中的 `README.md` 和 `python experiment.py --help`。

## 用户明确需要设备时

本插件的 8 个工具只能操作固定模板和合成数据。以下步骤由用户在本机完成，不能代为确认。未完成前每步都应标为待检查。

1. 在 Studio 连接设备，核对采集模式、采样率、通道与实际信号质量。只用正常采集，先排除掉线、平线和过载。阻抗测试波可能触发动作，测阻抗前先退出接收程序。
2. 用户在生成目录按需运行 `python -m pip install -r requirements-live.txt`，确认能加载 liblsl。获得许可后在可信网络开启 LSL。运行 `python main.py --list-sources`，在 `config.json` 中匹配通道与采样率后运行 `python experiment.py check --source-id "SOURCE_ID"`。来源 ID 只在本机替换。预检只检验传输和样本，不证明接触或行为质量。失败立即停止，不能自动换源或回退模拟。
3. 预检通过后用 `python experiment.py plan --out live-plan.json` 建计划，无标签时加 `--unmarked`。用 `collect` 按外部范式逐试次人工确认。改配置后重新预检、建计划并采集，每次用新文件名。计划标签不代表设备触发码或精确刺激起点。插件不发出视觉刺激。不要要求用户上传来源 ID、记录、原始数据、试次文件或模型。
4. 带标签的独立轮次才能依次运行 `validate` 和 `fit`。只用同批数据及其通过验证的报告，数据或报告变化后重新验证。模型只支持本机离线 `predict`。实时免训练控制用 `python main.py --live "SOURCE_ID"`，仅限原版或已审阅的控制端。结束后停止接收并在 Studio 关闭共享。

## HTML 游戏流程

若只有工坊下载的单个 HTML，不要从文件名猜 `project_id` 或模拟同名旧项目。请用户在 Connect 目录用 `python connect.py --inspect "游戏文件的完整路径"` 离线核对该文件。

1. 仅在用户要求新建时运行 `mcp__mynur__create_project`，例如 `{"project_id":"harbor","template_id":"lighthouse","config":{"title":"晚潮","goal":5,"threshold":0.6,"palette":"sunset"}}`。
2. 运行 `mcp__mynur__validate_project`，参数只需 `{"project_id":"harbor"}`。只与原版比对，不运行 HTML。核对失败时停止。改标题时保留原作。要保留门槛精度，沿用核对返回的 `template_id` 和 `config`，只改 `config.title`，用新短名创建并核对副本。若只需单个 HTML，可在候选版工坊点「打开作品」，选原项目的 `index.html`，确认是否接受门槛取整后再「下载作品」。0.3.2 工坊只支持重新编辑工坊导出的作品。
3. 用户想知道「哪种信号最快集齐星星」时，先看宿主展示的 `mcp__mynur__simulate_project` 参数。若 `scenario` 选项含 `all`，用 `{"project_id":"harbor","scenario":"all"}` 一次对照。按 `results` 下的 `mixed`、`steady`、`poor_quality`、`dropout` 报告合成星数 `stars` 和通关秒数 `completed_at`。`completed=false` 时说未通关，不把 `null` 当零秒。汇总没有 `frames`。看不到 `all` 时逐项调用，需要看逐秒变化也用单项（默认 `mixed`，共 36 帧）。`list_templates` 的 `scenarios` 只列四种实际场景。连续 5 秒有效输入后每秒更新一次，达到阈值加星。

   用户问「改成 84% 会怎样」时，先看宿主是否列出 `preview`。若没有，说明未试算，不新建作品代试。若有，用核对过的短名代入 `{"project_id":"harbor","scenario":"mixed","preview":{"threshold":0.84}}` 试改门槛。也可试改 `goal`，未填项沿用原值。顶层是原作，单场读 `preview`，四场读 `preview.results`。以上面的 `harbor` 为例，原作 60% 第 22 秒集齐五星，试算 84% 第 26 秒集齐。按实际结果回答。试算不写文件，只有用户要求保存时才确认新短名并另建副本。
4. 给出 `entry` 并说明可双击 `index.html` 离线打开。希望接入 Studio 时，引导用户在本机按[游戏连接说明](connect.md)选择游戏文件，自行核对来源和通道。不要向用户索取来源 ID，不要代为启动共享或接收器。振幅、CCA 得分和动作结果都不能用于判断注意力、心理状态或疾病。
