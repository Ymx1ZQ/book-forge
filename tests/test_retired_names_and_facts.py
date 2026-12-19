"""M157: a revision keeps the chapter's recorded facts true, and a name the author retired
does not reach a later draft."""
import contextlib
import io
import json
from pathlib import Path

from test_review import RoleProvider, cold_answer, prose
from test_speech_and_corrections import SOURCE, ChapterFixture, answer

RENAME = "Ada's surname is now Rowe (canon CHR-0001): change 'Ada Marsh' to 'Ada Rowe'; change nothing else."
RETIRED = [{"name": "Marsh", "now": "Rowe", "correction": "AC-001"}]


class Fixture(ChapterFixture):
    def canon(self, text):
        path = self.project / "universe/canon/characters/CHR-0001.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def state(self, **values):
        path = self.project / f"books/{self.book}/state.yaml"
        state = json.loads(path.read_text())
        state.update(values)
        path.write_text(json.dumps(state))

    def read_state(self):
        return json.loads((self.project / f"books/{self.book}/state.yaml").read_text())

    def manuscript(self, chapter_id, text):
        path = self.project / f"books/{self.book}/manuscript/chapters/{chapter_id}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


class WhichNamesAreRetiredTests(Fixture):
    def test_a_renaming_correction_retires_the_old_word(self):
        self.canon("# Ada Rowe\n\nAda Rowe keeps the harbor records.")
        self.record([(RENAME, ["CH-0003"])])
        self.assertEqual(self.bf._retired_names(self.project, self.book), RETIRED)

    def test_no_word_is_retired_while_the_canon_still_uses_it(self):
        self.canon("# Ada Rowe\n\nAda Rowe works for Marsh and Sons.")
        self.record([(RENAME, ["CH-0003"])])
        self.assertEqual(self.bf._retired_names(self.project, self.book), [])

    def test_a_new_name_the_canon_does_not_carry_retires_nothing(self):
        self.canon("# Ben Hale\n\nBen Hale keeps the harbor records.")
        self.record([(RENAME, ["CH-0003"])])
        self.assertEqual(self.bf._retired_names(self.project, self.book), [])

    def test_a_correction_of_common_words_retires_nothing(self):
        self.canon("# Ada Rowe\n\nAda Rowe cooks.")
        self.record([
            ("The dish is pansoti: change 'ravioli' to 'pansoti' here; change nothing else.", ["CH-0005"]),
            ("Her debt dates from first year: change 'From the autumn.' to 'From first year.'", ["CH-0006"]),
        ])
        self.assertEqual(self.bf._retired_names(self.project, self.book), [])

    def test_a_name_renamed_twice_ends_at_the_name_the_canon_carries(self):
        self.canon("# Ada Lane\n\nAda Lane keeps the harbor records.")
        self.record([(RENAME, ["CH-0003"]), ("Change 'Ada Rowe' to 'Ada Lane'.", ["CH-0004"])])
        self.assertEqual(self.bf._retired_names(self.project, self.book), [
            {"name": "Marsh", "now": "Lane", "correction": "AC-001"},
            {"name": "Rowe", "now": "Lane", "correction": "AC-002"},
        ])


def writer_answer(text, fact="Marsh signs the form."):
    return answer({
        "prose_markdown": prose() + "\n\n" + text,
        "beat_map": [{"beat": "Find signal", "evidence": "Marsh found it"}],
        "consequences": [{"fact": fact, "entities": ["CHR-0001"], "scope": "book"}],
    })


