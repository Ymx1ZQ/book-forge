"""M115: the writer is told to give a character's past one piece at a time, to write
only what a native speaker would say, and to grant each side of an argument its
strongest true point; the line read reports `exposition`, `idiom` and `argument`.
An `idiom` finding is a span edit like the others. An `exposition` or `argument`
finding is never applied as an edit: it reaches the passage reviser as a note on
its paragraph, and the technical editor rules the rewrite."""
import json
import re
import unittest
from pathlib import Path

from test_review import cold_answer
from test_sequence_check import CASE, SeqProvider, SequenceFixture, answer, finding, load_module

PROMPTS = Path(__file__).parents[1] / "assets" / "prompts"
NEW_KINDS = ("exposition", "idiom", "argument")

IDIOM = "She made a photo of the gate."
IDIOM_FIXED = "She took a photo of the gate."
QUARREL = "The keeper won the quarrel over the road, and the surveyor had nothing to say for it."
QUARREL_FAIR = "The keeper won the quarrel over the road, though the surveyor was right that the old one flooded each spring."
PAST = (
    "Mara had grown up above the ferry office, lost her brother in the river flood, "
    "kept her father's ledgers and meant to learn the bell-founder's trade."
)
PAST_ONE = "Mara had grown up above the ferry office, and the river still sounded like it."
FILLER = " ".join(["memory"] * 640)
PROSE = f"# Chapter\n\n{CASE} {IDIOM} {QUARREL}\n\n{FILLER}\n\n{PAST}\n"


def noted(identifier, evidence, kind):
    """A finding of a kind no span edit can fix: no `edit`."""
    row = finding(identifier, evidence, "", kind=kind)
    row.pop("edit")
    return row


def passage(**paragraphs):
    return {
        "paragraphs": [{"n": int(n[1:]), "text": text} for n, text in paragraphs.items()],
        "dispositions": [],
    }


def verdicts(*numbers):
    return {"verdicts": [{"n": number, "ok": True, "why": "met"} for number in numbers]}


class PromptTests(unittest.TestCase):
    def test_the_writer_is_told_all_three(self):
        writer = (PROMPTS / "system" / "writer.md").read_text()
        for phrase in ("one piece at a time", "native speaker", "strongest true point", "concedes what is true"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, writer)

    def test_the_line_read_and_the_checker_report_the_three_kinds(self):
        for name, marker in (("sequence-lens-reader.md", "({kind})"), ("sequence-checker.md", "**{kind}**")):
            text = (PROMPTS / name).read_text()
            enum = re.search(r'"kind":"([^"]+)"', text).group(1).split("|")
            for kind in NEW_KINDS:
                with self.subTest(prompt=name, kind=kind):
                    self.assertIn(marker.format(kind=kind), text)
                    self.assertIn(kind, enum)
            with self.subTest(prompt=name):
                self.assertIn("carries no `edit`", text)

    def test_a_note_may_give_the_reviser_the_point_it_adds(self):
        # An argument note names the true point the other side lacks; the passage
        # reviser and its check let a note supply that much.
        self.assertIn("that a note does not give you", (PROMPTS / "passage-reviser.md").read_text())
        self.assertIn("that its note does not give", (PROMPTS / "passage-check.md").read_text())


class FindingShapeTests(unittest.TestCase):
    def setUp(self):
        self.bf = load_module()

    def test_exposition_and_argument_need_no_edit_and_idiom_does(self):
        bare_idiom = noted("Q-03", IDIOM, "idiom")
        usable, set_aside = self.bf._sequence_findings({"findings": [
            noted("Q-01", PAST, "exposition"), finding("Q-02", QUARREL, "x", kind="argument"), bare_idiom,
        ]})
        self.assertEqual([row["id"] for row in usable], ["Q-01", "Q-02"])
        self.assertNotIn("edit", usable[1])
        self.assertEqual([row["id"] for row in set_aside], ["Q-03"])

    def test_they_count_within_the_answer_bound(self):
        rows = [noted(f"Q-{n:02d}", PAST, "exposition") for n in range(1, 17)]
        usable, set_aside = self.bf._sequence_findings({"findings": rows})
        self.assertEqual((len(usable), len(set_aside)), (15, 1))


