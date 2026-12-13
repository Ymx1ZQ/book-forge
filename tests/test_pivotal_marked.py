"""M145: a chapter the designer marks pivotal is drafted through the pivotal workflow.

The designer wrote `"pivotal": true` into six contracts; the run sent each to the
pivotal workflow, which accepted only a label and stopped the book at its first
chapter. The workflow also stopped at the first blind draft that failed the writer
checks, where an ordinary draft is asked again once with the error.
"""

import json
import unittest

from test_book_design import proposal
from test_book_design import load_module as load_design_module
from test_pivotal import PivotalProvider, PivotalTests, prose

import tempfile
from pathlib import Path


class ShortOnceProvider(PivotalProvider):
    """Writes variant `short` too short `times` times, then as asked."""

    def __init__(self, short="A", times=1):
        super().__init__()
        self.short = short
        self.times = times
        self.variant_tasks = []

    def __call__(self, role, envelope, attempt_dir):
        result = super().__call__(role, envelope, attempt_dir)
        if role == "writer":
            task = envelope["payload"]["task"]
            label = "A" if "intimate" in task["variant_brief"] else "B"
            with self.lock:
                self.variant_tasks.append((label, task))
                if label == self.short and self.times:
                    self.times -= 1
                    payload = json.loads(result["text"])
                    payload["prose_markdown"] = "# Finale\n\n" + " ".join(["glass"] * 40)
                    result["text"] = json.dumps(payload)
        return result


class MarkedTrueTests(PivotalTests):
    """The pivotal tests, on a contract marked `true` instead of with a label."""

    def setUp(self):
        super().setUp()
        path = self.project / f"books/{self.book}/chapters/CH-0001.json"
        contract = json.loads(path.read_text())
        contract["pivotal"] = True
        path.write_text(json.dumps(contract))


class PredicateTests(unittest.TestCase):
    def test_a_label_or_true_is_pivotal_and_nothing_else_is(self):
        bf = load_design_module()
        for value in (True, "opener", "finale", "user-selected"):
            self.assertTrue(bf._is_pivotal({"pivotal": value}), value)
        for value in (None, False, "", "yes", 1, "turning point"):
            self.assertFalse(bf._is_pivotal({"pivotal": value}), value)


class DesignCheckTests(unittest.TestCase):
    def setUp(self):
        self.bf = load_design_module()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name) / "world"
        self.bf.init_project(self.project, "World", chorus_models=[])
        self.book = self.bf.add_book(self.project, "A")["id"]

    def codes(self, pivotal):
        value = proposal()
        value["chapters"][0]["pivotal"] = pivotal
        return [row["code"] for row in self.bf.validate_book_design(self.project, self.book, value) if row["severity"] == "blocking"]

    def test_any_other_value_is_blocking(self):
        self.assertIn("chapter.pivotal-value", self.codes("turning point"))
        self.assertIn("chapter.pivotal-value", self.codes(1))

    def test_null_true_and_a_label_pass(self):
        for value in (None, True, "climax"):
            self.assertNotIn("chapter.pivotal-value", self.codes(value), value)

    def test_the_designer_is_told_what_the_field_holds(self):
        prompt = (Path(self.bf.__file__).resolve().parents[1] / "assets" / "prompts" / "designer.md").read_text()
        self.assertIn("`pivotal` is `null` for an ordinary chapter", prompt)


class VariantRetryTests(PivotalTests):
    def test_a_variant_that_fails_the_checks_is_asked_again_with_the_error(self):
        provider = ShortOnceProvider(short="A", times=1)
        result = self.bf.produce_pivotal_chapter(self.project, self.book, "CH-0001", provider=provider)
        self.assertEqual(result["state"], "closed")
        labels = [label for label, _ in provider.variant_tasks]
        self.assertEqual(sorted(labels), ["A", "A", "B"])
        retried = provider.variant_tasks[-1]
        self.assertEqual(retried[0], "A")
        self.assertIn("word count", retried[1]["repair"]["validation_error"])

    def test_a_variant_that_fails_twice_stops_and_keeps_the_other(self):
        provider = ShortOnceProvider(short="B", times=2)
        with self.assertRaises(self.bf.BookForgeError) as caught:
            self.bf.produce_pivotal_chapter(self.project, self.book, "CH-0001", provider=provider)
        self.assertIn("blocked after one repair", str(caught.exception))
        self.assertIn("variant B", str(caught.exception))
        self.assertTrue((self.project / f"books/{self.book}/work/CH-0001/variants/A/draft.md").is_file())
        self.assertFalse((self.project / f"books/{self.book}/work/CH-0001/variants/B/draft.md").exists())
        # Asked again, only the failed variant is drafted: the kept one is read from disk.
        provider = PivotalProvider()
        result = self.bf.produce_pivotal_chapter(self.project, self.book, "CH-0001", provider=provider)
        self.assertEqual(result["state"], "closed")
        self.assertEqual(provider.calls.count("writer"), 1)

    def test_the_variants_read_the_previous_chapter_tail(self):
        state_path = self.project / f"books/{self.book}/state.yaml"
        state = json.loads(state_path.read_text())
        state["previous_chapter_tail"] = "She closed the door on the tide."
        state_path.write_text(json.dumps(state))
        seen = []
        provider = PivotalProvider()
        original = provider.__call__

        def recording(role, envelope, attempt_dir):
            if role == "writer":
                seen.append(json.dumps(envelope["payload"]))
            return original(role, envelope, attempt_dir)

        self.bf.produce_pivotal_chapter(self.project, self.book, "CH-0001", provider=recording)
        self.assertEqual(len(seen), 2)
        self.assertTrue(all("She closed the door on the tide." in text for text in seen))


for name in [name for name in dir(PivotalTests) if name.startswith("test_")]:
    if name in vars(VariantRetryTests):
        continue
    setattr(VariantRetryTests, name, None)

del PivotalTests


if __name__ == "__main__":
    unittest.main()
