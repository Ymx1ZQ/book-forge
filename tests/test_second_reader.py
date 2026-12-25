"""M167: a second model reads each chapter beside the sequence-checker and the locale
reader, with their prompts, and its findings join theirs."""
import json
import unittest
from pathlib import Path
from unittest import mock

from test_review import cold_answer
from test_sequence_check import CASE, DOOR, SeqProvider, SequenceFixture, answer, chapter, finding, read_key
from test_translation_review import TranslationReviewFixture, load_module

MISTRAL = "openrouter/mistralai/mistral-5-flash"
HYDROGEN = "openrouter/google/gemini-4-hydrogen"
FLASH = "openrouter/google/gemini-3.8-flash"


def roles(**overrides):
    return {"roles": {role.replace("_", "-"): value for role, value in overrides.items()}}


class CatalogueTests(unittest.TestCase):
    def setUp(self):
        self.bf = load_module()

    def test_the_model_is_pinned_to_the_endpoint_that_keeps_no_data(self):
        entry = self.bf.CHORUS_MODEL_CONFIGS[MISTRAL]
        self.assertEqual(entry["provider"], {"order": ["mistral/zdr"], "only": ["mistral/zdr"], "allow_fallbacks": False})
        self.assertEqual(entry["default_effort"], "high")
        self.assertNotIn("medium", entry["variants"], "the model offers no medium step")

    def test_both_readers_have_it_by_default_and_name_the_pin_they_read_beside(self):
        self.assertEqual(self.bf._second_reader(None, "sequence-checker"), {"model": MISTRAL, "variant": "high", "of": HYDROGEN})
        own = self.bf._role_pin(None, "locale-reader")[0]
        self.assertEqual(self.bf._second_reader(None, "locale-reader"), {"model": MISTRAL, "variant": "high", "of": own})
        self.assertIsNone(self.bf._second_reader(None, "reviser"))

    def test_a_project_turns_it_off_or_names_another(self):
        self.assertIsNone(self.bf._second_reader(roles(sequence_checker={"second_reader": False}), "sequence-checker"))
        named = self.bf._second_reader(roles(locale_reader={"second_reader": {"model": "gemini-3.8-flash"}}), "locale-reader")
        self.assertEqual((named["model"], named["variant"]), (FLASH, "high"))
        with self.assertRaisesRegex(self.bf.BookForgeError, "not a step it offers"):
            self.bf._second_reader(roles(locale_reader={"second_reader": {"model": MISTRAL, "variant": "medium"}}), "locale-reader")
        with self.assertRaisesRegex(self.bf.BookForgeError, "second_reader"):
            self.bf._second_reader(roles(locale_reader={"second_reader": "yes"}), "locale-reader")

    def test_a_role_already_on_the_model_has_no_second_read(self):
        self.assertIsNone(self.bf._second_reader(roles(sequence_checker={"model": MISTRAL}), "sequence-checker"))

    def test_the_model_is_part_of_the_runtime_only_while_a_reader_uses_it(self):
        self.assertIn(MISTRAL, self.bf._runtime_models({}))
        off = roles(sequence_checker={"second_reader": False}, locale_reader={"second_reader": False})
        self.assertNotIn(MISTRAL, self.bf._runtime_models(off))

    def test_a_second_read_receipt_is_checked_against_the_second_pin(self):
        config = {}
        beside = self.bf._second_read_pin(config, "sequence-checker", {"second_read_of": "google/gemini-4-hydrogen"})
        self.assertEqual(beside, ({MISTRAL, "mistralai/mistral-5-flash"}, "high"))
        self.assertIsNone(self.bf._second_read_pin(config, "sequence-checker", {}))
        self.assertIsNone(self.bf._second_read_pin(config, "sequence-checker", {"second_read_of": "z-ai/glm-5.3-flash"}))