class CloseTests(SequenceFixture):
    def responses(self, reads, passages, checks):
        return SeqProvider({
            "cold-reader": [cold_answer()],
            "technical-editor": [{"findings": [], "consequences": []}, *checks],
            "reviser": [self.revision(PROSE), *passages],
        }, reads)

    def passage_capsules(self, provider):
        return [row["capsule"] for row in provider.envelopes
                if row["role"] == "reviser" and "Revise only the paragraphs the notes point at" in row["prompt"]]

    def test_exposition_and_argument_reach_the_passage_reviser_as_notes_and_idiom_is_a_span_edit(self):
        reads = {
            "1-reader-a": [answer(
                noted("Q-01", PAST, "exposition"),
                finding("Q-02", QUARREL, "The keeper won.", kind="argument"),
                finding("Q-03", "made a photo", "took a photo", kind="idiom"),
            )],
            "1-reader-b": [answer(noted("Q-09", "lost her brother in the river flood", "exposition"))],
        }
        p2 = f"{CASE} {IDIOM_FIXED} {QUARREL_FAIR}"
        provider = self.responses(reads, [passage(p2=p2, p4=PAST_ONE)], [verdicts(2, 4)])
        self.close(provider)
        (capsule,) = self.passage_capsules(provider)
        self.assertEqual(capsule["allowed"], [2, 4])
        # One note per paragraph: the second read's report of the same past is not asked twice.
        self.assertEqual([row["paragraphs"] for row in capsule["notes"]], [[2], [4]])
        self.assertIn("Q-02 cannot happen as written", capsule["notes"][0]["note"])
        self.assertIn("Q-01 cannot happen as written", capsule["notes"][1]["note"])
        self.assertNotIn("Q-09", capsule["notes"][1]["note"])
        # The reviser reads the idiom's span edit in place, and the argument's edit was never applied.
        read = {row["n"]: row["text"] for row in capsule["paragraphs"]}
        self.assertEqual(read[2], f"{CASE} {IDIOM_FIXED} {QUARREL}")
        self.assertEqual(self.manuscript().read_text(), f"# Chapter\n\n{p2}\n\n{FILLER}\n\n{PAST_ONE}\n")
        record = self.record()
        self.assertEqual(record["rounds"][0]["applied"], ["reader-a-Q-03"])
        self.assertEqual(record["open"], [])
        self.assertEqual([row["paragraphs"] for row in record["notes"]], [[2], [4]])
        feedback = json.loads((self.project / f"books/{self.book}/feedback/CH-0001.json").read_text())
        self.assertEqual({row["origin"] for row in feedback["notes"]}, {"sequence"})
        # The next chapter is drafted against the revised close.
        state = json.loads((self.project / f"books/{self.book}/state.yaml").read_text())
        self.assertTrue(state["previous_chapter_tail"].rstrip().endswith(PAST_ONE))

    def test_a_note_whose_quote_is_not_in_the_chapter_is_set_aside_and_no_reviser_is_asked(self):
        provider = self.responses({"1-reader-a": [answer(noted("Q-01", "words the chapter never had", "exposition"))]}, [], [])
        self.close(provider)
        self.assertEqual(self.passage_capsules(provider), [])
        (row,) = self.record()["rounds"][0]["set_aside"]
        self.assertEqual(row["id"], "reader-a-Q-01")
        self.assertIn("not in", row["why"])
        self.assertEqual(self.manuscript().read_text(), PROSE)

    def test_revise_sequence_sends_them_to_the_passage_reviser_too(self):
        self.close(self.responses({}, [], []))
        reads = {"1-reader-a": [answer(noted("Q-01", PAST, "exposition"))]}
        provider = SeqProvider({"reviser": [passage(p4=PAST_ONE)], "technical-editor": [verdicts(4)]}, reads)
        result = self.bf.sequence_check_chapter(self.project, self.book, "CH-0001", provider=provider)
        self.assertEqual(result["applied"], [])
        self.assertEqual(result["passages"]["changed"], [4])
        self.assertTrue(self.manuscript().read_text().endswith(f"{PAST_ONE}\n"))


if __name__ == "__main__":
    unittest.main()
