import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path


MODULE_PATH = Path(__file__).parents[1] / "scripts" / "book_forge.py"


def load_module():
    spec = importlib.util.spec_from_file_location("book_forge_process", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class DerivedConfigTests(unittest.TestCase):
    """Every call started the operator's ten MCP servers and waited for them; one
    stalled a run for two hours. And the operator's own instruction files reached
    every role's system prompt (M159)."""

    def setUp(self):
        self.bf = load_module()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        base = Path(self.temp.name)
        self.config_home = base / "config"
        self.operator = self.config_home / "opencode"
        self.operator.mkdir(parents=True)
        (self.operator / "AGENTS.md").write_text("OPERATOR-MARKER-GLOBAL-AGENTS\n")
        self.config = self.operator / "opencode.json"
        self.config.write_text(json.dumps({
            "model": "openrouter/deepseek/deepseek-v4.1-flash-1017",
            "provider": {"openrouter": {"options": {"apiKey": "{file:keys/openrouter}"}}},
            "permission": {"edit": "deny"},
            "instructions": ["~/notes/house-rules.md"],
            "agent": {"helper": {"prompt": "{file:~/prompts/helper.md}"}},
            "mcp": {"airtable": {"command": ["npx", "airtable"]}, "linkedin": {"command": ["uvx", "scraper@latest"]}},
        }))
        keys = ("XDG_CONFIG_HOME", "OPENCODE_CONFIG", "OPENCODE_CONFIG_DIR", "OPENCODE_CONFIG_CONTENT",
                "OPENCODE_DISABLE_CLAUDE_CODE", "OPENCODE_DISABLE_PROJECT_CONFIG", "OPENROUTER_API_KEY")
        self._restore = {key: os.environ.get(key) for key in keys}
        for key in keys:
            os.environ.pop(key, None)
        os.environ["XDG_CONFIG_HOME"] = str(self.config_home)
        os.environ["OPENROUTER_API_KEY"] = "sk-must-not-travel"
        self.addCleanup(self._put_back)

    def _put_back(self):
        for key, value in self._restore.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def derived(self, root=None):
        environment = self.bf._opencode_environment(root)
        folder = Path(environment["XDG_CONFIG_HOME"]) / "opencode"
        return environment, json.loads((folder / "opencode.json").read_text())

    def test_the_servers_and_the_instruction_files_are_gone(self):
        _, config = self.derived()
        self.assertNotIn("mcp", config)
        self.assertNotIn("instructions", config)

    def test_the_model_pin_the_provider_and_the_permissions_survive(self):
        _, config = self.derived()
        self.assertEqual(config["model"], "openrouter/deepseek/deepseek-v4.1-flash-1017")
        self.assertEqual(config["permission"], {"edit": "deny"})
        self.assertIn("openrouter", config["provider"])
        self.assertIn("helper", config["agent"])

    def test_the_provider_key_does_not_travel(self):
        environment, _ = self.derived()
        self.assertNotIn("OPENROUTER_API_KEY", environment)

    def test_opencode_reads_the_derived_folder_and_not_the_operator_s(self):
        environment, _ = self.derived()
        folder = Path(environment["XDG_CONFIG_HOME"]) / "opencode"
        self.assertNotEqual(folder, self.operator)
        self.assertFalse((folder / "AGENTS.md").exists())
        self.assertNotIn("OPENCODE_CONFIG", environment)

    def test_claude_code_instruction_files_are_off(self):
        environment, _ = self.derived()
        self.assertEqual(environment["OPENCODE_DISABLE_CLAUDE_CODE"], "1")

    def test_the_title_agent_is_disabled(self):
        _, config = self.derived()
        self.assertEqual(config["agent"]["title"], {"disable": True})

    def test_a_relative_file_reference_still_finds_its_file(self):
        _, config = self.derived()
        key = config["provider"]["openrouter"]["options"]["apiKey"]
        self.assertEqual(key, "{file:" + str(self.operator / "keys" / "openrouter") + "}")
        self.assertEqual(config["agent"]["helper"]["prompt"], "{file:~/prompts/helper.md}")

    def test_the_files_merge_in_opencode_s_order(self):
        (self.operator / "config.json").write_text(json.dumps({"model": "first", "theme": "kept"}))
        extra = Path(self.temp.name) / "extra.jsonc"
        extra.write_text('{\n  // an override, with a comment and trailing commas\n  "permission": {"bash": "ask",},\n}\n')
        os.environ["OPENCODE_CONFIG"] = str(extra)
        _, config = self.derived()
        self.assertEqual(config["model"], "openrouter/deepseek/deepseek-v4.1-flash-1017")
        self.assertEqual(config["theme"], "kept")
        self.assertEqual(config["permission"], {"edit": "deny", "bash": "ask"})

    def test_a_config_that_cannot_be_read_is_left_alone(self):
        self.config.write_text("{ not json")
        environment = self.bf._opencode_environment()
        self.assertEqual(environment["XDG_CONFIG_HOME"], str(self.config_home))
        self.assertEqual(environment["OPENCODE_DISABLE_CLAUDE_CODE"], "1")
        self.assertNotIn("OPENROUTER_API_KEY", environment)

    def test_no_config_at_all_is_not_an_error(self):
        self.config.unlink()
        _, config = self.derived()
        self.assertEqual(config, {"agent": {"title": {"disable": True}}})

    def test_a_project_call_reads_the_project_s_config_and_nothing_above_it(self):
        root = Path(self.temp.name) / "world"
        environment, _ = self.derived(root)
        self.assertEqual(environment["OPENCODE_DISABLE_PROJECT_CONFIG"], "1")
        self.assertEqual(environment["OPENCODE_CONFIG"], str(root / "opencode.json"))
        self.assertEqual(environment["OPENCODE_CONFIG_DIR"], str(root / ".opencode"))


class WallClockTests(unittest.TestCase):
    def setUp(self):
        self.bf = load_module()

    def test_a_process_that_never_answers_is_killed_and_reported(self):
        started = time.monotonic()
        with self.assertRaises(self.bf.OpencodeTimeout) as caught:
            self.bf._run_opencode_process(
                ["sh", "-c", "sleep 60"], cwd=Path.cwd(), env=dict(os.environ), timeout=1.0, what="call for writer"
            )
        self.assertLess(time.monotonic() - started, 20)
        self.assertIn("call for writer", str(caught.exception))

    def test_a_process_that_answers_in_time_comes_back_whole(self):
        result = self.bf._run_opencode_process(
            ["sh", "-c", "echo hello"], cwd=Path.cwd(), env=dict(os.environ), timeout=30.0, what="probe"
        )
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout.strip(), "hello")

    def test_what_the_process_wrote_before_the_clock_ran_out_is_kept(self):
        with self.assertRaises(self.bf.OpencodeTimeout) as caught:
            self.bf._run_opencode_process(
                ["sh", "-c", 'echo \'{"sessionID":"ses_1"}\'; sleep 60'],
                cwd=Path.cwd(), env=dict(os.environ), timeout=2.0, what="call for writer",
            )
        self.assertIn("ses_1", caught.exception.stdout)

    def test_the_whole_group_goes_not_just_the_child(self):
        marker = Path(tempfile.mkdtemp()) / "child-still-alive"
        with self.assertRaises(self.bf.OpencodeTimeout):
            self.bf._run_opencode_process(
                ["sh", "-c", f"(sleep 25; touch {marker}) & sleep 60"],
                cwd=Path.cwd(), env=dict(os.environ), timeout=1.0, what="call for writer",
            )
        time.sleep(3)
        self.assertFalse(marker.exists(), "a grandchild outlived the timeout")

    def test_a_session_id_is_found_in_a_partial_stream(self):
        stream = 'not json\n{"type":"step-start"}\n{"type":"text","sessionID":"ses_42"}\n'
        self.assertEqual(self.bf._session_id_in(stream), "ses_42")

    def test_an_empty_stream_names_no_session(self):
        self.assertIsNone(self.bf._session_id_in(""))
        self.assertIsNone(self.bf._session_id_in("Killed\n"))


