"""M163: a book audit asks its window passes three at a time and its schedule passes in book order."""
import hashlib
import importlib.util
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path


MODULE_PATH = Path(__file__).parents[1] / "scripts" / "book_forge.py"
CHAPTER_COUNT = 16
IMPORTS = ["UNI-0001#kernel"]


def load_module():
    spec = importlib.util.spec_from_file_location("book_forge_audit_window_pool", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def chapter(index):
    return {
        "id": f"CH-{index:04d}", "order": index, "title": f"The Ninth Tide {index}",
        "pov": "CHR-0001", "beats": ["She wants the log and the warden will not open it"],
        "want": "Mara wants the log.", "obstacle": "The warden will not open it.",
        "turn": {"kind": "decision", "text": "She opens it herself."},
        "plants": [f"the warden keeps a key for {index}"], "reveals": [f"the key opens door {index}"],
        "target_words": 3000, "imports": list(IMPORTS), "obligations": [], "pivotal": None,
    }


class PoolProvider:
    """Answers each audit pass from its envelope alone, and records how the calls overlapped.

    `unreadable` names (kind, chapters) passes answered with text that is not JSON,
    except when asked about a chapter alone. `limit` names passes the provider
    refuses for a limit; `limit_alone` names passes refused for a limit only when
    asked about a chapter alone; `hold` names passes that answer only after a refusal.
    """

    def __init__(self, bf, book, model, variant, *, unreadable=(), limit=(), limit_alone=(), hold=(), delay=0.02):
        self.bf = bf
        self.book = book
        self.model = model
        self.variant = variant
        self.unreadable = set(unreadable)
        self.limit = set(limit)
        self.limit_alone = set(limit_alone)
        self.hold = set(hold)
        self.delay = delay
        self.limited = threading.Event()
        self.lock = threading.Lock()
        self.running = {"window": 0, "schedule": 0}
        self.peak = {"window": 0, "schedule": 0, "all": 0}
        self.directories = []
        self.shared_directory = False
        self.asked = []

    @staticmethod
    def describe(envelope):
        task = envelope["payload"]["task"]
        scope = task["design_scope"]
        rows = scope["proposal"]["chapters"]
        kind = "schedule" if "paid" in task["required_output"] else "window"
        alone = ("neighbourhood_digest" if kind == "window" else "open_promises") not in scope
        return kind, f"{rows[0]['order']}-{rows[-1]['order']}", alone, scope

    def answer(self, kind, part, scope):
        first, last = (int(value) for value in part.split("-"))
        cited = {"evidence": [{"location": "UNI-0001#kernel"}], "repair_scope": [self.book]}
        if kind == "window":
            findings = [{"id": "F-001", "severity": "warning" if first % 3 == 0 else "note", "issue": f"Seeded on {part}.", **cited}]
            if first == 11:
                # A promise the walk makes in chapter four and never pays. When the
                # passes ran one at a time no window had seen the walk, so this
                # citation never resolved.
                findings[0]["evidence"] = [*findings[0]["evidence"], {"location": "P-004"}]
            if first == 7:
                findings.append({
                    "id": "F-002", "severity": "note", "issue": "Cites a place nobody wrote.",
                    "evidence": [{"location": "PL-0001#summary"}], "repair_scope": [self.book],
                })
            return {"findings": findings}
        carried = [row["id"] for row in scope.get("open_promises", [])]
        return {
            "findings": [{"id": "F-001", "severity": "note", "issue": f"Walked {part}.", **cited}],
            "paid": carried[:1],
            "added": [
                {"id": f"P-{order:03d}", "chapter": f"CH-{order:04d}", "promise": f"the key opens door {order}", "expected_in": ""}
                for order in range(first, last + 1)
            ],
        }

    def __call__(self, role, envelope, attempt_dir):
        kind, part, alone, scope = self.describe(envelope)
        with self.lock:
            beside = sum(self.running.values())
            self.running[kind] += 1
            self.peak[kind] = max(self.peak[kind], self.running[kind])
            self.peak["all"] = max(self.peak["all"], sum(self.running.values()))
            self.shared_directory = self.shared_directory or str(attempt_dir) in self.directories
            self.directories.append(str(attempt_dir))
            self.asked.append({
                "kind": kind, "part": part, "alone": alone, "beside": beside,
                "thread": threading.current_thread().name,
            })
        try:
            if (kind, part) in self.limit or (alone and (kind, part) in self.limit_alone):
                self.limited.set()
                raise self.bf.ProviderLimitReached(
                    "The provider refused the call and asking again will not clear it: Key limit exceeded (daily limit)"
                )
            if (kind, part) in self.hold:
                self.limited.wait(5)
                time.sleep(0.3)
            # Each call takes a time read off its envelope, so the answers come back
            # in another order than the passes were asked in.
            time.sleep(self.delay * (1 + int(envelope["hash"][:2], 16) % 4))
            if (kind, part) in self.unreadable and not alone:
                text = "this answer is not JSON"
            else:
                text = json.dumps(self.answer(kind, part, scope))
            return {
                "text": text, "provider": "openrouter", "model": self.model, "variant": self.variant,
                "session_id": f"ses-{envelope['hash'][:12]}",
                "tokens": {"input": envelope["estimated_input_tokens"], "output": 100},
                "cost": 0.01, "latency_ms": 5, "finish": "stop",
            }
        finally:
            with self.lock:
                self.running[kind] -= 1
                self.directories.remove(str(attempt_dir))

    def parts(self, kind, *, alone=False):
        return [row["part"] for row in self.asked if row["kind"] == kind and row["alone"] == alone]


class PoolFixture(unittest.TestCase):
    def setUp(self):
        self.bf = load_module()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name) / "world"
        self.bf.init_project(self.project, "World", chorus_models=[])
        self.book = self.bf.add_book(self.project, "A")["id"]
        (self.project / f"books/{self.book}/book-brief.json").write_text(json.dumps(
            {"schema": 1, "premise": "A diver must decide.", "characters": ["Mara"], "plot": ["dive"], "tone": "quiet"}
        ))
        (self.project / f"books/{self.book}/design.md").write_text("# Design\n", encoding="utf-8")
        self.model, self.variant = self.bf._role_pin(self.bf._project_config(self.project), "canon-auditor")
        workers = self.bf.AUDIT_WINDOW_WORKERS
        self.addCleanup(setattr, self.bf, "AUDIT_WINDOW_WORKERS", workers)

    def provider(self, **kwargs):
        return PoolProvider(self.bf, self.book, self.model, self.variant, **kwargs)

    def scope(self):
        return {
            "scope": "book", "book": self.book,
            "proposal": {"premise": "p", "arc": ["a"], "chapters": [chapter(i) for i in range(1, CHAPTER_COUNT + 1)]},
        }

    def audit(self, task_id, provider):
        """One chunked audit under a task of its own: (claim, findings, results, envelope, unverifiable)."""
        if not any(task["id"] == task_id for task in self.bf._load_plan(self.project)["tasks"]):
            self.bf.add_task(self.project, task_id, "canon-auditor", outputs=[])
        return self.bf._run_book_audit_chunked(self.project, task_id, self.scope(), IMPORTS, provider)

    def envelopes(self, attempt_dir):
        return {path.name: path.read_bytes() for path in sorted(Path(attempt_dir).glob("envelope-*.json"))}

    def running_attempt(self, task_id):
        plan = self.bf._load_plan(self.project)
        return next(row for row in plan["attempts"] if row["task"] == task_id and row["state"] == "running")

    def expected_passes(self, split=()):
        """The passes in book order, windows then the walk, with `split` windows replaced by their halves."""
        windows = []
        for first in range(1, CHAPTER_COUNT + 1, 2):
            part = f"{first}-{first + 1}"
            windows.extend([f"window-{first}-{first}", f"window-{first + 1}-{first + 1}"] if part in split else [f"window-{part}"])
        width = self.bf.SCHEDULE_WINDOW_SIZE
        walk = [f"schedule-{first}-{min(first + width - 1, CHAPTER_COUNT)}" for first in range(1, CHAPTER_COUNT + 1, width)]
        return windows + walk


