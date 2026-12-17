"""M152: a translation pins the locale style and glossary it was made under, and `adopt` can confirm what an earlier adopt left stale."""
import json
import unittest
from pathlib import Path

from test_adopt import load_module
from test_passages import I2, I3, P3, P3_NEW, SOURCE, PassageFixture, Provider


class TermProvider(Provider):
    """Appends one glossary term with each chapter after the first."""

    def __call__(self, role, envelope, attempt_dir):
        answer = super().__call__(role, envelope, attempt_dir)
        payload = envelope["payload"]
        if role == "translator" and "translated_markdown" in payload["role_prompt"] and payload["task"]["chapter"] != "CH-0001":
            value = json.loads(answer["text"])
            value["glossary_updates"] = [{"source": "tower", "translation": "torre", "note": "the lamp tower", "kind": "term"}]
            answer["text"] = json.dumps(value)
        return answer


class PinFixture(PassageFixture):
    def path(self, relative):
        return self.project / f"books/{self.book}/{relative}"

    def registry(self):
        return json.loads((self.project / ".book-forge/artifact-deps.json").read_text())["artifacts"]

    def currentness(self):
        return json.loads((self.project / ".book-forge/currentness.json").read_text())["artifacts"]

    def file_hash(self, relative):
        return self.bf._file_hash(self.path(relative))

    def pin(self, chapter, dependency):
        return self.registry()[f"TRANSLATION-{self.book}-{chapter}-it"]["dependency_hashes"][dependency]

    def add_second_chapter(self):
        contract = {**self.contract, "id": "CH-0002", "order": 2}
        self.path("chapters/CH-0002.json").write_text(json.dumps(contract))
        self.path("manuscript/chapters/CH-0002.md").write_text(SOURCE, encoding="utf-8")
        self.bf.translate_next(self.project, self.book, "it", provider=TermProvider())

    def edit_the_style(self):
        style = self.path("translations/it/style.md")
        style.write_text(style.read_text(encoding="utf-8") + "Ogni battuta nel paragrafo della fonte.\n", encoding="utf-8")

    @property
    def style_id(self):
        return f"LOCALE-STYLE-{self.book}-it"

    @property
    def glossary_id(self):
        return f"LOCALE-GLOSSARY-{self.book}-it"


class PinnedAtThePresentFileTests(PinFixture):
    def test_a_chapter_translated_after_the_style_was_edited_is_pinned_to_that_style(self):
        self.edit_the_style()
        self.add_second_chapter()
        self.assertEqual(self.pin("CH-0002", self.style_id), self.file_hash("translations/it/style.md"))
        # The chapter made under the old style is stale; the new one is not a cause.
        self.assertEqual(self.currentness()[f"TRANSLATION-{self.book}-CH-0002-it"]["causes"], [f"TRANSLATION-{self.book}-CH-0001-it"])

    def test_terms_a_chapter_appends_keep_the_chapters_before_it_current(self):
        before = self.file_hash("translations/it/glossary.md")
        self.add_second_chapter()
        after = self.file_hash("translations/it/glossary.md")
        self.assertNotEqual(before, after)
        self.assertEqual(self.pin("CH-0001", self.glossary_id), after)
        self.assertEqual(self.pin("CH-0002", self.glossary_id), after)
        self.assertEqual(self.bf.reconcile_artifacts(self.project), [])

    def test_a_hand_edit_of_the_glossary_still_makes_them_stale(self):
        glossary = self.path("translations/it/glossary.md")
        glossary.write_text(glossary.read_text(encoding="utf-8").replace("the institutional religion", "the church"), encoding="utf-8")
        self.assertEqual(self.bf.reconcile_artifacts(self.project), [f"TRANSLATION-{self.book}-CH-0001-it"])
        self.add_second_chapter()
        self.assertEqual(self.currentness()[f"TRANSLATION-{self.book}-CH-0001-it"]["causes"], [f"TRANSLATION-{self.book}-CH-0001-it"])
        self.assertEqual(self.pin("CH-0002", self.glossary_id), self.file_hash("translations/it/glossary.md"))

    def test_a_chapter_translated_again_is_pinned_to_everything_it_was_made_from(self):
        self.edit_the_style()
        self.path("manuscript/chapters/CH-0001.md").write_text(SOURCE.replace(P3, P3_NEW), encoding="utf-8")
        self.bf.adopt_artifact(self.project, f"SOURCE-{self.book}-CH-0001", reason="wording")
        state = json.loads(self.path("translations/it/state.yaml").read_text())
        (self.project / ".book-forge/source-text" / f"{state['input_hashes']['source']['CH-0001']}.md").unlink()
        report = self.bf.translate_next(self.project, self.book, "it", provider=Provider())
        self.assertEqual(report["translated_again"], ["CH-0001"])
        self.assertEqual(self.pin("CH-0001", self.style_id), self.file_hash("translations/it/style.md"))
        self.assertEqual(self.bf.reconcile_artifacts(self.project), [])


