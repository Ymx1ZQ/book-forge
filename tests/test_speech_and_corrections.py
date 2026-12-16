"""M150: speech gets its own paragraph, and a `revise` note can stand as an author's correction."""
import argparse
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

from test_review import RoleProvider, prose
from engagement_support import with_engagement_fields

MODULE_PATH = Path(__file__).parents[1] / "scripts" / "book_forge.py"
MODEL = "openrouter/deepseek/deepseek-v4.1-flash-1017"

EXCHANGE = (
    '"It was fine," Ada said.\n'
    '"The form needs signing before Friday."\n'
    "She folded the letter and put it in her coat."
)
NOTE = "Do not name the bridge report here: she signs it in CH-0032."


def load_module():
    spec = importlib.util.spec_from_file_location("book_forge_speech", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def answer(text, model=MODEL, variant="low", number=1):
    return {
        "text": json.dumps(text), "provider": "openrouter", "model": model, "variant": variant,
        "session_id": f"ses-{number}", "tokens": {"input": 100, "output": 100}, "cost": 0.0,
        "latency_ms": 1, "finish": "stop",
    }


class SpeechParagraphTests(unittest.TestCase):
    def setUp(self):
        self.bf = load_module()

    def test_an_exchange_set_one_newline_apart_becomes_one_paragraph_per_line(self):
        text = f"# The Form\n\n{EXCHANGE}\n\nLater, the rain stopped."
        self.assertEqual(
            self.bf._speech_paragraphs(text),
            "# The Form\n\n"
            '"It was fine," Ada said.\n\n'
            '"The form needs signing before Friday."\n\n'
            "She folded the letter and put it in her coat.\n\n"
            "Later, the rain stopped.",
        )

    def test_guillemets_and_dialogue_dashes_open_a_speech(self):
        self.assertEqual(self.bf._speech_paragraphs("«Sì», disse.\n«No.»"), "«Sì», disse.\n\n«No.»")
        self.assertEqual(self.bf._speech_paragraphs("—Sí —dijo.\n—No."), "—Sí —dijo.\n\n—No.")

    def test_a_block_without_speech_keeps_its_newlines(self):
        text = "The list on the door read\nbread, salt, candles.\n\nShe went in."
        self.assertIs(self.bf._speech_paragraphs(text), text)

    def test_a_list_or_a_quotation_keeps_its_newlines(self):
        for text in ('- "bread"\n- "salt"', '> "One line,"\n> "and another."', '1. "First"\n2. "Second"'):
            self.assertEqual(self.bf._speech_paragraphs(text), text)

    def test_a_scene_break_does_not_hold_an_exchange_together(self):
        self.assertEqual(self.bf._speech_paragraphs('* * *\n"Hi."\n"Hello."'), '* * *\n\n"Hi."\n\n"Hello."')

    def test_paragraphs_already_apart_are_returned_unchanged(self):
        text = '"It was fine," Ada said.\n\n"The form needs signing."'
        self.assertIs(self.bf._speech_paragraphs(text), text)

    def test_the_writer_output_is_set_with_its_speeches_apart(self):
        contract = {"target_words": 30, "beats": []}
        value = self.bf.validate_writer_output(contract, json.dumps({
            "prose_markdown": f"# The Form\n\n{EXCHANGE}\n\nLater, the rain stopped over the harbor wall.",
            "beat_map": [], "consequences": [],
        }))
        self.assertIn('"It was fine," Ada said.\n\n"The form needs signing before Friday."\n\nShe folded', value["prose_markdown"])


class EditionTests(unittest.TestCase):
    def test_a_chapter_promoted_with_speeches_one_newline_apart_exports_them_apart(self):
        bf = load_module()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        project = Path(temp.name) / "world"
        bf.init_project(project, "World")
        book = bf.add_book(project, "Book")["id"]
        (project / f"books/{book}/chapters").mkdir()
        (project / f"books/{book}/chapters/CH-0001.json").write_text(json.dumps(
            {"schema": 1, "book": book, "id": "CH-0001", "order": 1, "target_words": 10, "imports": []}
        ))
        (project / f"books/{book}/manuscript/chapters/CH-0001.md").write_text(f"# The Form\n\n{EXCHANGE}\n", encoding="utf-8")
        state_path = project / f"books/{book}/state.yaml"
        state = json.loads(state_path.read_text())
        state["closed_chapters"] = ["CH-0001"]
        state_path.write_text(json.dumps(state))
        markdown = bf.assemble_edition(project, book, "en")["chapters"][0]["markdown"]
        self.assertIn('"It was fine," Ada said.\n\n"The form needs signing before Friday."\n\nShe folded', markdown)
        # The manuscript itself is not rewritten.
        self.assertIn('Ada said.\n"The form', (project / f"books/{book}/manuscript/chapters/CH-0001.md").read_text())


class ChapterFixture(unittest.TestCase):
    def setUp(self):
        self.bf = load_module()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name) / "world"
        self.bf.init_project(self.project, "World")
        self.book = self.bf.add_book(self.project, "Book")["id"]
        chapters = self.project / f"books/{self.book}/chapters"
        chapters.mkdir()
        self.contract = with_engagement_fields({
            "schema": 1, "book": self.book, "id": "CH-0001", "order": 1, "pov": "CHR-0001",
            "beats": ["Find signal"], "plants": [], "reveals": [], "target_words": 700,
            "imports": ["UNI-0001#kernel"], "pivotal": None, "title": "Chapter",
        })
        (chapters / "CH-0001.json").write_text(json.dumps(self.contract))
        self.corrections = self.project / f"books/{self.book}/author-corrections.json"

    def record(self, rows):
        self.corrections.write_text(json.dumps({"schema": 1, "corrections": [
            {"id": f"AC-{index:03d}", "issue": issue, "rows": named, "source": "notes.json"}
            for index, (issue, named) in enumerate(rows, 1)
        ]}))


