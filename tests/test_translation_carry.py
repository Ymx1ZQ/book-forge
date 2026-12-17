"""M153: `translate next` carries a stale chapter's changed paragraphs before it translates the chapter whole."""
import json
import unittest

from test_passages import I3, I3_NEW, I4, P3, SOURCE, Provider
from test_translation_stale import StaleFixture


class CarryTests(StaleFixture):
    def test_a_stale_chapter_receives_only_its_changed_paragraphs(self):
        before = self.italian()
        self.edit_the_source(keep=False)
        provider = Provider()
        report = self.bf.translate_next(self.project, self.book, "it", provider=provider)
        self.assertEqual(report["carried"], {"CH-0001": [3]})
        self.assertNotIn("translated_again", report)
        self.assertNotIn("translate", provider.asked)
        self.assertEqual(self.italian(), before.replace(I3, I3_NEW))
        self.assertEqual(self.bf._stale_translations(self.project, self.book, "it"), {})
        self.assertEqual(self.bf.translate_next(self.project, self.book, "it", provider=Provider())["chapters"], [])

    def test_a_chapter_whose_paragraphs_do_not_pair_is_translated_whole(self):
        self.split_the_translation()
        self.edit_the_source(keep=False)
        report = self.bf.translate_next(self.project, self.book, "it", provider=Provider())
        self.assertEqual(report["translated_again"], ["CH-0001"])
        self.assertNotIn("carried", report)

    def test_too_many_changed_paragraphs_are_translated_whole(self):
        self.bf.CARRY_MAX_PARAGRAPHS = 0
        self.edit_the_source(keep=False)
        report = self.bf.translate_next(self.project, self.book, "it", provider=Provider())
        self.assertEqual(report["translated_again"], ["CH-0001"])

    def test_a_paragraph_left_untranslated_falls_back_to_the_whole_chapter(self):
        self.edit_the_source(keep=False)
        provider = Provider(translations=[""])
        report = self.bf.translate_next(self.project, self.book, "it", provider=provider)
        self.assertEqual(report["translated_again"], ["CH-0001"])
        self.assertIn("translate", provider.asked)
        self.assertEqual(self.bf._stale_translations(self.project, self.book, "it"), {})

    def test_a_change_only_in_whitespace_is_recorded_without_a_call(self):
        path = self.project / f"books/{self.book}/manuscript/chapters/CH-0001.md"
        path.write_text(SOURCE.replace(P3, P3 + "  "), encoding="utf-8")
        self.bf.adopt_artifact(self.project, f"SOURCE-{self.book}-CH-0001", reason="spacing")
        provider = Provider()
        report = self.bf.translate_next(self.project, self.book, "it", provider=provider)
        self.assertEqual(report["carried"], {"CH-0001": []})
        self.assertEqual(report["calls"], 0)
        self.assertEqual(provider.asked, [])
        self.assertEqual(self.bf._stale_translations(self.project, self.book, "it"), {})


P4_NEW = "Below, the barge waited with its ropes slack."
I4_NEW = "Sotto, la chiatta aspettava con le cime lente."


class ReviseBehindTests(StaleFixture):
    def test_a_revision_of_a_chapter_already_behind_carries_every_change_since(self):
        self.edit_the_source(keep=False)
        provider = Provider(reviser={"paragraphs": [{"n": 4, "text": P4_NEW}], "dispositions": []}, translations=[I3_NEW, I4_NEW])
        before = self.italian()
        report = self.bf.revise_passages(self.project, self.book, "CH-0001", [{"note": "Shorter.", "paragraphs": [4]}], provider)
        self.assertEqual(report["changed"], [4])
        self.assertEqual(report["locales"][0]["state"], "retranslated")
        self.assertEqual(report["locales"][0]["retranslated"], [3, 4])
        self.assertEqual(self.italian(), before.replace(I3, I3_NEW).replace(I4, I4_NEW))
        self.assertEqual(self.bf._stale_translations(self.project, self.book, "it"), {})

    def test_without_the_text_it_was_made_from_the_translation_stays_stale(self):
        self.edit_the_source(keep=False)
        self.forget_the_old_source()
        provider = Provider(reviser={"paragraphs": [{"n": 4, "text": P4_NEW}], "dispositions": []})
        report = self.bf.revise_passages(self.project, self.book, "CH-0001", [{"note": "Shorter.", "paragraphs": [4]}], provider)
        self.assertEqual(report["locales"][0]["state"], "stale")
        self.assertIn("CH-0001", self.bf._stale_translations(self.project, self.book, "it"))


class NextChapterTests(StaleFixture):
    def setUp(self):
        super().setUp()
        contract = {**self.contract, "id": "CH-0002", "order": 2}
        (self.project / f"books/{self.book}/chapters/CH-0002.json").write_text(json.dumps(contract))
        (self.project / f"books/{self.book}/manuscript/chapters/CH-0002.md").write_text(SOURCE, encoding="utf-8")
        self.bf.translate_next(self.project, self.book, "it", provider=Provider())

    def test_the_chapter_after_a_carried_one_stays_current(self):
        self.edit_the_source(keep=False)
        report = self.bf.translate_next(self.project, self.book, "it", provider=Provider(), run_all=True)
        self.assertEqual(report["carried"], {"CH-0001": [3]})
        self.assertEqual(self.bf.reconcile_artifacts(self.project), [])


if __name__ == "__main__":
    unittest.main()
