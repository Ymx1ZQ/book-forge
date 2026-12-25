"""M171: a chapter does not state what a later chapter reveals.

A pilot chapter set years before a later one had its viewpoint character keep her
eyes on a number of steps the later chapter's contract has her count for the first
time. No withheld row covered the number, and the chapter's writer and checks saw
only their own contract. The writer and the sequence check of a chapter are now
handed what the later chapters of its book reveal, each under its chapter, and a
breach comes back as a `reveal` finding whose issue names that chapter.

M174: the rule binds every character, not only the point of view. A character who
knows, recognises, names or acts on what a later row says they do not know yet, or
learn later, is a breach too.
"""
import json
import re
import tempfile
import unittest
from pathlib import Path

from engagement_support import with_engagement_fields
from test_review import MODEL, load_module
from test_sequence_check import CASE, DOOR, SeqProvider, SequenceFixture, answer, chapter, finding

PROMPTS = Path(__file__).parents[1] / "assets" / "prompts"

OWN = "The reader learns that the keeper keeps the lamp lit through the storm."
FERRY = "The reader learns that the ferry stopped running in 1994."
LAMPS = "The reader learns that the keeper counts the forty-one lamps alone for the first time."
DROWNED = "The reader learns that the keeper's brother drowned off the north rock."
LETTERS = "The reader learns that Halvard wrote the unsigned letters."
BOAT = "The reader learns that the keeper sells the boat."
WITHHELD = {
    "id": "WH-0001", "status": "withheld", "seen_as": "a name nobody says at supper",
    "revealed_in": "CH-0004", "told_by": "CHR-0002", "never_write": ["Halvard"],
}
# Each chapter's (order, reveals). CH-0002 and CH-0003 swap places: book order is `order`.
CHAPTERS = {
    "CH-0001": (1, [OWN]),
    "CH-0002": (3, [LAMPS]),
    "CH-0003": (2, [FERRY]),
    "CH-0004": (4, [DROWNED]),
    "CH-0005": (5, [LETTERS, BOAT]),
}
# What CH-0001 is handed: CH-0004 reveals the withheld row and goes whole, and the
# sentence that writes the row's forbidden word goes.
FIRST_LATER = [
    {"chapter": "CH-0003", "reveals": [FERRY]},
    {"chapter": "CH-0002", "reveals": [LAMPS]},
    {"chapter": "CH-0005", "reveals": [BOAT]},
]
LEAK = "Mara counted the forty-one lamps from the car."


def contract(book, chapter_id, order, reveals, status):
    return with_engagement_fields({
        "schema": 1, "book": book, "id": chapter_id, "order": order, "title": "Chapter",
        "pov": "CHR-0001", "beats": ["Find signal"], "plants": [], "reveals": list(reveals),
        "target_words": 700, "imports": ["UNI-0001#kernel"], "pivotal": None,
        "withheld": [{**WITHHELD, "status": status} if status == "withheld" else {
            key: value for key, value in {**WITHHELD, "status": status, "fact": "The keeper's brother is Halvard."}.items()
            if key != "never_write"
        }],
    })


def status_at(order):
    return "withheld" if order < 4 else ("revealed here" if order == 4 else "known")


class Recorder(SeqProvider):
    """A sequence provider that also keeps each envelope's size and budget."""

    def __init__(self, responses, reads=None):
        super().__init__(responses, reads)
        self.sizes = []

    def __call__(self, role, envelope, attempt_dir):
        with self.lock:
            self.sizes.append((role, envelope["estimated_input_tokens"], envelope["input_budget"]))
        return super().__call__(role, envelope, attempt_dir)


class DraftRecorder:
    def __init__(self, draft):
        self.draft = draft
        self.envelopes = []

    def __call__(self, role, envelope, attempt_dir):
        self.envelopes.append(envelope)
        return {"text": json.dumps(self.draft), "provider": "openrouter", "model": MODEL, "variant": "low",
                "session_id": "ses-draft", "tokens": {"input": 1000, "output": 800}, "cost": .001,
                "latency_ms": 10, "finish": "stop"}