class InheritedStdinTests(unittest.TestCase):
    """Seven calls launched from a background script produced zero provider events
    in 900s each, while five replays of the same argv, environment and envelope
    answered in 139-294s. opencode inherited the caller's stdin, and a live pipe
    there is something it waits on. The seventeen chapters written before it were
    protected only by having been launched with `nohup`."""

    def setUp(self):
        self.bf = load_module()

    def _with_a_live_pipe_on_fd_zero(self):
        """Put an open pipe on fd 0, the way a background launcher does."""
        read_end, write_end = os.pipe()
        saved = os.dup(0)
        os.dup2(read_end, 0)

        def restore():
            os.dup2(saved, 0)
            for handle in (saved, read_end, write_end):
                try:
                    os.close(handle)
                except OSError:
                    pass

        self.addCleanup(restore)

    def test_a_child_that_reads_stdin_is_not_left_waiting_on_the_caller_s_pipe(self):
        self._with_a_live_pipe_on_fd_zero()
        started = time.monotonic()
        result = self.bf._run_opencode_process(
            ["sh", "-c", "cat > /dev/null; echo answered"],
            cwd=Path.cwd(), env=dict(os.environ), timeout=20.0, what="call for writer",
        )
        self.assertEqual(result.stdout.strip(), "answered")
        self.assertLess(time.monotonic() - started, 10, "the child waited on a pipe nobody was going to write to")

    def test_the_probes_close_it_too(self):
        seen = []
        original = subprocess.run

        def record(argv, **kwargs):
            seen.append((list(argv), kwargs.get("stdin")))
            return original(["true"], capture_output=True, text=True)

        subprocess.run = record
        self.addCleanup(lambda: setattr(subprocess, "run", original))
        try:
            self.bf._opencode_version("opencode")
        except Exception:
            pass
        self.assertTrue(seen, "the version probe did not run")
        for argv, stdin in seen:
            self.assertEqual(stdin, subprocess.DEVNULL, f"{argv} left stdin inherited")


