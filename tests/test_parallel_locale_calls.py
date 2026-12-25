"""M177: the calls of one locale read run side by side (every slice, and the second
reader beside the first), and so do the reviser's slices. Each call has its own
task, the plan stays on the calling thread, and the rows and pieces are joined in
paragraph order, so a read gives the same rows with a pool of three as with one."""
import json
import re
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from test_translation_review import TranslationReviewFixture

MISTRAL = "openrouter/mistralai/mistral-5-flash"
# A title and 36 paragraphs: four slices of twelve, the last holding paragraph 37 alone.
CHAPTER = "# Titolo\n\n" + "\n\n".join(f"Paragrafo {n}: la chiatta contava le lampade." for n in range(1, 37))
SLICES = ["paragraphs 1 to 12 of 4", "paragraphs 13 to 24 of 4", "paragraphs 25 to 36 of 4", "paragraphs 37 to 37 of 4"]


def first_paragraph(task):
    """The number of the first paragraph a call was shown."""
    named = re.match(r"paragraphs (\d+) to", str(task.get("passage") or ""))
    return int(named.group(1)) if named else 1


class Clocked:
    """A locale reader and reviser that record when each call ran, on which task, and how many ran at once.

    The reader stumbles on the first paragraph it is shown, and on the second reader's
    pin on the first two, so its first row repeats the first read's and is dropped.
    `slow` maps a first paragraph to the seconds its first read takes, which makes the
    answers come back out of order; `barrier` holds that many calls until all have
    started; `fail` names the first paragraph whose first read raises.
    """

    def __init__(self, *, pause=0.02, slow=None, barrier=0, fail=None):
        self.pause, self.slow, self.fail = pause, dict(slow or {}), fail
        self.barrier = threading.Barrier(barrier, timeout=20) if barrier else None
        self.lock = threading.Lock()
        self.started = 0
        self.running = 0
        self.peak = 0
        self.calls = []

    def answer(self, role, envelope, attempt_dir, model=None):
        task = envelope["payload"]["task"]
        capsule = json.loads((Path(attempt_dir) / "capsule.json").read_text())
        with self.lock:
            index = self.started
            self.started += 1
            self.running += 1
            self.peak = max(self.peak, self.running)
        try:
            if self.barrier is not None and index < self.barrier.parties:
                self.barrier.wait()
            first = first_paragraph(task)
            time.sleep(self.slow.get(first, self.pause) if not model else self.pause)
            if self.fail == first and not model and role == "locale-reader":
                raise RuntimeError(f"the endpoint went away on paragraph {first}")
            if role == "locale-reader":
                text = task["translated_markdown"]
                paragraphs = text.split("\n\n")
                quoted = paragraphs[:2] if model else paragraphs[:1]
                value = {"summary": "letto", "followed": True, "stumbles": [
                    {"sentence": sentence, "why": "non si legge", "severity": "warning", "natural": False}
                    for sentence in quoted
                ]}
            else:
                value = {"revised_markdown": task["chapter_markdown"].replace("Paragrafo", "Capoverso"), "changed": []}
            return {
                "text": json.dumps(value), "provider": "openrouter",
                "model": model.split("/", 1)[1] if model else envelope["payload"]["model"],
                "variant": envelope["payload"]["variant"], "session_id": f"ses-{index}",
                "tokens": {"input": envelope["estimated_input_tokens"], "output": 50},
                "cost": 0.0, "latency_ms": 1, "finish": "stop",
            }
        finally:
            with self.lock:
                self.running -= 1
                self.calls.append({
                    "task": capsule["task"]["id"], "role": role, "second": bool(model),
                    "first": first_paragraph(task), "passage": task.get("passage"),
                    "asked": task.get("asked"), "ended": time.monotonic(), "index": index,
                })

    def __call__(self, role, envelope, attempt_dir):
        return self.answer(role, envelope, attempt_dir)


class ClockedTwo(Clocked):
    """The same, able to be asked on another model: the second reader reads beside the first (M167)."""

    def __call__(self, role, envelope, attempt_dir, variant=None, model=None):
        return self.answer(role, envelope, attempt_dir, model=model)


class ParallelLocaleFixture(TranslationReviewFixture):
    def workers(self, count):
        config = json.loads((self.project / "book-forge.yaml").read_text())
        config.setdefault("translation", {})["call_workers"] = count
        (self.project / "book-forge.yaml").write_text(json.dumps(config, indent=2, sort_keys=True) + "\n")

    def read(self, runner, text=CHAPTER, **kwargs):
        unread: list[str] = []
        found = self.bf._ask_locale_reader(self.project, self.book, "it", "CH-0001", text, "stile", runner, unread, **kwargs)
        return found, unread

    def attempts(self):
        return json.loads((self.project / ".book-forge" / "plan.json").read_text())["attempts"]