class LaterRevealsFixture(SequenceFixture):
    """A five-chapter book whose first chapter is drafted with the later contracts on disk."""

    chapters = CHAPTERS

    def setUp(self):
        self.bf = load_module()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name) / "world"
        self.bf.init_project(self.project, "World")
        self.book = self.bf.add_book(self.project, "Book")["id"]
        self.chapter_dir = self.project / f"books/{self.book}/chapters"
        self.chapter_dir.mkdir()
        for chapter_id, (order, reveals) in self.chapters.items():
            self.write_contract(chapter_id, order, reveals)
        self.contract = json.loads((self.chapter_dir / "CH-0001.json").read_text())
        draft = {"prose_markdown": chapter(CASE, DOOR), "beat_map": [{"beat": "Find signal", "evidence": "found"}], "consequences": []}
        self.drafter = DraftRecorder(draft)
        self.bf.draft_chapter(self.project, self.book, "CH-0001", provider=self.drafter)

    def write_contract(self, chapter_id, order, reveals):
        value = contract(self.book, chapter_id, order, reveals, status_at(order))
        (self.chapter_dir / f"{chapter_id}.json").write_text(json.dumps(value))

    def later(self, chapter_id):
        value = json.loads((self.chapter_dir / f"{chapter_id}.json").read_text())
        return self.bf._later_reveals(self.project, self.book, chapter_id, value)

    def provider(self, reads, revisions, **responses):
        from test_review import cold_answer
        return Recorder({
            "cold-reader": [cold_answer()],
            "technical-editor": [{"findings": [], "consequences": []}],
            "reviser": list(revisions),
            **responses,
        }, reads)


def reveal(identifier, find, replace, issue):
    return {**finding(identifier, find, replace, kind="reveal"), "issue": issue}


class TheListTests(LaterRevealsFixture):
    def test_a_chapter_is_given_what_the_later_chapters_reveal_in_book_order(self):
        self.assertEqual(self.later("CH-0001"), FIRST_LATER)

    def test_what_earlier_chapters_reveal_is_never_listed(self):
        listed = [row["chapter"] for row in self.later("CH-0004")]
        self.assertEqual(listed, ["CH-0005"])
        for chapter_id in ("CH-0001", "CH-0002", "CH-0003", "CH-0004"):
            for row in self.later(chapter_id):
                self.assertGreater(self.chapters[row["chapter"]][0], self.chapters[chapter_id][0])

    def test_a_chapter_after_the_reveal_is_given_the_row_s_words(self):
        self.assertEqual(self.later("CH-0004"), [{"chapter": "CH-0005", "reveals": [LETTERS, BOAT]}])

    def test_the_last_chapter_is_given_nothing(self):
        self.assertEqual(self.later("CH-0005"), [])


class TheWriterTests(LaterRevealsFixture):
    def test_the_writer_is_not_handed_the_list(self):
        """A writer cannot leak a truth it was never given: the check catches a breach instead."""
        capsule = self.drafter.envelopes[0]["payload"]["task"]
        self.assertNotIn("later_reveals", capsule)
        self.assertNotIn("later_reveals", self.drafter.envelopes[0]["payload"]["role_prompt"])


