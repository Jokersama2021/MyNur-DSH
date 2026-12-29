# 用 MyNur 做脑机游戏和应用

当用户想开发、改造或试跑 MyNur 项目时，优先复用以下模板。按用户的语言回答，用实际工具结果说明已完成和待完成的步骤。询问原理时只解释，不创建文件。

## 先选项目

若用户只有一个 HTML，来源或用途不明时先问清，不索取文件或路径。若是工坊下载的游戏，直接说明本机操作，不调用项目工具，不从文件名猜 `project_id` 或模拟同名旧项目。请用户在另行解压的 Connect 包或含 `connect.py` 的源码目录用 `python connect.py --inspect "游戏文件的完整路径"` 离线核对。只想看改成 6 星的效果时，若 `--help` 列出 `--preview-goal`，可在命令末尾加 `--preview-goal 6`，原件不变。

找不到 `mcp__mynur__list_templates` 时，先说明工具尚不可用。若报错提到 `outputRoot`，请用户在本机核对作品父目录的绝对路径。插件设置 `outputRoot` 优先于环境变量 `MYNUR_HARNESS_OUTPUT`。若是解释器问题，将 `python` 或 `MYNUR_HARNESS_PYTHON` 指向本机已有、可信的 Python 3.10+ 解释器文件绝对路径，不附加参数。修正后重启 DSH 再查。

调用 `mcp__mynur__list_templates`。正常时没有 `output_root_error`。若有，即使列出了模板也不要新建。请用户按提示修正输出根目录，重启对应的 DSH 配置，再次核对。`server.py --check` 只测试临时项目。解释安装报告时，`OK` 或顶层 `ok=true` 表示安装自检通过。`comparisons` 中的 `saved` 是临时示例原作，`preview` 提高门槛后未通过符合预期。不要据此判断用户作品。

笼统的「做一个脑机控制项目」默认选 `grid`，明确是合成数据。想要打开浏览器就能玩，选 `lighthouse`。不要猜设备型号、通道、来源 ID 或训练效果。

| 用户想要 | 入口 | 最少改什么 |
| --- | --- | --- |
| 多目标识别、SSVEP、方向控制 | `create_ssvep_project`，`preset=grid` | `config.json` 中的频率、命令和窗口 |
| 上一页、下一页、软件控制 | `create_ssvep_project`，`preset=reader` | `controls.py` 的文字和动作 |
| 非方向自定义命令 | `create_ssvep_project`，`preset=grid`，`config.adapter=console` | 配对等长的 `frequencies_hz` 和 `commands`，再接应用回调。可参考 DSH 插件包内的[课堂提词器](stage.md)（`docs/stage.md`） |
| 星港灯塔、逐光飞车 | `create_project`，`template_id=lighthouse` 或 `racer` | 标题、配色、星数、阈值 |

作品短名 `project_id` 以小写字母开头，限 1–40 位小写英文、数字、下划线或连字符。中文游戏名填 `config.title`，另取英文短名。不要使用路径、设备名、身份信息。新建会写入文件。提醒用户在本机核对输出根目录（作品文件夹的上一级），无需发送路径。仅在未指定新短名时请用户确认。已有作品直接核对，跳过创建。遇 `already_exists` 先停下，保留占用该短名的文件或目录。意图不明时先问要复用还是另建，不自动换名重试。

新建后沿用返回的 `project_id`，已有作品用用户确认的短名。核对、试跑和实验都用同一个短名，核实返回的 `project_id` 和 `entry`。例如新建四向作品 `maze` 后，下文的 `book` 都要换成 `maze`。失败时不改用示例短名。

不同输出目录里可能有同名作品。核对时先与用户说的原作设置对照。试跑和演练时，再比较两次返回的原作字段。游戏看 `template_id`、`config`，翻页器和棋盘看 `template_version`、`controller`、`channel_count`、`parameters`。有出入就暂停，请用户在本机确认输出目录和作品，重新核对后再继续。不要用 `preview` 补成预期设置。可见字段相同也不能证明所有文件逐字节相同。