class AdoptTranslationTests(PinFixture):
    def test_adopting_a_translation_pins_it_to_the_present_style(self):
        self.edit_the_style()
        translation_id = f"TRANSLATION-{self.book}-CH-0001-it"
        self.assertEqual(self.bf.reconcile_artifacts(self.project), [translation_id])
        result = self.bf.adopt_artifact(self.project, translation_id, reason="reads right under the new style")
        self.assertEqual(result["repinned"], [self.style_id])
        self.assertEqual(result["stale"], [])
        row = json.loads((self.project / ".book-forge/adopted.jsonl").read_text().strip().splitlines()[-1])
        self.assertEqual(row["repinned"], [self.style_id])

    def test_adopting_a_translation_as_it_stands_does_not_carry_a_source_change(self):
        self.path("manuscript/chapters/CH-0001.md").write_text(SOURCE.replace(P3, P3_NEW), encoding="utf-8")
        self.bf.adopt_artifact(self.project, f"SOURCE-{self.book}-CH-0001", reason="wording")
        self.edit_the_style()
        self.bf.adopt_artifact(self.project, f"TRANSLATION-{self.book}-CH-0001-it", reason="style")
        self.assertIn("CH-0001", self.bf._stale_translations(self.project, self.book, "it"))

    def test_an_adoption_that_changes_nothing_writes_no_row(self):
        journal = self.project / ".book-forge/adopted.jsonl"
        before = journal.read_text() if journal.is_file() else ""
        self.bf.adopt_artifact(self.project, f"TRANSLATION-{self.book}-CH-0001-it", keep_dependents=True)
        self.assertEqual(journal.read_text() if journal.is_file() else "", before)


class SecondKeepAdoptTests(PinFixture):
    def setUp(self):
        super().setUp()
        self.add_second_chapter()
        self.first = f"TRANSLATION-{self.book}-CH-0001-it"
        self.second = f"TRANSLATION-{self.book}-CH-0002-it"
        italian = self.path("translations/it/chapters/CH-0001.md")
        italian.write_text(italian.read_text(encoding="utf-8").replace("Sotto,", "Giù,"), encoding="utf-8")

    def test_a_second_keep_adopt_confirms_what_the_first_left_stale(self):
        self.assertEqual(self.bf.adopt_artifact(self.project, self.first, reason="aligned")["stale"], [self.second])
        result = self.bf.adopt_artifact(self.project, self.first, reason="aligned", keep_dependents=True)
        self.assertEqual(result["old_hash"], result["new_hash"])
        self.assertEqual(result["kept"], [self.second])
        self.assertEqual(result["stale"], [])
        row = json.loads((self.project / ".book-forge/adopted.jsonl").read_text().strip().splitlines()[-1])
        self.assertEqual(row["kept_dependents"], [self.second])

    def test_keeping_a_translation_s_dependents_records_no_carry(self):
        self.bf.adopt_artifact(self.project, self.first, reason="aligned", keep_dependents=True)
        self.assertEqual(self.bf.pending_carries(self.project), [])


class RegistryTests(unittest.TestCase):
    def setUp(self):
        import tempfile

        self.bf = load_module()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.project = Path(temp.name) / "world"
        self.bf.init_project(self.project, "World", chorus_models=[])
        self.root = self.bf._project_root(self.project)
        (self.root / "books").mkdir(exist_ok=True)

    def write(self, name, text):
        path = self.root / "books" / name
        path.write_text(text)
        return path

    def test_one_reconcile_finds_a_consumer_that_sorts_before_its_dependency(self):
        style = self.write("style.md", "one\n")
        self.bf.register_artifact(self.project, "Z-STYLE", "locale-style", path=style, authored=True)
        self.bf.register_artifact(self.project, "A-USER", "translation-chapter", path=self.write("a.md", "uno\n"), dependencies=["Z-STYLE"])
        style.write_text("two\n")
        self.assertEqual(self.bf.reconcile_artifacts(self.project), ["A-USER"])

    def test_completing_a_row_keeps_the_pins_it_had(self):
        source = self.write("src.md", "one\n")
        self.bf.register_artifact(self.project, "SRC", "source-chapter", path=source)
        self.bf.register_artifact(self.project, "EXTRA", "source-chapter", path=self.write("extra.md", "x\n"))
        derived = self.write("trn.md", "uno\n")
        self.bf.register_artifact(self.project, "TRN", "translation-chapter", path=derived, dependencies=["SRC"])
        source.write_text("two\n")
        self.bf.adopt_artifact(self.project, "SRC")
        self.bf._ensure_artifact(self.root, "TRN", {"kind": "translation-chapter", "path": derived, "dependencies": ["SRC", "EXTRA"]})
        self.assertEqual(self.bf.reconcile_artifacts(self.project), ["TRN"])

    def test_a_keep_adopt_carries_from_the_text_each_translation_was_pinned_to(self):
        source = self.write("src.md", "one\n\ntwo\n\nthree\n")
        self.bf.register_artifact(self.project, "SRC", "source-chapter", path=source)
        self.bf.register_artifact(self.project, "TRANSLATION-BX-CH-0001-it", "translation-chapter", path=self.write("BX-d.md", "uno due tre\n"), dependencies=["SRC"])
        first = self.bf._file_hash(source)
        source.write_text("one\n\n2\n\nthree\n")
        self.bf.adopt_artifact(self.project, "SRC", reason="r")
        self.bf.adopt_artifact(self.project, "SRC", reason="r", keep_dependents=True)
        pending = self.bf.pending_carries(self.project)
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0]["old_hash"], first)
        self.assertEqual(pending[0]["changes"], [{"old": "two", "new": "2"}])
        self.assertEqual(self.bf.reconcile_artifacts(self.project), [])


if __name__ == "__main__":
    unittest.main()
