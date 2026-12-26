"""M181: a refusal for credit stops the run at once and names the account's credit.

A pilot project's `run --next` stopped after one task failed three runs in a row on
OpenRouter's 402 "This request would exceed your available credits given your
current in-flight requests". The account every key draws on was empty while the
key showed money under its own limit, and no limit mark matched the message, so
each run asked again twice and was counted as a failed run."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from test_provider_error_surfaces import events, load_module
from test_run_exit_codes import CommandLine
from test_sequence_check import CASE, DOOR, SequenceFixture, chapter

IN_FLIGHT = (
    "This request would exceed your available credits given your current in-flight requests. "
    "Retry after in-flight requests settle, or add credits."
)


def refusal(message, status=None):
    data = {"message": message, "isRetryable": False}
    if status is not None:
        data["statusCode"] = status
    return {"type": "error", "sessionID": "ses-1", "error": {"name": "APIError", "data": data}}


class CreditRefusalCallTests(unittest.TestCase):
    """The refusal as `run_opencode_role` reads it out of the event stream."""

    def setUp(self):
        self.bf = load_module()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name) / "world"
        self.bf.init_project(self.project, "World", chorus_models=[])
        self.attempt_dir = self.project / ".book-forge" / "runs" / "RUN-0001" / "attempts" / "ATT-0001"
        self.attempt_dir.mkdir(parents=True)
        self.envelope = {"bytes": b'{"schema":1}\n', "hash": "abc", "estimated_input_tokens": 10}

    def _call(self, stdout):
        def fake_run(args, **kwargs):
            if "debug" in args:
                model_id, variant = self.bf._expected_pin("writer")
                return mock.Mock(
                    stdout=json.dumps({"name": "writer", "model": {"providerID": "openrouter", "modelID": model_id}, "variant": variant}),
                    stderr="", returncode=0,
                )
            return mock.Mock(stdout=stdout, stderr="OpenCode ended without a complete result", returncode=1)

        with mock.patch.object(self.bf, "_verify_opencode_cli", lambda binary: None), \
             mock.patch.object(self.bf, "_run_opencode_process", side_effect=fake_run):
            return self.bf.run_opencode_role("writer", self.envelope, self.attempt_dir)

    def test_the_in_flight_refusal_stops_the_call_and_names_the_account(self):
        with self.assertRaises(self.bf.ProviderLimitReached) as raised:
            self._call(events({"type": "step_start", "sessionID": "ses-1"}, refusal(IN_FLIGHT, 402)))
        said = str(raised.exception)
        self.assertIn("would exceed your available credits", said)
        self.assertIn("account", said)
        self.assertIn("topped up", said)

    def test_the_in_flight_words_are_a_limit_without_a_status(self):
        with self.assertRaises(self.bf.ProviderLimitReached):
            self._call(events(refusal(IN_FLIGHT)))

    def test_a_402_in_words_no_mark_knows_is_still_a_limit(self):
        with self.assertRaises(self.bf.ProviderLimitReached) as raised:
            self._call(events(refusal("Your request could not be completed for this route.", 402)))
        self.assertIn("account", str(raised.exception))

    def test_a_rate_limit_stays_a_call_to_ask_again(self):
        with self.assertRaises(self.bf.ProviderProducedNothing):
            self._call(events(refusal("Rate limit exceeded: too many requests per minute.", 429)))


class CreditRefusalRunTests(CommandLine, SequenceFixture):
    """The chapter is drafted; the run reviews it, and a read is refused for credit."""

    def reviser(self):
        return f"REVISE-{self.book}-CH-0001"

    def test_a_credit_refusal_is_exit_2_and_leaves_no_failed_run_counted(self):
        limit = self.bf.ProviderLimitReached(self.bf._credit_refusal_note(f"APIError: {IN_FLIGHT}"))
        self.bf.run_opencode_role = self.provider({"1-reader-a": [limit]}, [self.revision(chapter(CASE, DOOR))])
        code, err = self.cli()
        self.assertEqual(code, 2, err)
        self.assertIn("would exceed your available credits", err)
        self.assertIn("account", err)
        self.assertNotIn("runs in a row", err)
        self.assertEqual([row for row in self.plan()["attempts"] if row.get("run_again")], [])
        self.assertEqual(self.task_state(self.reviser()), "pending")


class LegacyMarkTests(unittest.TestCase):
    """Marks an earlier engine left on runs that ended on a credit refusal."""

    def setUp(self):
        self.bf = load_module()

    def attempts(self, failure):
        refused = f"The provider refused the call before answering: APIError: {failure}"
        return {"attempts": [
            {"id": "ATT-0001", "task": "T", "state": "validation_failed", "failure": "Model output contains no JSON object"},
            {"id": "ATT-0002", "task": "T", "state": "validation_failed", "failure": refused, "run_again": 1},
            {"id": "ATT-0003", "task": "T", "state": "validation_failed", "failure": refused},
            {"id": "ATT-0004", "task": "T", "state": "validation_failed", "failure": refused, "run_again": 2},
        ]}

    def test_marks_on_credit_refusals_are_not_counted(self):
        self.assertEqual(self.bf._runs_failed_in_a_row(self.attempts(IN_FLIGHT), "T"), 1)

    def test_marks_on_other_failures_still_are(self):
        self.assertEqual(self.bf._runs_failed_in_a_row(self.attempts("upstream connect timeout"), "T"), 3)


if __name__ == "__main__":
    unittest.main()