class WindowsOverlapTests(PoolFixture):
    def test_the_pool_is_three_wide(self):
        self.assertEqual(self.bf.AUDIT_WINDOW_WORKERS, 3)

    def test_windows_are_asked_together_and_the_walk_one_pass_at_a_time(self):
        provider = self.provider(delay=0.05)
        self.audit("AUDIT-POOL", provider)
        self.assertGreaterEqual(provider.peak["window"], 2, "window passes were asked one at a time")
        self.assertLessEqual(provider.peak["all"], 3, "more than three calls were out at once")
        self.assertEqual(provider.peak["schedule"], 1, "two schedule passes were out at once")
        width = self.bf.SCHEDULE_WINDOW_SIZE
        self.assertEqual(
            provider.parts("schedule"),
            [f"{first}-{min(first + width - 1, CHAPTER_COUNT)}" for first in range(1, CHAPTER_COUNT + 1, width)],
            "the walk is asked in book order",
        )

    def test_no_two_calls_out_at_once_share_a_directory(self):
        """The runner writes the envelope it sends into the directory it is given,
        so two calls sharing one would each send the other's question."""
        provider = self.provider(delay=0.05)
        claim, *_ = self.audit("AUDIT-POOL", provider)
        self.assertFalse(provider.shared_directory)
        self.assertTrue((Path(claim["capsule"]).parent / "windows" / "window-1-2").is_dir())


