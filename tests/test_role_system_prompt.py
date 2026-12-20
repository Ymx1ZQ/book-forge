"""What a role call sends as its system prompt (M159).

A role's agent file is its system prompt: opencode puts the agent body first and
its own environment block after it. Before this, the body was one line naming
the role, the craft rules travelled inside every envelope, and opencode added the
operator's own instruction files after the environment block: the global
`AGENTS.md`, `~/.claude/CLAUDE.md`, and an `AGENTS.md`, `CLAUDE.md` or
`CONTEXT.md` found above the project.
"""

import contextlib
import hashlib
import http.server
import importlib.util
import io
import json
import os
import re
import shutil
import signal
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path


MODULE_PATH = Path(__file__).parents[1] / "scripts" / "book_forge.py"
PROMPTS = Path(__file__).parents[1] / "assets" / "prompts"
OPENCODE = shutil.which("opencode")
ANSWER = '{"prose_markdown":"# A\\n\\nMara opened the log.","beat_map":[],"consequences":[]}'
# Written into the operator's files of the test home. None may reach a request.
MARKERS = {
    "global AGENTS.md": "OPERATOR-MARKER-GLOBAL-AGENTS",
    "home CLAUDE.md": "OPERATOR-MARKER-HOME-CLAUDE",
    "parent AGENTS.md": "OPERATOR-MARKER-PARENT-AGENTS",
    "parent CLAUDE.md": "OPERATOR-MARKER-PARENT-CLAUDE",
    "parent CONTEXT.md": "OPERATOR-MARKER-PARENT-CONTEXT",
}
ENVIRONMENT_BLOCK = re.compile(
    r"You are powered by the model named \S+\. The exact model ID is \S+\n"
    r"Here is some useful information about the environment you are running in:\n"
    r"<env>\n(?:  [^\n]*\n)+</env>"
)


