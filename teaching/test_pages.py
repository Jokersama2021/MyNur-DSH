# SPDX-License-Identifier: Apache-2.0
"""Check the teaching pages with python -B -m unittest discover -s teaching."""

from base64 import b64encode
from hashlib import sha256
from html.parser import HTMLParser
from pathlib import Path
import re
import unittest
from urllib.parse import unquote, urlsplit


ROOT = Path(__file__).resolve().parent
# The two workshop files are saved game fixtures, separate from the teaching UI.
PAGES = (
    "00-Start.html", "Student/00-Open.html", "Student/Student-Worksheet.html",
    "Teacher/Start-Teacher.html", "Teacher/Present.html", "Teacher/Guide.html",
)


def source_hash(text):
    digest = b64encode(sha256(text.encode("utf-8")).digest()).decode("ascii")
    return f"'sha256-{digest}'"


class Page(HTMLParser):
    """Keep script and style raw text intact, including leading and trailing LF."""

    def __init__(self, case):
        super().__init__()
        self.case = case
        self.in_head = False
        self.policy = {}
        self.inline = {"script": [], "style": []}
        self.active = None
        self.images = False
        self.links = set()

    def handle_starttag(self, tag, attrs):
        check = self.case
        fields = dict(attrs)
        check.assertEqual(len(fields), len(attrs), f"Duplicate attribute on <{tag}>")
        check.assertNotIn(tag, {"form", "base", "iframe", "object", "embed", "link"})
        if tag == "head":
            self.in_head = True
        if tag == "meta" and "http-equiv" in fields:
            check.assertEqual(fields["http-equiv"].lower(), "content-security-policy")
            check.assertTrue(self.in_head, "CSP must be in the document head")
            check.assertFalse(self.policy, "Duplicate CSP")
            for clause in fields["content"].split(";"):
                if clause.strip():
                    name, *values = clause.split()
                    name = name.lower()
                    check.assertNotIn(name, self.policy, "Duplicate CSP directive")
                    self.policy[name] = sorted(values)
        if tag in self.inline:
            check.assertTrue(self.policy, f"CSP must precede <{tag}>")
            self.active = tag
            self.inline[tag].append("")
        for name, value in attrs:
            check.assertFalse(name.startswith("on"), f"Inline handler {name}")
            check.assertNotIn(name, {"style", "action", "formaction", "srcset", "ping",
                                     "poster", "xlink:href", "background", "srcdoc"})
            if name == "src":
                check.assertEqual(tag, "img")
                check.assertTrue(self.policy and value.startswith("data:image/png;base64,"),
                                 "Only embedded screenshots are expected")
                self.images = True
            if name == "href":
                check.assertEqual(tag, "a")
                target = urlsplit(unquote(value).strip())
                check.assertFalse(target.scheme or target.netloc or target.path.startswith("/"), value)
                check.assertNotIn("\\", target.path)
                check.assertNotIn("..", target.path.split("/"))
                if target.path:
                    self.links.add(target.path)

    def handle_data(self, data):
        if self.active:
            self.inline[self.active][-1] += data

    def handle_endtag(self, tag):
        if tag == "head":
            self.in_head = False
        if tag in self.inline:
            self.case.assertEqual(self.active, tag)
            self.active = None


class TeachingPageChecks:
    def check_page(self, data):
        # The builder archives the HTML bytes unchanged. Do not let read_text normalize CRLF.
        self.assertFalse(b"\r" in data, "Archive HTML must use LF")
        page = Page(self)
        page.feed(data.decode("utf-8"))
        page.close()
        self.assertIsNone(page.active, "Unclosed inline block")
        expected = {name: ["'none'"] for name in ("default-src", "base-uri", "form-action")}
        if "connect-src" in page.policy:
            expected["connect-src"] = ["'none'"]
        if page.images:
            expected["img-src"] = ["data:"]
        for tag, blocks in page.inline.items():
            name = tag + "-src"
            if blocks:
                expected[name] = sorted({source_hash(text) for text in blocks})
            elif name in page.policy:
                expected[name] = ["'none'"]  # Otherwise default-src already denies it.
        self.assertEqual(page.policy, expected)
        for css in page.inline["style"]:
            self.assertNotRegex(css, re.compile(r"@import\b|\burl\s*\(", re.I))
        for script in page.inline["script"]:
            self.assertNotRegex(script, re.compile(r"""(?:https?|wss?|ftp)://|['"]\s*//""", re.I))

        return page.links


class TestTeachingPages(TeachingPageChecks, unittest.TestCase):
    def test_offline_pages(self):
        for name in PAGES:
            with self.subTest(page=name):
                self.check_page((ROOT / name).read_bytes())
