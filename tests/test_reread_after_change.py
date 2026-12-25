"""M164: text changed after a chapter's checks is read again before it is promoted,
on the paragraphs the change touched and one on each side, for at most two rounds:
the source by the sequence check, a translation by the locale reader. A restore
leaves both reads due, and the next `run` and `translate next` perform them."""
import json

from test_advance import ScriptedProvider
from test_passages import I3, I3_NEW, I4, P2, P3, P3_NEW, P4, PassageFixture, Provider
from test_restore_chapter import RestoreFixture, SilentProvider
from test_sequence_check import SeqProvider, answer, finding

P2_EDIT = "Mara climbed the tower at first light and counted the lamps the Faith had left burning."
P3_EDIT = "She read the letter two times. It was not a warning. It was an invitation."
P4_EDIT = "Below, the barge waited with its ropes slack, and the tide had already turned."
P4_LATE = "Below, the barge waited with slack ropes, and the tide had already turned."
I3_FIXED = "Lesse due volte la lettera. Era un invito."
I4_NEW = "Sotto, la chiatta aspettava con le cime lente, e la marea era già girata."
TIDE = "and the tide was already turning."


class Reading(Provider):
    """The passage revision as in M58 (the reviser answering `revisions` in turn when
    given), with a sequence check answering `sequence` in
    turn (`broken` answers it with no findings list at all), a locale reader that
    stops at each sentence of `stumbles` wherever it is shown one, and a locale
    reviser that writes the sentences it is handed as `rewrites` says."""

    def __init__(self, *, sequence=(), broken=False, stumbles=(), rewrites=None, revisions=(), **kw):
        super().__init__(**kw)
        self.revisions = list(revisions)
        self.sequence = list(sequence)
        self.broken = broken
        self.stumbles = list(stumbles)
        self.rewrites = dict(rewrites or {})
        self.tasks = []

    def __call__(self, role, envelope, attempt_dir):
        payload = envelope["payload"]
        task = payload["task"]
        if "Revise only the paragraphs the notes point at" in payload["role_prompt"] and self.revisions:
            self.reviser = self.revisions.pop(0)
        if role == "sequence-checker":
            kind = "sequence"
            value = {} if self.broken else (self.sequence.pop(0) if self.sequence else {"findings": []})
        elif role == "locale-reader":
            kind = "reader"
            value = {"summary": "letto", "followed": True, "stumbles": [
                {"sentence": sentence, "why": "non si legge come italiano", "natural": False, "severity": "warning"}
                for sentence in self.stumbles if sentence in task["translated_markdown"]
            ]}
        elif role == "locale-reviser":
            kind, text = "locale-reviser", task["chapter_markdown"]
            for row in task.get("findings") or []:
                text = text.replace(row["sentence"], self.rewrites.get(row["sentence"], row["sentence"]))
            value = {"revised_markdown": text, "changed": []}
        else:
            return super().__call__(role, envelope, attempt_dir)
        self.asked.append(kind)
        self.tasks.append((kind, task))
        return {
            "text": json.dumps(value), "provider": "openrouter", "model": payload["model"],
            "variant": payload["variant"], "session_id": f"ses-{len(self.asked)}",
            "tokens": {"input": 10, "output": 10}, "cost": 0.0, "latency_ms": 1, "finish": "stop",
        }

    def of(self, kind):
        return [task for asked, task in self.tasks if asked == kind]


def paragraphs(text):
    return [part.strip() for part in text.split("\n\n")]


def due(project):
    path = project / ".book-forge/reads-due.json"
    return json.loads(path.read_text()) if path.is_file() else None


