"""M161: a recorded fact the prose contradicts is rewritten from the prose, without changing the prose."""
import contextlib
import io
import json
import unittest
from pathlib import Path

from test_passages import P3_NEW, PassageFixture, Provider

FACTS = [
    {"chapter": "CH-0001", "fact": "Mara reads the letter as a warning.", "entities": [], "scope": "book"},
    {"chapter": "CH-0001", "fact": "The barge waits below the tower.", "entities": [], "scope": "book"},
]
OTHER = {"chapter": "CH-0000", "fact": "The pier was closed for the winter.", "entities": [], "scope": "book"}
REWRITTEN = "Mara reads the letter as an invitation."
NOTE = "Fact 1 says the letter is a warning; the chapter says it is an invitation."


class FactsProvider(Provider):
    """Records every role asked and every task capsule, and answers as `Provider` does."""

    def __init__(self, facts=None, **kwargs):
        reviser = kwargs.pop("reviser", None) or {
            "paragraphs": [],
            "dispositions": [{"note": "N-1", "action": "repaired", "paragraphs": [], "why": "fact 1 follows paragraph 3"}],
            "facts": facts if facts is not None else [{"n": 1, "fact": REWRITTEN, "paragraphs": [3]}],
        }
        super().__init__(reviser=reviser, **kwargs)
        self.roles: list[str] = []
        self.tasks: list[dict] = []

    def __call__(self, role, envelope, attempt_dir):
        self.roles.append(role)
        self.tasks.append(envelope["payload"]["task"])
        return super().__call__(role, envelope, attempt_dir)


class FactsFixture(PassageFixture):
    def setUp(self):
        super().setUp()
        self.book_dir = self.project / f"books/{self.book}"
        self.write_state(closed_chapters=["CH-0001"], consequences=[OTHER, *FACTS], previous_chapter_tail="an old tail")
        (self.book_dir / "work/CH-0001").mkdir(parents=True, exist_ok=True)
        (self.book_dir / "work/CH-0001/consequences.json").write_text(json.dumps({
            "schema": 1, "chapter": "CH-0001",
            "consequences": [{key: row[key] for key in ("fact", "entities", "scope")} for row in FACTS],
        }))
        (self.book_dir / "reader-state.md").write_text("# Reader State\n\nMara has read the letter.\n")

    def write_state(self, **values):
        path = self.book_dir / "state.yaml"
        state = json.loads(path.read_text())
        state.update(values)
        path.write_text(json.dumps(state))

    def read_state(self):
        return json.loads((self.book_dir / "state.yaml").read_text())

    def work_facts(self):
        return [row["fact"] for row in json.loads((self.book_dir / "work/CH-0001/consequences.json").read_text())["consequences"]]

    def untouched(self):
        """Every file facts-only must leave byte-identical, and the tail."""
        paths = (
            "manuscript/chapters/CH-0001.md", "translations/it/chapters/CH-0001.md",
            "translations/it/state.yaml", "reader-state.md",
        )
        return {
            **{rel: (self.book_dir / rel).read_bytes() for rel in paths},
            "tail": self.read_state().get("previous_chapter_tail"),
            "locale": self.bf._locale_state_now(self.project, self.book, "it"),
            "registry": self.bf._artifact_registry(self.project)["artifacts"][f"TRANSLATION-{self.book}-CH-0001-it"],
        }

    def revise(self, provider, notes=None):
        printed = io.StringIO()
        with contextlib.redirect_stderr(printed):
            report = self.bf.revise_passages(
                self.project, self.book, "CH-0001", notes or [{"note": NOTE}], provider, facts_only=True,
            )
        return report, printed.getvalue()


