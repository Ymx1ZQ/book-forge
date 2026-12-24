import os
import tempfile
import unittest
from pathlib import Path

import test_advance_lock


class RunLockTests(unittest.TestCase):
    """`run` took no driver lock, so `translate` started beside it and the two
    lost each other's plan rows. It now holds the book it drives."""

    def setUp(self):
        self.bf = test_advance_lock.load_module()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name) / "world"
        self.bf.init_project(self.project, "World", chorus_models=[])
        self.book = self.bf.add_book(self.project, "A")["id"]
        self.other = self.bf.add_book(self.project, "B")["id"]
        self.root = self.bf._project_root(self.project)

    def held_by_another(self, book):
        path = self.bf._advance_lock_path(self.root, book)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("1\n", encoding="utf-8")  # pid 1 is always alive

    def lock_of(self, book):
        return self.bf._advance_lock_path(self.root, book)

    def test_run_on_a_book_another_driver_holds_exits_naming_it(self):
        self.held_by_another(self.book)
        with self.assertRaises(self.bf.AdvanceBusy) as caught:
            self.bf.run_next(self.project, book_id=self.book)
        self.assertIn("pid 1", str(caught.exception))

    def test_a_bare_run_holds_every_book(self):
        self.held_by_another(self.other)
        with self.assertRaises(self.bf.AdvanceBusy):
            self.bf.run_next(self.project)

    def test_a_task_run_holds_the_tasks_book(self):
        self.held_by_another(self.book)
        with self.assertRaises(self.bf.AdvanceBusy):
            self.bf.run_next(self.project, task_id=f"DRAFT-{self.book}-CH-0001")

    def test_run_holds_the_lock_while_it_works_and_releases_it_after(self):
        seen = []
        self.bf._run_next_retrying = lambda root, **kw: seen.append(self.lock_of(self.book).read_text().strip()) or {}
        self.bf.run_next(self.project, book_id=self.book)
        self.assertEqual(seen, [str(os.getpid())])
        self.assertFalse(self.lock_of(self.book).exists())

    def test_run_releases_the_lock_when_it_fails(self):
        def fail(root, **kw):
            raise self.bf.BookForgeError("boom")
        self.bf._run_next_retrying = fail
        with self.assertRaises(self.bf.BookForgeError):
            self.bf.run_next(self.project, book_id=self.book)
        self.assertFalse(self.lock_of(self.book).exists())

    def test_advance_keeps_its_lock_across_the_nested_run(self):
        self.bf._run_next_retrying = lambda root, **kw: {}
        with self.bf._advance_lock(self.root, self.book):
            self.bf.run_next(self.project, book_id=self.book)
            self.assertEqual(self.lock_of(self.book).read_text().strip(), str(os.getpid()))
        self.assertFalse(self.lock_of(self.book).exists())


if __name__ == "__main__":
    unittest.main()
