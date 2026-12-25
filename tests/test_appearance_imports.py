"""M170: a chapter's writer, reviser and sequence check see how the characters on its page look.

A pilot project's canon kept each character's look in an `appearance` block, and no
contract imported one: the designer imports `#summary` and `#voice`. A chapter gave
a character her hair tied back where the canon cuts it short, and no read could know.
The look is added when a chapter role's envelope is built, never to the contract, so
what a closed chapter and its translations are pinned to stays as it was."""
import json
import tempfile
import unittest
from pathlib import Path

from engagement_support import with_engagement_fields
from test_passages import Provider as TranslationProvider
from test_passages import SOURCE
from test_review import MODEL, cold_answer, load_module
from test_sequence_check import CASE, DOOR, SeqProvider, chapter

LOOK = "A grey braid to her waist and a burn scar across the back of her left hand."
MARA = (
    "---\nid: CHR-0001\ncontinuity: CNT-0001\n---\n\n# Mara\n\n"
    "<!-- bf:block summary -->\nA diver who will not explain herself.\n\n"
    "<!-- bf:block voice -->\nShe answers questions with questions.\n\n"
    f"<!-- bf:block appearance -->\n{LOOK}\n"
)
# A character canon gives no look.
TOMAS = (
    "---\nid: CHR-0002\ncontinuity: CNT-0001\n---\n\n# Tomas\n\n"
    "<!-- bf:block summary -->\nThe harbour warden, who keeps the keys.\n"
)
IMPORTS = ["UNI-0001#kernel", "CHR-0001#summary", "CHR-0001#voice", "CHR-0002#summary"]


def write_cast(project):
    characters = project / "universe" / "canon" / "characters"
    (characters / "CHR-0001.md").write_text(MARA, encoding="utf-8")
    (characters / "CHR-0002.md").write_text(TOMAS, encoding="utf-8")


class LookImportTests(unittest.TestCase):
    def setUp(self):
        self.bf = load_module()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name) / "world"
        self.bf.init_project(self.project, "World", chorus_models=[])
        write_cast(self.project)
        self.bf.rebuild_indexes(self.project)

    def imports(self, imports):
        return self.bf._chapter_imports(self.project, {"imports": list(imports)})

    def test_a_character_whose_summary_is_imported_brings_their_look(self):
        self.assertEqual(self.imports(IMPORTS), [*IMPORTS, "CHR-0001#appearance"])

    def test_a_character_without_a_look_adds_nothing(self):
        imports = ["UNI-0001#kernel", "CHR-0002#summary"]
        self.assertEqual(self.imports(imports), imports)

    def test_a_voice_without_the_summary_brings_no_look(self):
        imports = ["UNI-0001#kernel", "CHR-0001#voice"]
        self.assertEqual(self.imports(imports), imports)

    def test_a_look_the_contract_imports_is_not_added_twice(self):
        imports = ["CHR-0001#appearance", "CHR-0001#summary"]
        self.assertEqual(self.imports(imports), imports)

    def test_the_look_reaches_the_envelope_context(self):
        envelope = self.bf.build_envelope(
            self.project, role="writer", task_capsule={}, imports=self.imports(IMPORTS),
            state={}, tools=[], max_output_tokens=2000,
        )
        rows = {row["id"]: row["content"] for row in envelope["payload"]["context"]}
        self.assertIn(LOOK, rows["CHR-0001#appearance"])
        self.assertNotIn("CHR-0002#appearance", rows)


class ContextProvider(SeqProvider):
    """Keeps the canon blocks each call was shown, by role and technical-editor half."""

    def __init__(self, responses, reads=None):
        super().__init__(responses, reads)
        self.contexts = []

    def __call__(self, role, envelope, attempt_dir):
        with self.lock:
            self.contexts.append((self._key(role, envelope), [row["id"] for row in envelope["payload"]["context"]]))
        return super().__call__(role, envelope, attempt_dir)

    def shown(self, key):
        return [ids for role, ids in self.contexts if role == key]