交付时给出 `entry`，说明它相对于当前输出根目录，默认在用户主目录下的 `MyNur/Projects`，宿主可覆盖。忘记短名时，请用户在本机查看该目录，只提供所选文件夹的短名和类型。`index.html` 是网页游戏入口，`main.py` 是 Python 项目入口。`list_templates` 不列出已保存的作品。

已有作品报 `not_found` 时，先停止创建。请用户核对输出根目录和原短名。若误选 `Projects/book`，将根目录改回上一级 `Projects`，重启对应的 DSH 配置后用 `book` 重新核对，避免在原作内再建同名目录。

## SSVEP 固定流程

首次创建时，从 `list_templates` 返回的 `ssvep.create_examples` 中选 `grid` 或 `reader`，把对应对象直接作为创建参数，按需换掉 `project_id`。`ssvep.defaults` 仅适用于棋盘。翻页器省略 `config` 即可，默认是 10 Hz 上一页、12 Hz 下一页。若需交换翻页方向，改 `frequencies_hz` 为 `[12,10]`，保留 `commands` 的 `previous`、`next` 顺序。

自定义命令用小写英文字母开头，限 1–24 个小写英文字母、数字、`_` 或 `-`。每个命令须唯一，避开 `neutral`、`idle`、`idles`。中文按钮文字写在 `controls.py` 中。

创建工具会保留同名目录。已有项目要改参数或动作，须在本地编辑 `config.json` 或 `controls.py`，再用原短名核对和合成试跑。要保留原版，可换短名新建并填写希望沿用的配置。新建不会复制原项目改过的控制端。

`template_version` 表示当前工具匹配到的模板版本。多个版本可能共用一套内核，不可据此推断创建日期。若核对通过并提示过渡版，仅在用户需要兼容正式版 0.3.2 时才建议按原配置另建副本。

1. 用户要求创建时，用 `mcp__mynur__create_ssvep_project`。翻页示例给 `{"project_id":"book","preset":"reader"}`。四向示例给 `{"project_id":"maze","preset":"grid"}`。默认窗口 2 秒，步长 0.5 秒，连续确认两次。优先调整参数或替换控制端，保留采集、识别、断流复位和验证流程。需要辨认新范式时先明确目标和标签，不虚构算法。
2. 用 `mcp__mynur__validate_ssvep_project` 和 `{"project_id":"book"}` 核对参数与内核。若失败，解释错误并停止。核对通过也要看 `parameters.commands`，动作与用户想要的不符时，先确认选对了作品。`controller=custom` 表示控制端由用户修改，不能声称已验证其行为。对比 `template_version` 与试跑的 `simulation_version`。若版本不同，说明只使用旧配置和当前插件进行演练，不能声称验证了旧内核的运行结果。不得执行未知的控制端。不要把插件系统的命令或文件操作绑定给脑电动作。
3. 用 `mcp__mynur__simulate_ssvep_project` 和 `{"project_id":"book","scenario":"all"}` 一次检查当前配置的 `sequence`、`idle`、`dropout` 和 `ambiguous`。必须读取 `assessment.passed`。`ok=true` 只说明工具运行完成。原作未通过时，查看 `assessment.scenarios` 中各项的 `expected`、`commands` 和 `issues`，说明哪一项的判定命令与预期不同，停止自动推进实验。若用户明确要求诊断已有项目，可继续只读对照，仍须先通过项目核对。需要细看时用单个场景查看 `actions`、`states` 和 `steps`。只报告合成判定的命令，不声称已实际翻页。持续选中只触发一次，断流后必须重新积满窗口。请用户核对频率、门槛和领先分差，不要擅自降低阈值。

   用户要比较门槛时，确认宿主为 `simulate_ssvep_project` 列出 `preview`，再用 `{"project_id":"book","scenario":"all","preview":{"min_score":1}}` 试算。只接受 `min_score` 和 `min_margin`，均大于 0 且不超过 1。未填项沿用原值，省略 `preview` 或将它设为 `{}` 只返回原作。顶层是原作，`preview` 给出两个生效门槛和同一组合成输入的结果。四项对照分别读 `assessment.passed` 与 `preview.assessment.passed`，单项对照两处的命令和状态。试算失败不代表原作失败。旧版不支持时说明未试算，不改文件或另建项目代试。
