"""M108: a note revision keeps the chapter's narration within the em dash allowance
of M107, the reviser's prompt carries the writer's dash rule, and a book spelled
American promotes and exports its em dashes closed up (`word—word`)."""
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from test_draft import FakeProvider
from test_sequence_check import CASE, DOOR, SequenceFixture, answer, chapter, finding, load_module

PROMPTS = Path(__file__).parents[1] / "assets" / "prompts"

HEAD = "# The Dawn Barge"
P2 = "Mara climbed the tower at dawn—the stairs were wet—and counted the lamps."
P2_PLAIN = "Mara climbed the tower at dawn and counted the lamps."
P3 = "She read the letter twice."
P4 = "Below, the barge waited with its ropes slack."
# About 1,070 words in all, so the allowance is one.
P5 = " ".join(["harbor"] * 1050) + "."
P3_DASHED = "She read the letter — the one from the harbor — twice."
P4_DASHED = "Below, the barge waited — its ropes slack."
P3_FIXED = "She read the letter from the harbor twice."
P4_FIXED = "Below, the barge waited, its ropes slack."


def revision(**paragraphs):
    return {"paragraphs": [{"n": int(n[1:]), "text": text} for n, text in paragraphs.items()], "dispositions": []}


class Provider:
    """Answers the passage reviser in turn from `revisions`, and passes every change."""

    def __init__(self, revisions):
        self.revisions = list(revisions)
        self.asked = []

    def __call__(self, role, envelope, attempt_dir):
        payload = envelope["payload"]
        task, prompt = payload["task"], payload["role_prompt"]
        if "Revise only the paragraphs the notes point at" in prompt:
            kind, value = "revise", self.revisions.pop(0)
        elif "You check a revision of a finished chapter" in prompt:
            kind, value = "check", {"verdicts": [{"n": c["n"], "ok": True, "why": "kept"} for c in task["changes"]]}
        elif role == "sequence-checker":
            # The re-read of the changed paragraphs before promotion (M164).
            kind, value = "sequence", {"findings": []}
        else:
            kind, value = role, {}
        self.asked.append((kind, task))
        return {
            "text": json.dumps(value), "provider": "openrouter", "model": payload["model"],
            "variant": payload["variant"], "session_id": f"ses-{len(self.asked)}",
            "tokens": {"input": 10, "output": 10}, "cost": 0.0, "latency_ms": 1, "finish": "stop",
        }

    def kinds(self):
        return [kind for kind, _ in self.asked]

    def tasks(self, kind):
        return [task for asked, task in self.asked if asked == kind]


def set_directives(project, *rows):
    path = project / "book-forge.yaml"
    config = json.loads(path.read_text())
    config.setdefault("style", {})["directives"] = list(rows)
    path.write_text(json.dumps(config))


class NoteFixture(unittest.TestCase):
    def setUp(self):
        self.bf = load_module()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name) / "world"
        self.bf.init_project(self.project, "World", chorus_models=[])
        self.book = self.bf.add_book(self.project, "Book")["id"]
        contract = {
            "schema": 1, "book": self.book, "id": "CH-0001", "order": 1, "pov": "CHR-0001",
            "beats": ["Mara reads the letter"], "plants": [], "reveals": [], "target_words": 1070,
            "imports": [], "pivotal": None, "title": "The Dawn Barge",
        }
        chapters = self.project / f"books/{self.book}/chapters"
        chapters.mkdir(exist_ok=True)
        (chapters / "CH-0001.json").write_text(json.dumps(contract))
        (self.project / f"books/{self.book}/manuscript/chapters").mkdir(parents=True, exist_ok=True)

    def write(self, *paragraphs):
        self.path().write_text("\n\n".join((HEAD, *paragraphs)) + "\n", encoding="utf-8")

    def path(self):
        return self.project / f"books/{self.book}/manuscript/chapters/CH-0001.md"

    def revise(self, provider, paragraphs=(3, 4)):
        return self.bf.revise_passages(
            self.project, self.book, "CH-0001", [{"note": "Say where the letter came from.", "paragraphs": list(paragraphs)}], provider,
        )