class TheDeclaredBudgetReachesTheProviderTests(unittest.TestCase):
    """`max_output_tokens` was a number written into the payload and read by the
    model as advice: the request asked the provider for 32000 whatever the role
    declared, so a model could spend the whole ceiling reasoning and have nothing
    left to write. The cap is shared between reasoning and completion — an override
    of 120 came back `output: 56, reasoning: 64` — so the budget cannot be a limit
    on what a role writes. It is made room reasoning cannot take instead."""

    def setUp(self):
        self.bf = load_module()

    def test_the_cap_is_the_providers_own_default_plus_the_role_s_budget(self):
        self.assertEqual(self.bf.OPENCODE_OUTPUT_TOKEN_MAX, 32000)
        for role, (_input, output) in self.bf.ROLE_BUDGETS.items():
            self.assertGreater(output, 0, role)
            self.assertGreater(
                self.bf.OPENCODE_OUTPUT_TOKEN_MAX + output, self.bf.OPENCODE_OUTPUT_TOKEN_MAX,
                f"{role} would be given no room its reasoning cannot take",
            )

    def test_the_override_is_the_variable_opencode_reads(self):
        # Read out of the binary and confirmed live before it was written down.
        self.assertEqual(self.bf.OPENCODE_OUTPUT_TOKEN_MAX_ENV, "OPENCODE_EXPERIMENTAL_OUTPUT_TOKEN_MAX")

    def test_the_effort_ladder_uses_the_key_the_provider_reads(self):
        """`reasoningEffort` is not a key `@openrouter/ai-sdk-provider` knows: it
        travelled as an unknown field and was dropped, so every variant set no
        effort at all, which is why lowering it never helped any role.

        A model whose reasoning is budget-controlled is the exception: OpenCode
        supplies `reasoning.max_tokens` for it, and an effort beside that is
        refused by OpenRouter (M52), so its entry carries no reasoning key."""
        config = self.bf._opencode_config()
        for model_id, entry in config["provider"]["openrouter"]["models"].items():
            if self.bf.CHORUS_MODEL_CONFIGS.get(f"openrouter/{model_id}", {}).get("reasoning_control") == "budget":
                self.assertNotIn("reasoning", entry["options"], model_id)
                self.assertTrue(all(variant == {} for variant in entry["variants"].values()), model_id)
                continue
            self.assertIn("reasoning", entry["options"], model_id)
            self.assertIn("effort", entry["options"]["reasoning"], model_id)
            self.assertNotIn("reasoningEffort", entry["options"], model_id)
            for name, variant in entry.get("variants", {}).items():
                self.assertIn("effort", variant.get("reasoning", {}), f"{model_id}/{name}")
                self.assertNotIn("reasoningEffort", variant, f"{model_id}/{name}")


class TimeoutReportingTests(unittest.TestCase):
    """A timeout after the provider accepted the call may already have been paid
    for, and that is a judgement for a person, not a silent retry."""

    def setUp(self):
        self.bf = load_module()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name) / "world"
        self.bf.init_project(self.project, "World", chorus_models=[])
        self.attempt = self.project / ".book-forge" / "runs" / "RUN-0001" / "attempts" / "ATT-0001"
        self.attempt.mkdir(parents=True)
        self.bf._opencode_binary = lambda: "/bin/true"
        self.bf._verify_opencode_cli = lambda binary: None
        model, variant = self.bf._expected_pin("writer")
        self.probe = json.dumps({"name": "writer", "variant": variant, "model": {"providerID": "openrouter", "modelID": model}})
        self.envelope = self.bf.build_envelope(
            self.project, role="writer", task_capsule={"scope": "test"}, imports=[], state={}, tools=[], max_output_tokens=100
        )

    def _with_call_timing_out(self, stdout):
        calls = []

        def fake(argv, *, cwd, env, timeout, what):
            calls.append(what)
            if "agent probe" in what:
                return subprocess.CompletedProcess(argv, 0, self.probe, "")
            raise self.bf.OpencodeTimeout(what, timeout, stdout, "")

        self.bf._run_opencode_process = fake
        return calls

    def test_a_timeout_before_acceptance_is_retryable(self):
        self._with_call_timing_out("")
        with self.assertRaises(self.bf.BookForgeError) as caught:
            self.bf.run_opencode_role("writer", self.envelope, self.attempt)
        self.assertNotIsInstance(caught.exception, self.bf.ProviderOutcomeUnknown)

    def test_a_timeout_after_acceptance_is_an_unknown_outcome(self):
        self._with_call_timing_out('{"type":"step-start","sessionID":"ses_paid"}\n')
        with self.assertRaises(self.bf.ProviderOutcomeUnknown) as caught:
            self.bf.run_opencode_role("writer", self.envelope, self.attempt)
        self.assertEqual(caught.exception.session_id, "ses_paid")

    def test_the_partial_transcript_is_kept_either_way(self):
        self._with_call_timing_out('{"type":"step-start","sessionID":"ses_paid"}\n')
        with self.assertRaises(self.bf.ProviderOutcomeUnknown):
            self.bf.run_opencode_role("writer", self.envelope, self.attempt)
        self.assertIn("ses_paid", (self.attempt / "provider-events.jsonl").read_text())