class WriterReadsCorrectionsTests(ChapterFixture):
    def test_the_writer_reads_the_corrections_that_name_its_chapter_and_no_others(self):
        self.record([(NOTE, ["CH-0001"]), ("Another chapter's fact.", ["CH-0007"])])
        tasks = []

        def writer(role, envelope, attempt_dir):
            tasks.append(envelope["payload"]["task"])
            return answer({
                "prose_markdown": prose(), "beat_map": [{"beat": "Find signal", "evidence": "found"}], "consequences": [],
            })

        self.bf.draft_chapter(self.project, self.book, "CH-0001", provider=writer)
        self.assertEqual(tasks[0]["author_corrections"], [{"id": "AC-001", "issue": NOTE}])
        self.assertEqual(tasks[0]["corrections_stand"], self.bf.WRITER_CORRECTIONS_STAND)

    def test_a_chapter_without_corrections_gets_no_key(self):
        tasks = []

        def writer(role, envelope, attempt_dir):
            tasks.append(envelope["payload"]["task"])
            return answer({
                "prose_markdown": prose(), "beat_map": [{"beat": "Find signal", "evidence": "found"}], "consequences": [],
            })

        self.bf.draft_chapter(self.project, self.book, "CH-0001", provider=writer)
        self.assertNotIn("author_corrections", tasks[0])

    def test_the_prompts_say_what_the_corrections_are(self):
        prompts = Path(__file__).parents[1] / "assets" / "prompts"
        for name in ("writer.md", "technical-editor.md", "reviser.md"):
            self.assertIn("author_corrections", (prompts / name).read_text(encoding="utf-8"), name)


class ReviewReadsCorrectionsTests(ChapterFixture):
    def test_the_contract_half_and_the_reviser_read_the_chapter_corrections(self):
        def writer(role, envelope, attempt_dir):
            return answer({
                "prose_markdown": prose(), "beat_map": [{"beat": "Find signal", "evidence": "found"}], "consequences": [],
            })

        self.bf.draft_chapter(self.project, self.book, "CH-0001", provider=writer)
        self.record([(NOTE, ["CH-0001"])])
        tasks = {}

        class Recording(RoleProvider):
            def __call__(inner, role, envelope, attempt_dir):
                tasks.setdefault(inner._key(role, envelope), envelope["payload"]["task"])
                return super().__call__(role, envelope, attempt_dir)

        provider = Recording({
            "cold-reader": [{"findings": [], "events": ["Ada signs."], "undefined_terms": [], "stakes": "the form"}],
            "technical-editor": [{"findings": [], "consequences": []}],
            "reviser": [{
                "prose_markdown": prose(), "beat_map": [{"beat": "Find signal", "evidence": "found"}],
                "consequences": [], "dispositions": [], "reader_state": "Ada knows.",
            }],
        })
        self.bf.review_and_close_chapter(self.project, self.book, "CH-0001", provider=provider)
        self.assertEqual(tasks["technical-contract"]["author_corrections"], [{"id": "AC-001", "issue": NOTE}])
        self.assertEqual(tasks["technical-contract"]["corrections_check"], self.bf.CORRECTIONS_CHECK)
        self.assertNotIn("author_corrections", tasks["technical-editor"])
        self.assertEqual(tasks["reviser"]["author_corrections"], [{"id": "AC-001", "issue": NOTE}])
        self.assertEqual(tasks["reviser"]["corrections_stand"], self.bf.AUTHOR_CORRECTIONS_STAND)


