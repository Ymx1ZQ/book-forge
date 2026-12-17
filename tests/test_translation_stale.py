"""M151: a translation a revision could not carry is stale, and `translate next` translates it again."""
import json
import unittest
from pathlib import Path

from test_passages import I2, I3, I4, P3, P3_NEW, SOURCE, PassageFixture, Provider

SPLIT = f"# La chiatta dell'alba\n\n{I2}\n\n{I3.replace('. ', '.\n\n', 1)}\n\n{I4}\n"


class ChapterProvider(Provider):
    """Ends each translated chapter with a boundary that names the chapter."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.translated: list[dict] = []

    def __call__(self, role, envelope, attempt_dir):
        answer = super().__call__(role, envelope, attempt_dir)
        payload = envelope["payload"]
        if role == "translator" and "translated_markdown" in payload["role_prompt"]:
            chapter = payload["task"]["chapter"]
            self.translated.append({"chapter": chapter, "state": payload["state"]})
            value = json.loads(answer["text"])
            value["boundary"] = f"end of {chapter}"
            answer["text"] = json.dumps(value)
        return answer


class StaleFixture(PassageFixture):
    def locale_state(self):
        return self.bf._locale_state_now(self.project, self.book, "it")

    def split_the_translation(self):
        """A chapter translated before the count was checked, its speeches split apart."""
        path = self.project / f"books/{self.book}/translations/it/chapters/CH-0001.md"
        path.write_text(SPLIT, encoding="utf-8")
        self.bf.adopt_artifact(self.project, f"TRANSLATION-{self.book}-CH-0001-it", reason="translated before M151")

    def forget_the_old_source(self, chapter="CH-0001"):
        """Without the text it was translated from, a stale chapter is translated whole (M153)."""
        state = json.loads((self.project / f"books/{self.book}/translations/it/state.yaml").read_text())
        (self.project / ".book-forge/source-text" / f"{state['input_hashes']['source'][chapter]}.md").unlink()

    def edit_the_source(self, *, keep):
        path = self.project / f"books/{self.book}/manuscript/chapters/CH-0001.md"
        path.write_text(SOURCE.replace(P3, P3_NEW), encoding="utf-8")
        self.bf.adopt_artifact(self.project, f"SOURCE-{self.book}-CH-0001", reason="wording", keep_dependents=keep)


class ValidationTests(StaleFixture):
    def test_a_translation_that_splits_a_paragraph_is_refused_with_both_counts(self):
        value = {"translated_markdown": SPLIT, "glossary_updates": [], "boundary": "b"}
        problems = self.bf._translation_validation(SOURCE, value)
        self.assertTrue(any("5 paragraphs against 4 in the source" in problem for problem in problems), problems)

    def test_the_text_s_own_ends_do_not_count(self):
        value = {"translated_markdown": f"\n# La chiatta dell'alba\n\n{I2}\n\n{I3}\n\n{I4}\n\n", "glossary_updates": [], "boundary": "b"}
        problems = self.bf._translation_validation(SOURCE, value)
        self.assertFalse(any("paragraphs against" in problem for problem in problems), problems)

    def test_the_prompt_keeps_the_source_paragraphing(self):
        prompt = (Path(self.bf.__file__).resolve().parents[1] / "assets/prompts/translator.md").read_text(encoding="utf-8")
        self.assertIn("never where a paragraph ends", prompt)


class StaleAfterReviseTests(StaleFixture):
    def test_a_revision_that_cannot_pair_leaves_the_translation_stale(self):
        self.split_the_translation()
        report = self.bf.revise_passages(self.project, self.book, "CH-0001", [{"note": "Drop the negation.", "paragraphs": [3]}], Provider())
        self.assertEqual(report["locales"][0]["state"], "stale")
        self.assertIn("translate next", report["locales"][0]["why"])
        state = self.locale_state()
        self.assertFalse(state["current"])
        self.assertEqual(state["status"], "stale")
        self.assertEqual(state["stale_prose"], ["CH-0001"])
        self.assertIn("the source changed", state["stale_causes"]["CH-0001"][0])

    def test_a_partial_carry_leaves_it_stale_too(self):
        report = self.bf.revise_passages(
            self.project, self.book, "CH-0001", [{"note": "Drop the negation.", "paragraphs": [3]}],
            Provider(translations=["Lesse.\n\nEra un invito."]),
        )
        self.assertEqual(report["locales"][0]["state"], "partial")
        self.assertEqual(self.locale_state()["stale_prose"], ["CH-0001"])

    def test_a_carried_revision_leaves_it_current(self):
        self.bf.revise_passages(self.project, self.book, "CH-0001", [{"note": "Drop the negation.", "paragraphs": [3]}], Provider())
        state = self.locale_state()
        self.assertTrue(state["current"])
        self.assertNotIn("stale_prose", state)

    def test_the_cli_status_reads_it_now(self):
        self.split_the_translation()
        self.bf.revise_passages(self.project, self.book, "CH-0001", [{"note": "Drop the negation.", "paragraphs": [3]}], Provider())
        overview = self.bf.status_project(self.project, book_id=self.book, locale="it")
        self.assertEqual(overview["scope"]["locales"][0]["state"]["stale_prose"], ["CH-0001"])


class TranslateAgainTests(StaleFixture):
    def test_translate_next_translates_a_stale_chapter_whole_and_it_is_current(self):
        self.edit_the_source(keep=False)
        self.forget_the_old_source()
        report = self.bf.translate_next(self.project, self.book, "it", provider=Provider())
        self.assertEqual(report["chapters"], ["CH-0001"])
        self.assertEqual(report["translated_again"], ["CH-0001"])
        self.assertEqual(report["state"], "current")
        self.assertEqual(self.bf._stale_translations(self.project, self.book, "it"), {})
        self.assertTrue(self.locale_state()["current"])
        currentness = json.loads((self.project / ".book-forge" / "currentness.json").read_text())
        self.assertTrue(currentness["artifacts"][f"TRANSLATION-{self.book}-CH-0001-it"]["current"])
        again = self.bf.translate_next(self.project, self.book, "it", provider=Provider())
        self.assertEqual(again["chapters"], [])

    def test_a_translation_kept_through_adopt_stays_current(self):
        self.edit_the_source(keep=True)
        self.assertEqual(self.bf._stale_translations(self.project, self.book, "it"), {})
        self.assertEqual(self.bf.translate_next(self.project, self.book, "it", provider=Provider())["chapters"], [])

    def test_a_translation_carried_by_hand_and_adopted_after_its_source_stays_current(self):
        self.edit_the_source(keep=False)
        self.assertIn("CH-0001", self.bf._stale_translations(self.project, self.book, "it"))
        path = self.project / f"books/{self.book}/translations/it/chapters/CH-0001.md"
        path.write_text(self.italian().replace(I3, "Lesse la lettera due volte. Era un invito."), encoding="utf-8")
        self.bf.adopt_artifact(self.project, f"TRANSLATION-{self.book}-CH-0001-it", reason="carried by hand")
        self.assertEqual(self.bf._stale_translations(self.project, self.book, "it"), {})

    def test_a_translation_adopted_before_its_source_changed_is_still_stale(self):
        path = self.project / f"books/{self.book}/translations/it/chapters/CH-0001.md"
        path.write_text(self.italian().replace("Sotto,", "Giù,"), encoding="utf-8")
        self.bf.adopt_artifact(self.project, f"TRANSLATION-{self.book}-CH-0001-it", reason="wording")
        self.edit_the_source(keep=False)
        self.assertIn("CH-0001", self.bf._stale_translations(self.project, self.book, "it"))

    def test_publication_is_refused_while_a_chapter_is_stale_draft_included(self):
        self.edit_the_source(keep=False)
        with self.assertRaisesRegex(self.bf.BookForgeError, "CH-0001 translated from a source that changed since"):
            self.bf.assemble_edition(self.project, self.book, "it", draft=True)


class UnpairedTests(StaleFixture):
    def test_status_names_a_translation_that_does_not_pair_and_it_stays_current(self):
        self.split_the_translation()
        state = self.locale_state()
        self.assertIn("5 paragraphs against 4", state["unpaired"]["CH-0001"])
        self.assertTrue(state["current"])
        self.assertEqual(self.bf.translate_next(self.project, self.book, "it", provider=Provider())["chapters"], [])


class BoundaryTests(StaleFixture):
    def setUp(self):
        super().setUp()
        contract = {**self.contract, "id": "CH-0002", "order": 2}
        (self.project / f"books/{self.book}/chapters/CH-0002.json").write_text(json.dumps(contract))
        (self.project / f"books/{self.book}/manuscript/chapters/CH-0002.md").write_text(SOURCE, encoding="utf-8")
        self.provider = ChapterProvider()
        self.bf.translate_next(self.project, self.book, "it", provider=self.provider)

    def test_a_chapter_translated_again_keeps_the_locale_boundary_on_the_last_chapter(self):
        self.edit_the_source(keep=False)
        self.forget_the_old_source()
        self.bf.translate_next(self.project, self.book, "it", provider=self.provider)
        self.assertEqual(self.provider.translated[-1]["chapter"], "CH-0001")
        self.assertEqual(self.provider.translated[-1]["state"]["previous_boundary"], "")
        state = json.loads((self.project / f"books/{self.book}/translations/it/state.yaml").read_text())
        self.assertEqual(state["boundary"], "end of CH-0002")
        self.assertEqual(state["boundaries"]["CH-0001"], "end of CH-0001")
        self.assertEqual(state["completed_chapters"], ["CH-0001", "CH-0002"])

    def test_the_chapter_after_reads_the_boundary_of_the_chapter_before_it(self):
        path = self.project / f"books/{self.book}/manuscript/chapters/CH-0002.md"
        path.write_text(SOURCE.replace(P3, P3_NEW), encoding="utf-8")
        self.bf.adopt_artifact(self.project, f"SOURCE-{self.book}-CH-0002", reason="wording")
        self.bf.translate_next(self.project, self.book, "it", provider=self.provider)
        self.assertEqual(self.provider.translated[-1]["chapter"], "CH-0002")
        # CH-0001 was translated by the fixture's provider; the locale's own boundary is CH-0002's.
        self.assertEqual(self.provider.translated[-1]["state"]["previous_boundary"], "La marea gira.")

    def test_forgetting_one_chapter_forgets_its_boundary(self):
        state_path = self.project / f"books/{self.book}/translations/it/state.yaml"
        self.bf._forget_chapter_in_locale(state_path, "CH-0002")
        state = json.loads(state_path.read_text())
        self.assertNotIn("CH-0002", state.get("boundaries", {}))


if __name__ == "__main__":
    unittest.main()
