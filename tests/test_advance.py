import importlib.util
import json
import tempfile
import unittest
from pathlib import Path


MODULE_PATH = Path(__file__).parents[1] / "scripts" / "book_forge.py"
MODEL = "openrouter/deepseek/deepseek-v4.1-flash-1017"


def load_module():
    spec = importlib.util.spec_from_file_location("book_forge_advance", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ROLE_VARIANTS = {name: spec[1] for name, spec in load_module().ROLE_SPECS.items()}
def _prose(words=700):
    """A stub chapter that meets the contract's word count."""
    body = " ".join(f"Mara counted the stone at step {index} and the warden said nothing." for index in range(words // 12 + 2))
    return f'# The Ninth Tide\n\nMara set the lamp on the stone. "Open it," she said.\n\n{body}\n\nThe warden did not move.\n'


def _prose_it(words=700):
    """The same chapter in Italian: same numbers in the same order, one heading in
    sentence case, and no ten-word run of the source left standing."""
    body = " ".join(f"Mara contò la pietra al gradino {index} e il guardiano non disse nulla." for index in range(words // 12 + 2))
    return f'# La nona marea\n\nMara posò la lampada sulla pietra. «Aprilo», disse.\n\n{body}\n\nIl guardiano non si mosse.\n'


PROSE = _prose()
PROSE_IT = _prose_it()


class ScriptedProvider:
    """A provider that answers every role, and can be told to fail a role N times."""

    def __init__(self, bf, chapters=2, fail=None):
        self.bf = bf
        self.chapters = chapters
        self.fail = dict(fail or {})
        self.calls = []
        self.payload = None

    def _envelope(self, value, role, finish="stop"):
        # Echo the model and variant the envelope asked for. A role the project
        # pins elsewhere — the translation critic is pinned on a pilot project — makes a
        # hard-coded model come back as a receipt that does not match the pin.
        payload = self.payload or {}
        return {
            "text": json.dumps(value),
            "provider": "openrouter",
            "model": payload.get("model", MODEL),
            "variant": payload.get("variant", ROLE_VARIANTS.get(role, "high")),
            "session_id": f"ses-{len(self.calls)}", "tokens": {"input": 100, "output": 200},
            "cost": 0.001, "latency_ms": 5, "finish": finish,
        }

    def _designer(self, task):
        chunk = task.get("chunk") or {}
        spine = {
            "premise": "A diver must decide whether memory can be owned.",
            "entry_state": {"CHR-0001": "isolated"},
            "arc": ["refusal", "cost", "choice"],
            "exit_boundary": {"CHR-0001": "committed"},
        }
        if chunk.get("category") == "chapters":
            first, last = int(chunk["first_order"]), int(chunk["last_order"])
            return {"chapters": [{
                "id": f"CH-{index:04d}", "order": index, "title": "The Ninth Tide", "pov": "CHR-0001",
                "beats": ["Mara wants the log and the warden will not open it"],
                "want": "Mara wants the log.", "obstacle": "The warden will not open it.", "turn": {"kind": "decision", "text": "She opens it herself."},
                "plants": [], "reveals": [], "target_words": 700,
                "imports": ["UNI-0001#kernel"], "obligations": [], "pivotal": None,
            } for index in range(first, last + 1)]}
        return {**spine, "chapter_outline": [
            {"id": f"CH-{i:04d}", "order": i, "title": "The Ninth Tide", "pov": "CHR-0001", "summary": "She goes down."}
            for i in range(1, self.chapters + 1)]}

    def __call__(self, role, envelope, attempt_dir):
        self.calls.append(role)
        self.payload = envelope.get("payload") or {}
        remaining = self.fail.get(role, 0)
        if remaining:
            self.fail[role] = remaining - 1
            return self._envelope({}, role, finish="length")
        task = envelope["payload"]["task"]
        if role.startswith("advisor-") or role == "chorus-synthesizer":
            return self._envelope({"findings": [], "suggestions": []}, role)
        if role == "designer":
            return self._envelope(self._designer(task), role)
        if role == "canon-auditor":
            return self._envelope({"findings": []}, role)
        if role == "writer":
            return self._envelope({"prose_markdown": PROSE, "beat_map": [{"beat": "Mara wants the log and the warden will not open it", "evidence": "Open it, she said."}], "consequences": []}, role)
        if role in {"cold-reader"}:
            return self._envelope({
                "findings": [],
                "events": ["Mara asks the warden to open the log."],
                "undefined_terms": [],
                "stakes": "Mara can lose the log.",
            }, role)
        if role == "technical-editor":
            return self._envelope({"findings": [], "consequences": []}, role)
        if role == "sequence-checker":
            return self._envelope({"findings": []}, role)
        if role == "reviser":
            return self._envelope({"prose_markdown": PROSE, "beat_map": [{"beat": "Mara wants the log and the warden will not open it", "evidence": "Open it, she said."}], "consequences": [], "dispositions": [], "reader_state": "Mara asked."}, role)
        if role == "translator":
            return self._envelope({"translated_markdown": PROSE_IT, "glossary_updates": [], "boundary": "Mara ha chiesto."}, role)
        if role == "translation-critic":
            return self._envelope({"findings": [], "verdict": "faithful"}, role)
        if role == "locale-reviser":
            # Unchanged: the reviser saying the chapter already reads as its language.
            return {
                "text": json.dumps({"revised_markdown": envelope["payload"]["task"]["chapter_markdown"], "changed": []}),
                "provider": "openrouter", "model": envelope["payload"]["model"],
                "variant": envelope["payload"]["variant"], "session_id": "ses-rev",
                "tokens": {"input": envelope["estimated_input_tokens"], "output": 100},
                "cost": 0.0, "latency_ms": 10, "finish": "stop",
            }
        if role == "locale-reader":
            return self._envelope({"summary": "Mara asks the warden to open it.", "followed": True, "stumbles": []}, role)
        raise AssertionError(role)


# One word per version of a chapter, in each language: no digit, so the translation
# checks that compare numbers read both versions alike.
TAGS = {"amber": "ambra", "cobalt": "cobalto"}


class TaggedProvider(ScriptedProvider):
    """ScriptedProvider whose closes and translations carry a tag.

    A chapter written twice, once under each tag, differs in its prose, its facts,
    its reader state, its translation and its boundary, so a test can tell which
    version a file holds. The tag is a paragraph of its own in both languages, and
    the paragraphs still pair."""

    def __init__(self, bf, tag, **kwargs):
        super().__init__(bf, **kwargs)
        self.tag = tag

    def __call__(self, role, envelope, attempt_dir, *args, **kwargs):
        result = super().__call__(role, envelope, attempt_dir, *args, **kwargs)
        if role == "reviser":
            value = json.loads(result["text"])
            value["prose_markdown"] = value["prose_markdown"].rstrip() + f"\n\nThe {self.tag} lamp stayed lit.\n"
            value["reader_state"] = f"Mara holds the {self.tag} lamp."
            value["consequences"] = [{"fact": f"Mara keeps the {self.tag} log.", "entities": [], "scope": "book"}]
            result["text"] = json.dumps(value)
        if role == "translator":
            value = json.loads(result["text"])
            value["translated_markdown"] = value["translated_markdown"].rstrip() + f"\n\nLa lampada {TAGS[self.tag]} restò accesa.\n"
            value["boundary"] = f"Mara tiene la lampada {TAGS[self.tag]}."
            result["text"] = json.dumps(value)
        return result


class AdvanceFixture(unittest.TestCase):
    def setUp(self):
        self.bf = load_module()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name) / "world"
        self.bf.init_project(self.project, "World", chorus_models=[])
        config = json.loads((self.project / "book-forge.yaml").read_text())
        config["chorus"] = {"enabled": False, "models": [], "synthesizer": self.bf.CHORUS_SYNTHESIZER, "style_review": {"enabled": False}}
        (self.project / "book-forge.yaml").write_text(json.dumps(config, indent=2, sort_keys=True) + "\n")
        self.book = self.bf.add_book(self.project, "A")["id"]
        (self.project / f"books/{self.book}/book-brief.json").write_text(
            json.dumps({"schema": 1, "premise": "A diver must decide.", "characters": ["Mara"], "plot": ["dive"], "tone": "quiet"})
        )

    def plan(self):
        return self.bf._load_plan(self.project)

    def task(self, task_id):
        return next(row for row in self.plan()["tasks"] if row["id"] == task_id)


class AdvanceEndToEndTests(AdvanceFixture):
    def test_a_book_goes_from_an_empty_design_to_closed_chapters_in_one_command(self):
        result = self.bf.advance_book(self.project, self.book, until="chapters", provider=ScriptedProvider(self.bf))
        self.assertEqual(result["stages"], ["design", "chapters"])
        chapters = sorted((self.project / f"books/{self.book}/manuscript/chapters").glob("CH-*.md"))
        self.assertEqual(len(chapters), 2)
        self.assertIn("Mara set the lamp", chapters[0].read_text())

    def test_it_skips_the_design_when_the_book_already_has_one(self):
        provider = ScriptedProvider(self.bf)
        self.bf.advance_book(self.project, self.book, until="design", provider=provider)
        again = ScriptedProvider(self.bf)
        result = self.bf.advance_book(self.project, self.book, until="design", provider=again)
        self.assertEqual(result["stages"], [])
        self.assertEqual(again.calls, [])

    def test_a_truncated_answer_costs_a_retry_and_not_a_human(self):
        provider = ScriptedProvider(self.bf, fail={"writer": 1})
        result = self.bf.advance_book(self.project, self.book, until="chapters", provider=provider)
        self.assertEqual(result["stages"], ["design", "chapters"])
        self.assertEqual(len(list((self.project / f"books/{self.book}/manuscript/chapters").glob("CH-*.md"))), 2)

    def test_an_unknown_stage_is_refused(self):
        with self.assertRaises(self.bf.BookForgeError):
            self.bf.advance_book(self.project, self.book, until="publish", provider=ScriptedProvider(self.bf))


class ChapterResetTests(AdvanceFixture):
    """Redoing one chapter has to cost one chapter. The whole-book reset would have
    thrown away every other chapter and every translation of them; deleting the file
    by hand leaves the plan reporting DRAFT as succeeded, so the writer is never
    re-run and the restart silently does nothing."""

    def setUp(self):
        super().setUp()
        self.bf.advance_book(self.project, self.book, until="chapters", provider=ScriptedProvider(self.bf))
        self.bf.add_translation(self.project, self.book, "it")
        style = self.project / f"books/{self.book}/translations/it/style.md"
        style.write_text(
            "---\nid: LOC\n---\n\n# Locale Style\n\n<!-- bf:block style -->\n"
            "Formal address throughout; guillemets for dialogue; past tense preserved.\n",
            encoding="utf-8",
        )
        self.bf.advance_book(self.project, self.book, until="translate", locales=["it"], provider=ScriptedProvider(self.bf))

    def test_the_reset_chapter_is_rewritten_by_the_next_run_and_its_translation_follows(self):
        book = self.project / f"books/{self.book}"
        kept = (book / "manuscript/chapters/CH-0002.md").read_bytes()
        kept_translation = (book / "translations/it/chapters/CH-0002.md").read_bytes()

        self.bf.reset_book(self.project, self.book, confirm=True, chapter="CH-0001")
        self.assertFalse((book / "manuscript/chapters/CH-0001.md").exists())

        provider = ScriptedProvider(self.bf)
        self.bf.advance_book(self.project, self.book, until="translate", locales=["it"], provider=provider)

        self.assertTrue((book / "manuscript/chapters/CH-0001.md").is_file())
        self.assertTrue((book / "translations/it/chapters/CH-0001.md").is_file())
        self.assertEqual((book / "manuscript/chapters/CH-0002.md").read_bytes(), kept)
        self.assertEqual((book / "translations/it/chapters/CH-0002.md").read_bytes(), kept_translation)
        self.assertEqual(provider.calls.count("writer"), 1)
        self.assertEqual(provider.calls.count("translator"), 1)
        self.assertNotIn("designer", provider.calls)

    def test_the_book_state_records_the_rewritten_chapter_in_its_place(self):
        self.bf.reset_book(self.project, self.book, confirm=True, chapter="CH-0001")
        state = self.bf._read_json(self.project / f"books/{self.book}/state.yaml")
        self.assertEqual(state["closed_chapters"], ["CH-0002"])
        self.bf.advance_book(self.project, self.book, until="translate", locales=["it"], provider=ScriptedProvider(self.bf))
        state = self.bf._read_json(self.project / f"books/{self.book}/state.yaml")
        self.assertEqual(sorted(state["closed_chapters"]), ["CH-0001", "CH-0002"])
        locale_state = self.bf._read_json(self.project / f"books/{self.book}/translations/it/state.yaml")
        self.assertEqual(sorted(locale_state["completed_chapters"]), ["CH-0001", "CH-0002"])


class StageRetryTests(AdvanceFixture):
    """A failure inside a stage used to reach the caller as the engine's own message
    with the run left blocked and nothing said about what to do next."""

    def test_a_stage_that_fails_once_and_then_succeeds_is_never_surfaced(self):
        provider = ScriptedProvider(self.bf, fail={"designer": 3})
        result = self.bf.advance_book(self.project, self.book, until="design", provider=provider)
        self.assertEqual(result["stages"], ["design"])
        self.assertTrue((self.project / f"books/{self.book}/chapters/CH-0001.json").is_file())

    def test_a_stage_that_keeps_failing_halts_naming_the_failure(self):
        provider = ScriptedProvider(self.bf, fail={"designer": 999})
        with self.assertRaises(self.bf.AdvanceHalted) as caught:
            self.bf.advance_book(self.project, self.book, until="design", provider=provider)
        message = str(caught.exception)
        self.assertIn("design", message)
        self.assertTrue("DESIGN" in message or "failed" in message)

    def test_a_clean_failure_is_asked_again_rather_than_being_fatal(self):
        """Recovery used to be the licence to retry, so a failure that settled
        cleanly — the better-behaved case — gave up on the first ask. The technical
        editor spent its ceiling on CH-0005 and stopped a book, on a role that
        answers 15 times in 18 and once answered the identical envelope that had
        just come back empty."""
        calls = {"n": 0}
        real = self.bf.recover_before_dispatch

        def nothing_to_recover(root, **kwargs):
            state = dict(real(root, **kwargs))
            state["recovered"] = False
            calls["n"] += 1
            return state

        self.bf.recover_before_dispatch = nothing_to_recover
        self.addCleanup(setattr, self.bf, "recover_before_dispatch", real)
        provider = ScriptedProvider(self.bf, fail={"designer": 3})
        result = self.bf.advance_book(self.project, self.book, until="design", provider=provider)
        self.assertEqual(result["stages"], ["design"])
        self.assertGreaterEqual(calls["n"], 1, "the stage went through recovery and retried anyway")

    def test_a_clean_failure_still_ends_at_the_cap(self):
        real = self.bf.recover_before_dispatch

        def nothing_to_recover(root, **kwargs):
            state = dict(real(root, **kwargs))
            state["recovered"] = False
            return state

        self.bf.recover_before_dispatch = nothing_to_recover
        self.addCleanup(setattr, self.bf, "recover_before_dispatch", real)
        with self.assertRaises(self.bf.AdvanceHalted) as caught:
            self.bf.advance_book(
                self.project, self.book, until="design",
                provider=ScriptedProvider(self.bf, fail={"designer": 999}),
            )
        self.assertIn("times in a row", str(caught.exception))
        self.assertIn("raw output", str(caught.exception), "a halt still says what to do next")

    def test_a_halt_always_says_what_to_do_next(self):
        self.bf.add_task(self.project, "DRAFT-Q", "writer", deps=[], priority=50, outputs=[])
        plan = self.plan()
        next(row for row in plan["tasks"] if row["id"] == "DRAFT-Q")["state"] = "outcome_unknown"
        self.bf._save_plan(self.project, plan)
        with self.assertRaises(self.bf.AdvanceHalted) as caught:
            self.bf.advance_book(self.project, self.book, until="design", provider=ScriptedProvider(self.bf))
        self.assertIn("resolve-unknown", str(caught.exception))


class RecoveryTests(AdvanceFixture):
    def test_a_task_blocked_by_a_length_failure_returns_to_pending(self):
        self.bf.add_task(self.project, "DRAFT-X", "writer", deps=[], priority=50, outputs=[])
        plan = self.plan()
        task = next(row for row in plan["tasks"] if row["id"] == "DRAFT-X")
        task["state"] = "blocked"
        plan["attempts"].append({"id": "ATT-9001", "task": "DRAFT-X", "role": "writer", "state": "failed_length", "failure": "finish_reason==length after retries", "provider_accepted": False})
        self.bf._save_plan(self.project, plan)

        state = self.bf.recover_before_dispatch(self.project)

        self.assertEqual(state["recovered"], ["DRAFT-X"])
        self.assertEqual(self.task("DRAFT-X")["state"], "pending")
        self.assertEqual(self.task("DRAFT-X")["auto_retries"], 1)

    def test_recovery_gives_up_after_three_tries_and_names_the_task(self):
        self.bf.add_task(self.project, "DRAFT-Y", "writer", deps=[], priority=50, outputs=[])
        plan = self.plan()
        task = next(row for row in plan["tasks"] if row["id"] == "DRAFT-Y")
        task["state"] = "blocked"
        task["auto_retries"] = self.bf.MAX_AUTO_RETRIES
        plan["attempts"].append({"id": "ATT-9002", "task": "DRAFT-Y", "role": "writer", "state": "failed_length", "failure": "truncated again", "provider_accepted": False})
        self.bf._save_plan(self.project, plan)

        state = self.bf.recover_before_dispatch(self.project)

        self.assertEqual(state["recovered"], [])
        self.assertEqual(state["exhausted"][0]["task"], "DRAFT-Y")
        self.assertEqual(self.task("DRAFT-Y")["state"], "blocked")

    def test_an_unknown_outcome_is_never_recovered_because_a_retry_may_pay_twice(self):
        self.bf.add_task(self.project, "DRAFT-Z", "writer", deps=[], priority=50, outputs=[])
        plan = self.plan()
        task = next(row for row in plan["tasks"] if row["id"] == "DRAFT-Z")
        task["state"] = "blocked"
        plan["attempts"].append({"id": "ATT-9003", "task": "DRAFT-Z", "role": "writer", "state": "outcome_unknown", "failure": "provider accepted, result unknown", "provider_accepted": True})
        self.bf._save_plan(self.project, plan)

        state = self.bf.recover_before_dispatch(self.project)

        self.assertEqual(state["recovered"], [])
        self.assertIn("DRAFT-Z", state["needs_a_person"])
        self.assertEqual(self.task("DRAFT-Z")["state"], "blocked")

    def test_a_claim_the_provider_accepted_and_never_finished_becomes_a_decision(self):
        self.bf.add_task(self.project, "DRAFT-A", "writer", deps=[], priority=50, outputs=[])
        plan = self.plan()
        next(row for row in plan["tasks"] if row["id"] == "DRAFT-A")["state"] = "running"
        plan["attempts"].append({
            "id": "ATT-9101", "task": "DRAFT-A", "role": "writer", "state": "running",
            "provider_accepted": True, "lease_expires_at": 1.0, "run": "RUN-0001",
        })
        self.bf._save_plan(self.project, plan)

        state = self.bf.recover_before_dispatch(self.project)

        self.assertIn("DRAFT-A", state["needs_a_person"])
        self.assertEqual(self.task("DRAFT-A")["state"], "outcome_unknown")

    def test_a_claim_the_provider_never_accepted_just_goes_back_to_pending(self):
        self.bf.add_task(self.project, "DRAFT-B", "writer", deps=[], priority=50, outputs=[])
        plan = self.plan()
        next(row for row in plan["tasks"] if row["id"] == "DRAFT-B")["state"] = "running"
        plan["attempts"].append({
            "id": "ATT-9102", "task": "DRAFT-B", "role": "writer", "state": "running",
            "provider_accepted": False, "lease_expires_at": 1.0, "run": "RUN-0001",
        })
        self.bf._save_plan(self.project, plan)

        state = self.bf.recover_before_dispatch(self.project)

        self.assertIn("DRAFT-B", state["recovered"])
        self.assertEqual(state["needs_a_person"], [])
        self.assertEqual(self.task("DRAFT-B")["state"], "pending")

    def test_the_driver_halts_on_a_stale_accepted_claim_and_names_the_resolution(self):
        self.bf.add_task(self.project, "DRAFT-C", "writer", deps=[], priority=50, outputs=[])
        plan = self.plan()
        next(row for row in plan["tasks"] if row["id"] == "DRAFT-C")["state"] = "running"
        plan["attempts"].append({
            "id": "ATT-9103", "task": "DRAFT-C", "role": "writer", "state": "running",
            "provider_accepted": True, "lease_expires_at": 1.0, "run": "RUN-0001",
        })
        self.bf._save_plan(self.project, plan)

        with self.assertRaises(self.bf.AdvanceHalted) as caught:
            self.bf.advance_book(self.project, self.book, until="chapters", provider=ScriptedProvider(self.bf))

        self.assertIn("DRAFT-C", str(caught.exception))
        self.assertIn("resolve-unknown", str(caught.exception))

    def test_the_driver_halts_and_says_who_must_decide(self):
        self.bf.add_task(self.project, "DRAFT-W", "writer", deps=[], priority=50, outputs=[])
        plan = self.plan()
        next(row for row in plan["tasks"] if row["id"] == "DRAFT-W")["state"] = "outcome_unknown"
        self.bf._save_plan(self.project, plan)
        with self.assertRaises(self.bf.AdvanceHalted) as caught:
            self.bf.advance_book(self.project, self.book, until="chapters", provider=ScriptedProvider(self.bf))
        self.assertIn("DRAFT-W", str(caught.exception))
        self.assertIn("resolve-unknown", str(caught.exception))


class BudgetTests(AdvanceFixture):
    def test_an_envelope_over_the_advisory_budget_proceeds(self):
        config_path = self.project / "book-forge.yaml"
        config = json.loads(config_path.read_text())
        config["context"] = {"writer_max_input_tokens": 200}
        config_path.write_text(json.dumps(config, indent=2, sort_keys=True) + "\n")
        envelope = self.bf.build_envelope(
            self.project, role="writer",
            task_capsule={"id": "CH-0001", "book": self.book, "beats": ["b" * 4000], "target_words": 900},
            imports=[], state={}, tools=[], max_output_tokens=1000,
        )
        self.assertGreater(envelope["estimated_input_tokens"], 200)

    def test_enforce_budgets_restores_the_wall(self):
        config_path = self.project / "book-forge.yaml"
        config = json.loads(config_path.read_text())
        config["context"] = {"writer_max_input_tokens": 200, "enforce_budgets": True}
        config_path.write_text(json.dumps(config, indent=2, sort_keys=True) + "\n")
        with self.assertRaises(self.bf.ContextOverflowError):
            self.bf.build_envelope(
                self.project, role="writer",
                task_capsule={"id": "CH-0001", "book": self.book, "beats": ["b" * 4000], "target_words": 900},
                imports=[], state={}, tools=[], max_output_tokens=1000,
            )

    def test_the_wall_is_what_the_model_can_accept(self):
        window = self.bf._model_input_window("writer", 1000)
        self.assertGreater(window, 100000)
        with self.assertRaises(self.bf.ContextOverflowError):
            self.bf.build_envelope(
                self.project, role="writer",
                task_capsule={"id": "CH-0001", "book": self.book, "beats": ["b" * (window * 4)], "target_words": 900},
                imports=[], state={}, tools=[], max_output_tokens=1000,
            )


if __name__ == "__main__":
    unittest.main()


class BlockedAuditStageTests(unittest.TestCase):
    """A design whose audit ran and blocked was reported finished, so the stage that
    owns the repair was never dispatched: `stages none` beside five blocking
    findings the same receipt had just listed."""

    def setUp(self):
        self.bf = load_module()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name) / "world"
        self.bf.init_project(self.project, "World", chorus_models=[])
        self.book = self.bf.add_book(self.project, "A")["id"]
        book_root = self.project / "books" / self.book
        (book_root / "chapters").mkdir(parents=True, exist_ok=True)
        (book_root / "outline.yaml").write_text(json.dumps({"schema": 1, "chapters": [{"id": "CH-0001", "order": 1}]}))
        (book_root / "chapters" / "CH-0001.json").write_text(json.dumps({"id": "CH-0001", "order": 1}))
        for task_id, role in ((f"DESIGN-{self.book}", "designer"), (f"AUDIT-{self.book}", "canon-auditor")):
            self.bf.add_task(self.project, task_id, role, deps=[], priority=50, outputs=[])
            plan = self.bf._load_plan(self.project)
            next(row for row in plan["tasks"] if row["id"] == task_id)["state"] = "succeeded"
            self.bf._save_plan(self.project, plan)
        self.audit = book_root / "design-audit.json"

    def test_a_blocking_verdict_keeps_the_design_stage_due(self):
        self.audit.write_text(json.dumps({"schema": 1, "state": "blocked", "findings": [{"id": "F-001"}]}))
        self.assertTrue(self.bf._advance_needs_design(self.project, self.book))

    def test_a_clean_verdict_lets_the_stage_go(self):
        self.audit.write_text(json.dumps({"schema": 1, "state": "design_clean", "findings": [],
                                          "question": self.bf._auditor_question_hash(),
                                          "brief": self.bf._book_inputs_hash(self.project, self.book)}))
        self.assertFalse(self.bf._advance_needs_design(self.project, self.book))

    def test_a_clean_verdict_reached_without_the_brief_keeps_the_stage_due(self):
        """M140. The audit that cleared it never read the brief or the author's corrections."""
        self.audit.write_text(json.dumps({"schema": 1, "state": "design_clean", "findings": [],
                                          "question": self.bf._auditor_question_hash()}))
        self.assertTrue(self.bf._advance_needs_design(self.project, self.book))

    def test_a_clean_verdict_from_an_earlier_auditor_keeps_the_stage_due(self):
        """M116. A book audited clean before the audit read the timeline reported
        `stages none · ready to write`, and the drafting gate would have let it draft."""
        self.audit.write_text(json.dumps({"schema": 1, "state": "design_clean", "findings": [],
                                          "question": "an-earlier-auditor"}))
        self.assertTrue(self.bf._advance_needs_design(self.project, self.book))

    def test_a_clean_verdict_that_names_no_auditor_keeps_the_stage_due(self):
        self.audit.write_text(json.dumps({"schema": 1, "state": "design_clean", "findings": []}))
        self.assertTrue(self.bf._advance_needs_design(self.project, self.book))

    def test_a_missing_verdict_keeps_the_stage_due(self):
        self.assertTrue(self.bf._advance_needs_design(self.project, self.book))


class ALeaseOutlivesTheCallItProtectsTests(unittest.TestCase):
    """`Only a running attempt can be marked accepted` appeared three times in one
    night. The lease was 300 seconds and the call timeout 900, so a call could run
    three times longer than the claim protecting it. Measured over 294 calls: the
    translation critic exceeded the lease on 46 of 51, the reviser on 14 of 52, the
    writer on 9 of 18."""

    def setUp(self):
        self.bf = load_module()

    def test_a_call_that_runs_to_its_own_limit_never_outlives_its_claim(self):
        self.assertGreater(
            self.bf.LEASE_SECONDS, self.bf.OPENCODE_CALL_TIMEOUT,
            "a lease shorter than the timeout declares healthy work abandoned by arithmetic",
        )

    def test_the_lease_is_derived_and_not_typed_beside_the_timeout(self):
        """Two independent numbers drift apart; this pair did, by a factor of three."""
        self.assertAlmostEqual(
            self.bf.LEASE_SECONDS / self.bf.OPENCODE_CALL_TIMEOUT, 4 / 3, places=6
        )