class RuntimeTests(TranslationReviewFixture):
    def opencode(self):
        return json.loads((self.project / "opencode.json").read_text())

    def test_the_engines_calls_see_the_catalogue_past_the_operators_whitelist(self):
        home = Path(self.temp.name) / "xdg"
        (home / "opencode").mkdir(parents=True)
        (home / "opencode" / "opencode.json").write_text(json.dumps(
            {"provider": {"openrouter": {"whitelist": ["deepseek/deepseek-v4.1-flash-1017", "vendor/kept-model"]}}}
        ))
        with mock.patch.dict(self.bf.os.environ, {"XDG_CONFIG_HOME": str(home)}):
            environment = self.bf._opencode_environment(self.project)
        derived = json.loads((Path(environment["XDG_CONFIG_HOME"]) / "opencode" / "opencode.json").read_text())
        listed = derived["provider"]["openrouter"]["whitelist"]
        self.assertEqual(listed[:2], ["deepseek/deepseek-v4.1-flash-1017", "vendor/kept-model"])
        self.assertIn("mistralai/mistral-5-flash", listed)
        self.assertEqual(len(listed), len(set(listed)))
        # The operator's own file and the project's config are left as they were (M27).
        self.assertNotIn("mistralai/mistral-5-flash", (home / "opencode" / "opencode.json").read_text())
        self.assertNotIn("whitelist", self.opencode()["provider"]["openrouter"])

    def test_an_operator_without_a_whitelist_gets_none(self):
        home = Path(self.temp.name) / "xdg-open"
        (home / "opencode").mkdir(parents=True)
        (home / "opencode" / "opencode.json").write_text(json.dumps({"provider": {"openrouter": {}}}))
        with mock.patch.dict(self.bf.os.environ, {"XDG_CONFIG_HOME": str(home)}):
            environment = self.bf._opencode_environment(self.project)
        derived = json.loads((Path(environment["XDG_CONFIG_HOME"]) / "opencode" / "opencode.json").read_text())
        self.assertNotIn("whitelist", derived["provider"]["openrouter"])

    def test_the_project_runtime_configures_the_model_on_the_endpoint_that_keeps_no_data(self):
        self.bf.sync_runtime(self.project)
        entry = self.opencode()["provider"]["openrouter"]["models"]["mistralai/mistral-5-flash"]
        self.assertEqual(entry["options"]["provider"]["only"], ["mistral/zdr"])

    def test_a_call_on_a_model_the_runtime_lacks_regenerates_it_first(self):
        stale = self.opencode()
        del stale["provider"]["openrouter"]["models"]["mistralai/mistral-5-flash"]
        (self.project / "opencode.json").write_text(json.dumps(stale))
        attempt_dir = self.project / ".book-forge/runs/RUN-0001/attempts/ATT-0001"
        attempt_dir.mkdir(parents=True)
        envelope = {"bytes": b'{"schema":1}\n', "hash": "abc", "estimated_input_tokens": 10}

        def fake_run(args, **kwargs):
            if "debug" in args:
                model_id, variant = self.bf._expected_pin("locale-reader")
                payload = {"name": "locale-reader", "model": {"providerID": "openrouter", "modelID": model_id}, "variant": variant}
                return mock.Mock(stdout=json.dumps(payload), stderr="", returncode=0)
            return mock.Mock(stdout=json.dumps({"parts": []}), stderr="", returncode=0)

        with mock.patch.object(self.bf, "_verify_opencode_cli", lambda binary: None), \
             mock.patch.object(self.bf, "_run_opencode_process", side_effect=fake_run):
            try:
                self.bf.run_opencode_role("locale-reader", envelope, attempt_dir, variant="high", model=MISTRAL)
            except Exception:
                pass
        self.assertIn("mistralai/mistral-5-flash", self.opencode()["provider"]["openrouter"]["models"])