class ThePassageRevisionIsReadTests(PassageFixture):
    def revise(self, provider):
        return self.bf.revise_passages(
            self.project, self.book, "CH-0001", [{"note": "Drop the negation.", "paragraphs": [3]}], provider,
        )

    def test_the_paragraphs_it_changed_are_read_with_their_neighbours_before_promotion(self):
        provider = Reading(
            sequence=[answer(finding("Q-01", TIDE, "and the tide had already turned."))],
            translations=[I3_NEW, I4_NEW],
        )
        report = self.revise(provider)

        first, second = provider.of("sequence")
        self.assertTrue(first["passage"].startswith("Paragraphs 2 to 4 of 4:"), first["passage"])
        self.assertEqual(paragraphs(first["prose"]), [P2, P3_NEW, P4])
        (edited,) = first["edited"]
        self.assertEqual((edited["before"], edited["after"]), (P3, P3_NEW))
        self.assertEqual(edited["finding"], "Drop the negation.")
        # The check's edit reached paragraph 4, so the second re-read is 3 and 4.
        self.assertTrue(second["passage"].startswith("Paragraphs 3 to 4 of 4:"), second["passage"])
        self.assertIn(P3_NEW, self.source())
        self.assertIn(P4_EDIT, self.source())
        self.assertEqual(report["changed"], [3, 4])
        self.assertEqual(report["locales"][0]["retranslated"], [3, 4])
        self.assertEqual(paragraphs(self.italian())[2:], [I3_NEW, I4_NEW])
        self.assertNotIn("sequence_open", report)

    def test_an_edit_the_last_re_read_asks_for_is_not_applied_and_stays_open(self):
        provider = Reading(sequence=[
            answer(finding("Q-01", TIDE, "and the tide had already turned.")),
            answer(finding("Q-02", "with its ropes slack,", "with slack ropes,")),
        ], translations=[I3_NEW, I4_NEW])
        report = self.revise(provider)
        self.assertEqual(provider.asked.count("sequence"), 2, "two rounds, no third")
        self.assertIn(P4_EDIT, self.source())
        self.assertNotIn(P4_LATE, self.source())
        (row,) = report["sequence_open"]
        self.assertEqual(row["id"], "Q-02")
        self.assertIn("no read is left", row["why"])

    def test_an_exposition_note_the_re_read_raises_goes_to_the_passage_reviser_once(self):
        note = finding("Q-01", "Below, the barge waited", "", kind="exposition")
        provider = Reading(sequence=[answer(note), answer(note)], revisions=[
            {"paragraphs": [{"n": 3, "text": P3_NEW}], "dispositions": []},
            {"paragraphs": [{"n": 4, "text": P4_EDIT}], "dispositions": []},
        ], translations=[I3_NEW, I4_NEW])
        report = self.revise(provider)
        self.assertEqual(report["changed"], [3])
        self.assertEqual(report["passages"]["changed"], [4])
        self.assertIn(P4_EDIT, self.source())
        self.assertEqual(provider.asked.count("revise"), 2, "the second revision's own note is not revised again")
        self.assertEqual(provider.asked.count("sequence"), 2)

    def test_a_re_read_that_did_not_run_is_left_due_and_the_next_run_performs_it(self):
        report = self.revise(Reading(broken=True))
        self.assertEqual(report["changed"], [3])
        self.assertIn(P3_NEW, self.source())
        row = due(self.project)["books"][self.book]["CH-0001"]["source"]
        self.assertEqual(row["paragraphs"], [3])

        provider = Reading()
        result = self.bf.run_next(self.project, provider=provider)
        self.assertEqual(result["read"], "source")
        (read,) = provider.of("sequence")
        self.assertTrue(read["passage"].startswith("Paragraphs 2 to 4 of 4:"), read["passage"])
        self.assertIsNone(due(self.project))


