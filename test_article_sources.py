"""Run: python3 test_article_sources.py  (no network, no LLM, never starts the bot)"""
import json, os, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import article_sources as a

TOPIC = "Optimizing Tyrosine for Catecholamine Synthesis"
KB = """TOPIC: tyrosine
SOURCE: PubMed/PMC full text (ingested 2026-12-01)

### Tyrosine and catecholamine release under stress
J Test | 2015
https://doi.org/10.1000/one

First paper body about tyrosine and catecholamine levels in soldiers.

### Tyrosine loading & catecholamine turnover
J Test | 2019
https://doi.org/10.1000/two

Second paper body about tyrosine and catecholamine turnover.
"""
HIT = {"title": "Oral <i>tyrosine</i> & catecholamine <script>x</script> output", "pmid": "123", "doi": None,
       "abstract": "", "journal": "J A", "year": "2007"}
MISS = {"title": "Whale migration", "pmid": "9", "doi": None, "abstract": "ocean"}


class Studies(unittest.TestCase):
    def setUp(self):
        self.kb = tempfile.mkdtemp()
        os.makedirs(self.kb + "/pubmed_feed")
        with open(self.kb + "/pubmed_feed/tyr.txt", "w") as f:
            f.write(KB)

    def test_finds_the_paper_a_passage_came_from(self):
        ctx = ("[SOURCE: tyr.txt]\nSecond paper body about tyrosine and catecholamine turnover.\n---\n"
               "[SOURCE: some-book.pdf]\nTyrosine catecholamine book text")
        got = a.pick_studies(TOPIC, ctx, [HIT, MISS, HIT], self.kb)
        self.assertEqual([a.study_url(s) for s in got], ["https://doi.org/10.1000/two", "https://pubmed.ncbi.nlm.nih.gov/123/"])

    def test_nothing_on_topic_means_no_box(self):
        self.assertEqual(a.studies_html(a.pick_studies(TOPIC, "", [MISS], self.kb)), "")
        self.assertEqual(a.pick_studies(TOPIC, "", None, self.kb), [])
        self.assertEqual(a.studies_html(None), "")

    def test_titles_are_safe_and_bad_links_dropped(self):
        h = a.studies_html([HIT, {"title": "x", "doi": "javascript:alert(1)", "pmid": None}])
        self.assertIn("Oral tyrosine &amp; catecholamine x output", h)
        self.assertNotIn("<script", h)
        self.assertEqual(h.count("<li"), 1)


class Caution(unittest.TestCase):
    def test_names_meds_and_habit_forming(self):
        h = a.caution_html("<p>Pairs with <b>methylphenidate</b>; kratom and nicotine too.</p>")
        for part in ("mentions methylphenidate.", "Kratom and nicotine can be habit-forming.", "Mixing kratom with opioids"):
            self.assertIn(part, h)

    def test_quiet_when_not_needed(self):
        self.assertEqual(a.caution_html("<p>L-DOPA forms from tyrosine; opioid receptors; magnesium.</p>"), "")
        self.assertNotIn("Mixing", a.caution_html("<p>Nicotine gum</p>"))


class Text(unittest.TestCase):
    def test_blurb_and_abstract(self):
        self.assertEqual(a.blurb("short"), "short")
        s = a.blurb("word " * 100)
        self.assertTrue(len(s) <= 200 and s.endswith("word..."))
        self.assertTrue(a.blurb("A" * 90 + " b. " + "c " * 100).endswith("b."))
        self.assertTrue(a.abstract_ends("start " + "x " * 900 + "finding").endswith("finding"))


class Article(unittest.TestCase):
    def test_whole_article_from_the_real_bot_code(self):
        import test_prostar_hack as t
        os.chdir(t.ROOT)
        bot = t.Bot()
        bot.SITE_BASE_URL = "https://example.test"
        bot._sanitize_topic = bot._short_title = lambda x: x
        bot._log_uplink = self.fail
        body = "<h2>1. A</h2><p>Tyrosine with methylphenidate.</p>"
        bot.llm = t.SimpleNamespace(generate_response=lambda *x, **k: json.dumps({"body": body, "hack": "Track it.", "priority": 2, "title": "T"}))
        html, _, _ = bot._beautify_for_blog("raw", TOPIC, None, studies=[HIT])
        self.assertLess(html.index("caution-box"), html.rindex("Tyrosine with methylphenidate"))
        self.assertLess(html.index("hack-box"), html.index("study-box"))
        plain, _, _ = bot._beautify_for_blog("raw", TOPIC, None)
        self.assertNotIn("study-box", plain)
        self.assertNotIn("{{SYNDICATE", plain)


if __name__ == "__main__":
    unittest.main()