class ADraftNeverCarriesARetiredNameTests(Fixture):
    def setUp(self):
        super().setUp()
        self.canon("# Ada Rowe\n\nAda Rowe keeps the harbor records.")
        self.record([(RENAME, ["CH-0003"])])

    def test_the_writer_is_told_and_its_draft_is_written_with_the_new_name(self):
        tasks = []

        def writer(role, envelope, attempt_dir):
            tasks.append(envelope["payload"]["task"])
            return writer_answer("Ada Marsh waved. Marsh laughed, and Marshall did not.")

        self.bf.draft_chapter(self.project, self.book, "CH-0001", provider=writer)
        self.assertEqual(tasks[0]["retired_names"], RETIRED)
        self.assertIn("retired_names", tasks[0]["retired_names_stand"])
        work = self.project / f"books/{self.book}/work/CH-0001"
        draft = (work / "draft.md").read_text()
        self.assertIn("Ada Rowe waved. Rowe laughed, and Marshall did not.", draft)
        self.assertEqual(json.loads((work / "consequences.json").read_text())["consequences"][0]["fact"], "Rowe signs the form.")
        self.assertEqual(json.loads((work / "beat-map.json").read_text())["beats"][0]["evidence"], "Rowe found it")
        record = json.loads((self.project / f"books/{self.book}/reviews/CH-0001/retired-names.json").read_text())
        self.assertEqual(record["replaced"][-1]["names"], [{"name": "Marsh", "now": "Rowe", "count": 4}])

    def test_the_book_state_is_swept_before_the_writer_reads_it(self):
        self.state(
            consequences=[{"chapter": "CH-0000", "fact": "Ada Marsh adds Ben to her contacts.", "entities": [], "scope": "book"}],
            previous_chapter_tail="Marsh closed the door.",
        )
        states = []

        def writer(role, envelope, attempt_dir):
            states.append(envelope["payload"]["state"])
            return writer_answer("Ada waved.", fact="Ada waves.")

        self.bf.draft_chapter(self.project, self.book, "CH-0001", provider=writer)
        self.assertEqual(states[0]["book_state"]["consequences"][0]["fact"], "Ada Rowe adds Ben to her contacts.")
        self.assertEqual(states[0]["previous_chapter_tail"], "Rowe closed the door.")
        self.assertEqual(self.read_state()["consequences"][0]["fact"], "Ada Rowe adds Ben to her contacts.")

    def test_a_closed_chapter_still_carrying_a_retired_name_is_named_with_its_command(self):
        self.manuscript("CH-0002", "# Two\n\nAda Marsh waved.\n")
        self.manuscript("CH-0003", "# Three\n\nAda Rowe waved.\n")
        self.state(closed_chapters=["CH-0002", "CH-0003"])
        printed = io.StringIO()
        with contextlib.redirect_stderr(printed):
            report = self.bf._sweep_retired_names(self.project, self.book)
        self.assertEqual(report["chapters"], {"CH-0002": ["Marsh"]})
        self.assertIn(f"revise --book {self.book} --chapter CH-0002", printed.getvalue())
        self.assertIn("Ada Marsh waved.", (self.project / f"books/{self.book}/manuscript/chapters/CH-0002.md").read_text())

    def test_a_reviser_that_writes_a_retired_name_closes_the_chapter_with_the_new_one(self):
        self.bf.draft_chapter(self.project, self.book, "CH-0001", provider=lambda *a: writer_answer("Ada waved.", "Ada waves."))
        provider = RoleProvider({
            "cold-reader": [cold_answer()],
            "technical-editor": [{"findings": [], "consequences": []}],
            "reviser": [{
                "prose_markdown": prose() + "\n\nAda Marsh waved.",
                "beat_map": [{"beat": "Find signal", "evidence": "found"}],
                "consequences": [{"fact": "Marsh waves.", "entities": [], "scope": "book"}],
                "dispositions": [], "reader_state": "Marsh is at the harbor.",
            }],
        })
        self.bf.review_and_close_chapter(self.project, self.book, "CH-0001", provider=provider)
        chapter = (self.project / f"books/{self.book}/manuscript/chapters/CH-0001.md").read_text()
        self.assertIn("Ada Rowe waved.", chapter)
        self.assertNotIn("Marsh", chapter)
        state = self.read_state()
        self.assertEqual(state["consequences"][-1]["fact"], "Rowe waves.")
        self.assertNotIn("Marsh", state["previous_chapter_tail"])
        self.assertIn("Rowe is at the harbor.", (self.project / f"books/{self.book}/reader-state.md").read_text())

    def test_a_book_without_a_renaming_correction_gets_no_key(self):
        self.corrections.unlink()
        tasks = []

        def writer(role, envelope, attempt_dir):
            tasks.append(envelope["payload"]["task"])
            return writer_answer("Ada Marsh waved.")

        self.bf.draft_chapter(self.project, self.book, "CH-0001", provider=writer)
        self.assertNotIn("retired_names", tasks[0])
        self.assertIn("Ada Marsh waved.", (self.project / f"books/{self.book}/work/CH-0001/draft.md").read_text())


FACTS = [
    {"chapter": "CH-0001", "fact": "Ada signed the bridge report that morning.", "entities": [], "scope": "book"},
    {"chapter": "CH-0001", "fact": "The harbor is quiet.", "entities": [], "scope": "book"},
]
OTHER = {"chapter": "CH-0000", "fact": "Ben signed the bridge report.", "entities": [], "scope": "book"}
REWRITTEN = "Ada walked past the bridge without thinking of the report."