class SameAnswersSameVerdictTests(PoolFixture):
    """The answers depend only on the envelope, so the pool must reach the verdict
    the passes reached one at a time, byte for byte."""

    UNREADABLE = {("window", "5-6"), ("window", "9-10"), ("window", "9-9")}

    def verdict(self, task_id, workers):
        self.bf.AUDIT_WINDOW_WORKERS = workers
        output = f"books/{self.book}/{task_id.lower()}.json"
        self.bf.add_task(self.project, task_id, "canon-auditor", outputs=[output])
        captured = {}
        original = self.bf._run_book_audit_chunked

        def capture(*args, **kwargs):
            captured["value"] = original(*args, **kwargs)
            return captured["value"]

        self.bf._run_book_audit_chunked = capture
        try:
            record = self.bf._design_audit_record(
                self.project, task_id, self.scope(), IMPORTS, self.provider(unreadable=self.UNREADABLE), output,
                raise_on_blocked=False,
            )
        finally:
            self.bf._run_book_audit_chunked = original
        claim, findings, results, envelope, unverifiable = captured["value"]
        return {
            "record": record,
            "file": (self.project / output).read_bytes(),
            "findings": findings,
            "results": results,
            "envelope": envelope["hash"],
            "unverifiable": unverifiable,
            "envelopes": self.envelopes(Path(claim["capsule"]).parent),
        }

    def test_the_verdict_findings_and_envelopes_match_the_passes_asked_one_at_a_time(self):
        one = self.verdict("AUDIT-ONE", 1)
        three = self.verdict("AUDIT-THREE", 3)
        self.assertEqual(sorted(one["envelopes"]), sorted(three["envelopes"]))
        for name, value in one["envelopes"].items():
            self.assertEqual(value, three["envelopes"][name], name)
        self.assertEqual(one["file"], three["file"])
        self.assertEqual(one["record"], three["record"])
        self.assertEqual(one["findings"], three["findings"])
        self.assertEqual(one["results"], three["results"])
        self.assertEqual(one["unverifiable"], three["unverifiable"])
        self.assertEqual(one["envelope"], three["envelope"])
        # And the run had something to agree on: halves, a chapter asked alone,
        # a citation nobody can look up, and the walk's promises.
        self.assertEqual(
            [row["pass"] for row in three["findings"] if row["id"].endswith("F-001")],
            self.expected_passes(split={"5-6", "9-10"}),
        )
        self.assertIn("envelope-window-9-9-alone.json", three["envelopes"])
        self.assertEqual([row["id"] for row in three["unverifiable"]], ["A-window-7-8-F-002"])
        cited = next(row for row in three["findings"] if row["id"] == "A-window-11-12-F-001")
        self.assertEqual(cited["unresolved_evidence"], ["P-004"], "a window binds as if the walk had not begun")
        walk = json.loads(three["envelopes"]["envelope-schedule-13-16.json"])["task"]["design_scope"]["open_promises"]
        self.assertTrue(walk, "the last schedule pass was handed what the walk left open")