FAKE_OPENCODE = r"""#!{python}
import json, os, stat, sys, time

args = sys.argv[1:]
if args[:3] == ["--pure", "debug", "agent"]:
    print(json.dumps({{"name": args[3], "variant": {variant!r}, "model": {{"providerID": "openrouter", "modelID": {model!r}}}}}))
elif args[:1] == ["run"]:
    for event in (
        {{"type": "step_start", "sessionID": "ses_long"}},
        {{"type": "text", "sessionID": "ses_long", "part": {{"text": "the answer"}}}},
        {{"type": "step_finish", "sessionID": "ses_long", "part": {{"reason": "stop", "tokens": {{"input": 1, "output": 1}}, "cost": 0.001}}}},
    ):
        print(json.dumps(event))
elif args[:1] == ["export"]:
    if {export_sleeps}:
        time.sleep(60)
    receipt = {{
        "info": {{"agent": {agent!r}, "tokens": {{"input": 51234, "output": 2345}}, "cost": 0.0421}},
        "messages": [{{"role": "assistant", "text": "x" * 1000}} for _ in range(150)],
    }}
    data = json.dumps(receipt).encode()
    # opencode 1.18.32 stops a piped export at about 64 KB; written to a file it is whole.
    if stat.S_ISFIFO(os.fstat(1).st_mode):
        data = data[:65536]
    os.write(1, data)
"""


class TranscriptExportTests(unittest.TestCase):
    """`opencode export` read through a pipe stops at about 64 KB and does not parse,
    so 430 of 508 calls on this machine recorded cost from the last event and never
    checked which agent answered. The export goes to a file in the attempt directory."""

    def setUp(self):
        self.bf = load_module()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name) / "world"
        self.bf.init_project(self.project, "World", chorus_models=[])
        self.attempt = self.project / ".book-forge" / "runs" / "RUN-0001" / "attempts" / "ATT-0001"
        self.attempt.mkdir(parents=True)
        self.bf._verify_opencode_cli = lambda binary: None
        self.envelope = self.bf.build_envelope(
            self.project, role="writer", task_capsule={"scope": "test"}, imports=[], state={}, tools=[], max_output_tokens=100
        )

    def _fake(self, *, agent="writer", export_sleeps=False):
        model, variant = self.bf._expected_pin("writer")
        script = Path(self.temp.name) / "opencode"
        script.write_text(FAKE_OPENCODE.format(
            python=sys.executable, model=model, variant=variant, agent=agent, export_sleeps=export_sleeps,
        ))
        script.chmod(0o755)
        self.bf._opencode_binary = lambda: str(script)

    def test_an_export_longer_than_a_pipe_reaches_the_receipt_whole(self):
        self._fake()
        result = self.bf.run_opencode_role("writer", self.envelope, self.attempt)
        self.assertEqual(result["session_export"], "complete")
        self.assertEqual(result["cost"], 0.0421, "the cost is the session's, not the last event's")
        self.assertEqual(result["tokens"], {"input": 51234, "output": 2345})
        self.assertGreater(len(json.loads((self.attempt / "session-export.json").read_text())["messages"]), 100)

    def test_a_receipt_naming_another_agent_fails_the_call(self):
        self._fake(agent="build")
        with self.assertRaises(self.bf.BookForgeError) as caught:
            self.bf.run_opencode_role("writer", self.envelope, self.attempt)
        self.assertIn("OpenCode fell back from writer to build", str(caught.exception))

    def test_an_export_that_does_not_come_back_falls_back_to_the_events(self):
        self._fake(export_sleeps=True)
        self.bf.OPENCODE_PROBE_TIMEOUT = 3
        result = self.bf.run_opencode_role("writer", self.envelope, self.attempt)
        self.assertEqual(result["session_export"], "truncated-fallback-to-events")
        self.assertEqual(result["text"], "the answer")
        self.assertEqual(result["cost"], 0.001)


if __name__ == "__main__":
    unittest.main()
