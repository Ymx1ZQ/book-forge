import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock


MODULE_PATH = Path(__file__).parents[1] / "scripts" / "book_forge.py"


def load_module():
    spec = importlib.util.spec_from_file_location("book_forge_provider_error", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def events(*rows):
    return "".join(json.dumps(row) + "\n" for row in rows)


KEY_LIMIT = {
    "type": "error",
    "sessionID": "ses_f86e81db",
    "error": {
        "name": "APIError",
        "data": {"message": "Key limit exceeded (daily limit). Manage it using https://openrouter.ai/workspaces/default/keys/64b8"},
    },
}


CONTENT_REFUSAL = {
    "type": "error",
    "sessionID": "ses-1",
    "error": {
        "name": "UnknownError",
        "data": {"message": json.dumps({
            "code": 403,
            "message": "Output data may contain inappropriate content.",
            "metadata": {"error_type": "content_policy_violation", "provider_code": "data_inspection_failed"},
        })},
    },
}


class WhatTheProviderSaidTests(unittest.TestCase):
    """A pilot project spent three stage attempts per task, a model swap and a memory
    lookup on `Key limit exceeded (daily limit)` — a message the engine had already
    written to `provider-events.jsonl` and then replaced, in what it showed the
    operator, with `OpenCode ended without a complete result`."""

    def setUp(self):
        self.bf = load_module()

    def test_the_providers_message_is_read_out_of_the_event_stream(self):
        said = self.bf._provider_errors_in([KEY_LIMIT])
        self.assertEqual(said, ["APIError: Key limit exceeded (daily limit). Manage it using https://openrouter.ai/workspaces/default/keys/64b8"])

    def test_an_error_without_data_still_gives_its_name(self):
        said = self.bf._provider_errors_in([{"type": "error", "error": {"name": "UnknownError"}}])
        self.assertEqual(said, ["UnknownError"])

    def test_rows_that_are_not_errors_say_nothing(self):
        self.assertEqual(self.bf._provider_errors_in([{"type": "step_finish", "part": {"reason": "stop"}}]), [])

    def test_a_spending_limit_is_recognised(self):
        self.assertTrue(self.bf._is_provider_limit(self.bf._provider_errors_in([KEY_LIMIT])))

    def test_an_ordinary_failure_is_not_called_a_limit(self):
        said = self.bf._provider_errors_in([
            {"type": "error", "error": {"name": "APIError", "data": {"message": "upstream connect timeout"}}},
        ])
        self.assertFalse(self.bf._is_provider_limit(said), "a transient failure must stay retryable")


class WhatTheOperatorIsToldTests(unittest.TestCase):
    def setUp(self):
        self.bf = load_module()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name) / "world"
        self.bf.init_project(self.project, "World", chorus_models=[])
        self.attempt_dir = self.project / ".book-forge" / "runs" / "RUN-0001" / "attempts" / "ATT-0001"
        self.attempt_dir.mkdir(parents=True)
        self.envelope = {"bytes": b'{"schema":1}\n', "hash": "abc", "estimated_input_tokens": 10}

    def _call(self, stdout, returncode=1, stderr="OpenCode ended without a complete result"):
        def fake_run(args, **kwargs):
            if "debug" in args:
                model_id, variant = self.bf._expected_pin("writer")
                return mock.Mock(
                    stdout=json.dumps({"name": "writer", "model": {"providerID": "openrouter", "modelID": model_id}, "variant": variant}),
                    stderr="", returncode=0,
                )
            return mock.Mock(stdout=stdout, stderr=stderr, returncode=returncode)

        with mock.patch.object(self.bf, "_verify_opencode_cli", lambda binary: None), \
             mock.patch.object(self.bf, "_run_opencode_process", side_effect=fake_run):
            return self.bf.run_opencode_role("writer", self.envelope, self.attempt_dir)

    def test_a_key_limit_is_raised_as_its_own_condition(self):
        with self.assertRaises(self.bf.ProviderLimitReached) as raised:
            self._call(events(KEY_LIMIT))
        self.assertIn("Key limit exceeded (daily limit)", str(raised.exception))

    def test_a_key_limit_is_not_reported_as_an_unknown_outcome(self):
        """`ProviderOutcomeUnknown` is what the stage retries. A refusal settled
        before the call was made spends three windows of latency for the same answer."""
        with self.assertRaises(self.bf.ProviderLimitReached):
            self._call(events(KEY_LIMIT))

    def test_an_ordinary_provider_error_still_quotes_the_provider(self):
        stream = events({
            "type": "error", "sessionID": "ses-1",
            "error": {"name": "APIError", "data": {"message": "upstream connect timeout"}},
        })
        with self.assertRaises(self.bf.ProviderOutcomeUnknown) as raised:
            self._call(stream)
        self.assertIn("upstream connect timeout", str(raised.exception))

    def test_a_stream_with_no_error_row_falls_back_to_stderr(self):
        stream = events({"type": "step_start", "sessionID": "ses-1"})
        with self.assertRaises(self.bf.ProviderOutcomeUnknown) as raised:
            self._call(stream, stderr="the CLI exited 1")
        self.assertIn("the CLI exited 1", str(raised.exception))

    def test_a_content_refusal_with_nothing_written_is_nothing_accepted(self):
        """M110: the stream a technical-editor call left when the provider refused
        it for content. OpenCode could not type the error, so the provider's body
        is its message, status included."""
        with self.assertRaises(self.bf.ProviderProducedNothing) as raised:
            self._call(events({"type": "step_start", "sessionID": "ses-1"}, CONTENT_REFUSAL))
        self.assertIn("Output data may contain inappropriate content.", str(raised.exception))

    def test_a_typed_server_error_with_nothing_written_is_nothing_accepted(self):
        stream = events({
            "type": "error", "sessionID": "ses-1",
            "error": {"name": "APIError", "data": {"message": "Service unavailable", "statusCode": 503}},
        })
        with self.assertRaises(self.bf.ProviderProducedNothing):
            self._call(stream)

    def test_a_refusal_after_a_finished_step_is_still_an_unknown_outcome(self):
        """A step that finished was answered and counted: asking again may pay twice."""
        stream = events(
            {"type": "step_start", "sessionID": "ses-1"},
            {"type": "step_finish", "sessionID": "ses-1", "part": {"reason": "tool-calls"}},
            CONTENT_REFUSAL,
        )
        with self.assertRaises(self.bf.ProviderOutcomeUnknown):
            self._call(stream)

    def test_a_credit_refusal_is_a_limit(self):
        stream = events({
            "type": "error", "sessionID": "ses-1",
            "error": {"name": "APIError", "data": {
                "message": "This request requires more credits, or fewer max_tokens. You requested up to 64000 tokens, but can only afford 1200.",
                "statusCode": 402,
            }},
        })
        with self.assertRaises(self.bf.ProviderLimitReached):
            self._call(stream)


