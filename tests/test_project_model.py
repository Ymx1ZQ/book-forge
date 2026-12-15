"""M148: a project's `model` moves its roles, and the pivotal variant briefs give way to its style.

Moving a project from one DeepSeek release to the next by its `model` key and
`runtime sync` left every role where it was: the key was read by nothing. The
pivotal variant A brief asked for "intimate restraint, subtext", a register,
beside style directives asking for feelings named openly.
"""

import json
import tempfile
import unittest
from pathlib import Path

from test_pivotal import PivotalProvider, PivotalTests
from test_pivotal_marked import load_design_module

OLD = "openrouter/deepseek/deepseek-v4.1-flash-1017"
NEW = "openrouter/deepseek/deepseek-v4.1-flash-1214"


class PinTests(unittest.TestCase):
    def setUp(self):
        self.bf = load_design_module()

    def test_every_role_on_the_engine_model_follows_the_project(self):
        config = {"model": NEW}
        for role in self.bf.ROLE_SPECS:
            model, _ = self.bf._role_pin(config, role)
            if self.bf._role_pin({}, role)[0] == OLD:
                self.assertEqual(model, NEW, role)
            else:
                self.assertEqual(model, self.bf._role_pin({}, role)[0], role)
        self.assertEqual(self.bf._role_pin(config, "writer"), (NEW, self.bf.ROLE_SPECS["writer"][1]))

    def test_a_role_override_still_wins(self):
        config = {"model": NEW, "roles": {"writer": {"model": "openrouter/google/gemini-4-hydrogen", "variant": "high"}}}
        self.assertEqual(self.bf._role_pin(config, "writer"), ("openrouter/google/gemini-4-hydrogen", "high"))
        self.assertEqual(self.bf._role_pin(config, "reviser")[0], NEW)

    def test_a_short_name_is_accepted_and_an_unknown_model_refused(self):
        self.assertEqual(self.bf._role_pin({"model": "deepseek-v4.1-flash-1214"}, "designer")[0], NEW)
        with self.assertRaises(self.bf.BookForgeError) as raised:
            self.bf._role_pin({"model": "openrouter/acme/none-1"}, "designer")
        self.assertIn("book-forge.yaml model", str(raised.exception))

    def test_a_step_the_project_model_lacks_becomes_its_operating_point(self):
        model = "openrouter/google/gemini-4-hydrogen"
        self.assertEqual(self.bf.ROLE_SPECS["judge"][1], "max")
        self.assertEqual(self.bf._role_pin({"model": model}, "judge"), (model, "high"))

    def test_no_model_key_keeps_the_engine_pin(self):
        self.assertEqual(self.bf._role_pin({}, "writer")[0], OLD)

    def test_the_runtime_config_leads_with_the_project_model(self):
        config = self.bf._opencode_config(None, {"model": NEW, "chorus": {"models": []}})
        self.assertEqual(config["model"], f"{NEW}")
        self.assertEqual(config["small_model"], f"{NEW}")


class ProjectTests(unittest.TestCase):
    def setUp(self):
        self.bf = load_design_module()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.project = Path(temp.name) / "world"
        self.bf.init_project(self.project, "World", chorus_models=[])
        self.config_path = self.project / "book-forge.yaml"
        config = json.loads(self.config_path.read_text())
        config["model"] = NEW
        self.config_path.write_text(json.dumps(config))

    def test_sync_writes_every_agent_on_the_project_model(self):
        result = self.bf.sync_runtime(self.project)
        self.assertEqual(result["model"], NEW)
        self.assertEqual(result["roles"]["writer"]["model"], NEW)
        writer = (self.project / ".opencode" / "agents" / "writer.md").read_text()
        self.assertIn(f"model: {NEW}", writer)
        self.assertEqual(json.loads((self.project / "opencode.json").read_text())["model"], NEW)

    def test_init_again_does_not_refuse_a_project_that_moved_its_model(self):
        self.assertEqual(self.bf.init_project(self.project, "World")["created"], False)


class BriefTests(unittest.TestCase):
    def setUp(self):
        self.bf = load_design_module()

    def test_the_default_briefs_name_no_register(self):
        briefs = self.bf._pivot_variant_briefs({})
        self.assertEqual(list(briefs), ["A", "B"])
        for word in ("restraint", "subtext", "interior", "intimate", "contrast"):
            self.assertNotIn(word, " ".join(briefs.values()).lower())

    def test_a_project_sets_its_own(self):
        briefs = self.bf._pivot_variant_briefs({"pivotal": {"variant_briefs": {"A": "A confession at the table."}}})
        self.assertEqual(briefs["A"], "A confession at the table.")
        self.assertEqual(briefs["B"], self.bf.PIVOT_VARIANT_BRIEFS["B"])

    def test_bad_briefs_are_refused(self):
        for value in ({"C": "x"}, {"A": ""}, {"A": "same", "B": "same"}, ["x"]):
            with self.assertRaises(self.bf.BookForgeError, msg=value):
                self.bf._pivot_variant_briefs({"pivotal": {"variant_briefs": value}})

    def test_the_writer_is_told_the_style_wins_over_the_brief(self):
        prompt = (Path(self.bf.__file__).resolve().parents[1] / "assets" / "prompts" / "writer.md").read_text()
        self.assertIn("`variant_brief`", prompt)
        self.assertIn("where the brief seems to ask for another register, they win", prompt)


class BriefReachesTheWriterTests(PivotalTests):
    def test_the_project_brief_reaches_the_variant(self):
        path = self.project / "book-forge.yaml"
        config = json.loads(path.read_text())
        config["pivotal"] = {"variant_briefs": {"A": "A confession at the table.", "B": "A door is locked from outside."}}
        path.write_text(json.dumps(config))
        seen = []

        class Recording(PivotalProvider):
            def __call__(inner, role, envelope, attempt_dir):
                if role == "writer":
                    seen.append(envelope["payload"]["task"]["variant_brief"])
                return PivotalProvider.__call__(inner, role, envelope, attempt_dir)

        self.bf.produce_pivotal_chapter(self.project, self.book, "CH-0001", provider=Recording())
        self.assertEqual(sorted(seen), ["A confession at the table.", "A door is locked from outside."])


for name in dir(PivotalTests):
    if name.startswith("test_") and name != "test_the_project_brief_reaches_the_variant":
        setattr(BriefReachesTheWriterTests, name, None)


if __name__ == "__main__":
    unittest.main()
