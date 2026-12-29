"""Articles must show 'Prostar Life Hack' exactly once (in the hack-box).

Run from anywhere: python3 test_prostar_hack.py
The real methods are lifted out of bot.py by AST, so this needs no venv, .env,
network or LLM, and never starts the bot.
"""
import ast
import article_sources
import json
import os
import re
import unittest
from datetime import datetime
from types import SimpleNamespace

ROOT = os.path.dirname(os.path.abspath(__file__))
WANTED = {"_PROSTAR_ACTION_KW", "_PROSTAR_REJECT_KW", "_derive_prostar_hack",
          "_strip_prostar_section", "_beautify_for_blog"}


def load_bot_class():
    with open(os.path.join(ROOT, "bot.py"), encoding="utf-8") as f:
        tree = ast.parse(f.read())
    cls = next(n for n in tree.body
               if isinstance(n, ast.ClassDef) and n.name == "HopesAndDreamsBot")
    cls.body = [n for n in cls.body
                if getattr(n, "name", None) in WANTED
                or (isinstance(n, ast.Assign) and n.targets[0].id in WANTED)]
    ns = {"re": re, "article_sources": article_sources, "json": json, "datetime": datetime,
          "Config": SimpleNamespace(WEBSITE_API_KEY="")}
    exec(compile(ast.Module([cls], []), "bot.py", "exec"), ns)
    return ns["HopesAndDreamsBot"]


Bot = load_bot_class()
INTRO = "<h2>1. The Mechanism</h2><p>Intro text.</p>"
AFTER = "<h2>5. Safety</h2><p>Keep this.</p>"


class StripSection(unittest.TestCase):
    def test_heading_variants_to_end_of_body(self):
        for heading in ("<h2>Prostar Life Hack</h2>",
                        "<h2>4. Prostar Life Hack</h2>",
                        "<h2>5. The Prostar Life Hack</h2>",
                        "<h2>6. Prostar Life Hack: The Tapered Exit</h2>",
                        '<h2 class="x"><strong>PROSTAR LIFE HACK</strong></h2>'):
            with self.subTest(heading):
                body = INTRO + heading + "<p>One.</p>\n<p>Two.</p>"
                self.assertEqual(Bot._strip_prostar_section(body), INTRO)

    def test_stops_at_next_h2(self):
        body = INTRO + "<h2>4. Prostar Life Hack</h2><p>Gone.</p><h3>Gone too</h3>" + AFTER
        self.assertEqual(Bot._strip_prostar_section(body), INTRO + AFTER)

    def test_leaves_other_content_alone(self):
        body = INTRO + "<p>A Prostar Life Hack mentioned in prose.</p>" + AFTER
        self.assertEqual(Bot._strip_prostar_section(body), body)


class Article(unittest.TestCase):
    def setUp(self):
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(ROOT)  # _beautify_for_blog opens articles/template.html

    def build(self, body, hack="Track your baseline."):
        bot = Bot()
        bot.SITE_BASE_URL = "https://example.test"
        bot._sanitize_topic = bot._short_title = lambda t: t
        bot._log_uplink = lambda msg: self.fail(msg)
        prompts = []

        def generate_response(prompt, *a, **k):
            prompts.append(prompt)
            return json.dumps({"body": body, "hack": hack, "priority": 2, "title": "T"})

        bot.llm = SimpleNamespace(generate_response=generate_response)
        html, _, _ = bot._beautify_for_blog("raw content", "Topic", None)
        return html, prompts[0]

    def test_hack_appears_once(self):
        html, _ = self.build(INTRO + "<h2>4. Prostar Life Hack</h2><p>Body copy.</p>")
        self.assertEqual(len(re.findall("prostar life hack", html, re.I)), 1)
        self.assertIn('<div class="hack-box"><h4>Prostar Life Hack</h4>', html)
        self.assertIn("Intro text.", html)
        self.assertNotIn("Body copy.", html)

    def test_prompt_no_longer_asks_for_section(self):
        _, prompt = self.build(INTRO)
        self.assertNotIn("prostar life hack", prompt.lower())
        steps = re.findall(r"^(\d+)\. ", prompt, re.M)
        self.assertEqual(steps, [str(i) for i in range(1, 9)])


if __name__ == "__main__":
    unittest.main()