4. 做实验时，用 `mcp__mynur__rehearse_experiment` 和 `{"project_id":"book","markers":true}` 演练带标签路径。默认各目标每轮一次，共三轮。每次整轮留出验证，拒判计为错误。单独说明 `mapping_diagnostic` 中单窗最高分与计划标签的匹配数、总数和拒判数。即使离线分类通过也要核对每个动作。仅原作 `validation.passed` 为真时在内存全量拟合。`markers=false` 时只提取特征，`validation=null` 表示未验证，不算失败，也不训练。常规 CCA 直接比较参考信号，无需训练。绝不把合成结果说成真实准确率、已采集、已保存模型或已验证硬件。

   仅在带标记且宿主为 `rehearse_experiment` 列出 `preview` 时试算，例如 `{"project_id":"book","markers":true,"preview":{"min_score":1}}`。门槛范围和空对象规则同上。不支持时说明未试算，不改文件代试。两边用同一种子独立生成相同的合成试次。在同一份带标记结果里，分别读原作的 `validation` 和试算的 `preview.validation`，对照 `min_accuracy` 和 `min_recall`，按 `classes` 顺序报告召回率和 `abstentions_by_class`。区分动作自检、单窗映射和按轮验证。试算分支始终 `fit=false`，两边都不保存模型或改写作品。
5. 请用户在生成目录运行 `python selftest.py`。若 `controller=custom`，先说明 `notice` 中的提示。若控制端为空，保留作品，从备份恢复后再试。请用户先在本机审阅 `controls.py`。审阅前只做自检或用 `python main.py --jsonl` 查看合成判定，两者都跳过控制端。使用原版或已审阅的控制端时，自检通过后可运行 `python main.py`。本机实验流程见项目中的 `README.md` 和 `python experiment.py --help`。

## 用户明确需要设备时

本插件的 8 个工具只能操作固定模板和合成数据。以下步骤由用户在本机完成，不能代为确认。未完成前每步都应标为待检查。

1. 在 Studio 连接设备，核对采集模式、采样率、通道与实际信号质量。只用正常采集，先排除掉线、平线和过载。阻抗测试波可能触发动作，测阻抗前先退出接收程序。
2. 用户在生成目录按需运行 `python -m pip install -r requirements-live.txt`，确认能加载 liblsl。获得许可后在可信网络开启 LSL。运行 `python main.py --list-sources`，在 `config.json` 中匹配通道与采样率后运行 `python experiment.py check --source-id "SOURCE_ID"`。来源 ID 只在本机替换。预检只检验传输和样本，不证明接触或行为质量。失败立即停止，不能自动换源或回退模拟。
3. 预检通过后用 `python experiment.py plan --out live-plan.json` 建计划，无标签时加 `--unmarked`。用 `collect` 按外部范式逐试次人工确认。改配置后重新预检、建计划并采集，每次用新文件名。计划标签不代表设备触发码或精确刺激起点。插件不发出视觉刺激。不要要求用户上传来源 ID、记录、原始数据、试次文件或模型。
4. 带标签的独立轮次才能依次运行 `validate` 和 `fit`。只用同批数据及其通过验证的报告，数据或报告变化后重新验证。模型只支持本机离线 `predict`。实时免训练控制用 `python main.py --live "SOURCE_ID"`，仅限原版或已审阅的控制端。结束后停止接收并在 Studio 关闭共享。

## HTML 游戏流程