def load_module():
    spec = importlib.util.spec_from_file_location("book_forge_system_prompt", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def sha256(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class FakeChatServer:
    """An OpenAI-compatible chat endpoint on localhost that records every request.

    opencode's provider asks with `stream: true` and reads server-sent events: a
    chunk per delta, a last chunk with the finish reason and the usage, then
    `[DONE]`. An endpoint that answers with plain JSON leaves the call waiting.
    """

    def __init__(self, answer=ANSWER):
        self.requests = []
        lock = threading.Lock()
        requests = self.requests

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.0"

            def log_message(self, *args):
                pass

            def do_GET(self):
                body = b'{"data":[]}'
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):
                raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                try:
                    body = json.loads(raw)
                except ValueError:
                    body = {"raw": raw.decode("utf-8", "replace")}
                with lock:
                    requests.append({"path": self.path, "body": body})
                model = body.get("model", "fake") if isinstance(body, dict) else "fake"
                chunks = [
                    {"id": "fake", "object": "chat.completion.chunk", "created": int(time.time()), "model": model,
                     "choices": [{"index": 0, "delta": {"role": "assistant", "content": answer}, "finish_reason": None}]},
                    {"id": "fake", "object": "chat.completion.chunk", "created": int(time.time()), "model": model,
                     "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
                     "usage": {"prompt_tokens": 10, "completion_tokens": 2, "total_tokens": 12}},
                ]
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                for chunk in chunks:
                    self.wfile.write(b"data: " + json.dumps(chunk).encode() + b"\n\n")
                self.wfile.write(b"data: [DONE]\n\n")
                self.wfile.flush()

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def system_text(request):
    """The system message of a recorded request, as one string."""
    parts = []
    for message in request["body"].get("messages") or []:
        if message.get("role") != "system":
            continue
        content = message.get("content")
        if isinstance(content, str):
            parts.append(content)
        else:
            parts.extend(str(part.get("text") or "") for part in content)
    return "\n".join(parts)


class AgentPromptTests(unittest.TestCase):
    """The roles that write or revise prose run on a writing system prompt."""

    def setUp(self):
        self.bf = load_module()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name) / "world"
        self.bf.init_project(self.project, "World", chorus_models=[])

    def body(self, role):
        text = (self.project / ".opencode" / "agents" / f"{role}.md").read_text(encoding="utf-8")
        return text.split("\n---\n", 1)[1].strip()

    def test_each_prose_agent_runs_on_its_family_s_system_prompt(self):
        for role, name in (("writer", "writer.md"), ("reviser", "reviser.md"),
                           ("translator", "translator.md"), ("locale-reviser", "locale-reviser.md")):
            with self.subTest(role=role):
                system = (PROMPTS / "system" / name).read_text(encoding="utf-8").strip()
                self.assertEqual(self.body(role), self.bf._agent_prompt(role))
                self.assertTrue(self.body(role).endswith(system))
                self.assertTrue(self.body(role).startswith(f"You are the Book Forge {role} role."))

    def test_a_candidate_runs_on_the_system_prompt_of_the_role_it_stands_in_for(self):
        model = self.bf._project_model(self.bf._project_config(self.project))
        for namer, base in ((self.bf._writer_candidate_name, "writer"), (self.bf._translator_candidate_name, "translator"),
                            (self.bf._reviser_candidate_name, "locale-reviser")):
            with self.subTest(base=base):
                self.assertEqual(self.body(namer(model)), self.bf._agent_prompt(base))

    def test_a_role_that_writes_no_prose_keeps_its_one_line(self):
        for role in ("technical-editor", "cold-reader", "continuity-reviser", "judge"):
            with self.subTest(role=role):
                self.assertIsNone(self.bf._system_prompt(role))
                self.assertEqual(
                    self.body(role),
                    f"You are the Book Forge {role} role. Return only the task's requested output contract. "
                    "You have no tools and must not assume context outside the supplied envelope.",
                )

    def test_the_moved_rules_are_not_sent_twice(self):
        moved = {
            "writer.md": ("How to write it.", "Prefer the thing to the statement about the thing"),
            "reviser.md": ("use the em dash at most once per 1,000 words", "An em dash is never spaced"),
            "passage-reviser.md": ("use the em dash at most once per 1,000 words", "An em dash is never spaced"),
            "translator.md": ("Punctuation that marks speech, interruption and suspension", "Do not let a reader lose who acts"),
            "passage-translator.md": ("Three rules from the translator", "not turned into a definite article"),
            "locale-reviser.md": ("You write in one language", "## What you must not change"),
        }
        for name, phrases in moved.items():
            text = (PROMPTS / name).read_text(encoding="utf-8")
            for phrase in phrases:
                with self.subTest(prompt=name, phrase=phrase):
                    self.assertNotIn(phrase, text)

    def test_what_each_call_is_given_stays_in_the_envelope(self):
        for name, phrase in (
            ("writer.md", "The task may carry `withheld`"),
            ("writer.md", '{"prose_markdown":"...'),
            ("passage-reviser.md", "Revise only the paragraphs the notes point at"),
            ("translator.md", "never where a paragraph ends"),
            ("passage-translator.md", "Translate the paragraphs of a chapter whose source changed"),
            ("locale-reviser.md", "The capsule may carry `findings`"),
        ):
            with self.subTest(prompt=name):
                self.assertIn(phrase, (PROMPTS / name).read_text(encoding="utf-8"))


class SystemPromptHashTests(unittest.TestCase):
    """A changed system prompt is a changed question: it is never answered from cache."""

    def setUp(self):
        self.bf = load_module()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name) / "world"
        self.bf.init_project(self.project, "World", chorus_models=[])

    def envelope(self, role="writer", prompt_role=None):
        return self.bf.build_envelope(
            self.project, role=role, prompt_role=prompt_role, task_capsule={"chapter": "CH-0001"},
            imports=[], state={}, tools=[], max_output_tokens=1000,
        )

    def test_the_envelope_names_the_agent_prompt_it_runs_on(self):
        payload = self.envelope()["payload"]
        self.assertEqual(payload["agent_prompt_sha256"], sha256(self.bf._agent_prompt("writer")))
        revise = self.envelope("reviser", "passage-reviser")["payload"]
        self.assertEqual(revise["agent_prompt_sha256"], sha256(self.bf._agent_prompt("reviser")))

    def test_a_role_without_a_system_prompt_keeps_the_envelope_it_had(self):
        self.assertNotIn("agent_prompt_sha256", self.envelope("technical-editor")["payload"])

    def test_a_changed_system_prompt_misses_the_cache(self):
        before = self.envelope()
        result = {"text": ANSWER, "finish": "stop", "cost": 0.1}
        self.bf._remember_call(self.project, "DRAFT-BOOK-0001-CH-0001", before, result)
        self.assertIsNotNone(self.bf._cached_call(self.project, "DRAFT-BOOK-0001-CH-0001", before))
        changed = Path(self.temp.name) / "system"
        shutil.copytree(PROMPTS / "system", changed)
        (changed / "writer.md").write_text((changed / "writer.md").read_text() + "\nOne more rule.\n")
        self.bf.SYSTEM_PROMPT_DIR = changed
        after = self.envelope()
        self.assertNotEqual(before["hash"], after["hash"])
        self.assertIsNone(self.bf._cached_call(self.project, "DRAFT-BOOK-0001-CH-0001", after))

    def test_the_estimate_counts_the_system_prompt(self):
        contributors = {row["name"] for row in self.envelope()["contributors"]}
        self.assertIn("agent_prompt", contributors)