class ChapterEnvelopeTests(unittest.TestCase):
    """A contract designed before the change, with no look in its imports, is written and closed with one."""

    def setUp(self):
        self.bf = load_module()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name) / "world"
        self.bf.init_project(self.project, "World")
        self.book = self.bf.add_book(self.project, "Book")["id"]
        write_cast(self.project)
        chapter_dir = self.project / f"books/{self.book}/chapters"
        chapter_dir.mkdir()
        self.contract_path = chapter_dir / "CH-0001.json"
        self.contract = with_engagement_fields({
            "schema": 1, "book": self.book, "id": "CH-0001", "order": 1, "title": "Chapter",
            "pov": "CHR-0001", "beats": ["Find signal"], "plants": [], "reveals": [],
            "target_words": 700, "imports": list(IMPORTS), "pivotal": None,
        })
        self.contract_path.write_text(json.dumps(self.contract))
        self.prose = chapter(CASE, DOOR)
        draft = {"prose_markdown": self.prose, "beat_map": [{"beat": "Find signal", "evidence": "found"}], "consequences": []}
        self.writer_contexts = []
        contexts = self.writer_contexts

        class DraftProvider:
            def __call__(inner_self, role, envelope, attempt_dir):
                contexts.append([row["id"] for row in envelope["payload"]["context"]])
                return {"text": json.dumps(draft), "provider": "openrouter", "model": MODEL, "variant": "low",
                        "session_id": "ses-draft", "tokens": {"input": 1000, "output": 800}, "cost": .001,
                        "latency_ms": 10, "finish": "stop"}

        self.bf.draft_chapter(self.project, self.book, "CH-0001", provider=DraftProvider())
        self.provider = ContextProvider({
            "cold-reader": [cold_answer()],
            "technical-editor": [{"findings": [], "consequences": []}],
            "reviser": [{
                "prose_markdown": self.prose, "beat_map": [{"beat": "Find signal", "evidence": "found"}],
                "consequences": [], "dispositions": [], "reader_state": "Mara is at the door.",
            }],
        })
        self.closed = self.bf.review_and_close_chapter(self.project, self.book, "CH-0001", provider=self.provider)

    def test_the_writer_sees_the_look(self):
        self.assertEqual(len(self.writer_contexts), 1)
        self.assertIn("CHR-0001#appearance", self.writer_contexts[0])
        self.assertNotIn("CHR-0002#appearance", self.writer_contexts[0])

    def test_the_reviser_and_the_technical_editor_see_it(self):
        self.assertEqual(self.closed["state"], "closed")
        for key in ("reviser", "technical-editor"):
            with self.subTest(role=key):
                shown = self.provider.shown(key)
                self.assertTrue(shown)
                for ids in shown:
                    self.assertIn("CHR-0001#appearance", ids)
                    self.assertNotIn("CHR-0002#appearance", ids)
        # The contract half is asked without canon, and stays so.
        self.assertEqual(self.provider.shown("technical-contract"), [[]])

    def test_every_sequence_read_sees_the_looks_and_no_other_canon(self):
        shown = self.provider.shown("sequence-checker")
        self.assertGreaterEqual(len(shown), 2)
        for ids in shown:
            self.assertEqual(ids, ["CHR-0001#appearance"])

    def test_the_contract_is_not_rewritten(self):
        self.assertEqual(json.loads(self.contract_path.read_text())["imports"], IMPORTS)

    def test_both_sequence_prompts_say_what_the_look_is_for(self):
        prompts = Path(self.bf.__file__).resolve().parents[1] / "assets" / "prompts"
        for name in ("sequence-lens-reader.md", "sequence-checker.md"):
            with self.subTest(prompt=name):
                text = (prompts / name).read_text()
                self.assertIn("`appearance` block", text)
                self.assertIn("`conflicts_with` quotes the block", text)