class TheSequenceCheckTests(LaterRevealsFixture):
    def test_every_read_is_handed_the_list_and_the_chapter_s_own_reveals(self):
        provider = self.provider({}, [self.revision(chapter(CASE, DOOR))])
        self.close(provider)
        reads = self.sequence_capsules(provider)
        self.assertEqual(len(reads), 2)
        for row in reads:
            self.assertEqual(row["capsule"]["later_reveals"], FIRST_LATER)
            self.assertEqual(row["capsule"]["contract"]["reveals"], [OWN])

    def test_a_reveal_finding_that_names_its_chapter_is_applied(self):
        prose = chapter(LEAK, DOOR)
        issue = "CH-0002 reveals that the keeper counts the forty-one lamps alone for the first time; here she already knows the number."
        provider = self.provider(
            {"1-reader-a": [answer(reveal("Q-01", LEAK, "Mara counted the lamps from the car.", issue))]},
            [self.revision(prose)],
        )
        self.close(provider)
        text = self.manuscript().read_text()
        self.assertNotIn("forty-one", text)
        self.assertIn("Mara counted the lamps from the car.", text)
        first = self.record()["rounds"][0]
        self.assertEqual(first["applied"], ["reader-a-Q-01"])
        self.assertEqual(first["findings"][0]["kind"], "reveal")
        # Round two, the checker's read of the edit, is handed the list too.
        later_rounds = [row for row in self.sequence_capsules(provider) if row["task"] == self.seq("2")]
        self.assertEqual([row["capsule"]["later_reveals"] for row in later_rounds], [FIRST_LATER])

    def test_a_reveal_finding_left_open_reaches_the_reviser_naming_its_chapter(self):
        issue = "CH-0002 reveals that the keeper counts the forty-one lamps alone for the first time; here she already knows the number."
        stuck = reveal("Q-01", "a sentence the chapter never had", "anything", issue)
        reads = {"1-reader-a": [answer(stuck)], "2": [answer(stuck)], "3": [answer(stuck)]}
        with self.assertRaises(self.bf.BookForgeError):
            self.close(self.provider(reads, [self.revision(chapter(CASE, DOOR))]))
        disposition = {"finding": "Q-0001", "action": "repaired", "evidence": "the count", "loss": "none", "supersedes": []}
        second = SeqProvider({"reviser": [self.revision(chapter(CASE, DOOR), [disposition])]})
        self.close(second)
        reviser = next(row["capsule"] for row in second.envelopes if row["role"] == "reviser")
        owed = next(row for row in reviser["findings"] if row["id"] == "Q-0001")
        self.assertEqual(owed["issue"], issue)
        self.assertNotIn("later_reveals", reviser)

    def test_a_closed_chapter_s_check_is_handed_the_list(self):
        self.close(self.provider({}, [self.revision(chapter(CASE, DOOR))]))
        provider = self.provider({}, [])
        self.bf.sequence_check_chapter(self.project, self.book, "CH-0001", provider=provider)
        for row in self.sequence_capsules(provider):
            self.assertEqual(row["capsule"]["later_reveals"], FIRST_LATER)

    def test_a_closed_chapter_stays_current_when_a_later_contract_changes(self):
        self.close(self.provider({}, [self.revision(chapter(CASE, DOOR))]))
        self.assertEqual(self.bf.reconcile_artifacts(self.project), [])
        self.write_contract("CH-0002", 3, [LAMPS, "The reader learns that the lamp room key is lost."])
        self.write_contract("CH-0006", 6, ["The reader learns that the island is sold."])
        self.assertEqual(self.bf.reconcile_artifacts(self.project), [])
        registry = json.loads((self.project / ".book-forge/artifact-deps.json").read_text())
        self.assertEqual(registry["artifacts"][f"SOURCE-{self.book}-CH-0001"]["dependencies"], ["UNI-0001#kernel"])
        self.assertEqual(self.later("CH-0001")[1], {"chapter": "CH-0002", "reveals": [LAMPS, "The reader learns that the lamp room key is lost."]})


class FindingShapeTests(unittest.TestCase):
    def setUp(self):
        self.bf = load_module()

    def test_a_reveal_finding_must_name_a_chapter_of_the_list(self):
        named = reveal("Q-01", CASE, "Mara took the case.", "CH-0002 reveals the count.")
        unnamed = reveal("Q-02", DOOR, "She stood.", "A later chapter reveals the count.")
        elsewhere = reveal("Q-03", DOOR, "She waited.", "CH-0009 reveals the count.")
        usable, set_aside = self.bf._sequence_findings({"findings": [named, unnamed, elsewhere]}, later={"CH-0002", "CH-0003"})
        self.assertEqual([row["id"] for row in usable], ["Q-01"])
        self.assertEqual([row["id"] for row in set_aside], ["Q-02", "Q-03"])
        self.assertIn("names no chapter of `later_reveals`", set_aside[0]["why"])

    def test_a_reveal_finding_without_a_list_is_set_aside(self):
        named = reveal("Q-01", CASE, "Mara took the case.", "CH-0002 reveals the count.")
        other = finding("Q-02", DOOR, "She stood at the gate.")
        usable, set_aside = self.bf._sequence_findings({"findings": [named, other]})
        self.assertEqual([row["id"] for row in usable], ["Q-02"])
        self.assertEqual([row["id"] for row in set_aside], ["Q-01"])


LONG_REVEAL = (
    "The reader learns that the keeper's ledger for winter number {n} records a lamp that failed on the third night, "
    "that the relief boat came late because the harbour master kept it for the mail, and that nobody wrote down who rowed it."
)