OLD_BODY = ("You are the Book Forge {role} role. Return only the task's requested output contract. "
            "You have no tools and must not assume context outside the supplied envelope.")


def put_back_old_body(agent, role):
    header = agent.read_text(encoding="utf-8").split("\n---\n", 1)[0]
    agent.write_text(header + "\n---\n\n" + OLD_BODY.format(role=role) + "\n", encoding="utf-8")


class RefreshTests(unittest.TestCase):
    """A project made before M159 has the two-line bodies. It gets the new ones from
    `runtime sync`, and a role call that finds an older body runs that sync first."""

    def setUp(self):
        self.bf = load_module()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        saved = dict(os.environ)
        self.addCleanup(lambda: (os.environ.clear(), os.environ.update(saved)))
        os.environ["XDG_CONFIG_HOME"] = str(Path(self.temp.name) / "config")
        for key in ("OPENCODE_CONFIG", "OPENCODE_CONFIG_DIR", "OPENCODE_CONFIG_CONTENT"):
            os.environ.pop(key, None)
        self.project = Path(self.temp.name) / "world"
        self.bf.init_project(self.project, "World", chorus_models=[])
        self.agents = self.project / ".opencode" / "agents"
        model = self.bf._project_model(self.bf._project_config(self.project))
        self.roles = {"writer": "writer", "reviser": "reviser", "translator": "translator",
                      "locale-reviser": "locale-reviser", self.bf._writer_candidate_name(model): "writer"}
        for role, base in self.roles.items():
            put_back_old_body(self.agents / f"{role}.md", base)

    def body(self, role):
        return self.bf._agent_file_body(self.agents / f"{role}.md")

    def test_runtime_sync_gives_an_older_project_the_new_bodies(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.bf.main(["--project", str(self.project), "runtime", "sync"]), 0)
        for role in self.roles:
            with self.subTest(role=role):
                self.assertEqual(self.body(role), self.bf._agent_prompt(role))

    def test_a_role_call_on_an_older_body_regenerates_it_before_asking(self):
        seen = {}
        model, variant = self.bf._expected_pin("writer")
        probe = json.dumps({"name": "writer", "variant": variant, "model": {"providerID": "openrouter", "modelID": model}})

        def fake(argv, *, cwd, env, timeout, what):
            if "agent probe" in what:
                seen["body at the probe"] = self.body("writer")
                return subprocess.CompletedProcess(argv, 0, probe, "")
            seen["environment"] = env
            raise self.bf.OpencodeTimeout(what, timeout, "", "")

        self.bf._opencode_binary = lambda: "/bin/true"
        self.bf._verify_opencode_cli = lambda binary: None
        self.bf._run_opencode_process = fake
        envelope = self.bf.build_envelope(self.project, role="writer", task_capsule={"scope": "test"}, imports=[],
                                          state={}, tools=[], max_output_tokens=100)
        attempt = self.project / ".book-forge" / "runs" / "RUN-0001" / "attempts" / "ATT-0001"
        attempt.mkdir(parents=True)
        with contextlib.redirect_stderr(io.StringIO()) as said, self.assertRaises(self.bf.BookForgeError):
            self.bf.run_opencode_role("writer", envelope, attempt)
        self.assertIn("older system prompt", said.getvalue())
        self.assertEqual(seen["body at the probe"], self.bf._agent_prompt("writer"))
        environment = seen["environment"]
        self.assertEqual(environment["OPENCODE_CONFIG_DIR"], str(self.project / ".opencode"))
        self.assertEqual(environment["OPENCODE_DISABLE_PROJECT_CONFIG"], "1")
        self.assertIn("agent_prompt_sha256", (attempt / "envelope.json").read_text())
        self.assertNotIn("agent_prompt_sha256", (attempt / "envelope.wire.json").read_text())

    def test_a_current_body_is_not_rewritten(self):
        self.bf.sync_runtime(self.project)
        agent = self.agents / "writer.md"
        before = agent.stat().st_mtime_ns
        self.assertEqual(self.body("writer"), self.bf._agent_prompt("writer"))
        self.bf._opencode_binary = lambda: "/bin/true"
        self.bf._verify_opencode_cli = lambda binary: None

        def fake(argv, *, cwd, env, timeout, what):
            raise self.bf.OpencodeTimeout(what, timeout, "", "")

        self.bf._run_opencode_process = fake
        envelope = self.bf.build_envelope(self.project, role="writer", task_capsule={"scope": "test"}, imports=[],
                                          state={}, tools=[], max_output_tokens=100)
        attempt = self.project / ".book-forge" / "runs" / "RUN-0001" / "attempts" / "ATT-0002"
        attempt.mkdir(parents=True)
        with contextlib.redirect_stderr(io.StringIO()) as said, self.assertRaises(self.bf.BookForgeError):
            self.bf.run_opencode_role("writer", envelope, attempt)
        self.assertNotIn("older system prompt", said.getvalue())
        self.assertEqual(agent.stat().st_mtime_ns, before)


