"""M144: a book repair rewrites the withheld facts a finding names, and the brief outranks them.

A book's withheld fact said a gesture and a pet name were the one true memory its
narrator keeps; the brief and an author's correction said the dream adds them around
that memory. The audit's brief check ranked the brief above canon rows and the
timeline only, the schedule passes did not read the brief at all, and no repair
could rewrite a withheld fact: the designer flipped the chapter that followed the
brief five times, and a review naming the withheld fact was refused.
"""

import contextlib
import io
import json
import re
import unittest
from unittest import mock

from test_book_review_findings import DesignedBook
from test_design_repair import RepairProvider, load_module


def chapter(order, **fields):
    return {"id": f"CH-{order:04d}", "order": order, "title": "t", "beats": [f"beat {order}"], **fields}


CORRECTED = "The diver met the warden once as a child; the hand she remembers is the dream's."


class WithheldProvider(RepairProvider):
    """A RepairProvider that answers the withheld repair with `answers`, one per ask."""

    def __init__(self, bf, answers=None, **kwargs):
        super().__init__(bf, **kwargs)
        self.answers = list(answers or [])
        self.withheld_capsules = []

    def __call__(self, role, envelope, attempt_dir):
        task = envelope["payload"]["task"]
        if role == "designer" and (task.get("chunk") or {}).get("part") == "withheld":
            self.calls.append(role)
            self.withheld_capsules.append(task)
            rows = task["rows_to_rewrite"]
            answer = self.answers.pop(0) if self.answers else [{**row, "fact": CORRECTED} for row in rows]
            return self._ok(envelope, {
                "withheld": answer,
                "decisions": [{"finding": "R-001", "choice": "The hand is the dream's.", "rows": [row["id"] for row in rows]}],
            }, role)
        return super().__call__(role, envelope, attempt_dir)


class ScopeTests(unittest.TestCase):
    def setUp(self):
        self.bf = load_module()
        self.scope = {
            "scope": "book", "book": "BOOK-0001",
            "proposal": {"chapters": [chapter(order) for order in range(1, 9)], "withheld": [{"id": "WH-0001"}]},
            "brief": {"plot": "The hand is the dream's."}, "brief_path": "books/BOOK-0001/book-brief.json",
            "author_corrections": [
                {"id": "AC-001", "issue": "The hand is the dream's.", "rows": ["WH-0001"]},
                {"id": "AC-002", "issue": "Chapter seven is wrong.", "rows": ["CH-0007"]},
            ],
            "corrections_path": "books/BOOK-0001/author-corrections.json", "brief_check": self.bf.BOOK_BRIEF_CHECK,
        }

    def chunk(self, category, first, last):
        return {"category": category, "first_order": first, "last_order": last}

    def test_a_schedule_pass_reads_the_brief_and_the_check(self):
        schedule = self.bf._audit_chunk_scope(self.scope, self.chunk("schedule", 1, 4))
        self.assertEqual(schedule["brief"], self.scope["brief"])
        self.assertEqual(schedule["brief_check"], self.bf.BOOK_BRIEF_CHECK)

    def test_a_correction_on_a_withheld_fact_reaches_every_pass(self):
        for category in ("window", "schedule"):
            sliced = self.bf._audit_chunk_scope(self.scope, self.chunk(category, 1, 4))
            self.assertEqual([row["id"] for row in sliced["author_corrections"]], ["AC-001"], category)

    def test_a_correction_on_a_chapter_reaches_the_passes_that_read_it(self):
        sliced = self.bf._audit_chunk_scope(self.scope, self.chunk("schedule", 5, 8))
        self.assertEqual([row["id"] for row in sliced["author_corrections"]], ["AC-001", "AC-002"])

    def test_the_brief_check_ranks_the_brief_above_the_withheld_facts_and_the_promises(self):
        check = self.bf.BOOK_BRIEF_CHECK
        self.assertIn("withheld fact", check)
        self.assertIn("promise a chapter plants", check)
        self.assertIn("never the chapter that follows the brief", check)