class ClosedChapterTests(unittest.TestCase):
    """A chapter closed and translated under canon that already held a look reads current as before.

    Its registry row and its translation's canon pins are both made from the
    contract's imports, which M170 leaves as they are; the look exists only in the
    envelope."""

    def setUp(self):
        self.bf = load_module()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name) / "world"
        self.bf.init_project(self.project, "World", chorus_models=[])
        self.book = self.bf.add_book(self.project, "Book")["id"]
        write_cast(self.project)
        self.contract = {
            "schema": 1, "book": self.book, "id": "CH-0001", "order": 1, "pov": "CHR-0001",
            "beats": ["Mara reads the letter"], "plants": [], "reveals": [], "target_words": 60,
            "imports": list(IMPORTS), "pivotal": None, "title": "The Dawn Barge",
        }
        chapters = self.project / f"books/{self.book}/chapters"
        chapters.mkdir(exist_ok=True)
        (chapters / "CH-0001.json").write_text(json.dumps(self.contract))
        manuscript = self.project / f"books/{self.book}/manuscript/chapters"
        manuscript.mkdir(parents=True, exist_ok=True)
        (manuscript / "CH-0001.md").write_text(SOURCE, encoding="utf-8")
        self.bf.add_translation(self.project, self.book, "it")
        locale_root = self.project / f"books/{self.book}/translations/it"
        (locale_root / "style.md").write_text(
            "---\nid: S\n---\n\n<!-- bf:block style -->\nImperfetto come tempo di base. Caporali per i dialoghi.\n",
            encoding="utf-8",
        )
        (locale_root / "glossary.md").write_text(
            "---\nid: G\n---\n\n<!-- bf:block terms -->\n- **the Faith** → la Fede — the institutional religion.\n",
            encoding="utf-8",
        )
        config = json.loads((self.project / "book-forge.yaml").read_text())
        config["roles"] = {"translator": {"model": "openrouter/z-ai/glm-5.3-flash", "variant": "high"}}
        config["translation"] = {"review": False}
        (self.project / "book-forge.yaml").write_text(json.dumps(config, indent=2, sort_keys=True) + "\n")
        self.bf.sync_runtime(self.project)
        self.bf.translate_next(self.project, self.book, "it", provider=TranslationProvider(), run_all=False)
        self.source_id = f"SOURCE-{self.book}-CH-0001"

    def files(self):
        names = (".book-forge/artifact-deps.json", ".book-forge/currentness.json", f"books/{self.book}/translations/it/state.yaml")
        return {name: (self.project / name).read_text() for name in names}

    def current(self):
        stale = self.bf.reconcile_artifacts(self.project)
        locale = self.bf._locale_state_now(self.project, self.book, "it")
        return stale, locale["current"], self.bf.translation_impact(self.project, self.book, "it")["stale_prose"]

    def test_the_closed_chapter_and_its_translation_read_current(self):
        # The envelope a role of this chapter would be given carries the look.
        self.assertIn("CHR-0001#appearance", self.bf._chapter_imports(self.project, self.contract))
        self.assertEqual(self.current(), ([], True, []))
        row = self.bf._artifact_registry(self.project)["artifacts"][self.source_id]
        self.assertEqual(row["dependencies"], IMPORTS)
        state = json.loads((self.project / f"books/{self.book}/translations/it/state.yaml").read_text())
        self.assertEqual(sorted(state["input_hashes"]["canon"]["CH-0001"]), sorted(IMPORTS))

    def test_backfill_and_reconcile_change_nothing(self):
        before = self.files()
        self.assertEqual(self.bf.backfill_artifacts(self.project)["count"], 0)
        self.bf.reconcile_artifacts(self.project)
        self.assertEqual(self.files(), before)

    def test_the_look_is_not_a_pin(self):
        # A look the chapter was never pinned to leaves it current when it changes;
        # the summary it was pinned to does not.
        path = self.project / "universe/canon/characters/CHR-0001.md"
        path.write_text(MARA.replace(LOOK, "Cropped hair and a diver's tan."), encoding="utf-8")
        self.assertEqual(self.current(), ([], True, []))
        path.write_text(MARA.replace("will not explain herself", "explains nothing"), encoding="utf-8")
        stale, locale_current, stale_prose = self.current()
        self.assertIn(self.source_id, stale)
        self.assertEqual(stale_prose, ["CH-0001"])


if __name__ == "__main__":
    unittest.main()