class ACarriedPassageIsReadTests(PassageFixture):
    def setUp(self):
        super().setUp()
        config = json.loads((self.project / "book-forge.yaml").read_text())
        config["translation"] = {"review": True}
        (self.project / "book-forge.yaml").write_text(json.dumps(config, indent=2, sort_keys=True) + "\n")
        path = self.project / f"books/{self.book}/manuscript/chapters/CH-0001.md"
        path.write_text(self.source().replace(P3, P3_NEW), encoding="utf-8")
        self.bf.adopt_artifact(self.project, f"SOURCE-{self.book}-CH-0001", reason="wording", keep_dependents=False)

    def test_the_carried_paragraph_is_read_and_its_warning_written_again(self):
        provider = Reading(stumbles=[I3_NEW], rewrites={I3_NEW: I3_FIXED})
        report = self.bf.translate_next(self.project, self.book, "it", provider=provider)

        self.assertEqual(report["carried"], {"CH-0001": [3]})
        reads = provider.of("reader")
        # The chapter is one slice, so its re-read of paragraphs 2 to 4 is one run,
        # as many as an ordinary read's slices: it reads the chapter whole (M177).
        self.assertEqual([task.get("passage") for task in reads], [None] * 2)
        self.assertEqual([task["asked"] for task in reads], [["stumbles", "unidentified"]] * 2)
        self.assertEqual([len(paragraphs(task["translated_markdown"])) for task in reads], [4] * 2)
        (revision,) = provider.of("locale-reviser")
        self.assertEqual([row["sentence"] for row in revision["findings"]], [I3_NEW])
        self.assertEqual(paragraphs(self.italian())[2:], [I3_FIXED, I4])
        self.assertNotIn(I3, self.italian())
        self.assertEqual(self.bf._stale_translations(self.project, self.book, "it"), {})


class ARestoreLeavesTheReadsDueTests(RestoreFixture):
    def test_run_reads_the_source_and_translate_next_the_translation_before_either_is_current(self):
        self.write_again("CH-0001")
        result = self.restore("CH-0001")
        self.assertEqual(result["reads_due"], ["source", "it"])

        # The translation's read waits for the source's, which may change the source.
        waiting = self.bf.translate_next(self.project, self.book, "it", provider=SilentProvider(self.bf), run_all=True)
        self.assertEqual(waiting["reads_due"], ["CH-0001"])

        provider = SeqProvider({})
        read = self.bf.run_next(self.project, provider=provider)
        self.assertEqual((read["read"], read["chapter"]), ("source", "CH-0001"))
        self.assertTrue(provider.calls)
        self.assertNotIn("source", due(self.project)["books"][self.book]["CH-0001"])

        reader = ScriptedProvider(self.bf)
        translated = self.bf.translate_next(self.project, self.book, "it", provider=reader, run_all=True)
        self.assertEqual(translated["reread"], ["CH-0001"])
        self.assertIn("locale-reader", reader.calls)
        self.assertIsNone(due(self.project))

        current = self.bf.translate_next(self.project, self.book, "it", provider=SilentProvider(self.bf), run_all=True)
        self.assertEqual((current["state"], current["calls"]), ("current", 0))
        self.assertNotIn("reads_due", current)


class TheSequenceChecksLastEditsAreReadTests(PassageFixture):
    def test_an_edit_of_the_last_round_is_read_on_its_paragraphs_and_the_last_re_read_s_edit_stays_open(self):
        provider = SeqProvider({}, {
            "1-reader-a": [answer(finding("Q-01", "at dawn", "at first light"))],
            "2": [answer(finding("Q-02", "She read the letter twice.", "She read the letter two times."))],
            "3": [answer(finding("Q-03", TIDE, "and the tide had already turned."))],
            "reread-1": [answer(finding("Q-04", "with its ropes slack,", "with slack ropes,"))],
            "reread-2": [answer(finding("Q-05", "with slack ropes,", "with its slack ropes,"))],
        })
        result = self.bf.sequence_check_chapter(self.project, self.book, "CH-0001", provider=provider)

        capsules = {row["task"].split("-CH-0001-")[1]: row["capsule"] for row in provider.envelopes if "reread" in row["task"]}
        first, second = capsules["reread-1"], capsules["reread-2"]
        self.assertTrue(first["passage"].startswith("Paragraphs 3 to 4 of 4:"), first["passage"])
        self.assertEqual(paragraphs(first["prose"]), [P3_EDIT, P4_EDIT])
        self.assertTrue(second["passage"].startswith("Paragraphs 3 to 4 of 4:"), second["passage"])
        text = self.source()
        self.assertIn(P2_EDIT, text)
        self.assertIn(P4_LATE, text)
        self.assertEqual(result["rounds"], 5)
        (row,) = result["open"]
        self.assertEqual(row["id"], "Q-05")
        self.assertIn("no read is left", row["why"])


if __name__ == "__main__":
    import unittest

    unittest.main()