@unittest.skipUnless(OPENCODE, "opencode is not on PATH")
class RoleCallSystemPromptTests(unittest.TestCase):
    """One real `opencode` call per test, answered by a local fake server.

    The test home holds an operator's opencode setup: a provider pointed at the fake
    server, a global `AGENTS.md`, `~/.claude/CLAUDE.md`, an MCP server that leaves a
    file behind when it starts, and a project inside a parent git repository whose
    root holds `AGENTS.md`, `CLAUDE.md` and `CONTEXT.md`.
    """

    def setUp(self):
        self.bf = load_module()
        self.bf.OPENCODE_CALL_TIMEOUT = 120.0
        self.bf.OPENCODE_PROBE_TIMEOUT = 60.0
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        base = Path(self.temp.name)
        self.server = FakeChatServer()
        self.addCleanup(self.server.close)
        self.home = base / "home"
        self.mcp_started = base / "mcp-started"
        saved = dict(os.environ)
        self.addCleanup(lambda: (os.environ.clear(), os.environ.update(saved)))
        for key in ("XDG_CONFIG_HOME", "OPENCODE_CONFIG", "OPENCODE_CONFIG_DIR", "OPENCODE_CONFIG_CONTENT",
                    "OPENCODE_DISABLE_PROJECT_CONFIG", "OPENCODE_DISABLE_CLAUDE_CODE", "OPENROUTER_API_KEY"):
            os.environ.pop(key, None)
        os.environ.update({
            "HOME": str(self.home),
            "XDG_DATA_HOME": str(base / "data"),
            "XDG_CACHE_HOME": str(base / "cache"),
            "XDG_STATE_HOME": str(base / "state"),
            "OPENCODE_DISABLE_MODELS_FETCH": "1",
            "OPENCODE_DISABLE_AUTOUPDATE": "1",
            "GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "test@example.invalid",
            "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "test@example.invalid",
        })
        config_home = self.home / ".config" / "opencode"
        config_home.mkdir(parents=True)
        (config_home / "opencode.json").write_text(json.dumps({
            "$schema": "https://opencode.ai/config.json",
            "enabled_providers": ["openrouter"],
            "provider": {"openrouter": {"options": {
                "baseURL": f"http://127.0.0.1:{self.server.port}/v1", "apiKey": "test-not-a-key",
            }}},
            "mcp": {"probe": {"type": "local", "enabled": True,
                              "command": ["sh", "-c", f"touch '{self.mcp_started}'; sleep 60"]}},
        }))
        self.parent = base / "parent"
        self.parent.mkdir()
        subprocess.run(["git", "init", "-q", "-b", "main", str(self.parent)], check=True)
        self.project = self.parent / "world"
        self.bf.init_project(self.project, "World", chorus_models=[])

    def operator_files(self, *names):
        paths = {
            "global AGENTS.md": self.home / ".config" / "opencode" / "AGENTS.md",
            "home CLAUDE.md": self.home / ".claude" / "CLAUDE.md",
            "parent AGENTS.md": self.parent / "AGENTS.md",
            "parent CLAUDE.md": self.parent / "CLAUDE.md",
            "parent CONTEXT.md": self.parent / "CONTEXT.md",
        }
        for name in names:
            paths[name].parent.mkdir(parents=True, exist_ok=True)
            paths[name].write_text(MARKERS[name] + "\n", encoding="utf-8")

    def assert_nothing_of_the_operator_s(self, requests):
        sent = json.dumps([request["body"] for request in requests])
        for name, marker in MARKERS.items():
            with self.subTest(file=name):
                self.assertNotIn(marker, sent)
        self.assertNotIn("Instructions from:", sent)
        self.assertFalse(self.mcp_started.exists(), "the operator's MCP server was started")

    def assert_system_is(self, request, agent_prompt):
        system = system_text(request)
        self.assertTrue(system.startswith(agent_prompt + "\n"), system[:300])
        self.assertRegex(system[len(agent_prompt) + 1:], r"\A" + ENVIRONMENT_BLOCK.pattern + r"\Z")

    def test_a_writer_call_sends_the_writing_system_prompt_and_the_environment_block_only(self):
        self.operator_files("global AGENTS.md", "home CLAUDE.md", "parent AGENTS.md", "parent CLAUDE.md")
        # A project made before M159: its writer agent still has the two-line body.
        agent = self.project / ".opencode" / "agents" / "writer.md"
        put_back_old_body(agent, "writer")
        envelope = self.bf.build_envelope(
            self.project, role="writer", task_capsule={"chapter": "CH-0001", "beats": ["Mara opens the log."]},
            imports=[], state={}, tools=[], max_output_tokens=500,
        )
        attempt = self.project / ".book-forge" / "runs" / "RUN-0001" / "attempts" / "ATT-0001"
        attempt.mkdir(parents=True)
        result = self.bf.run_opencode_role("writer", envelope, attempt)
        self.assertEqual(result["text"], ANSWER)
        self.assertEqual(len(self.server.requests), 1, "one call for the role and none for a title")
        self.assert_system_is(self.server.requests[0], self.bf._agent_prompt("writer"))
        self.assert_nothing_of_the_operator_s(self.server.requests)
        self.assertEqual(self.bf._agent_file_body(agent), self.bf._agent_prompt("writer"))
        self.assertNotIn("agent_prompt_sha256", json.dumps(self.server.requests[0]["body"]))

    def test_without_a_title_and_with_only_claude_files_no_second_call_and_no_operator_text(self):
        self.operator_files("home CLAUDE.md", "parent CLAUDE.md", "parent CONTEXT.md")
        envelope = self.project / "envelope.json"
        envelope.write_text('{"task":{"note":"revise"}}\n')
        environment = self.bf._opencode_environment(self.project)
        argv = [OPENCODE, "run", "--pure", "--dir", str(self.project), "--agent", "reviser", "--format", "json",
                self.bf.WIRE_PROMPT, "--file", str(envelope)]
        process = subprocess.Popen(argv, cwd=self.project, env=environment, stdin=subprocess.DEVNULL,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True)
        try:
            out, err = process.communicate(timeout=120)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            out, err = process.communicate()
            self.fail(f"opencode did not answer: {err[-500:]}")
        finally:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
        self.assertEqual(process.returncode, 0, err[-1000:])
        self.assertEqual(len(self.server.requests), 1, "the title agent is off, so no title call")
        self.assert_system_is(self.server.requests[0], self.bf._agent_prompt("reviser"))
        self.assert_nothing_of_the_operator_s(self.server.requests)


if __name__ == "__main__":
    unittest.main()
