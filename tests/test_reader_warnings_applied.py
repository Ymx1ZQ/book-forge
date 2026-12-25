"""M164: the locale reader's open warnings reach the locale reviser after the
chapter's last read, the paragraphs that changed are read again for at most two
rounds, and what stays open is recorded in the review and listed by the export.
A repair that lands after the last read is read again on what it changed."""
import json
import unittest

from test_translation_review import TranslationReviewFixture, translation

SOURCE_PARAGRAPHS = [
    "Mara climbed the tower before dawn and counted the lamps along the quay.",
    "The barge waited below with its ropes slack and its lantern dark.",
    "She read the letter twice and folded it into her coat.",
    "The harbor master watched her from the door of the customs shed.",
    "Rain came in from the sea and the lamps went out one by one.",
    "By the time she reached the barge the tide had turned.",
]
SOURCE = "# The Dawn Barge\n\n" + "\n\n".join(SOURCE_PARAGRAPHS) + "\n"

FIRST = "Mara salì sulla torre prima dell'alba e contò le lampade lungo il molo."
SECOND = "La chiatta aspettava di sotto con le cime lente e la lanterna spenta."
CALQUE = "Lei lesse la lettera due volte e la piegò dentro il suo cappotto."
CALQUE_AGAIN = "Lei lesse la lettera per due volte e la piegò nel suo cappotto."
CALQUE_THIRD = "Lesse la lettera due volte, e lei la piegò nel cappotto suo."
FIXED = "Lesse la lettera due volte e se la mise in tasca, piegata."
FOURTH = "Il capitano del porto la guardava dalla porta della dogana."
FIFTH = "La pioggia arrivò dal mare e le lampade si spensero una alla volta."
SIXTH = "Quando raggiunse la chiatta la marea era girata."
REPAIRED_FIFTH = "Venne la pioggia dal mare, e le lampade una a una esse si spensero."
FIFTH_FIXED = "Dal mare arrivò la pioggia e le lampade si spensero una dopo l'altra."


def body(*paragraphs):
    return "\n\n".join(paragraphs)


class Provider:
    """The translator in turn from `translations`; a locale reader that stops at each
    sentence of `stumbles` wherever it is shown one; a locale reviser that writes the
    sentences it is handed as `rewrites` says; a critic answering `critic`."""

    def __init__(self, translations, *, stumbles=(), rewrites=None, critic=None):
        self.translations = list(translations)
        self.stumbles = list(stumbles)
        self.rewrites = dict(rewrites or {})
        self.critic = critic
        self.asked = []

    def __call__(self, role, envelope, attempt_dir):
        payload = envelope["payload"]
        task = payload["task"]
        self.asked.append((role, task))
        if role == "locale-reviser":
            text = task["chapter_markdown"]
            for row in task.get("findings") or []:
                text = text.replace(row["sentence"], self.rewrites.get(row["sentence"], row["sentence"]))
            answer = json.dumps({"revised_markdown": text, "changed": []})
        elif role == "locale-reader":
            seen = task["translated_markdown"]
            answer = json.dumps({"summary": "letto", "followed": True, "stumbles": [
                {"sentence": sentence, "why": "non si legge come italiano", "natural": False, "severity": "warning"}
                for sentence in self.stumbles if sentence in seen
            ]})
        elif role == "translation-critic" and "changed" in task:
            answer = json.dumps({"moved": []})
        elif role == "translation-critic":
            answer = json.dumps(self.critic or {"findings": [], "verdict": "faithful"})
        else:
            answer = self.translations.pop(0)
        return {
            "text": answer, "provider": "openrouter", "model": payload["model"], "variant": payload["variant"],
            "session_id": f"ses-{len(self.asked)}", "tokens": {"input": 10, "output": 10},
            "cost": 0.0, "latency_ms": 1, "finish": "stop",
        }

    def roles(self):
        return [role for role, _ in self.asked]

    def reads(self):
        return [task for role, task in self.asked if role == "locale-reader"]

    def revisions(self):
        return [task for role, task in self.asked if role == "locale-reviser"]


class ReaderFixture(TranslationReviewFixture):
    def setUp(self):
        super().setUp()
        (self.project / f"books/{self.book}/manuscript/chapters/CH-0001.md").write_text(SOURCE, encoding="utf-8")

    def text(self):
        return (self.locale_root / "chapters" / "CH-0001.md").read_text(encoding="utf-8")

    def review(self):
        return json.loads((self.locale_root / "reviews" / "CH-0001.json").read_text(encoding="utf-8"))


