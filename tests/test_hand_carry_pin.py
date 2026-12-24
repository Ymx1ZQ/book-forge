"""A source edit the engine adopted, written into the translation by hand and adopted there, leaves the registry current too."""
import json
import unittest

from test_passages import I3, I3_NEW, P3, P3_NEW, SOURCE
from test_translation_pins import PinFixture


class HandCarryPinTests(PinFixture):
    def engine_edit_of_the_source(self):
        """What a continuity repair does: edit the closed source and adopt it without `--keep-translations`."""
        self.path("manuscript/chapters/CH-0001.md").write_text(SOURCE.replace(P3, P3_NEW), encoding="utf-8")
        self.bf.adopt_artifact(self.project, f"SOURCE-{self.book}-CH-0001", reason="continuity repair CF-0001")

    def carry_by_hand(self, chapter="CH-0001"):
        italian = self.path(f"translations/it/chapters/{chapter}.md")
        italian.write_text(italian.read_text(encoding="utf-8").replace(I3, I3_NEW), encoding="utf-8")
        return self.bf.adopt_artifact(self.project, f"TRANSLATION-{self.book}-{chapter}-it", reason="carried by hand")

    def test_a_translation_carried_by_hand_after_an_engine_edit_is_current_in_the_registry(self):
        source_id, translation_id = f"SOURCE-{self.book}-CH-0001", f"TRANSLATION-{self.book}-CH-0001-it"
        self.engine_edit_of_the_source()
        self.assertEqual(self.currentness()[translation_id].get("moved"), [source_id])
        result = self.carry_by_hand()
        self.assertEqual(self.bf._stale_translations(self.project, self.book, "it"), {})
        self.assertEqual(result["stale"], [])
        self.assertTrue(self.currentness()[translation_id]["current"])
        self.assertNotIn("moved", self.currentness()[translation_id])
        self.assertIn(source_id, result["repinned"])
        row = json.loads((self.project / ".book-forge/adopted.jsonl").read_text().strip().splitlines()[-1])
        self.assertIn(source_id, row["repinned"])

    def test_a_sweep_in_book_order_leaves_the_chain_current(self):
        self.add_second_chapter()
        self.engine_edit_of_the_source()
        self.carry_by_hand()
        result = self.bf.adopt_artifact(self.project, f"TRANSLATION-{self.book}-CH-0002-it", reason="after the chapter before it")
        self.assertEqual(result["stale"], [])

    def test_adopting_the_translation_as_it_stands_still_leaves_the_source_pin_moved(self):
        source_id, translation_id = f"SOURCE-{self.book}-CH-0001", f"TRANSLATION-{self.book}-CH-0001-it"
        self.engine_edit_of_the_source()
        self.edit_the_style()
        result = self.bf.adopt_artifact(self.project, translation_id, reason="style")
        self.assertIn("CH-0001", self.bf._stale_translations(self.project, self.book, "it"))
        self.assertEqual(result["stale"], [translation_id])
        self.assertEqual(self.currentness()[translation_id].get("moved"), [source_id])


if __name__ == "__main__":
    unittest.main()
