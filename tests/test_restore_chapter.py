"""M160: `restore` puts a closed chapter back as it stood at an earlier commit."""
import hashlib
import json
import subprocess
import unittest

from test_advance import AdvanceFixture, ScriptedProvider, TaggedProvider


STYLE = (
    "---\nid: LOC\n---\n\n# Locale Style\n\n<!-- bf:block style -->\n"
    "Formal address throughout; guillemets for dialogue; past tense preserved.\n"
)


class SilentProvider(ScriptedProvider):
    """Fails the test on any call: what it is handed must already be current."""

    def __call__(self, role, envelope, attempt_dir, *args, **kwargs):
        raise AssertionError(f"unexpected call: {role}")


def sha(data):
    return hashlib.sha256(data).hexdigest()


class RestoreFixture(AdvanceFixture):
    """Two chapters closed and translated under the tag `amber`, committed; then the
    tests reset a chapter and write it again under `cobalt`."""

    def setUp(self):
        super().setUp()
        self.dir = self.project / f"books/{self.book}"
        self.bf.advance_book(self.project, self.book, until="chapters", provider=TaggedProvider(self.bf, "amber"))
        self.bf.add_translation(self.project, self.book, "it")
        (self.dir / "translations/it/style.md").write_text(STYLE, encoding="utf-8")
        self.bf.advance_book(self.project, self.book, until="translate", locales=["it"], provider=TaggedProvider(self.bf, "amber"))
        self.write_facts()
        self.write_flags(["CH-0001", "CH-0002"])
        self.git("add", "-A")
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-q", "-m", "restore point")
        self.commit = self.git("rev-parse", "HEAD").strip()
        self.then = self.snapshot("CH-0001")

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.project), *args], capture_output=True, text=True, check=True).stdout

    def state(self):
        return json.loads((self.dir / "state.yaml").read_text())

    def locale_state(self):
        return json.loads((self.dir / "translations/it/state.yaml").read_text())

    def registry(self):
        return json.loads((self.project / ".book-forge/artifact-deps.json").read_text())["artifacts"]

    def write_facts(self):
        """The ledger's record of each chapter, keyed by the text it was read from."""
        facts = self.dir / "work/continuity/facts"
        facts.mkdir(parents=True, exist_ok=True)
        for chapter in ("CH-0001", "CH-0002"):
            text = (self.dir / f"manuscript/chapters/{chapter}.md").read_bytes()
            (facts / f"{chapter}.json").write_text(json.dumps(
                {"schema": 1, "chapter": chapter, "source_hash": sha(text), "facts": []}
            ))

    def write_flags(self, chapters):
        # Resolved, so they do not hold `translate` back; a restore drops them all the same.
        flags = [{"id": f"CF-{chapter}", "state": "resolved", "chapter": chapter, "earlier_chapter": chapter,
                  "quotes": [], "reason": "kept"} for chapter in chapters]
        (self.dir / "work/continuity/flags.json").write_text(json.dumps(
            {"schema": 1, "book": self.book, "flags": flags, "checked": {chapter: "x" for chapter in chapters}}
        ))

    def tree(self, directory, chapter):
        root = self.dir / directory
        return {
            str(path.relative_to(root)): path.read_bytes()
            for path in sorted(root.rglob("*"))
            if path.is_file() and (path.relative_to(root).parts[0] == chapter or path.relative_to(root).parts[0].startswith(f"{chapter}."))
        }

    def snapshot(self, chapter):
        state, locale = self.state(), self.locale_state()
        return {
            "prose": (self.dir / f"manuscript/chapters/{chapter}.md").read_bytes(),
            "translation": (self.dir / f"translations/it/chapters/{chapter}.md").read_bytes(),
            "facts": (self.dir / f"work/continuity/facts/{chapter}.json").read_bytes(),
            "reviews": self.tree("reviews", chapter),
            "work": self.tree("work", chapter),
            "coldread": self.tree("coldread-state", chapter),
            "rows": [row for row in state["consequences"] if row.get("chapter") == chapter],
            "locale": {
                key: (locale.get(key) or {}).get(chapter) for key in ("boundaries", "boundary_hashes")
            } | {"source": locale["input_hashes"]["source"].get(chapter)},
            "registry": {name: row for name, row in self.registry().items() if f"-{chapter}" in name},
            "tail": state["previous_chapter_tail"],
            "reader": (self.dir / "reader-state.md").read_bytes(),
        }

    def write_again(self, chapter):
        self.bf.reset_book(self.project, self.book, confirm=True, chapter=chapter)
        self.bf.advance_book(self.project, self.book, until="translate", locales=["it"], provider=TaggedProvider(self.bf, "cobalt"))
        self.write_facts()
        self.write_flags(["CH-0001", "CH-0002"])
        self.assertIn(b"cobalt", (self.dir / f"manuscript/chapters/{chapter}.md").read_bytes())

    def restore(self, chapter, *, confirm=True, commit=None):
        return self.bf.restore_chapter(self.project, self.book, chapter, commit or self.commit, confirm=confirm)