class WhatTheRunDoesWithItTests(unittest.TestCase):
    def setUp(self):
        self.bf = load_module()

    def test_the_stage_loop_lets_a_limit_through_instead_of_retrying(self):
        """The retry lives in `advance`'s `stage`, which catches `BookForgeError`.
        `ProviderLimitReached` is one, so it has to be named to escape."""
        source = MODULE_PATH.read_text(encoding="utf-8")
        body = source[source.index("    def stage(name: str, action) -> object:"):]
        body = body[:body.index("raise AdvanceHalted")]
        self.assertIn("except ProviderLimitReached:", body)
        self.assertLess(
            body.index("except ProviderLimitReached:"),
            body.index("except BookForgeError as exc:"),
            "a subclass caught after its base never fires",
        )


if __name__ == "__main__":
    unittest.main()


ANSWERED = (
    {"type": "step_start", "sessionID": "ses-2"},
    {"type": "text", "sessionID": "ses-2", "part": {"text": "{\"ok\": true}"}},
    {"type": "step_finish", "sessionID": "ses-2", "part": {"reason": "stop", "cost": 0.01, "tokens": {"input": 10, "output": 5}}},
)


class ContentRefusalRerouteTests(unittest.TestCase):
    """M128: Alibaba, the cheapest DeepSeek endpoint, refused continuity checks for
    two chapters in a row with 403 `data_inspection_failed`, and OpenRouter sends
    the same request back to the same filter. The call is asked once more on the
    model's refusal route."""

    def setUp(self):
        self.bf = load_module()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name) / "world"
        self.bf.init_project(self.project, "World", chorus_models=[])
        self.attempt_dir = self.project / ".book-forge" / "runs" / "RUN-0001" / "attempts" / "ATT-0001"
        self.attempt_dir.mkdir(parents=True)
        self.envelope = {"bytes": b'{"schema":1}\n', "hash": "abc", "estimated_input_tokens": 10}
        self.model_id, self.rung = self.bf._expected_pin("writer")

    def _call(self, *answers):
        calls = []
        replies = list(answers)

        def fake_run(args, **kwargs):
            if "debug" in args:
                return mock.Mock(
                    stdout=json.dumps({"name": "writer", "model": {"providerID": "openrouter", "modelID": self.model_id}, "variant": self.rung}),
                    stderr="", returncode=0,
                )
            if "export" in args:
                return mock.Mock(stdout="", stderr="", returncode=1)
            calls.append(list(args))
            stdout, code = replies.pop(0)
            return mock.Mock(stdout=stdout, stderr="OpenCode ended without a complete result", returncode=code)

        with mock.patch.object(self.bf, "_verify_opencode_cli", lambda binary: None), \
             mock.patch.object(self.bf, "_run_opencode_process", side_effect=fake_run):
            try:
                return self.bf.run_opencode_role("writer", self.envelope, self.attempt_dir), calls
            except self.bf.BookForgeError as exc:
                exc.calls = calls
                raise

    def _variants(self):
        config = json.loads((self.project / "opencode.json").read_text())
        return config["provider"]["openrouter"]["models"][self.model_id]["variants"]

    def test_each_rung_has_a_rerouted_sibling_on_the_refusal_route(self):
        variants = self._variants()
        route = self.bf.CHORUS_MODEL_CONFIGS[self.bf.MODEL]["refusal_route"]
        for rung in ("low", "medium", "high", "max"):
            self.assertEqual(variants[f"{rung}-rerouted"]["provider"], route)
            self.assertEqual(variants[f"{rung}-rerouted"]["reasoning"], variants[rung]["reasoning"])
            self.assertNotIn("provider", variants[rung])
        self.assertNotIn("alibaba", route["only"])

    def test_a_model_without_a_route_gets_no_rerouted_variants(self):
        config = self.bf._opencode_config(["openrouter/z-ai/glm-5.3-flash"], {})
        variants = config["provider"]["openrouter"]["models"]["z-ai/glm-5.3-flash"]["variants"]
        self.assertFalse([name for name in variants if name.endswith("-rerouted")])

    def test_a_content_refusal_is_answered_on_the_route(self):
        refused = events({"type": "step_start", "sessionID": "ses-1"}, CONTENT_REFUSAL)
        result, calls = self._call((refused, 1), (events(*ANSWERED), 0))
        self.assertEqual(result["text"], '{"ok": true}')
        self.assertEqual(result["variant"], self.rung, "the receipt keeps the pinned effort")
        self.assertEqual(result["rerouted_to"], self.bf.CHORUS_MODEL_CONFIGS[self.bf.MODEL]["refusal_route"]["only"])
        self.assertEqual(len(calls), 2)
        self.assertNotIn("--variant", calls[0])
        self.assertEqual(calls[1][calls[1].index("--variant") + 1], f"{self.rung}-rerouted")
        self.assertTrue((self.attempt_dir / "provider-events.refused.jsonl").is_file())

    def test_a_lower_rung_is_rerouted_at_its_own_effort(self):
        refused = events({"type": "step_start", "sessionID": "ses-1"}, CONTENT_REFUSAL)

        def fake_run(args, **kwargs):
            if "debug" in args:
                return mock.Mock(
                    stdout=json.dumps({"name": "writer", "model": {"providerID": "openrouter", "modelID": self.model_id}, "variant": self.rung}),
                    stderr="", returncode=0,
                )
            if "export" in args:
                return mock.Mock(stdout="", stderr="", returncode=1)
            seen.append(args[args.index("--variant") + 1])
            return mock.Mock(stdout=refused if len(seen) == 1 else events(*ANSWERED), stderr="", returncode=1 if len(seen) == 1 else 0)

        seen = []
        with mock.patch.object(self.bf, "_verify_opencode_cli", lambda binary: None), \
             mock.patch.object(self.bf, "_run_opencode_process", side_effect=fake_run):
            result = self.bf.run_opencode_role("writer", self.envelope, self.attempt_dir, variant="medium")
        self.assertEqual(seen, ["medium", "medium-rerouted"])
        self.assertEqual(result["variant"], "medium")

    def test_a_second_refusal_on_the_route_is_nothing_accepted(self):
        refused = events({"type": "step_start", "sessionID": "ses-1"}, CONTENT_REFUSAL)
        with self.assertRaises(self.bf.ProviderProducedNothing) as raised:
            self._call((refused, 1), (refused, 1))
        self.assertEqual(len(raised.exception.calls), 2, "the route is asked once, not in a loop")

    def test_a_refusal_of_another_kind_is_not_rerouted(self):
        stream = events({
            "type": "error", "sessionID": "ses-1",
            "error": {"name": "APIError", "data": {"message": "Service unavailable", "statusCode": 503}},
        })
        with self.assertRaises(self.bf.ProviderProducedNothing) as raised:
            self._call((stream, 1))
        self.assertEqual(len(raised.exception.calls), 1)

    def test_a_runtime_written_before_the_route_is_regenerated(self):
        path = self.project / "opencode.json"
        config = json.loads(path.read_text())
        variants = config["provider"]["openrouter"]["models"][self.model_id]["variants"]
        for name in [name for name in variants if name.endswith("-rerouted")]:
            del variants[name]
        path.write_text(json.dumps(config))
        refused = events({"type": "step_start", "sessionID": "ses-1"}, CONTENT_REFUSAL)
        result, _ = self._call((refused, 1), (events(*ANSWERED), 0))
        self.assertEqual(result["text"], '{"ok": true}')
        self.assertIn(f"{self.rung}-rerouted", self._variants())