class FactReviser:
    """Rewrites paragraph 2 and the first fact; the checker passes or reverts the paragraph."""

    def __init__(self, ok=True, paragraphs=(2,)):
        self.ok = ok
        self.paragraphs = list(paragraphs)
        self.tasks = []

    def __call__(self, role, envelope, attempt_dir):
        payload = envelope["payload"]
        task, prompt = payload["task"], payload["role_prompt"]
        self.tasks.append(task)
        if "Revise only the paragraphs the notes point at" in prompt:
            value = {
                "paragraphs": [{"n": 2, "text": "Ada walked past the bridge without looking at it."}],
                "dispositions": [],
                "facts": [{"n": 1, "fact": REWRITTEN, "paragraphs": self.paragraphs}],
                "reader_state": {"text": "Ada walked past the bridge.", "paragraphs": self.paragraphs},
            }
        else:
            value = {"verdicts": [{"n": row["n"], "ok": self.ok, "why": "checked"} for row in task["changes"]]}
        return answer(value, payload["model"], payload["variant"], len(self.tasks))


class ARevisionKeepsItsFactsTrueTests(Fixture):
    def setUp(self):
        super().setUp()
        self.manuscript("CH-0001", SOURCE)
        self.state(closed_chapters=["CH-0001"], consequences=[OTHER, *FACTS], previous_chapter_tail="an old tail")
        book = self.project / f"books/{self.book}"
        (book / "work/CH-0001").mkdir(parents=True, exist_ok=True)
        (book / "work/CH-0001/consequences.json").write_text(json.dumps({
            "schema": 1, "chapter": "CH-0001",
            "consequences": [{key: row[key] for key in ("fact", "entities", "scope")} for row in FACTS],
        }))
        (book / "coldread-state").mkdir(exist_ok=True)
        (book / "coldread-state/CH-0001.md").write_text("# Synthetic Previous — CH-0001\n\nAda signed the report.\n")
        (book / "reader-state.md").write_text("# Reader State\n\nAda signed the report.\n")

    def revise(self, provider):
        return self.bf.revise_passages(
            self.project, self.book, "CH-0001", [{"note": "She does not sign it yet.", "anchor": "Ada walked"}], provider,
        )

    def test_the_reviser_is_given_the_chapter_s_facts_and_reader_state(self):
        provider = FactReviser()
        self.revise(provider)
        self.assertEqual(provider.tasks[0]["facts"], [{"n": 1, "fact": FACTS[0]["fact"]}, {"n": 2, "fact": FACTS[1]["fact"]}])
        self.assertEqual(provider.tasks[0]["reader_state"], "Ada signed the report.")

    def test_a_fact_the_kept_change_made_untrue_is_rewritten_everywhere_it_is_kept(self):
        report = self.revise(FactReviser())
        self.assertEqual(report["facts"], [1])
        state = self.read_state()
        self.assertEqual([row["fact"] for row in state["consequences"]], [OTHER["fact"], REWRITTEN, FACTS[1]["fact"]])
        book = self.project / f"books/{self.book}"
        work = json.loads((book / "work/CH-0001/consequences.json").read_text())["consequences"]
        self.assertEqual([row["fact"] for row in work], [REWRITTEN, FACTS[1]["fact"]])
        self.assertIn("Ada walked past the bridge.", (book / "reader-state.md").read_text())
        self.assertIn("Ada walked past the bridge.", (book / "coldread-state/CH-0001.md").read_text())
        chapter = (book / "manuscript/chapters/CH-0001.md").read_text()
        self.assertEqual(state["previous_chapter_tail"], chapter.rstrip()[-2000:])

    def test_a_rewrite_tied_to_a_reverted_paragraph_is_dropped(self):
        report = self.revise(FactReviser(ok=False))
        self.assertEqual(report["state"], "unchanged")
        self.assertEqual(self.read_state()["consequences"], [OTHER, *FACTS])
        self.assertIn("Ada signed the report.", (self.project / f"books/{self.book}/reader-state.md").read_text())

    def test_a_rewrite_that_names_no_paragraph_is_dropped(self):
        report = self.revise(FactReviser(paragraphs=()))
        self.assertEqual(report["state"], "revised")
        self.assertEqual(report.get("facts", []), [])
        self.assertEqual(self.read_state()["consequences"], [OTHER, *FACTS])

    def test_the_prompt_says_what_the_facts_are(self):
        prompt = (Path(__file__).parents[1] / "assets/prompts/passage-reviser.md").read_text(encoding="utf-8")
        self.assertIn("`facts`", prompt)
        self.assertIn("`reader_state`", prompt)


if __name__ == "__main__":
    import unittest

    unittest.main()