class NoteRevisionDashTests(NoteFixture):
    def test_past_the_allowance_the_reviser_is_asked_once_to_rewrite_the_sentences(self):
        self.write(P2, P3, P4, P5)
        provider = Provider([revision(p3=P3_DASHED, p4=P4_DASHED), revision(p3=P3_FIXED, p4=P4_FIXED)])
        report = self.revise(provider)
        self.assertEqual(provider.kinds(), ["revise", "revise", "check", "sequence"])
        repair = provider.tasks("revise")[1]
        self.assertEqual(repair["allowed"], [3, 4])
        (note,) = repair["notes"]
        self.assertIn(f'"{P3_DASHED}"', note["note"])
        self.assertIn(f'"{P4_DASHED}"', note["note"])
        self.assertIn("allowance of 1", note["note"])
        self.assertNotIn(P2, note["note"])
        # The reviser reads its own rewrite, and the technical editor rules on the repaired text.
        self.assertEqual({row["n"]: row["text"] for row in repair["paragraphs"]}[3], P3_DASHED)
        self.assertEqual([c["after"] for c in provider.tasks("check")[0]["changes"]], [P3_FIXED, P4_FIXED])
        self.assertEqual(report["changed"], [3, 4])
        self.assertEqual(report["reverted"], [])
        self.assertEqual(self.path().read_text(), "\n\n".join((HEAD, P2, P3_FIXED, P4_FIXED, P5)) + "\n")
        record = json.loads((self.project / f"books/{self.book}/reviews/CH-0001/passages.json").read_text())
        self.assertEqual(record["revisions"][0]["dashes"], {"allowance": 1, "sentences": [P3_DASHED, P4_DASHED], "rewritten": [3, 4]})

    def test_a_paragraph_that_still_adds_a_dash_past_the_allowance_reverts(self):
        self.write(P2, P3, P4, P5)
        still = "Below, as before — the barge waited, its ropes slack."
        provider = Provider([revision(p3=P3_DASHED, p4=P4_DASHED), revision(p3=P3_FIXED, p4=still)])
        report = self.revise(provider)
        self.assertEqual(report["changed"], [3])
        ((reverted),) = report["reverted"]
        self.assertEqual(reverted["n"], 4)
        self.assertIn("em dash", reverted["why"])
        self.assertIn("allowance", reverted["why"])
        self.assertEqual(self.path().read_text(), "\n\n".join((HEAD, P2, P3_FIXED, P4, P5)) + "\n")

    def test_an_unanswered_repair_reverts_every_paragraph_over(self):
        self.write(P2, P3, P4, P5)
        before = self.path().read_text()
        report = self.revise(Provider([revision(p3=P3_DASHED, p4=P4_DASHED), revision()]))
        self.assertEqual(report["state"], "unchanged")
        self.assertEqual([row["n"] for row in report["reverted"]], [3, 4])
        self.assertEqual(self.path().read_text(), before)

    def test_room_under_the_allowance_goes_to_the_first_paragraph(self):
        self.write(P2_PLAIN, P3, P4, P5)
        provider = Provider([revision(p3=P3_DASHED, p4=P4_DASHED), revision(p4=P4_FIXED)])
        report = self.revise(provider)
        repair = provider.tasks("revise")[1]
        self.assertEqual(repair["allowed"], [4])
        self.assertIn(f'"{P4_DASHED}"', repair["notes"][0]["note"])
        self.assertNotIn(P3_DASHED, repair["notes"][0]["note"])
        self.assertEqual(report["changed"], [3, 4])
        self.assertEqual(self.path().read_text(), "\n\n".join((HEAD, P2_PLAIN, P3_DASHED, P4_FIXED, P5)) + "\n")

    def test_within_the_allowance_the_reviser_is_asked_once(self):
        self.write(P2_PLAIN, P3, P4, P5)
        provider = Provider([revision(p3=P3_DASHED)])
        report = self.revise(provider, paragraphs=(3,))
        self.assertEqual(provider.kinds(), ["revise", "check", "sequence"])
        self.assertEqual(report["changed"], [3])
        self.assertNotIn("dashes", json.loads((self.project / f"books/{self.book}/reviews/CH-0001/passages.json").read_text())["revisions"][0])

    def test_a_dash_in_dialogue_is_not_counted(self):
        self.write(P2, P3, P4, P5)
        line = "“The letter — the harbor one,” she said."
        provider = Provider([revision(p3=line)])
        report = self.revise(provider, paragraphs=(3,))
        self.assertEqual(provider.kinds(), ["revise", "check", "sequence"])
        self.assertEqual(report["changed"], [3])

    def test_a_book_spelled_american_gets_the_dash_closed_up(self):
        set_directives(self.project, "Use American spelling throughout.")
        self.write(P2_PLAIN, P3, P4, P5)
        self.revise(Provider([revision(p3=P3_DASHED)]), paragraphs=(3,))
        self.assertIn("She read the letter—the one from the harbor—twice.", self.path().read_text())