class TheReadsRunSideBySideTests(ParallelLocaleFixture):
    def test_a_chapters_reads_overlap_with_a_pool_of_three(self):
        self.workers(3)
        # Three calls held until all three have started: only a pool of three gets past it.
        runner = Clocked(barrier=3)
        found, unread = self.read(runner)
        self.assertEqual(unread, [])
        self.assertEqual(len(runner.calls), 4)
        self.assertEqual(runner.peak, 3)
        self.assertEqual(len(found), 4, "one stumble from each slice")

    def test_with_one_worker_the_calls_run_one_after_another(self):
        self.workers(1)
        runner = Clocked(pause=0.05)
        self.read(runner)
        self.assertEqual(runner.peak, 1)
        self.assertEqual([call["first"] for call in runner.calls], [1, 13, 25, 37])

    def test_the_rows_and_their_order_are_the_same_either_way(self):
        # The first slice's first read is the slowest call, so the pool's answers
        # come back in another order than the calls were made.
        rows = {}
        for count in (1, 3):
            self.workers(count)
            runner = ClockedTwo(slow={1: 0.4})
            rows[count], unread = self.read(runner)
            self.assertEqual(unread, [])
            if count == 3:
                ended = [call["index"] for call in sorted(runner.calls, key=lambda call: call["ended"])]
                self.assertNotEqual(ended, sorted(ended), "the answers came back out of order")
                self.assertGreater(runner.peak, 1)
        self.assertEqual(rows[3], rows[1])
        # Each slice's first read, then the second reader's row the first did not
        # raise; the last slice is one paragraph, which the first read already quotes.
        self.assertEqual(
            [row["translated"].split(":")[0] for row in rows[3]],
            ["# Titolo", "Paragrafo 1", "Paragrafo 12", "Paragrafo 13", "Paragrafo 24", "Paragrafo 25", "Paragrafo 36"],
        )
        self.assertEqual([row.get("read") for row in rows[3]], [None, "second"] * 3 + [None])
        self.assertEqual([row["id"] for row in rows[3]], [f"R-{n:02d}" for n in range(1, 8)])

    def test_each_concurrent_call_claims_its_own_task(self):
        self.workers(3)
        runner = ClockedTwo(barrier=3)
        self.read(runner)
        base = f"LOCREAD-{self.book}-CH-0001-it"
        expected = {f"{base}-P{first}-R{reader}" for first in (1, 13, 25, 37) for reader in (1, 2)}
        tasks = [call["task"] for call in runner.calls]
        self.assertEqual(len(tasks), 8)
        self.assertEqual(set(tasks), expected, "one task to a call")
        self.assertEqual({call["task"] for call in runner.calls if call["second"]}, {task for task in expected if task.endswith("-R2")})
        attempts = [row for row in self.attempts() if str(row["task"]).startswith(base)]
        self.assertEqual(sorted(row["task"] for row in attempts), sorted(expected))
        self.assertEqual({row["state"] for row in attempts}, {"released"})

    def test_a_bake_off_derives_its_tasks_from_its_own_id(self):
        self.workers(3)
        runner = ClockedTwo()
        self.read(runner, task_id="BAKEREAD-x-CH-0001-it", second_reader=False)
        self.assertEqual(sorted(call["task"] for call in runner.calls), sorted(f"BAKEREAD-x-CH-0001-it-P{n}-R1" for n in (1, 13, 25, 37)))

    def test_a_failed_slice_leaves_the_other_slices_findings(self):
        self.workers(3)
        runner = Clocked(fail=13)
        found, unread = self.read(runner)
        self.assertEqual([row["translated"].split(":")[0] for row in found], ["# Titolo", "Paragrafo 24", "Paragrafo 36"])
        self.assertEqual([row["id"] for row in found], ["R-01", "R-02", "R-03"])
        (reason,) = unread
        self.assertIn("paragraph 13", reason)
        failed = [row for row in self.attempts() if row["task"].endswith("-P13-R1")]
        self.assertEqual([row["state"] for row in failed], ["validation_failed"])
        others = [row for row in self.attempts() if row["task"].startswith("LOCREAD-") and not row["task"].endswith("-P13-R1")]
        self.assertEqual({row["state"] for row in others}, {"released"})