class FactsOnlyTests(FactsFixture):
    def test_a_fact_rewrite_with_no_prose_change_is_taken(self):
        before = self.untouched()
        provider = FactsProvider()
        report, _ = self.revise(provider)
        self.assertEqual(report["state"], "facts rewritten")
        self.assertEqual(report["facts"], [1])
        self.assertEqual(report["facts_dropped"], [])
        self.assertEqual(report["changed"], [])
        self.assertEqual([row["fact"] for row in self.read_state()["consequences"]], [OTHER["fact"], REWRITTEN, FACTS[1]["fact"]])
        self.assertEqual(self.work_facts(), [REWRITTEN, FACTS[1]["fact"]])
        self.assertEqual(self.untouched(), before)
        self.assertEqual(self.bf._stale_translations(self.project, self.book, "it"), {})

    def test_the_reviser_is_told_the_mode_and_may_change_no_paragraph(self):
        provider = FactsProvider()
        self.revise(provider)
        task = provider.tasks[0]
        self.assertIs(task["facts_only"], True)
        self.assertEqual(task["allowed"], [])
        self.assertEqual(task["facts"], [{"n": 1, "fact": FACTS[0]["fact"]}, {"n": 2, "fact": FACTS[1]["fact"]}])
        self.assertNotIn("reader_state", task)
        self.assertEqual(len(task["paragraphs"]), 4)

    def test_one_task_records_the_facts_and_nothing_of_the_prose(self):
        report, _ = self.revise(FactsProvider())
        plan = self.bf._load_plan(self.project)
        task = next(row for row in plan["tasks"] if row["id"] == f"REVISE-FACTS-{self.book}-CH-0001")
        self.assertEqual(task["state"], "succeeded")
        self.assertFalse(any(row["id"] == f"REVISE-PASSAGE-{self.book}-CH-0001" for row in plan["tasks"]))
        receipt = next((self.project / ".book-forge/runs").glob(f"*/attempts/{report['receipt']}/promotion-receipt.json"))
        files = {row["path"] for row in json.loads(receipt.read_text())["files"]}
        self.assertEqual(files, {
            f"books/{self.book}/state.yaml", f"books/{self.book}/work/CH-0001/consequences.json",
            f"books/{self.book}/reviews/CH-0001/passages.json",
        })
        record = json.loads((self.book_dir / "reviews/CH-0001/passages.json").read_text())["revisions"][-1]
        self.assertIs(record["facts_only"], True)
        self.assertEqual(record["facts"], {"taken": [1], "dropped": []})

    def test_a_paragraph_change_in_the_answer_is_dropped_and_named(self):
        before = self.untouched()
        provider = FactsProvider(reviser={
            "paragraphs": [{"n": 3, "text": P3_NEW}], "dispositions": [],
            "facts": [{"n": 1, "fact": REWRITTEN, "paragraphs": [3]}],
        })
        report, printed = self.revise(provider)
        self.assertEqual(report["changed"], [])
        self.assertEqual([row["n"] for row in report["refused"]], [3])
        self.assertIn("paragraph 3 is dropped", printed)
        self.assertEqual(self.untouched(), before)
        self.assertEqual(report["facts"], [1])

    def test_a_fact_naming_a_missing_paragraph_or_none_is_dropped(self):
        provider = FactsProvider(facts=[
            {"n": 1, "fact": REWRITTEN, "paragraphs": [9]},
            {"n": 2, "fact": "The barge has left.", "paragraphs": []},
        ])
        report, printed = self.revise(provider)
        self.assertEqual(report["state"], "unchanged")
        self.assertEqual(report["facts"], [])
        self.assertEqual(report["facts_dropped"], [
            {"n": 1, "why": "paragraph(s) [9] are not in the chapter"},
            {"n": 2, "why": "it names no paragraph"},
        ])
        self.assertIn("the rewrite of fact 1 is dropped", printed)
        self.assertEqual(self.read_state()["consequences"], [OTHER, *FACTS])
        self.assertEqual(self.work_facts(), [row["fact"] for row in FACTS])

    def test_a_rewrite_of_a_fact_that_is_not_recorded_is_dropped(self):
        report, _ = self.revise(FactsProvider(facts=[{"n": 3, "fact": REWRITTEN, "paragraphs": [3]}]))
        self.assertEqual(report["facts_dropped"], [{"n": 3, "why": "no recorded fact has this number"}])
        self.assertEqual(self.read_state()["consequences"], [OTHER, *FACTS])

    def test_no_editor_dash_repair_or_translator_is_asked(self):
        provider = FactsProvider(reviser={
            "paragraphs": [{"n": 3, "text": P3_NEW + " — a dash — and another — and one more."}],
            "dispositions": [], "facts": [{"n": 1, "fact": REWRITTEN, "paragraphs": [3]}],
        })
        self.revise(provider)
        self.assertEqual(provider.roles, ["reviser"])
        self.assertEqual(provider.asked, ["revise"])

    def test_a_chapter_without_recorded_facts_is_refused_before_any_call(self):
        self.write_state(consequences=[OTHER])
        provider = FactsProvider()
        with self.assertRaisesRegex(self.bf.BookForgeError, "no recorded facts"):
            self.revise(provider)
        self.assertEqual(provider.roles, [])
        plan = self.bf._load_plan(self.project)
        self.assertFalse(any(str(row["id"]).startswith("REVISE-") for row in plan["tasks"]))

    def test_a_correction_is_refused_in_this_mode(self):
        with self.assertRaisesRegex(self.bf.BookForgeError, "--facts-only"):
            self.revise(FactsProvider(), notes=[{"note": NOTE, "correction": True}])
        self.assertFalse((self.book_dir / "author-corrections.json").exists())

    def test_the_prompt_says_what_facts_only_asks(self):
        prompt = (Path(__file__).parents[1] / "assets/prompts/passage-reviser.md").read_text(encoding="utf-8")
        self.assertIn("`facts_only: true`", prompt)

    def test_a_revise_without_the_flag_carries_no_facts_only_key(self):
        provider = FactsProvider(reviser={"paragraphs": [], "dispositions": []})
        with contextlib.redirect_stderr(io.StringIO()):
            self.bf.revise_passages(self.project, self.book, "CH-0001", [{"note": NOTE, "paragraphs": [3]}], provider)
        self.assertNotIn("facts_only", provider.tasks[0])
        self.assertEqual(provider.tasks[0]["allowed"], [3])


class FactsOnlyCliTests(FactsFixture):
    def main(self, *arguments):
        stderr = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(stderr):
            code = self.bf.main(["--project", str(self.project), "revise", "--book", self.book, "--chapter", "CH-0001", *arguments])
        return code, stderr.getvalue()

    def test_the_flag_reaches_revise_passages(self):
        calls = []

        def recorder(project, book_id, chapter_id, notes, provider=None, **kwargs):
            calls.append({"notes": notes, **kwargs})
            return {"state": "unchanged"}

        self.bf.revise_passages = recorder
        code, _ = self.main("--note", NOTE, "--facts-only")
        self.assertEqual(code, 0)
        self.assertEqual(calls, [{"notes": [{"note": NOTE}], "facts_only": True}])
        calls.clear()
        self.assertEqual(self.main("--note", NOTE)[0], 0)
        self.assertEqual(calls, [{"notes": [{"note": NOTE}]}])

    def test_the_flag_is_refused_beside_another_mode(self):
        keep = Path(self.temp.name) / "keep.json"
        keep.write_text(json.dumps([]))
        for extra in (["--sequence"], ["--note", NOTE, "--correction"], ["--note", NOTE, "--keep", str(keep)], []):
            with self.subTest(extra=extra):
                code, printed = self.main("--facts-only", *extra)
                self.assertEqual(code, 2)
                self.assertIn("--facts-only", printed)


if __name__ == "__main__":
    unittest.main()