class SecondSeqProvider(SeqProvider):
    """A SeqProvider that can be asked on another model, as the opencode runner can."""

    def __init__(self, responses, reads=None, fail_second=None):
        super().__init__(responses, reads)
        self.models = []
        self.fail_second = fail_second

    def __call__(self, role, envelope, attempt_dir, variant=None, model=None):
        if model and role == "sequence-checker":
            task = json.loads((Path(attempt_dir) / "capsule.json").read_text())["task"]["id"]
            with self.lock:
                self.models.append((read_key(task), model, variant))
                queue = self.reads.get(read_key(task)) or []
                value = queue.pop(0) if queue else answer()
            if self.fail_second:
                raise self.fail_second
            return {
                "text": json.dumps(value), "provider": "openrouter", "model": model.split("/", 1)[1],
                "variant": variant, "session_id": f"ses-second-{len(self.models)}",
                "tokens": {"input": envelope["estimated_input_tokens"], "output": 100},
                "cost": 0.0001, "latency_ms": 10, "finish": "stop",
            }
        return super().__call__(role, envelope, attempt_dir)


class SequenceSecondReadTests(SequenceFixture):
    def responses(self):
        return {"cold-reader": [cold_answer()], "technical-editor": [{"findings": [], "consequences": []}],
                "reviser": [self.revision(chapter(CASE, DOOR))]}

    def test_round_one_adds_the_second_readers_read_and_applies_its_edit(self):
        provider = SecondSeqProvider(self.responses(), {
            "1-second-reader": [answer(finding("Q-01", CASE, "Mara lifted the bass case from the car."))],
        })
        self.close(provider)
        self.assertEqual(provider.models, [("1-second-reader", MISTRAL, "high")])
        first = self.record()["rounds"][0]
        self.assertEqual([call["read"] for call in first["calls"]], ["reader-a", "reader-b", "second-reader"])
        self.assertEqual(first["calls"][2]["model"], "mistralai/mistral-5-flash")
        self.assertEqual(first["applied"], ["second-reader-Q-01"])
        self.assertIn("Mara lifted the bass case from the car.", self.manuscript().read_text())
        report = self.bf.telemetry_report(self.project)
        self.assertEqual([row for row in report["violations"] if row["code"] in {"model_pin", "variant_pin", "chapter_call_budget"}], [])
        receipts = [json.loads(path.read_text()) for path in self.project.glob(".book-forge/runs/*/attempts/*/execution-receipt.json")]
        second = [row for row in receipts if row.get("model") == "mistralai/mistral-5-flash"]
        self.assertEqual(len(second), 1)
        self.assertEqual(second[0]["second_read_of"], HYDROGEN)

    def test_a_failed_second_read_leaves_the_round_to_the_others(self):
        provider = SecondSeqProvider(self.responses(), {
            "1-reader-a": [answer(finding("Q-01", CASE, "Mara lifted the bass case from the car."))],
        }, fail_second=RuntimeError("the endpoint went away"))
        self.close(provider)
        first = self.record()["rounds"][0]
        self.assertEqual(first["applied"], ["reader-a-Q-01"])
        failed = next(call for call in first["calls"] if call["read"] == "second-reader")
        self.assertIn("the endpoint went away", failed["failed"])
        self.assertTrue(self.manuscript().is_file())
        self.assertEqual(self.held(), [])

    def test_a_runner_that_cannot_take_a_model_is_asked_nothing_more(self):
        provider = SeqProvider(self.responses())
        self.close(provider)
        tasks = {row["task"] for row in self.sequence_capsules(provider)}
        self.assertNotIn(self.seq("1-second-reader"), tasks)
        self.assertEqual(len(self.record()["rounds"][0]["calls"]), 2)

    def test_a_project_that_turns_it_off_reads_as_before(self):
        path = self.project / "book-forge.yaml"
        config = json.loads(path.read_text())
        config["roles"] = {"sequence-checker": {"second_reader": False}}
        path.write_text(json.dumps(config))
        provider = SecondSeqProvider(self.responses())
        self.close(provider)
        self.assertEqual(provider.models, [])


def reader_answer(*sentences):
    return {"summary": "letto", "followed": True,
            "stumbles": [{"sentence": sentence, "why": "non si legge", "severity": "warning", "natural": False} for sentence in sentences]}


