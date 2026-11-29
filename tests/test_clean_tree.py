"""M111: the project's tree is clean after every engine command.

A real project held 50 modified tracked files and 13 untracked paths the engine
wrote over a few weeks of design, repair and runs, because only a promoted
transaction's own files were committed. Each step now commits what it wrote, and
what is cache or transcript is in a `.gitignore` the engine keeps.
"""
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_e2e import MODEL, FixtureProvider, book_proposal, load_module


FINDING = {
    "id": "F-0001", "severity": "blocking",
    "issue": "The warden opens the log in CH-0001 and has never held its key.",
    "repair_scope": ["CH-0001"],
    "evidence": [{"location": "BOOK-0001#proposal/chapters/CH-0001"}],
}


def git(project, *args):
    return subprocess.run(["git", "-C", str(project), *args], capture_output=True, text=True, check=True).stdout


class RepairingProvider(FixtureProvider):
    """The book's first audit blocks on CH-0001, the repair rewrites it, and the re-audit is clean."""

    def __init__(self):
        super().__init__()
        self.book_audits = [[FINDING], []]
        self.repairs = 0

    def _answer(self, envelope, value, variant):
        return {
            "text": json.dumps(value), "provider": "openrouter", "model": MODEL, "variant": variant,
            "session_id": f"ses-repair-{len(self.calls)}", "tokens": {"input": 100, "output": 200},
            "cost": 0.001, "latency_ms": 5, "finish": "stop",
        }

    def __call__(self, role, envelope, attempt_dir):
        task = envelope["payload"]["task"]
        if role == "canon-auditor" and (task.get("design_scope") or {}).get("scope") == "book":
            self.calls.append(role)
            findings = self.book_audits.pop(0) if self.book_audits else []
            return self._answer(envelope, {"findings": findings}, "high")
        if role == "designer" and (task.get("chunk") or {}).get("category") == "repair":
            self.calls.append(role)
            self.repairs += 1
            chapter = {**book_proposal()["chapters"][0], "obstacle": "The warden keeps the key on his belt."}
            return self._answer(envelope, {
                "chapters": [chapter],
                "decisions": [{"finding": "F-0001", "choice": "The warden holds the key.", "rows": ["CH-0001"]}],
            }, "medium")
        return super().__call__(role, envelope, attempt_dir)


