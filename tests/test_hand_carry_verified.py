"""A hand adopt of a translation counts as a carry only when it carries every source paragraph changed since the pin (M173)."""
import json
import subprocess
import unittest

from test_passages import I2, I3, I3_NEW, I4, P3, P3_NEW, P4, SOURCE
from test_translation_pins import PinFixture

P4_NEW = "Below, the barge waited with its ropes slack."
I4_NEW = "Sotto, la chiatta aspettava con le cime lente."
I2_FIXED = "Mara salì sulla torre all'alba e contò le lampade rimaste accese."


class HandCarryVerifiedTests(PinFixture):
    @property
    def source_id(self):
        return f"SOURCE-{self.book}-CH-0001"

    @property
    def translation_id(self):
        return f"TRANSLATION-{self.book}-CH-0001-it"

    def engine_edit(self, *pairs):
        text = SOURCE
        for old, new in pairs:
            text = text.replace(old, new)
        self.path("manuscript/chapters/CH-0001.md").write_text(text, encoding="utf-8")
        self.bf.adopt_artifact(self.project, self.source_id, reason="continuity repair")

    def hand_edit(self, *pairs):
        italian = self.path("translations/it/chapters/CH-0001.md")
        text = italian.read_text(encoding="utf-8")
        for old, new in pairs:
            self.assertIn(old, text)
            text = text.replace(old, new)
        italian.write_text(text, encoding="utf-8")
        return self.bf.adopt_artifact(self.project, self.translation_id, reason="by hand")

    def last_row(self):
        return json.loads((self.project / ".book-forge/adopted.jsonl").read_text().strip().splitlines()[-1])

    def test_an_adopt_that_changed_another_paragraph_leaves_the_pin_and_names_the_one_not_carried(self):
        self.engine_edit((P3, P3_NEW))
        result = self.hand_edit((I2, I2_FIXED))
        self.assertEqual(result["not_carried"], {self.source_id: {"paragraphs": [3]}})
        self.assertNotIn("repinned", result)
        self.assertEqual(result["stale"], [self.translation_id])
        self.assertEqual(self.currentness()[self.translation_id].get("moved"), [self.source_id])
        self.assertIn("CH-0001", self.bf._stale_translations(self.project, self.book, "it"))
        self.assertEqual(self.last_row()["not_carried"], {self.source_id: {"paragraphs": [3]}})

    def test_an_adopt_that_carries_the_change_beside_another_fix_moves_the_pin(self):
        self.engine_edit((P3, P3_NEW))
        result = self.hand_edit((I2, I2_FIXED), (I3, I3_NEW))
        self.assertNotIn("not_carried", result)
        self.assertIn(self.source_id, result["repinned"])
        self.assertEqual(result["stale"], [])
        self.assertEqual(self.bf._stale_translations(self.project, self.book, "it"), {})

    def test_a_carry_made_in_two_adopts_counts(self):
        self.engine_edit((P3, P3_NEW), (P4, P4_NEW))
        first = self.hand_edit((I3, I3_NEW))
        self.assertEqual(first["not_carried"], {self.source_id: {"paragraphs": [4]}})
        self.assertIn("CH-0001", self.bf._stale_translations(self.project, self.book, "it"))
        second = self.hand_edit((I4, I4_NEW))
        self.assertNotIn("not_carried", second)
        self.assertIn(self.source_id, second["repinned"])
        self.assertEqual(second["stale"], [])
        self.assertEqual(self.bf._stale_translations(self.project, self.book, "it"), {})
        self.assertNotIn("carry_base", self.registry()[self.translation_id])

    def test_paragraphs_that_no_longer_pair_leave_the_pin_and_say_so(self):
        self.engine_edit((P3, P3_NEW))
        result = self.hand_edit((I3, I3_NEW), (f"{I3_NEW}\n\n{I4}", f"{I3_NEW} {I4}"))
        self.assertIn("unverified", result["not_carried"][self.source_id])
        self.assertEqual(result["stale"], [self.translation_id])

    def test_the_earlier_translation_is_read_from_git_when_no_snapshot_holds_it(self):
        if subprocess.run(["git", "-C", str(self.project), "rev-parse"], capture_output=True).returncode != 0:
            subprocess.run(["git", "-C", str(self.project), "init", "-q"], check=True)
        subprocess.run(["git", "-C", str(self.project), "add", "-A"], check=True)
        subprocess.run(["git", "-C", str(self.project), "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "-m", "translated", "--allow-empty"], check=True)
        before = self.file_hash("translations/it/chapters/CH-0001.md")
        self.engine_edit((P3, P3_NEW))
        (self.project / f".book-forge/source-text/{before}.md").unlink()
        result = self.hand_edit((I2, I2_FIXED))
        self.assertEqual(result["not_carried"], {self.source_id: {"paragraphs": [3]}})

    def test_a_translation_with_no_text_on_record_is_left_stale(self):
        self.engine_edit((P3, P3_NEW))
        found = self.bf._text_at_hash
        self.bf._text_at_hash = lambda root, relative, digest: None if "/translations/" in relative else found(root, relative, digest)
        result = self.hand_edit((I3, I3_NEW))
        self.assertIn("unverified", result["not_carried"][self.source_id])
        self.assertEqual(result["stale"], [self.translation_id])

if __name__ == "__main__":
    unittest.main()
