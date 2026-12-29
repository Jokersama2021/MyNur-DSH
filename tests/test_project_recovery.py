# SPDX-License-Identifier: Apache-2.0
"""Keep project recovery hints useful without disclosing local data."""
from contextlib import contextmanager, redirect_stderr, redirect_stdout
import errno
from io import StringIO
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import create
import create_ssvep
import projects
import server


class ProjectRecoveryTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "private-root"

    def error(self, name, project_id, code):
        with self.assertRaises(projects.ToolError) as caught:
            projects.run_tool(self.root, name, {"project_id": project_id})
        self.assertEqual(caught.exception.code, code)
        message = str(caught.exception)
        self.assertNotIn("private", message)
        return message

    def cli_error(self, module, name, *options):
        args = [module.__name__ + ".py", name, "--output-root", str(self.root), *options]
        out, err = StringIO(), StringIO()
        with patch.object(sys, "argv", args), redirect_stdout(out), redirect_stderr(err):
            with self.assertRaises(SystemExit) as exit_code:
                module.main()
        self.assertEqual(exit_code.exception.code, 2)
        self.assertFalse(out.getvalue())
        self.assertNotIn("private", err.getvalue())
        self.assertNotIn(str(self.root.parent), err.getvalue())
        return err.getvalue()

    def test_game_options_give_examples_without_repeating_the_input(self):
        for option, value, example in (("--threshold", "83%", "0.83"), ("--goal", "6.0", "6"),
                                       ("--template", "private-template", "racer"),
                                       ("--palette", "private-palette", "sunset")):
            with self.subTest(option=option):
                message = self.cli_error(create, "game", option, value)
                self.assertIn(f"{option} {example}", message)
                self.assertNotIn(value, message)
        self.assertFalse(self.root.exists())

    def test_ssvep_options_distinguish_presets_from_config_fields(self):
        for option, value, hint in (("--preset", "private-game", "--preset reader"),
                                    ("--adapter", "private-action", "--config config.json"),
                                    ("--frequencies_hz", "private-values", "--config config.json"),
                                    ("--template", "private-template", "create.py")):
            with self.subTest(option=option):
                self.assertIn(hint, self.cli_error(create_ssvep, "book", option, value))
        self.assertIn("16 KiB", self.cli_error(create_ssvep, "book", "--config", str(self.root.parent)))
        self.assertFalse(self.root.exists())

    def test_missing_templates_explain_zip_and_plugin_recovery(self):
        for module, target in ((create, "projects._TEMPLATES"), (create_ssvep, "ssvep_projects._ROOT")):
            with self.subTest(module=module.__name__), patch(target, self.root / "private-missing"):
                message = self.cli_error(module, "game")
                for hint in ("完整解压", "新目录", "DSH", "server.py --check"):
                    self.assertIn(hint, message)
        self.assertFalse(self.root.exists())

    def test_mcp_reports_low_space_without_disclosing_paths(self):
        failure = OSError(errno.ENOSPC, "private", str(self.root))
        with patch.object(Path, "mkdir", side_effect=failure):
            for tool in ("create_project", "create_ssvep_project"):
                reply = server.call_tool(self.root, tool, {"project_id": "test"})
                self.assertTrue(reply["isError"])
                error = reply["structuredContent"]["error"]
                self.assertEqual(error["code"], "io_error")
                self.assertIn("空间不足", error["message"])
                self.assertNotIn("private", str(reply))
        self.assertFalse(self.root.exists())

    def test_file_errors_do_not_expose_paths(self):
        locked = PermissionError(errno.EACCES, "private", str(self.root))
        locked.winerror = 32
        for error, hint in [(locked, "占用"), (PermissionError("private"), "权限"),
                            (OSError(errno.ENOSPC, "private"), "空间不足"), (OSError("private"), "路径")]:
            with self.subTest(hint=hint), patch.object(create_ssvep, "_read_regular", side_effect=error):
                message = self.cli_error(create_ssvep, "book", "--config", "private.json")
                self.assertIn("--config", message)
                self.assertIn(hint, message)
                if sys.platform == "win32" and isinstance(error, PermissionError):
                    self.assertIn("占用", message)
                self.assertNotIn("部分文件", message)
        self.assertFalse(self.root.exists())
        with patch.object(Path, "mkdir", side_effect=OSError(errno.EROFS, "private", str(self.root))):
            for module in (create, create_ssvep):
                self.assertIn("只读", self.cli_error(module, "test"))
        self.assertFalse(self.root.exists())

    @staticmethod
    def partial_write(target, failure=None):
        original_open = Path.open

        @contextmanager
        def open_file(path, mode="r", *args, **kwargs):
            with original_open(path, mode, *args, **kwargs) as stream:
                if path != target or mode != "xb":
                    yield stream
                    return

                def interrupted(data):
                    count = stream.write(data[:17])
                    if failure is not None:
                        raise OSError(failure, "private", str(path))
                    return count

                yield Mock(write=interrupted)

        return patch.object(Path, "open", open_file)

    def test_disk_full_preserves_partial_files_on_retry(self):
        for module, name, entry in [(create, "harbor", "index.html"), (create_ssvep, "book", "config.json")]:
            folder = self.root / name
            target = folder / entry
            with self.partial_write(target, errno.ENOSPC):
                message = self.cli_error(module, name)
            for hint in ("空间不足", "保留", "新短名"):
                self.assertIn(hint, message)
            self.assertEqual(target.stat().st_size, 17)
            before = {p: p.read_bytes() for p in folder.rglob("*") if p.is_file()}
            self.assertIn("已存在", self.cli_error(module, name))
            self.assertEqual({p: p.read_bytes() for p in folder.rglob("*") if p.is_file()}, before)

    def test_mcp_interrupted_and_short_writes_reserve_the_name(self):
        for tool, entry in (("create_project", "index.html"), ("create_ssvep_project", "controls.py")):
            for failure in (errno.EBUSY, None):
                with self.subTest(tool=tool, failure=failure):
                    name = tool + ("-busy" if failure else "-short")
                    folder = self.root / name
                    args = {"project_id": name}
                    with self.partial_write(folder / entry, failure):
                        reply = server.call_tool(self.root, tool, args)
                    self.assertTrue(reply["isError"])
                    error = reply["structuredContent"]["error"]
                    self.assertEqual(error["code"], "io_error")
                    for hint in ("保留", "新短名"):
                        self.assertIn(hint, error["message"])
                    self.assertNotIn("private", str(reply))
                    self.assertEqual((folder / entry).stat().st_size, 17)
                    before = {p: p.read_bytes() for p in folder.rglob("*") if p.is_file()}
                    retry = server.call_tool(self.root, tool, args)["structuredContent"]
                    self.assertEqual(retry["error"]["code"], "already_exists")
                    self.assertEqual({p: p.read_bytes() for p in folder.rglob("*") if p.is_file()}, before)

    def test_entry_requires_only_the_project_id(self):
        hint = self.error("validate_project", "private-game/index.html", "invalid_id")
        self.assertIn("harbor/index.html 填 harbor", hint)
        self.assertIn("book/main.py 填 book", hint)

    def test_file_occupying_a_project_id(self):
        root = self.root / "课堂 作品"
        root.mkdir(parents=True)
        occupied = root / "private-book"
        occupied.write_bytes(b"original")
        for tool in ("create_project", "create_ssvep_project"):
            reply = server.call_tool(root, tool, {"project_id": occupied.name})
            error = reply["structuredContent"]["error"]
            self.assertEqual(error["code"], "already_exists")
            self.assertIn("文件或目录", error["message"])
            self.assertNotIn("private", str(reply))
            self.assertEqual(occupied.read_bytes(), b"original")

    def test_missing_page_and_occupied_name(self):
        folder = self.root / "private-book"
        hint = self.error("validate_project", folder.name, "not_found")
        self.assertFalse(self.root.exists())
        for word in ("index.html", "输出根目录", "短名", "validate_ssvep_project", "换"):
            self.assertIn(word, hint)
        folder.mkdir(parents=True)
        self.assertEqual(self.error("simulate_project", folder.name, "not_found"), hint)
        for tool in ("create_project", "create_ssvep_project"):
            reply = server.call_tool(self.root, tool, {"project_id": folder.name})
            error = reply["structuredContent"]["error"]
            self.assertEqual(error["code"], "already_exists")
            self.assertNotIn(folder.name, error["message"])
            for word in ("原有文件未改", "原短名核对", "另建", "project_id"):
                self.assertIn(word, error["message"])
        self.assertEqual(list(folder.iterdir()), [])
        (folder / "main.py").write_bytes(b"raise AssertionError('private')")
        self.assertEqual(self.error("validate_project", folder.name, "not_found"), hint)

    def test_preview_guidance_keeps_the_saved_result_separate(self):
        for tool in ("simulate_project", "simulate_ssvep_project", "rehearse_experiment"):
            hint = server.SCHEMAS[tool]["properties"]["preview"]["description"]
            for word in ("顶层是原作", "preview", "分别说明", "ok=true"):
                self.assertIn(word, hint)
        args = {"project_id": "harbor"}
        projects.run_tool(self.root, "create_project", args)
        for preview, example in [({"threshold": 84}, "84% 填 0.84"), ({"goal": 0}, "目标星数")]:
            reply = server.call_tool(self.root, "simulate_project", {**args, "preview": preview})
            error = reply["structuredContent"]["error"]
            self.assertEqual(error["code"], "invalid_preview")
            self.assertIn(example, error["message"])

    def test_game_copy_matches_preview_without_changing_original(self):
        def call(tool, name, **options):
            reply = server.call_tool(self.root, tool, {"project_id": name, **options})
            self.assertFalse(reply["isError"], reply)
            return reply["structuredContent"]

        config = {"title": "晚潮 #1", "palette": "sunset", "threshold": 0.818, "goal": 5}
        change = {"threshold": 0.8340001, "goal": 6}
        for template in ("lighthouse", "racer"):
            with self.subTest(template=template):
                original, copy = template + "-old", template + "-new"
                created = call("create_project", original, template_id=template, config=config)
                page = self.root / created["entry"]
                before = page.read_bytes()
                saved = call("validate_project", original)
                self.assertEqual(saved["config"], config)
                trial = call("simulate_project", original, scenario="all", preview=change)["preview"]
                rules = {key: trial[key] for key in ("threshold", "goal")}
                call("create_project", copy, template_id=saved["template_id"], config=saved["config"] | rules)
                checked = call("validate_project", copy)
                self.assertEqual(checked["template_id"], template)
                self.assertEqual(checked["config"], config | change)
                self.assertEqual(set(trial["results"]), {"mixed", "steady", "poor_quality", "dropout"})
                self.assertFalse(trial["results"]["mixed"]["completed"])  # Rounding down to 83.4% would win.
                self.assertEqual(call("simulate_project", copy, scenario="all")["results"], trial["results"])
                self.assertEqual(page.read_bytes(), before)

    def test_workshop_download_names_are_not_project_lookups(self):
        stem = "mynur-lighthouse-a1b2c3d4"
        for name, code in [(stem + ".html", "invalid_id"),
                           ("mynur-racer-abcdef01 (2).html", "invalid_id"),
                           (stem, "not_found")]:
            with self.subTest(name=name), patch.object(projects, "_read_regular") as read:
                hint = self.error("simulate_project", name, code)
                read.assert_not_called()
                for word in ("工坊", "双击试玩", "打开作品", "0.3.2", "重新编辑", "Connect", "勿从文件名猜短名"):
                    self.assertIn(word, hint)
                self.assertNotIn(name, hint)
        self.assertFalse(self.root.exists())
        args = {"project_id": stem}
        projects.run_tool(self.root, "create_project", args)
        self.assertTrue(projects.run_tool(self.root, "validate_project", args)["valid"])
        self.assertEqual(projects.run_tool(self.root, "simulate_project", args)["project_id"], stem)

    def test_only_verified_pages_get_a_directory_name_hint(self):
        original = self.root / "private-game"
        projects.run_tool(self.root, "create_project", {
            "project_id": original.name, "config": {"title": "private-title"},
        })
        renamed = original.rename(self.root / "private-copy")
        page = renamed / "index.html"
        raw = page.read_bytes()
        self.assertEqual(projects.load_game(page)[0], original.name)
        for tool in ("validate_project", "simulate_project"):
            hint = self.error(tool, renamed.name, "invalid_project")
            for word in ("原短名", "打开作品", "Connect"):
                self.assertIn(word, hint)
        self.assertEqual(page.read_bytes(), raw)
        changed = raw.replace(b'"tick":1,', b'"tick":2,', 1)
        self.assertNotEqual(changed, raw)
        page.write_bytes(changed)
        self.assertNotIn("原短名", self.error("validate_project", renamed.name, "invalid_project"))
        page.write_bytes(raw)
        renamed.rename(original)
        self.assertEqual(projects.validated_page(original), raw)

    def test_reserved_id_pattern_matches_runtime(self):
        for name in ("con", "prn", "aux", "nul", "com0", "com9", "lpt0", "lpt9",
                     "mycon", "console", "lpt10", "com1-demo"):
            if re.search(projects.RESERVED_ID_PATTERN, name):
                with self.assertRaises(projects.ToolError):
                    projects._project_id(name)
            else:
                self.assertEqual(projects._project_id(name), name)