class CleanTreeTests(unittest.TestCase):
    def setUp(self):
        self.bf = load_module()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name) / "world"

    def assertClean(self, step):
        self.assertEqual(git(self.project, "status", "--porcelain", "--untracked-files=all"), "", f"after {step}")

    def author_commits(self, *paths):
        git(self.project, "add", "--", *paths)
        git(self.project, "commit", "-q", "-m", "author")

    def designed_book(self, provider):
        self.bf.init_project(self.project, "World")
        self.assertClean("init")
        # The post-design chorus synthesizes with the real runner whatever provider is
        # given, so it stays off here: these tests make no model call.
        self.bf.execute_universe_design(self.project, provider=provider, no_post_chorus=True)
        self.assertClean("design universe")
        book = self.bf.add_book(self.project, "Origin")["id"]
        self.assertClean("add-book")
        brief = Path("books") / book / "book-brief.json"
        (self.project / brief).write_text(json.dumps({"schema": 1, "premise": "A diver must decide.", "characters": ["Mara"], "plot": ["dive"], "tone": "quiet"}))
        self.author_commits(str(brief))
        return book

    def test_design_repair_run_and_reset_each_leave_nothing_to_commit(self):
        provider = RepairingProvider()
        book = self.designed_book(provider)

        self.bf.execute_book_design(self.project, book, provider=provider, no_post_chorus=True)
        self.assertEqual(provider.repairs, 1)
        self.assertClean("design book with a repair round")
        subjects = git(self.project, "log", "--format=%s").splitlines()
        self.assertIn(f"book-forge: design book {book}", subjects)
        self.assertIn(f"book-forge: design repair {book} round 1", subjects)

        self.assertEqual(self.bf.run_next(self.project, book_id=book, provider=provider)["state"], "drafted")
        self.assertClean("run (draft)")
        self.assertEqual(self.bf.run_next(self.project, book_id=book, provider=provider)["state"], "closed")
        self.assertClean("run (close)")
        self.assertIn(f"book-forge: run {book}", git(self.project, "log", "--format=%s").splitlines())

        self.bf.reset_book(self.project, book, scope="prose", confirm=True)
        self.assertClean("reset")
        self.assertEqual(git(self.project, "log", "-1", "--format=%s").strip(), f"book-forge: reset {book} prose")
        self.assertEqual(git(self.project, "ls-files", f"books/{book}/manuscript"), "")

    def test_what_a_fresh_clone_needs_is_committed_and_transcripts_are_ignored(self):
        provider = RepairingProvider()
        book = self.designed_book(provider)
        self.bf.execute_book_design(self.project, book, provider=provider, no_post_chorus=True)
        self.bf.run_next(self.project, book_id=book, provider=provider)
        self.bf.run_next(self.project, book_id=book, provider=provider)
        tracked = git(self.project, "ls-files").splitlines()
        for kept in ("execution-receipt.json", "promotion-receipt.json", "run.json", "journal.json", "repair-telemetry.json", "chorus-telemetry.json"):
            self.assertTrue(any(path.endswith("/" + kept) for path in tracked), kept)
        for state in ("plan.json", "control.json", "artifact-deps.json", "currentness.json"):
            self.assertIn(f".book-forge/{state}", tracked)
        self.assertIn(f"books/{book}/design-decisions.json", tracked)
        self.assertIn("DEVPLAN.md", tracked)
        on_disk = [path.relative_to(self.project).as_posix() for path in self.project.rglob("*") if path.is_file() and ".git" not in path.parts]
        transcripts = [path for path in on_disk if path.startswith(".book-forge/call-cache/") or path.endswith(("envelope.json", "raw-output.txt")) or "/staged/" in path]
        self.assertTrue(transcripts)
        self.assertFalse(set(transcripts) & set(tracked))
        clone = Path(self.temp.name) / "clone"
        subprocess.run(["git", "clone", "-q", str(self.project), str(clone)], check=True)
        status = self.bf.status_project(clone, book_id=book)
        self.assertEqual(status["tasks"], self.bf.status_project(self.project, book_id=book)["tasks"])
        self.assertEqual(status["telemetry"]["calls"], self.bf.status_project(self.project)["telemetry"]["calls"])
        self.bf.reconcile_artifacts(clone)

    def test_the_engine_never_commits_what_the_author_changed(self):
        self.bf.init_project(self.project, "World", chorus_models=[])
        kernel = self.project / "universe" / "kernel.md"
        kernel.write_text(kernel.read_text() + "\nA line the author is still drafting.\n")
        (self.project / "ideas.md").write_text("Notes for later.\n")
        self.bf.add_book(self.project, "Origin")
        status = git(self.project, "status", "--porcelain", "--untracked-files=all").splitlines()
        self.assertEqual(sorted(status), [" M universe/kernel.md", "?? ideas.md"])
        self.assertNotIn("universe/kernel.md", git(self.project, "show", "--name-only", "--format=", "HEAD").splitlines())

    def test_the_gitignore_keeps_the_authors_lines_and_gets_the_engines_back(self):
        self.bf.init_project(self.project, "World", chorus_models=[])
        path = self.project / ".gitignore"
        engine_lines = list(self.bf.ENGINE_GITIGNORE)
        authored = ["*.log", "bench/scratch/"]
        # An older project: the author's own ignore file, with one engine line lost.
        path.write_text("\n".join(authored + engine_lines[:3] + engine_lines[4:]) + "\n")
        self.author_commits(".gitignore")

        self.assertEqual(self.bf.main(["--project", str(self.project), "add-book", "Origin"]), 0)
        lines = path.read_text().splitlines()
        self.assertEqual(lines[:2], authored)
        self.assertTrue(set(engine_lines) <= set(lines))
        self.assertClean("add-book")
        self.assertEqual(git(self.project, "log", "-1", "--format=%s").strip(), "book-forge: add-book")
        before = path.read_bytes()
        self.assertEqual(self.bf.main(["--project", str(self.project), "status"]), 0)
        self.assertEqual(path.read_bytes(), before)
        self.assertClean("status")

    def test_a_gitignore_the_author_is_editing_is_extended_but_not_committed(self):
        self.bf.init_project(self.project, "World", chorus_models=[])
        path = self.project / ".gitignore"
        path.write_text("*.log\n")
        self.author_commits(".gitignore")
        path.write_text("*.log\nbench/\n")
        self.bf.add_book(self.project, "Origin")
        self.assertTrue(path.read_text().startswith("*.log\nbench/\n"))
        self.assertIn(self.bf.ENGINE_GITIGNORE[1], path.read_text().splitlines())
        self.assertEqual(git(self.project, "status", "--porcelain").splitlines(), [" M .gitignore"])

    def test_a_project_outside_git_is_left_as_it_was(self):
        self.bf.init_project(self.project, "World", chorus_models=[])
        shutil.rmtree(self.project / ".git")
        (self.project / ".gitignore").unlink()
        self.bf.add_book(self.project, "Origin")
        self.assertEqual(self.bf.main(["--project", str(self.project), "status"]), 0)
        self.assertFalse((self.project / ".gitignore").exists())
        self.assertFalse((self.project / ".git").exists())


if __name__ == "__main__":
    unittest.main()
