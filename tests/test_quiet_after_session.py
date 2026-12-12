"""M142: a design, audit or repair pass whose call goes quiet after the provider opened a session is asked again."""
import json
import unittest

import test_silent_provider as silent
import test_universe_cast_audit as cast
from test_design_repair import FINDING, RepairProvider
import test_repair_slice_groups as groups

HUNG = "OpenCode call for canon-auditor produced no result in 900s"


class HungAfterSession(silent.SilentOnSomeWindows):
    """The same provider, except that a quiet window had a session opened first."""

    def __call__(self, role, envelope, attempt_dir):
        try:
            return super().__call__(role, envelope, attempt_dir)
        except self.bf.ProviderProducedNothing as exc:
            raise self.bf.ProviderOutcomeUnknown(f"ses-hung-{len(self.calls)}", str(exc)) from None


class BookAuditTests(silent.ACallThatNeverAnswersIsAPassToReAskTests):
    """Inherits the M38 setUp; the silent-provider tests themselves are not rerun."""

    def test_a_window_hung_after_a_session_is_split_and_the_audit_reaches_a_verdict(self):
        provider = HungAfterSession(self.bf, silent={"3-4"})
        record = self.bf.execute_book_design(self.project, self.book, provider=provider)
        self.assertEqual(record["state"], "design_clean")
        self.assertIn("3-3", provider.asked)
        self.assertIn("4-4", provider.asked)

    def test_a_window_hung_every_time_is_set_aside_and_the_rest_is_audited(self):
        provider = HungAfterSession(self.bf, silent={"3-4", "3-3", "4-4"}, forever=True)
        record = self.bf.execute_book_design(self.project, self.book, provider=provider)
        self.assertEqual(record["state"], "design_clean")
        self.assertTrue([row for row in record["unverifiable"] if str(row["id"]).endswith("unread")])
        self.assertIn("5-6", provider.asked)

    def test_a_chapter_slice_hung_after_a_session_is_asked_for_again(self):
        provider = HungAfterSession(self.bf, silent=set())
        original = provider.__call__
        hung = []

        def hangs_once(role, envelope, attempt_dir):
            chunk = envelope["payload"]["task"].get("chunk") or {}
            if role == "designer" and chunk.get("category") == "chapters" and not hung:
                hung.append(chunk)
                raise self.bf.ProviderOutcomeUnknown("ses-hung", "OpenCode call for designer produced no result in 900s")
            return original(role, envelope, attempt_dir)

        record = self.bf.execute_book_design(self.project, self.book, provider=hangs_once)
        self.assertEqual(len(hung), 1)
        self.assertEqual(record["state"], "design_clean")

    # The inherited tests already ran in test_silent_provider.
    for name in [n for n in dir(silent.ACallThatNeverAnswersIsAPassToReAskTests) if n.startswith("test_")]:
        locals()[name] = None
    del name


class RepairSliceTests(groups.SlicedRoundTests):
    def test_a_repair_slice_hung_after_a_session_is_asked_again(self):
        provider = RepairProvider(self.bf, audits=[[{**FINDING, "repair_scope": ["CH-0003"]}], []])
        original = provider.__call__
        hung = []

        def hangs_once(role, envelope, attempt_dir):
            chunk = envelope["payload"]["task"].get("chunk") or {}
            if chunk.get("category") == "repair" and not hung:
                hung.append(envelope["payload"]["task"]["repair"]["rewrite_only"])
                raise self.bf.ProviderOutcomeUnknown("ses-hung", "OpenCode call for designer produced no result in 900s")
            return original(role, envelope, attempt_dir)

        self.design(hangs_once)
        self.assertEqual(hung, [["CH-0003"]])
        repaired = json.loads((self.project / f"books/{self.book}/chapters/CH-0003.json").read_text())
        self.assertIn("the drowned girl", repaired["beats"][0])

    for name in [n for n in dir(groups.SlicedRoundTests) if n.startswith("test_")]:
        locals()[name] = None
    del name


class CastPassTests(cast.CastAuditTests):
    def test_a_cast_pass_hung_after_a_session_is_asked_again(self):
        provider = cast.CastProvider(audits=[{"findings": []}, "HANG", {"findings": []}])
        original = provider.__call__

        def hangs(role, envelope, attempt_dir):
            if role == "canon-auditor" and provider.audits and provider.audits[0] == "HANG":
                provider.audits.pop(0)
                provider.calls.append((role, json.loads(envelope["bytes"])))
                raise self.bf.ProviderOutcomeUnknown("ses-hung", HUNG)
            return original(role, envelope, attempt_dir)

        self.bf.execute_universe_design(self.project, provider=hangs, skip_brief=True)
        self.assertEqual(len(provider.audits_asked()), 3)
        verdict = self.verdict()
        self.assertEqual(verdict["state"], "design_clean")
        self.assertEqual(verdict["unverifiable"], [])

    for name in [n for n in dir(cast.CastAuditTests) if n.startswith("test_")]:
        locals()[name] = None
    del name


if __name__ == "__main__":
    unittest.main()