class LongBookTests(LaterRevealsFixture):
    """Two hundred chapters, each revealing a long sentence: the list is bounded and the check stays in budget."""

    chapters = {f"CH-{n:04d}": (n, [LONG_REVEAL.format(n=n)]) for n in range(1, 201)}

    def write_contract(self, chapter_id, order, reveals):
        value = contract(self.book, chapter_id, order, reveals, "known")
        value["withheld"] = []
        (self.chapter_dir / f"{chapter_id}.json").write_text(json.dumps(value))

    def test_the_list_keeps_the_nearest_chapters_inside_its_bound(self):
        rows = self.later("CH-0001")
        size = self.bf._estimate_deepseek_tokens(json.dumps(rows, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode())
        self.assertLessEqual(size, self.bf.LATER_REVEALS_MAX_TOKENS)
        self.assertLess(len(rows), 199)
        self.assertEqual([row["chapter"] for row in rows], [f"CH-{n:04d}" for n in range(2, 2 + len(rows))])

    def test_the_sequence_check_stays_inside_its_budget(self):
        provider = self.provider({}, [self.revision(chapter(CASE, DOOR))])
        self.close(provider)
        checks = [(size, budget) for role, size, budget in provider.sizes if role == "sequence-checker"]
        self.assertEqual(len(checks), 2)
        for size, budget in checks:
            self.assertLessEqual(size, budget)
        self.assertEqual(budget, self.bf.ROLE_BUDGETS["sequence-checker"][0])


class PromptTests(unittest.TestCase):
    def test_both_sequence_prompts_report_a_reveal_naming_its_chapter(self):
        for name, marker in (("sequence-lens-reader.md", "(reveal)"), ("sequence-checker.md", "**reveal**")):
            text = (PROMPTS / name).read_text()
            enum = re.search(r'"kind":"([^"]+)"', text).group(1).split("|")
            with self.subTest(prompt=name):
                self.assertIn("reveal", enum)
                self.assertIn(marker, text)
                self.assertIn("`later_reveals`", text)
                self.assertIn("names the later chapter by its id", text)

    def test_only_what_the_pov_character_cannot_know_yet_is_a_breach(self):
        # A later row may repeat what an earlier chapter already told, and the check
        # does not see the earlier chapters: a fact that already holds and that the
        # point-of-view character can know is not reported.
        for name in ("sequence-lens-reader.md", "sequence-checker.md"):
            text = (PROMPTS / name).read_text()
            with self.subTest(prompt=name):
                self.assertIn("the point-of-view character or the narrator cannot know yet at this point of the story", text)
                self.assertIn("A fact that already holds at this point and that the point-of-view character can know is not a breach", text)
                self.assertIn("a row may repeat what an earlier chapter already told", text)

    def test_any_character_who_knows_what_a_later_row_has_them_learn_is_a_breach(self):
        # M174. A later row has the ferryman learn of the keeper's unsigned letters for
        # the first time; an earlier chapter that has him tease her about them breaks the
        # row though she, the point of view, knows of them. In a pilot project the M171
        # rule asked only about the point of view and missed such a case: a friend named
        # a place that a later row has him find, without recognising it, only later.
        wider = (
            "any character, the point-of-view character or another, knows, recognises, names or acts on "
            "something that a later row says that character does not know yet at this point, or finds, "
            "recognises or learns only later"
        )
        rows = "A row that has a character find, learn, recognise or be told something, or says that a character does not know or recognise it, fixes what that character may know before that chapter."
        exempt = "The same holds for what another character knows, unless a row says that character does not know it yet or learns it later."
        example = "Another has the ferryman tease the keeper about the unsigned letters, which a later chapter has him learn of for the first time."
        kinds = {
            "sequence-lens-reader.md": "or that any character knows, recognises, names or acts on here when a later chapter says that character does not know it yet, or learns it later**.",
            "sequence-checker.md": "or that has any character know, recognise, name or act on what a later row says that character does not know yet, or learns later.",
        }
        for name, kind in kinds.items():
            text = (PROMPTS / name).read_text()
            with self.subTest(prompt=name):
                for line in (wider, rows, exempt, example, kind):
                    self.assertIn(line, text)
                # The exemption for another character comes after the rule it bounds.
                self.assertLess(text.index(wider), text.index(exempt))


if __name__ == "__main__":
    unittest.main()