class ASplitWindowGoesBackIntoThePoolTests(PoolFixture):
    def test_a_window_whose_answer_will_not_parse_is_halved_and_its_halves_take_its_place(self):
        provider = self.provider(unreadable={("window", "5-6")}, delay=0.05)
        claim, findings, results, _envelope, _unverifiable = self.audit("AUDIT-POOL", provider)
        halves = [row for row in provider.asked if row["kind"] == "window" and row["part"] in {"5-5", "6-6"}]
        self.assertEqual(sorted(row["part"] for row in halves), ["5-5", "6-6"])
        self.assertTrue(all(row["thread"] != threading.main_thread().name for row in halves), "asked outside the pool")
        self.assertTrue(any(row["beside"] for row in halves), "the halves were asked while no other pass was out")
        self.assertEqual([row["pass"] for row in findings], self.expected_passes(split={"5-6"}))
        # The answer that would not parse is paid for and stays in the results, in
        # its own place: right before its first half's.
        attempt_dir = Path(claim["capsule"]).parent
        sessions = [row["session_id"] for row in results]

        def session(name):
            return "ses-" + hashlib.sha256((attempt_dir / name).read_bytes()).hexdigest()[:12]

        at = sessions.index(session("envelope-window-5-6.json"))
        self.assertEqual(sessions[at - 1], session("envelope-window-3-4.json"))
        self.assertEqual(sessions[at + 1], session("envelope-window-5-5.json"))
        self.assertEqual(sessions[at + 2], session("envelope-window-6-6.json"))


class ALimitInOneWindowTests(PoolFixture):
    def test_a_limit_lets_the_calls_out_finish_and_remember_and_starts_nothing_new(self):
        provider = self.provider(limit={("window", "3-4")}, hold={("window", "1-2"), ("schedule", "1-4")})
        with self.assertRaises(self.bf.ProviderLimitReached):
            self.audit("AUDIT-POOL", provider)
        self.assertEqual(
            sorted((row["kind"], row["part"]) for row in provider.asked),
            [("schedule", "1-4"), ("window", "1-2"), ("window", "3-4")],
            "a pass was started after the limit",
        )
        attempt = self.running_attempt("AUDIT-POOL")
        attempt_dir = self.bf._attempt_dir(self.project, attempt)

        def remembered(name):
            digest = hashlib.sha256((attempt_dir / name).read_bytes()).hexdigest()
            return self.bf._cached_call(self.project, "AUDIT-POOL", {"hash": digest}) is not None

        self.assertTrue(remembered("envelope-window-1-2.json"))
        self.assertTrue(remembered("envelope-schedule-1-4.json"))
        self.assertFalse(remembered("envelope-window-3-4.json"))

        # The retry asks only what the first run did not get back.
        self.bf._set_attempt_failure(self.project, attempt["id"], block=False, reason="provider limit")
        again = self.provider()
        _claim, findings, *_ = self.audit("AUDIT-POOL", again)
        asked = {(row["kind"], row["part"]) for row in again.asked}
        self.assertNotIn(("window", "1-2"), asked)
        self.assertNotIn(("schedule", "1-4"), asked)
        self.assertIn(("window", "3-4"), asked)
        _claim, reference, *_ = self.audit("AUDIT-REFERENCE", self.provider())
        self.assertEqual(findings, reference)

    def test_a_limit_on_the_last_resort_stops_the_audit_instead_of_setting_the_window_aside(self):
        provider = self.provider(
            unreadable={("window", "5-6"), ("window", "5-5")}, limit_alone={("window", "5-5")},
        )
        with self.assertRaises(self.bf.ProviderLimitReached):
            self.audit("AUDIT-POOL", provider)
        self.assertIn("5-5", provider.parts("window", alone=True), "the window was not asked alone")
        self.assertFalse(
            (self.project / f"books/{self.book}/design-audit.json").is_file(),
            "a verdict was written without the window",
        )


if __name__ == "__main__":
    unittest.main()