class RestoreChapterTests(RestoreFixture):
    def test_a_chapter_written_again_comes_back_as_it_stood_at_the_commit(self):
        self.write_again("CH-0001")
        other = self.snapshot("CH-0002")
        head = self.git("rev-list", "--count", "HEAD")

        result = self.restore("CH-0001")

        now = self.snapshot("CH-0001")
        for key in ("prose", "translation", "facts", "reviews", "work", "coldread", "rows"):
            self.assertEqual(now[key], self.then[key], key)
        self.assertEqual(now["locale"], self.then["locale"])
        self.assertEqual(self.state()["closed_chapters"], ["CH-0001", "CH-0002"])
        self.assertEqual([row["chapter"] for row in self.state()["consequences"]], ["CH-0001", "CH-0002"])
        locale = self.locale_state()
        self.assertEqual(locale["completed_chapters"], ["CH-0001", "CH-0002"])
        self.assertEqual(locale["status"], "current")

        # The other chapter, its translation, its rows and its locale entries are as they were.
        after = self.snapshot("CH-0002")
        for key in ("prose", "translation", "facts", "reviews", "work", "coldread", "rows", "locale", "tail", "reader"):
            self.assertEqual(after[key], other[key], key)

        # The registry pins the restored files, and the rows match the commit's.
        registry = self.registry()
        source, translation = f"SOURCE-{self.book}-CH-0001", f"TRANSLATION-{self.book}-CH-0001-it"
        self.assertEqual(registry[source]["hash"], sha(self.then["prose"]))
        self.assertEqual(registry[translation]["hash"], sha(self.then["translation"]))
        self.assertEqual(registry[translation]["dependencies"], self.then["registry"][translation]["dependencies"])
        self.assertEqual(registry[translation]["dependency_hashes"][source], sha(self.then["prose"]))
        later = f"TRANSLATION-{self.book}-CH-0002-it"
        self.assertIn(translation, registry[later]["dependencies"])
        self.assertNotIn(source, self.bf.reconcile_artifacts(self.project))
        self.assertNotIn(translation, self.bf.reconcile_artifacts(self.project))
        self.assertEqual(self.bf.backfill_artifacts(self.project, book=self.book)["count"], 0)

        # The ledger reads the chapter again: its flags and its checked mark are gone,
        # and its facts, read from this text, are reused without a call.
        flags = json.loads((self.dir / "work/continuity/flags.json").read_text())
        self.assertEqual([flag["id"] for flag in flags["flags"]], ["CF-CH-0002"])
        self.assertEqual(flags["checked"], {"CH-0002": "x"})
        ledger = self.bf.continuity_ledger(self.project, self.book, provider=SilentProvider(self.bf))
        self.assertIn("CH-0001", ledger["reused"])
        self.assertEqual(ledger["extracted"], [])

        # Translate and status see the chapter and its translation as current.
        translated = self.bf.translate_next(self.project, self.book, "it", provider=SilentProvider(self.bf), run_all=True)
        self.assertEqual((translated["state"], translated["calls"]), ("current", 0))
        status = self.bf.status_project(self.project, locale="it")
        self.assertEqual(status["scope"]["locales"][0]["state"]["status"], "current")

        # One commit records it.
        self.assertEqual(int(self.git("rev-list", "--count", "HEAD")), int(head) + 1)
        self.assertIn("restore", self.git("log", "-1", "--format=%s"))
        self.assertEqual(self.git("status", "--porcelain", "--", f"books/{self.book}/manuscript", f"books/{self.book}/translations",
                                  f"books/{self.book}/state.yaml", ".book-forge/artifact-deps.json"), "")
        self.assertEqual(result["chapter"], "CH-0001")
        self.assertIn(f"books/{self.book}/manuscript/chapters/CH-0001.md", result["written"])

    def test_a_canon_row_changed_since_the_commit_leaves_the_restored_chapter_stale(self):
        """The restored text was written against the canon its commit held. A row
        changed since is a cause on it, as on a chapter that was never written again,
        and its translation follows."""
        kernel = self.project / "universe/kernel.md"
        kernel.write_text(kernel.read_text(encoding="utf-8").rstrip() + "\nThe pier closed in winter.\n", encoding="utf-8")
        self.write_again("CH-0001")
        source, translation = f"SOURCE-{self.book}-CH-0001", f"TRANSLATION-{self.book}-CH-0001-it"
        self.assertNotIn(source, self.bf.reconcile_artifacts(self.project))

        self.restore("CH-0001")

        self.assertEqual(self.registry()[source]["dependency_hashes"], self.then["registry"][source]["dependency_hashes"])
        stale = self.bf.reconcile_artifacts(self.project)
        self.assertIn(source, stale)
        self.assertIn(translation, stale)

    def test_the_latest_chapter_brings_back_its_tail_and_reader_state(self):
        self.write_again("CH-0002")
        self.assertNotEqual((self.dir / "reader-state.md").read_bytes(), self.then["reader"])
        then = self.snapshot_at_commit_for_latest()
        self.restore("CH-0002")
        self.assertEqual(self.state()["previous_chapter_tail"], then["tail"])
        self.assertEqual((self.dir / "reader-state.md").read_bytes(), then["reader"])
        self.assertEqual(self.state()["closed_chapters"], ["CH-0001", "CH-0002"])

    def snapshot_at_commit_for_latest(self):
        state = json.loads(self.git("show", f"{self.commit}:books/{self.book}/state.yaml"))
        reader = subprocess.run(
            ["git", "-C", str(self.project), "show", f"{self.commit}:books/{self.book}/reader-state.md"],
            capture_output=True, check=True,
        ).stdout
        return {"tail": state["previous_chapter_tail"], "reader": reader}

    def test_a_chapter_restored_right_after_its_reset_needs_no_call(self):
        self.bf.reset_book(self.project, self.book, confirm=True, chapter="CH-0001")
        self.restore("CH-0001")
        self.assertEqual(self.snapshot("CH-0001")["prose"], self.then["prose"])
        task = next(row for row in self.plan()["tasks"] if row["id"] == f"TRANSLATE-{self.book}-CH-0001-it")
        self.assertEqual(task["state"], "succeeded")
        provider = ScriptedProvider(self.bf)
        self.bf.advance_book(self.project, self.book, until="translate", locales=["it"], provider=provider)
        self.assertEqual([role for role in provider.calls if role in {"writer", "reviser", "translator"}], [])
        self.assertEqual(self.locale_state()["status"], "current")

    def test_without_yes_it_lists_what_would_change_and_writes_nothing(self):
        self.write_again("CH-0001")
        before = {
            str(path.relative_to(self.project)): path.read_bytes()
            for path in sorted(self.project.rglob("*")) if path.is_file() and ".git" not in path.relative_to(self.project).parts
        }
        head = self.git("rev-parse", "HEAD")
        result = self.restore("CH-0001", confirm=False)
        self.assertTrue(result["dry_run"])
        self.assertIn(f"books/{self.book}/manuscript/chapters/CH-0001.md", result["written"])
        self.assertIn(f"books/{self.book}/translations/it/chapters/CH-0001.md", result["written"])
        self.assertEqual(self.bf.main(["--project", str(self.project), "restore", "--book", self.book,
                                       "--chapter", "CH-0001", "--from", self.commit]), 0)
        after = {
            str(path.relative_to(self.project)): path.read_bytes()
            for path in sorted(self.project.rglob("*")) if path.is_file() and ".git" not in path.relative_to(self.project).parts
        }
        self.assertEqual(after, before)
        self.assertEqual(self.git("rev-parse", "HEAD"), head)


