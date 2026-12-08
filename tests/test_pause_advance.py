"""M132: `pause` stops `advance` cleanly, and `resume` takes a run that has finished pausing."""
import unittest

from test_advance import AdvanceFixture, ScriptedProvider


class PausingProvider(ScriptedProvider):
    """Pauses the run while answering the first writer call, as a person would from another shell."""

    def __init__(self, bf, project, **kwargs):
        super().__init__(bf, **kwargs)
        self.project = project
        self.paused = False

    def __call__(self, role, envelope, attempt_dir, *args, **kwargs):
        if role == "writer" and not self.paused:
            self.paused = True
            self.bf.pause_run(self.project)
        return super().__call__(role, envelope, attempt_dir, *args, **kwargs)


class PauseStopsAdvanceTests(AdvanceFixture):
    def run_state(self):
        control = self.bf._control(self.project)
        return self.bf._read_json(self.bf._run_path(self.project, str(control["active_run"])))["state"]

    def chapters(self):
        return sorted((self.project / f"books/{self.book}/manuscript/chapters").glob("CH-*.md"))

    def test_a_pause_ends_advance_as_halted_and_resume_lets_it_finish(self):
        self.bf.advance_book(self.project, self.book, until="design", provider=ScriptedProvider(self.bf))
        provider = PausingProvider(self.bf, self.project)
        result = self.bf.advance_book(self.project, self.book, until="chapters", provider=provider)
        self.assertIn("paused", str(result["halted"]))
        self.assertIn("resume", str(result["halted"]))
        self.assertEqual(self.run_state(), "paused")
        self.assertEqual(provider.calls.count("writer"), 1, "the refused dispatch is not retried")
        self.bf.resume_run(self.project)
        again = self.bf.advance_book(self.project, self.book, until="chapters", provider=ScriptedProvider(self.bf))
        self.assertIsNone(again["halted"])
        self.assertEqual(len(self.chapters()), 2)

    def test_resume_takes_a_run_left_pausing_with_nothing_in_flight(self):
        self.bf.start_run(self.project)
        self.bf.pause_run(self.project)
        control = self.bf._control(self.project)
        path = self.bf._run_path(self.project, str(control["active_run"]))
        run = self.bf._read_json(path)
        run["state"] = "pausing"  # what an advance that stopped mid-pause leaves behind
        self.bf._write_json(path, run)
        self.assertEqual(self.bf.resume_run(self.project)["state"], "running")

    def test_resume_still_refuses_a_run_with_a_call_in_flight(self):
        self.bf.add_task(self.project, "DESIGN-UNI-0001", "designer", priority=10)
        self.bf.claim_task(self.project, "DESIGN-UNI-0001", request_hash="0" * 64)
        self.bf.pause_run(self.project)
        self.assertEqual(self.run_state(), "pausing")
        with self.assertRaises(self.bf.BookForgeError) as raised:
            self.bf.resume_run(self.project)
        self.assertIn("pausing", str(raised.exception))


if __name__ == "__main__":
    unittest.main()