class AReReadOverMostOfTheChapterTests(ParallelLocaleFixture):
    def reread(self, runner, changed):
        unread: list[str] = []
        found, window = self.bf._locale_reread(
            self.project, self.book, "it", "CH-0001", CHAPTER, changed, "stile", "", runner, unread,
        )
        return found, window, unread

    def test_a_re_read_over_most_of_the_chapter_makes_the_ordinary_reads_calls(self):
        self.workers(3)
        # Six runs of three paragraphs, where an ordinary read of the chapter is four slices.
        changed = [2, 8, 14, 20, 26, 32]
        self.assertEqual(len(self.bf._reread_runs(changed, 37, self.bf.LOCALE_SLICE_PARAGRAPHS)), 6)
        runner = Clocked()
        found, window, unread = self.reread(runner, changed)
        self.assertEqual(unread, [])
        self.assertEqual(window, set(range(1, 38)), "the merge sees the whole chapter read")
        self.assertEqual(sorted(call["passage"] for call in runner.calls), SLICES)
        asked = {call["first"]: call["asked"] for call in runner.calls}
        self.assertEqual(asked[1], ["stumbles", "unidentified"], "the ordinary read asks about names")
        self.assertEqual(asked[13], ["stumbles"])
        # A whole read replaces every earlier finding, as an ordinary read does.
        stale = [{"id": "R-01", "kind": "readability", "translated": "Paragrafo 5: la chiatta contava le lampade."}]
        merged = self.bf._merge_reread(stale, found, window, CHAPTER, CHAPTER)
        self.assertEqual(merged, found)

    def test_a_re_read_with_fewer_runs_than_slices_reads_only_them_side_by_side(self):
        self.workers(3)
        runner = Clocked(barrier=3)
        found, window, unread = self.reread(runner, [2, 14, 26])
        self.assertEqual(unread, [])
        self.assertEqual(window, {1, 2, 3, 13, 14, 15, 25, 26, 27})
        self.assertEqual(sorted(call["passage"] for call in runner.calls), [
            "paragraphs 1 to 3 of 37", "paragraphs 13 to 15 of 37", "paragraphs 25 to 27 of 37",
        ])
        self.assertEqual({tuple(call["asked"]) for call in runner.calls}, {("stumbles",)})
        self.assertEqual(runner.peak, 3)
        self.assertEqual([row["translated"].split(":")[0] for row in found], ["# Titolo", "Paragrafo 12", "Paragrafo 24"])


class TheReviserSlicesRunSideBySideTests(ParallelLocaleFixture):
    def test_the_revisers_pieces_are_joined_in_order(self):
        self.workers(3)
        source = "# Title\n\n" + "\n\n".join(f"Paragraph {n}: the barge counted the lamps." for n in range(1, 37))
        value = {"translated_markdown": CHAPTER, "glossary_updates": [], "boundary": "La sera finisce."}
        # The first slice is the slowest, so its piece comes back last.
        runner = Clocked(slow={1: 0.4}, barrier=3)
        with mock.patch.object(self.bf, "_translation_validation", return_value=[]):
            rewritten = self.bf._rewrite_in_locale(
                self.project, self.book, "it", "CH-0001", self.contract, source, value, runner=runner,
            )
        self.assertIsNotNone(rewritten)
        self.assertEqual(rewritten["translated_markdown"], CHAPTER.replace("Paragrafo", "Capoverso"))
        self.assertEqual(runner.peak, 3)
        ended = [call["first"] for call in sorted(runner.calls, key=lambda call: call["ended"])]
        self.assertEqual(ended[-1], 1, "the first piece came back last and was joined first")
        base = f"LOCREV-{self.book}-CH-0001-it"
        self.assertEqual(sorted(call["task"] for call in runner.calls), sorted(f"{base}-P{n}" for n in (1, 13, 25, 37)))
        record = json.loads((self.locale_root / "revisions" / "CH-0001.json").read_text())
        self.assertEqual((record["asked"], record["unrevised"], record["applied"]), (4, [], True))


class TheSettingTests(ParallelLocaleFixture):
    def test_three_by_default_one_at_least_and_never_past_the_claims_left(self):
        self.assertEqual(self.bf._call_workers_setting({}), 3)
        self.assertEqual(self.bf._call_workers_setting({"translation": {"call_workers": 1}}), 1)
        for wrong in (0, -2, "3", True, 2.5):
            with self.assertRaisesRegex(self.bf.BookForgeError, "translation.call_workers"):
                self.bf._call_workers_setting({"translation": {"call_workers": wrong}})
        self.workers(8)
        plan = self.bf._load_plan(self.project)
        held = {**plan, "attempts": [{"state": "running"}, {"state": "promotion_pending"}, {"state": "released"}]}
        with mock.patch.object(self.bf, "_load_plan", return_value=held):
            self.assertEqual(self.bf._call_workers(self.project), 2, "four claims at once, two already held")

    def test_translate_refuses_a_wrong_setting_before_any_call(self):
        self.workers(0)
        runner = Clocked()
        with self.assertRaisesRegex(self.bf.BookForgeError, "translation.call_workers"):
            self.translate(runner)
        self.assertEqual(runner.calls, [])


if __name__ == "__main__":
    unittest.main()