class RestoreRefusalTests(RestoreFixture):
    def assertRefused(self, chapter, commit, words):
        prose = (self.dir / f"manuscript/chapters/{chapter}.md").read_bytes() if (self.dir / f"manuscript/chapters/{chapter}.md").is_file() else None
        with self.assertRaises(self.bf.BookForgeError) as caught:
            self.restore(chapter, commit=commit)
        self.assertIn(words, str(caught.exception))
        now = (self.dir / f"manuscript/chapters/{chapter}.md").read_bytes() if (self.dir / f"manuscript/chapters/{chapter}.md").is_file() else None
        self.assertEqual(now, prose)

    def test_a_commit_that_does_not_resolve_is_refused(self):
        self.assertRefused("CH-0001", "no-such-commit", "no-such-commit")

    def test_a_commit_where_the_chapter_is_not_closed_is_refused(self):
        first = self.git("rev-list", "--max-parents=0", "HEAD").strip()
        self.assertRefused("CH-0001", first, "not closed")

    def test_a_commit_without_the_manuscript_is_refused(self):
        (self.dir / "manuscript/chapters/CH-0001.md").unlink()
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-q", "-a", "-m", "lost")
        lost = self.git("rev-parse", "HEAD").strip()
        self.assertRefused("CH-0001", lost, "manuscript")

    def test_a_held_lock_is_refused(self):
        lock = self.bf._advance_lock_path(self.project, self.book)
        lock.write_text("1\n")  # pid 1 is always alive
        with self.assertRaises(self.bf.AdvanceBusy):
            self.restore("CH-0001")

    def test_an_unknown_chapter_is_refused(self):
        with self.assertRaises(self.bf.BookForgeError) as caught:
            self.restore("CH-0009")
        self.assertIn("Unknown chapter", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