class OpenWarningsGoToTheReviserTests(ReaderFixture):
    def test_a_warning_found_again_is_written_again_and_its_paragraphs_read_again(self):
        provider = Provider(
            [translation(body(FIRST, SECOND, CALQUE, FOURTH, FIFTH, SIXTH))],
            stumbles=[CALQUE, CALQUE_AGAIN], rewrites={CALQUE: CALQUE_AGAIN, CALQUE_AGAIN: FIXED},
        )
        self.translate(provider)

        self.assertEqual(provider.roles(), [
            "translator", "locale-reviser", "locale-reader",
            "locale-reviser", "locale-reader", "locale-reviser", "locale-reader",
            "translation-critic",
        ])
        # The reviser is handed what the last read found. The chapter is one slice, so
        # a re-read of the paragraph the rewrite changed, with one on each side, is one
        # run, as many as an ordinary read's slices: it reads the chapter whole (M177).
        self.assertEqual([[row["sentence"] for row in task["findings"]] for task in provider.revisions()],
                         [[], [CALQUE], [CALQUE_AGAIN]])
        first, *again = provider.reads()
        self.assertNotIn("passage", first)
        self.assertEqual(len(again), 2)
        for task in again:
            self.assertNotIn("passage", task)
            self.assertEqual(task["asked"], ["stumbles", "unidentified"])
            self.assertEqual(len(task["translated_markdown"].split("\n\n")), 7)
        self.assertIn(FIXED, self.text())
        self.assertNotIn(CALQUE_AGAIN, self.text())
        self.assertEqual(self.review()["reader_open"], [])

    def test_after_two_rounds_what_stays_open_is_recorded_and_listed_by_the_export(self):
        provider = Provider(
            [translation(body(FIRST, SECOND, CALQUE, FOURTH, FIFTH, SIXTH))],
            stumbles=[CALQUE, CALQUE_AGAIN, CALQUE_THIRD],
            rewrites={CALQUE: CALQUE_AGAIN, CALQUE_AGAIN: CALQUE_THIRD, CALQUE_THIRD: FIXED},
        )
        self.translate(provider)

        self.assertEqual(provider.roles().count("locale-reviser"), 3, "the first rewrite and two rounds, no third")
        self.assertIn(CALQUE_THIRD, self.text())
        (row,) = self.review()["reader_open"]
        self.assertEqual((row["sentence"], row["severity"]), (CALQUE_THIRD, "warning"))
        # The chapter is promoted all the same: an open warning is listed, not blocking.
        self.assertEqual(self.bf._open_reader_warnings(self.project, self.book, "it"), {"CH-0001": [row]})

        state_path = self.project / f"books/{self.book}/state.yaml"
        state = json.loads(state_path.read_text())
        state["closed_chapters"] = ["CH-0001"]
        state_path.write_text(json.dumps(state))
        result = self.bf.export_epub(self.project, self.book, "it")
        self.assertEqual(result["reader_open"], {"CH-0001": [row]})
        self.assertEqual(json.loads((self.project / result["manifest"]).read_text())["reader_open"], {"CH-0001": [row]})

    def test_a_sentence_written_since_is_no_longer_listed(self):
        provider = Provider(
            [translation(body(FIRST, SECOND, CALQUE, FOURTH, FIFTH, SIXTH))],
            stumbles=[CALQUE, CALQUE_AGAIN, CALQUE_THIRD],
            rewrites={CALQUE: CALQUE_AGAIN, CALQUE_AGAIN: CALQUE_THIRD},
        )
        self.translate(provider)
        path = self.locale_root / "chapters" / "CH-0001.md"
        path.write_text(self.text().replace(CALQUE_THIRD, FIXED), encoding="utf-8")
        self.assertEqual(self.bf._open_reader_warnings(self.project, self.book, "it"), {})


class ARepairAfterTheLastReadTests(ReaderFixture):
    def test_what_the_critics_repair_changed_is_read_and_its_warnings_written_again(self):
        finding = {
            "id": "01", "severity": "warning", "kind": "meaning",
            "source": "Rain came in from the sea and the lamps went out one by one.",
            "translated": FIFTH, "rule": "Fedeltà", "issue": "manca la pioggia che arriva", "fix": "rendere l'arrivo",
        }
        provider = Provider(
            [translation(body(FIRST, SECOND, FIXED, FOURTH, FIFTH, SIXTH)),
             translation(body(FIRST, SECOND, FIXED, FOURTH, REPAIRED_FIFTH, SIXTH))],
            stumbles=[REPAIRED_FIFTH], rewrites={REPAIRED_FIFTH: FIFTH_FIXED},
            critic={"findings": [finding], "verdict": "repairable"},
        )
        self.translate(provider)

        self.assertEqual(provider.roles(), [
            "translator", "locale-reviser", "locale-reader", "translation-critic",
            "translator", "locale-reader", "locale-reviser", "locale-reader",
        ])
        after_repair = provider.reads()[1:]
        # One slice: the re-read of paragraphs 5 to 7 reads the chapter whole (M177).
        self.assertEqual([task.get("passage") for task in after_repair], [None] * 2)
        self.assertEqual([len(task["translated_markdown"].split("\n\n")) for task in after_repair], [7] * 2)
        self.assertIn(FIFTH_FIXED, self.text())
        self.assertNotIn(REPAIRED_FIFTH, self.text())
        self.assertEqual(self.review()["reader_open"], [])


if __name__ == "__main__":
    unittest.main()