class WithheldRepairTests(DesignedBook):
    def setUp(self):
        super().setUp()
        self.withhold("nursery")

    def run_review(self, provider, rows):
        return self.bf.execute_book_design(
            self.project, self.book, provider=provider, no_chorus=True, no_post_chorus=True,
            findings=self.review([{"id": "N-1", "rows": rows, "issue": "The brief says the hand is the dream's."}]),
        )

    def withheld_on_disk(self):
        found = re.search(r"^## Withheld\s*\n+(\[.*\])\s*$", self.design.read_text(), re.MULTILINE)
        return json.loads(found.group(1))

    def test_a_finding_on_a_withheld_fact_rewrites_it_before_the_chapters(self):
        provider = WithheldProvider(self.bf, audits=[[]])
        with contextlib.redirect_stderr(io.StringIO()) as err:
            result = self.run_review(provider, ["WH-0001", "CH-0005"])
        self.assertEqual(result["state"], "design_clean")
        self.assertEqual(len(provider.withheld_capsules), 1)
        capsule = provider.withheld_capsules[0]
        self.assertEqual([row["id"] for row in capsule["rows_to_rewrite"]], ["WH-0001"])
        self.assertEqual(capsule["repair"]["book_brief"]["premise"], "A diver decides.")
        self.assertEqual([row["rows"] for row in capsule["repair"]["author_corrections"]], [["CH-0005", "WH-0001"]])
        self.assertIn("CH-0005", [row["id"] for row in capsule["written_so_far"]])
        # The chapter slice is asked after the withheld rows and reads them corrected.
        chapter_capsule = provider.repair_capsules[0]
        self.assertEqual(chapter_capsule["repair"]["rewrite_only"], ["CH-0005"])
        self.assertEqual(chapter_capsule["spine"]["withheld"][0]["fact"], CORRECTED)
        self.assertEqual(self.withheld_on_disk()[0]["fact"], CORRECTED)
        self.assertIn("rewrote withheld facts WH-0001", err.getvalue())
        decisions = json.loads((self.project / f"books/{self.book}/design-decisions.json").read_text())
        self.assertIn("The hand is the dream's.", json.dumps(decisions))

    def test_a_finding_may_name_a_withheld_fact_alone(self):
        provider = WithheldProvider(self.bf, audits=[[]])
        with contextlib.redirect_stderr(io.StringIO()):
            result = self.run_review(provider, ["WH-0001"])
        self.assertEqual(result["state"], "design_clean")
        self.assertEqual(provider.repair_capsules, [])
        self.assertEqual(self.withheld_on_disk()[0]["fact"], CORRECTED)

    def test_every_audit_pass_is_forgotten(self):
        provider = WithheldProvider(self.bf, audits=[[]])
        with mock.patch.object(self.bf, "_forget_task_calls", wraps=self.bf._forget_task_calls) as forget, \
                contextlib.redirect_stderr(io.StringIO()):
            self.run_review(provider, ["WH-0001"])
        self.assertTrue(any("touching" not in call.kwargs for call in forget.call_args_list))

    def test_an_unknown_withheld_fact_refuses_the_file(self):
        with self.assertRaises(self.bf.BookForgeError) as caught:
            self.run_review(WithheldProvider(self.bf), ["WH-0099"])
        self.assertIn("WH-0099", str(caught.exception))

    def test_an_answer_without_the_row_is_asked_again_with_the_problem(self):
        provider = WithheldProvider(self.bf, answers=[[]], audits=[[]])
        with contextlib.redirect_stderr(io.StringIO()):
            result = self.run_review(provider, ["WH-0001"])
        self.assertEqual(result["state"], "design_clean")
        self.assertEqual(len(provider.withheld_capsules), 2)
        self.assertIn("WH-0001 is missing", provider.withheld_capsules[1]["repair"]["correction"]["problem"])

    def test_a_row_moved_to_the_first_chapter_is_refused(self):
        provider = WithheldProvider(self.bf)
        first = [{"id": "WH-0001", "fact": CORRECTED, "seen_as": "Strangers.", "revealed_in": "CH-0001", "never_write": []}]
        provider.answers = [first, first]
        with self.assertRaises(self.bf.BookForgeError) as caught, contextlib.redirect_stderr(io.StringIO()):
            self.run_review(provider, ["WH-0001"])
        self.assertIn("withheld.reveal-first-chapter", str(caught.exception))
        self.assertEqual(self.withheld_on_disk()[0]["fact"], "They met as children.")


if __name__ == "__main__":
    unittest.main()