SOURCE = (
    "# The Form\n\nAda walked past the bridge and thought of the report she had signed that morning.\n\n"
    "The harbor was quiet, and the boats knocked against the wall.\n"
)


class Reviser:
    def __init__(self):
        self.asked = []

    def __call__(self, role, envelope, attempt_dir):
        payload = envelope["payload"]
        task, prompt = payload["task"], payload["role_prompt"]
        self.asked.append(role)
        if "Revise only the paragraphs the notes point at" in prompt:
            value = {"paragraphs": [{"n": 2, "text": "Ada walked past the bridge without looking at it."}], "dispositions": []}
        else:
            value = {"verdicts": [{"n": row["n"], "ok": True, "why": "kept"} for row in task["changes"]]}
        return answer(value, payload["model"], payload["variant"], len(self.asked))


class ReviseCorrectionTests(ChapterFixture):
    def setUp(self):
        super().setUp()
        manuscript = self.project / f"books/{self.book}/manuscript/chapters"
        manuscript.mkdir(parents=True, exist_ok=True)
        (manuscript / "CH-0001.md").write_text(SOURCE, encoding="utf-8")

    def revise(self, notes):
        return self.bf.revise_passages(self.project, self.book, "CH-0001", notes, Reviser())

    def test_a_marked_note_is_recorded_once_against_its_chapter_and_applied(self):
        report = self.revise([{"note": NOTE, "anchor": "the report", "correction": True}])
        self.assertEqual(report["state"], "revised")
        self.assertEqual(report["corrections"], ["AC-001"])
        rows = json.loads(self.corrections.read_text())["corrections"]
        self.assertEqual(rows, [{
            "id": "AC-001", "issue": NOTE, "rows": ["CH-0001"], "source": f"books/{self.book}/feedback/CH-0001.json",
        }])
        again = self.revise([{"note": NOTE, "anchor": "Ada walked", "correction": True}])
        self.assertEqual(again["corrections"], ["AC-001"])
        self.assertEqual(len(json.loads(self.corrections.read_text())["corrections"]), 1)

    def test_an_unmarked_note_is_not_recorded(self):
        report = self.revise([{"note": "Shorter, please.", "anchor": "the report"}])
        self.assertNotIn("corrections", report)
        self.assertFalse(self.corrections.exists())

    def test_the_correction_is_recorded_before_the_call(self):
        def failing(role, envelope, attempt_dir):
            raise self.bf.BookForgeError("provider refused")

        with self.assertRaises(self.bf.BookForgeError):
            self.bf.revise_passages(
                self.project, self.book, "CH-0001", [{"note": NOTE, "anchor": "the report", "correction": True}], failing,
            )
        self.assertEqual(json.loads(self.corrections.read_text())["corrections"][0]["issue"], NOTE)

    def test_the_command_line_marks_its_notes(self):
        args = argparse.Namespace(notes=None, note=NOTE, anchor="the report", keep=None, correction=True)
        self.assertEqual(self.bf._cli_notes(args), [{"note": NOTE, "anchor": "the report", "correction": True}])
        notes_file = Path(self.temp.name) / "notes.json"
        notes_file.write_text(json.dumps([{"note": "one"}, {"note": "two", "correction": True}]))
        args = argparse.Namespace(notes=notes_file, note=None, anchor=None, keep=None, correction=False)
        self.assertEqual(self.bf._cli_notes(args), [{"note": "one"}, {"note": "two", "correction": True}])
        args = argparse.Namespace(notes=None, note=None, anchor=None, keep=Path("keep.json"), correction=True)
        with self.assertRaises(self.bf.BookForgeError):
            self.bf._cli_notes(args)


if __name__ == "__main__":
    unittest.main()