class ReviserPromptTests(unittest.TestCase):
    def test_the_reviser_agent_carries_the_writers_dash_rule_and_no_spaced_dash(self):
        """Both reviser prompts run on the reviser agent, whose system prompt holds the rule (M159)."""
        writer = (PROMPTS / "system" / "writer.md").read_text()
        rule = "In narration, use the em dash at most once per 1,000 words; a comma, a colon, parentheses or a full stop does the same work. Dialogue keeps the dash for a line that breaks off."
        self.assertIn(rule, writer)
        reviser = (PROMPTS / "system" / "reviser.md").read_text()
        self.assertIn(rule, reviser)
        self.assertIn("An em dash is never spaced", reviser)
        for name in ("passage-reviser.md", "reviser.md"):
            with self.subTest(prompt=name):
                self.assertNotIn(rule, (PROMPTS / name).read_text())


class CloseUpTests(unittest.TestCase):
    def setUp(self):
        self.bf = load_module()

    def test_a_spaced_em_dash_between_words_is_closed_up(self):
        for before, after in (
            ("The house — the one by the river — was sold.", "The house—the one by the river—was sold."),
            ("He said I — I — had to go.", "He said I—I—had to go."),
            ("The house\u00a0—\u00a0the one by the river.", "The house—the one by the river."),
            ("The house\u00a0— the one\u202f—\u2009by the river.", "The house—the one—by the river."),
            ("“I was — I was going to call,” he said.", "“I was—I was going to call,” he said."),
            ("The dogs’ — and the cats’ — bowls were full.", "The dogs’—and the cats’—bowls were full."),
            ("She read *Low Water* — twice.", "She read *Low Water*—twice."),
            ("The house —the one by the river.", "The house—the one by the river."),
        ):
            with self.subTest(before=before):
                self.assertEqual(self.bf._close_spaced_dashes(before), after)

    def test_dialogue_that_breaks_off_a_paragraph_opening_and_ranges_are_left_alone(self):
        for text in (
            "“I was going to —” she said.",
            "“I was going to — ”",
            "“— and then he left,” she said.",
            "— and then he left.",
            "The first paragraph.\n\n— and then he left.",
            "She turned — “Wait!”",
            "Pages 10 – 12, the years 1990–1995.",
            "# The House — Again\n\nShe came back.",
            "The house—the one by the river—was sold.",
        ):
            with self.subTest(text=text):
                self.assertEqual(self.bf._close_spaced_dashes(text), text)