class TwoReaders:
    """Answers the locale reader on its own pin with `first` and on another model with `second`."""

    def __init__(self, first, second, fail_second=None):
        self.first, self.second, self.fail_second = first, second, fail_second
        self.asked = []

    def __call__(self, role, envelope, attempt_dir, variant=None, model=None):
        self.asked.append((role, model, variant))
        if model and self.fail_second:
            raise self.fail_second
        value = self.second if model else self.first
        return {
            "text": json.dumps(value), "provider": "openrouter",
            "model": model.split("/", 1)[1] if model else envelope["payload"]["model"],
            "variant": variant or envelope["payload"]["variant"], "session_id": f"ses-read-{len(self.asked)}",
            "tokens": {"input": envelope["estimated_input_tokens"], "output": 50}, "cost": 0.0, "latency_ms": 1, "finish": "stop",
        }


SENTENCE = "Vai a contare il tuo gesso, disse la donna sulla torre."
OTHER = "La chiatta dell'alba contava le lampade una per una."
NEW = "Il Faith masticava gesso di marea sulla torre."


class LocaleSecondReadTests(TranslationReviewFixture):
    def read(self, runner, **kwargs):
        reason: list[str] = []
        found = self.bf._ask_locale_reader(
            self.project, self.book, "it", "CH-0001", f"{SENTENCE} {OTHER} {NEW}", "stile", runner, reason, **kwargs,
        )
        return found, reason

    def test_the_second_readers_new_stumbles_join_the_first(self):
        runner = TwoReaders(reader_answer(SENTENCE, OTHER), reader_answer(SENTENCE, "contare il tuo gesso, disse la donna", NEW))
        found, reason = self.read(runner)
        self.assertEqual([row["translated"] for row in found], [SENTENCE, OTHER, NEW])
        self.assertEqual([row.get("read") for row in found], [None, None, "second"])
        self.assertEqual([row["id"] for row in found], ["R-01", "R-02", "R-03"])
        # The two reads run side by side (M177), so either may reach the runner first.
        self.assertIn(("locale-reader", MISTRAL, "high"), runner.asked)
        self.assertEqual(reason, [])
        report = self.bf.telemetry_report(self.project)
        self.assertEqual([row for row in report["violations"] if row["code"] in {"model_pin", "variant_pin"}], [])

    def test_a_failed_second_read_leaves_the_chapter_read(self):
        runner = TwoReaders(reader_answer(SENTENCE), reader_answer(NEW), fail_second=RuntimeError("the endpoint went away"))
        found, reason = self.read(runner)
        self.assertEqual([row["translated"] for row in found], [SENTENCE])
        self.assertEqual(reason, [], "the chapter was read; only the second reader failed")

    def test_a_bake_off_keeps_the_single_reader(self):
        runner = TwoReaders(reader_answer(SENTENCE), reader_answer(NEW))
        found, _ = self.read(runner, second_reader=False)
        self.assertEqual([model for _, model, _ in runner.asked], [None])
        self.assertEqual(len(found), 1)

    def test_a_short_quote_inside_another_is_not_the_same_stumble(self):
        first = [{"kind": "readability", "translated": SENTENCE}, {"kind": "unidentified", "term": "Faith", "translated": "il Faith"}]
        second = [
            {"kind": "readability", "translated": "  Vai a contare il tuo gesso,\n disse la donna sulla torre. "},
            {"kind": "readability", "translated": "il tuo"},
            {"kind": "unidentified", "term": "faith", "translated": "il Faith"},
            {"kind": "unidentified", "term": "Scrofa", "translated": "la Scrofa"},
        ]
        kept = self.bf._beside_first_read(first, second)
        self.assertEqual([row["translated"] for row in kept], ["il tuo", "la Scrofa"])
        self.assertTrue(all(row["read"] == "second" for row in kept))


if __name__ == "__main__":
    unittest.main()