1. 仅在用户要求新建时运行 `mcp__mynur__create_project`，例如 `{"project_id":"harbor","template_id":"lighthouse","config":{"title":"晚潮","goal":5,"threshold":0.6,"palette":"sunset"}}`。
2. 运行 `mcp__mynur__validate_project`，参数只需 `{"project_id":"harbor"}`。只与原版比对，不运行 HTML。核对失败时停止。改标题时保留原作。要保留门槛精度，沿用核对返回的 `template_id` 和 `config`，只改 `config.title`，用新短名创建并核对副本。若只需单个 HTML，可在候选版工坊点「打开作品」，选原项目的 `index.html`，确认是否接受门槛取整后再「下载作品」。0.3.2 工坊只支持重新编辑工坊导出的作品。
3. 用户想知道「哪种信号最快集齐星星」时，先看宿主展示的 `mcp__mynur__simulate_project` 参数。若 `scenario` 选项含 `all`，用 `{"project_id":"harbor","scenario":"all"}` 一次对照。按 `results` 下的 `mixed`、`steady`、`poor_quality`、`dropout` 报告合成星数 `stars` 和通关秒数 `completed_at`。`completed=false` 时说未通关，不把 `null` 当零秒。汇总没有 `frames`。看不到 `all` 时逐项调用，需要看逐秒变化也用单项（默认 `mixed`，共 36 帧）。`list_templates` 的 `scenarios` 只列四种实际场景。连续 5 秒有效输入后每秒更新一次，达到阈值加星。

   用户问「改成 84% 会怎样」时，先看宿主是否列出 `preview`。若没有，说明未试算，不新建作品代试。若有，用核对过的短名代入 `{"project_id":"harbor","scenario":"mixed","preview":{"threshold":0.84}}` 试改门槛。只改目标星数时，未指定星数就先问。试 6 星时用 `{"project_id":"harbor","preview":{"goal":6}}`，沿用原门槛。顶层是原作，单场读 `preview`，四场读 `preview.results`。以上面的 `harbor` 为例，原作 60% 第 22 秒集齐五星，试算 84% 第 26 秒集齐。按实际结果回答。试算不写文件。

   改目标时，按场景分别列出原作和试算的「所得星数 / 各自目标」，用各自的 `completed` 判断通关。比如综合场景同得 5 星，原作 5/5 已通关，试算 5/6 还差 1 星。

   **保存试算结果。** 只有用户要求保存时才确认新短名。沿用原作核对结果的 `template_id` 和完整 `config`，只将 `config.threshold` 和 `config.goal` 换成这次返回的 `preview.threshold` 和 `preview.goal`，保留原始数值精度。不要把含有试跑结果的整个 `preview` 当成配置。用 `create_project` 另建副本，用 `validate_project` 核对新短名下的模板、标题、配色、门槛和目标。核对一致后再给出新入口，保留原作。

   「综合演示恰好集齐六星」先确认原作短名，核对后仅在支持 `preview` 时只读对照一次，例如 `{"project_id":"harbor","scenario":"mixed","preview":{"goal":6,"threshold":0.83}}`。按返回的 `frames` 将非空 `score` 从高到低排，保留并列。本例第六高 83.4%，所以最高整数门槛是 83%。试算第 26 秒集齐，按分数推算 84% 只有 5 星。以实际数据为准，不足六个分数时降到 0% 也不够。若工坊有「对照四种信号」，按上文打开原作，把「通关目标」设为 6 星、「得星门槛」设为 83%，点对照看「现在」的综合演示（飞车叫混合信号）。只试不下载。0.3.2 无试算和对照。
4. 说明可双击 `index.html` 离线打开。希望接入 Studio 时，引导用户按 DSH 插件包内的[游戏连接说明](connect.md)（`docs/connect.md`）在本机选择游戏文件，自行核对来源和通道。不要向用户索取来源 ID，不要代为启动共享或接收器。振幅、CCA 得分和动作结果都不能用于判断注意力、心理状态或疾病。