class PromotionTests(SequenceFixture):
    SPACED = "The house — the one by the river — was sold."
    CLOSED = "The house—the one by the river—was sold."

    def test_a_revision_in_a_book_spelled_american_is_promoted_closed_up(self):
        set_directives(self.project, "American spelling.")
        self.close(self.provider({}, [self.revision(chapter(self.SPACED, CASE, DOOR))]))
        text = self.manuscript().read_text()
        self.assertIn(self.CLOSED, text)
        self.assertNotIn(" — ", text)

    def test_a_book_spelled_british_keeps_its_dashes(self):
        set_directives(self.project, "British spelling.")
        self.close(self.provider({}, [self.revision(chapter(self.SPACED, CASE, DOOR))]))
        self.assertIn(self.SPACED, self.manuscript().read_text())

    def test_a_sequence_edit_is_promoted_closed_up(self):
        self.close(self.provider({}, [self.revision(chapter(CASE, DOOR))]))
        set_directives(self.project, "American spelling.")
        edit = finding("Q-01", CASE, "Mara took the case — the bass one — from the car.", kind="staging")
        result = self.bf.sequence_check_chapter(self.project, self.book, "CH-0001", provider=self.provider({"1-reader-a": [answer(edit)]}, []))
        self.assertEqual(result["applied"], ["1:reader-a-Q-01"])
        self.assertIn("Mara took the case—the bass one—from the car.", self.manuscript().read_text())


class DraftPromotionTests(unittest.TestCase):
    def setUp(self):
        self.bf = load_module()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name) / "world"
        self.bf.init_project(self.project, "World")
        self.book = self.bf.add_book(self.project, "Book")["id"]
        chapter_dir = self.project / f"books/{self.book}/chapters"
        chapter_dir.mkdir()
        (chapter_dir / "CH-0001.json").write_text(json.dumps({
            "schema": 1, "book": self.book, "id": "CH-0001", "order": 1,
            "pov": "CHR-0001", "beats": ["Find the signal"], "plants": [], "reveals": [],
            "target_words": 100, "imports": ["UNI-0001#kernel"], "pivotal": None,
        }))

    def draft(self):
        prose = "# The Signal\n\nThe signal came at noon — faint, then gone. " + " ".join(["memory"] * 90)
        self.bf.draft_chapter(self.project, self.book, "CH-0001", provider=FakeProvider([json.dumps({
            "prose_markdown": prose, "beat_map": [{"beat": "Find the signal", "evidence": "found"}], "consequences": [],
        })]))
        return (self.project / f"books/{self.book}/work/CH-0001/draft.md").read_text()

    def test_a_draft_in_a_book_spelled_american_is_promoted_closed_up(self):
        set_directives(self.project, "American spelling.")
        self.assertIn("The signal came at noon—faint, then gone.", self.draft())

    def test_a_draft_in_a_book_that_asks_nothing_keeps_its_dashes(self):
        self.assertIn("The signal came at noon — faint, then gone.", self.draft())


class ExportTests(unittest.TestCase):
    PROSE = "# The Tide Log\n\nThe house — the one by the river — was sold.\n\n“I was going to —” she said.\n"

    def setUp(self):
        self.bf = load_module()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name) / "base"
        self.bf.init_project(self.project, "World")
        self.book = self.bf.add_book(self.project, "Glass Tide")["id"]
        contracts = self.project / f"books/{self.book}/chapters"
        contracts.mkdir()
        (contracts / "CH-0001.json").write_text(json.dumps({"schema": 1, "book": self.book, "id": "CH-0001", "order": 1, "target_words": 10, "imports": []}))
        (self.project / f"books/{self.book}/manuscript/chapters/CH-0001.md").write_text(self.PROSE)
        state_path = self.project / f"books/{self.book}/state.yaml"
        state = json.loads(state_path.read_text())
        state["closed_chapters"] = ["CH-0001"]
        state_path.write_text(json.dumps(state))

    def chapter(self):
        result = self.bf.export_epub(self.project, self.book, "en")
        with zipfile.ZipFile(result["path"]) as archive:
            return archive.read("OEBPS/chapter-0001.xhtml").decode()

    def test_an_older_chapter_of_a_book_spelled_american_exports_closed_up(self):
        set_directives(self.project, "American spelling.")
        text = self.chapter()
        self.assertIn("The house—the one by the river—was sold.", text)
        self.assertIn("I was going to —”", text)

    def test_a_book_spelled_british_exports_its_dashes_as_written(self):
        set_directives(self.project, "British spelling.")
        self.assertIn("The house — the one by the river — was sold.", self.chapter())


if __name__ == "__main__":
    unittest.main()
