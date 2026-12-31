import sys, tempfile, os, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from factmill.evidence import Topic
from factmill.store import Catalogue


def fresh():
    return Catalogue(os.path.join(tempfile.mkdtemp(), "t.db"))


class TestCatalogue(unittest.TestCase):
    def setUp(self):
        self.c = fresh()
        t = Topic(query="octopus", canonical="Octopus", qid="Q40152", sense="mollusc",
                  aliases=["octopus", "octopuses", "cow", "cattle"])
        self.tid = self.c.add_topic(t)

    def test_duplicate_is_refused(self):
        self.assertTrue(self.c.add_fact(self.tid, {"fact": "Octopuses have three hearts."})["stored"])
        r = self.c.add_fact(self.tid, {"fact": "Octopuses have three hearts"})
        self.assertFalse(r["stored"])
        self.assertIn("duplicate", r["reason"])

    def test_near_duplicate_is_refused(self):
        self.c.add_fact(self.tid, {"fact": "Octopuses have three hearts and blue blood."})
        r = self.c.add_fact(self.tid, {"fact": "Octopuses have three hearts and blue blood!"})
        self.assertFalse(r["stored"])

    def test_misspelling_matches(self):
        self.c.add_fact(self.tid, {"fact": "Octopuses have three hearts."})
        out = self.c.fetch("octopusses")
        self.assertEqual(len(out["facts"]), 1)
        self.assertTrue(out["match"].startswith(("fuzzy", "typo")))

    def test_plural_matches(self):
        self.c.add_fact(self.tid, {"fact": "Octopuses have three hearts."})
        self.assertEqual(len(self.c.fetch("octopus")["facts"]), 1)

    def test_same_fact_never_served_twice_to_one_reader(self):
        self.c.add_fact(self.tid, {"fact": "Octopuses have three hearts."})
        self.assertEqual(len(self.c.fetch("octopus", reader_id="r1")["facts"]), 1)
        self.assertEqual(len(self.c.fetch("octopus", reader_id="r1")["facts"]), 0)
        self.assertEqual(len(self.c.fetch("octopus", reader_id="r2")["facts"]), 1)

    def test_takedown_removes_from_serving_and_keeps_audit(self):
        fid = self.c.add_fact(self.tid, {"fact": "Octopuses have three hearts."})["fact_id"]
        self.c.takedown(fid, "wrong")
        self.assertEqual(len(self.c.fetch("octopus")["facts"]), 0)
        audit = self.c.audit(fid)
        self.assertEqual(audit["fact"]["status"], "retracted")
        self.assertEqual(audit["fact"]["retract_reason"], "wrong")
        self.assertGreaterEqual(len(audit["fact"]["audit_log"]), 2)

    def test_unknown_topic_is_a_fast_miss(self):
        out = self.c.fetch("zyzzyx quux")
        self.assertTrue(out["catalogue_miss"])
        self.assertEqual(out["facts"], [])

    def test_age_filter(self):
        self.c.add_fact(self.tid, {"fact": "Octopuses have three hearts.", "min_age": 10})
        self.assertEqual(len(self.c.fetch("octopus", age_band="6-8")["facts"]), 0)
        self.assertEqual(len(self.c.fetch("octopus", age_band="10-12")["facts"]), 1)

    def test_strict_safety_filter(self):
        self.c.add_fact(self.tid, {"fact": "Some mushrooms are poisonous to eat.",
                                   "danger_terms": ["poisonous"]})
        self.assertEqual(len(self.c.fetch("octopus", safety="strict")["facts"]), 0)
        self.assertEqual(len(self.c.fetch("octopus", safety="standard")["facts"]), 1)


if __name__ == "__main__":
    unittest.main()
