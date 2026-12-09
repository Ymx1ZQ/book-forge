import importlib.util
import json
import tempfile
import threading
import unittest
from pathlib import Path


def _decide_locale_style(bf, project, book, locale):
    """A project must decide how the book speaks before anything is translated."""
    path = bf._project_root(project) / "books" / book / "translations" / bf._canonical_locale(locale) / "style.md"
    path.write_text("---\nid: LOC\n---\n\n# Locale Style\n\n<!-- bf:block style -->\nFormal address throughout; guillemets for dialogue; past tense preserved.\n", encoding="utf-8")


MODULE_PATH = Path(__file__).parents[1] / "scripts" / "book_forge.py"
MODEL = "openrouter/deepseek/deepseek-v4.1-flash-1017"


def load_module():
    spec = importlib.util.spec_from_file_location("book_forge_e2e", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def universe_proposal():
    return {
        "kernel": [{"id": "LAW-0001", "name": "Memory Law", "summary": "Memory cannot be manufactured."}],
        "eras": [{"id": "ERA-0001", "name": "Afterlight", "order": 1, "when": "2087", "material": ["archive skiffs on the canals", "no radio below the waterline", "credit is a favour owed"]}],
        "events": [{"id": "EVT-0001", "era": "ERA-0001", "order": 1, "summary": "The archive opens."}],
        "places": [{"id": "PLC-0001", "name": "Glass Harbor", "summary": "A tidal archive."}],
        "factions": [{"id": "FAC-0001", "name": "Keepers", "summary": "They guard inherited memories."}],
        "characters": [{"id": "CHR-0001", "name": "Mara", "summary": "A skeptical diver.", "voice": "Precise and dry."}],
        "themes": ["memory and consent"],
        "style": {"tense": "past", "person": "third-limited"},
        "continuity_material": {"CNT-0001": ["EVT-0001"]},
        "book_local": {},
        "unresolved_questions": [],
    }


def book_design_chunk(chunk):
    """The book design is driven in slices: a spine call, then one call per
    range of chapters. Answer whichever chunk the engine asked for."""
    whole = book_proposal()
    chapters = whole["chapters"]
    if chunk.get("category") == "chapters":
        first, last = int(chunk["first_order"]), int(chunk["last_order"])
        return {"chapters": [row for row in chapters if first <= int(row["order"]) <= last]}
    return {
        **{key: value for key, value in whole.items() if key != "chapters"},
        "chapter_outline": [{"id": row["id"], "order": row["order"], "pov": row["pov"]} for row in chapters],
    }


def book_proposal():
    return {
        "premise": "Mara must decide whether one memory can belong to a city.",
        "entry_state": {"CHR-0001": "isolated"},
        "arc": ["refusal", "cost", "choice"],
        "exit_boundary": {"CHR-0001": "committed"},
        "chapters": [{
            "id": "CH-0001",
            "order": 1,
            "pov": "CHR-0001",
            "beats": ["Mara chooses to open the archive"],
            "want": "Mara wants the log.", "obstacle": "The warden will not open it.", "turn": {"kind": "decision", "text": "She opens it herself."},
            "plants": [],
            "reveals": [],
            "target_words": 700,
            # A chapter carries the world it is written and judged against.
            "imports": ["UNI-0001#kernel", "CHR-0001#summary", "CHR-0001#voice", "PLC-0001#summary"],
            "obligations": [],
            "pivotal": None,
        }],
    }


def prose(word):
    return "# The Archive\n\n" + " ".join([word] * 700)


def _isolate_translator(bf, project):
    """These tests measure the translator, not the critic that now reads it back.

    The translation review is on by default, as the prose style review is, and it
    adds one call to every translation. A test that counts translator calls must
    say which of the two it is counting.
    """
    path = Path(project) / "book-forge.yaml"
    config = json.loads(path.read_text(encoding="utf-8"))
    config["translation"] = {"review": False}
    path.write_text(json.dumps(config, indent=2, sort_keys=True) + "\n", encoding="utf-8")

class FixtureProvider:
    def __init__(self):
        self.calls = []
        self.cast_passes = 0
        self.lock = threading.Lock()

    def __call__(self, role, envelope, attempt_dir):
        with self.lock:
            task = envelope["payload"]["task"]
            if role == "designer":
                value = universe_proposal() if task["scope"] == "universe" else book_design_chunk(task.get("chunk") or {})
            elif role == "canon-auditor":
                value = {"findings": []}
                # A universe audit's cast pass reads `rows` against the briefs (M136).
                self.cast_passes += int("rows" in (task.get("design_scope") or {}))
            elif role == "writer":
                value = {"prose_markdown": prose("memory"), "beat_map": [{"beat": "Mara chooses to open the archive", "evidence": "She opens it."}], "consequences": []}
            elif role == "cold-reader":
                value = {
                    "findings": [],
                    "events": ["Mara chooses to open the archive."],
                    "undefined_terms": [],
                    "stakes": "Mara can lose the archive.",
                }
            elif role == "technical-editor":
                value = {"findings": [], "consequences": []}
            elif role == "reviser":
                value = {"prose_markdown": prose("memory"), "beat_map": [{"beat": "Mara chooses to open the archive", "evidence": "She opens it."}], "consequences": [], "dispositions": [], "reader_state": "Mara opened the archive."}
            elif role == "sequence-checker":
                value = {"findings": []}
            elif role == "translator":
                value = {"translated_markdown": prose("memoria").replace("The Archive", "L'Archivio"), "glossary_updates": [], "boundary": "Mara ha aperto l'archivio."}
            else:
                raise AssertionError(role)
            self.calls.append(role)
            number = len(self.calls)
        variants = {"designer": "medium", "canon-auditor": "high", "writer": "low", "cold-reader": "low", "technical-editor": "high", "reviser": "medium", "sequence-checker": "high", "translator": "low"}
        return {
            "text": json.dumps(value),
            "provider": "openrouter",
            # The sequence-checker answers on its own pin, which its receipt is checked against.
            "model": envelope["payload"]["model"] if role == "sequence-checker" else MODEL,
            "variant": variants[role],
            "session_id": f"ses-{number}",
            "tokens": {"input": envelope["estimated_input_tokens"], "output": 300},
            "cost": 0.001,
            "latency_ms": 5,
            "finish": "stop",
        }


class EndToEndTests(unittest.TestCase):
    def test_fixture_lifecycle_from_universe_network_to_translated_exports(self):
        bf = load_module()
        provider = FixtureProvider()
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp) / "world"
            bf.init_project(project, "World")
            _isolate_translator(bf, project)
            self.assertEqual(bf.execute_universe_design(project, provider=provider)["calls"], len(bf.UNIVERSE_DESIGN_CHUNKS) + 1)

            a, b, c, local = [bf.add_book(project, title)["id"] for title in ("Origin", "Sequel", "Parallel", "Local")]
            alternate = bf.add_continuity(project, "Ash Timeline", fork_from="CNT-0001", imports=["UNI-0001#kernel"])["id"]
            alt_book = bf.add_book(project, "Alternate", continuity=alternate)["id"]
            for book_id in (a, b, c, local, alt_book):
                (project / f"books/{book_id}").mkdir(parents=True, exist_ok=True)
                (project / f"books/{book_id}/book-brief.json").write_text(json.dumps({"schema": 1, "premise": "A diver must decide.", "characters": ["Mara"], "plot": ["dive"], "tone": "quiet"}))
            alt_book = bf.add_book(project, "Alternate", continuity=alternate)["id"]
            sequel = bf.add_relation(project, "sequel_of", [b, a], obligations=["Carry the archive choice"])
            bf.add_relation(project, "parallel_to", [a, c])
            bf.add_relation(project, "crossover", [a, b, c])
            bf.add_relation(project, "alternate_of", [a, alt_book], imports=["UNI-0001#kernel"])
            collection = bf.collection_add(project, "Harbor Cycle", [a, b, c])
            bf.collection_order(project, collection["id"], [a, c, b])

            self.assertEqual(bf.execute_book_design(project, local, provider=provider)["calls"], 2)
            self.assertEqual(bf.run_next(project, book_id=local, provider=provider)["state"], "drafted")
            self.assertEqual(bf.run_next(project, book_id=local, provider=provider)["state"], "closed")
            self.assertGreaterEqual(bf.audit_continuity(project, relation_id=sequel["id"], provider=provider)["calls"], 1)

            bf.add_translation(project, local, "it-IT")

            _decide_locale_style(bf, project, local, "it-IT")
            translated = bf.translate_next(project, local, "it-IT", provider=provider, run_all=True)
            self.assertEqual(translated["state"], "current")
            epub = bf.export_epub(project, local, "it-IT")
            pdf = bf.export_pdf(project, local, "it-IT")
            self.assertTrue(Path(epub["path"]).is_file())
            self.assertTrue(Path(pdf["path"]).is_file())

            bf.add_task(project, "MAINTENANCE-CHECKPOINT", "designer")
            bf.claim_task(project, "MAINTENANCE-CHECKPOINT", request_hash="a" * 64)
            self.assertEqual(bf.pause_run(project, emergency=True)["state"], "paused")
            self.assertEqual(bf.resume_run(project)["state"], "running")
            self.assertTrue(bf.migrate_project(project, "check")["compatible"])
            report = bf.telemetry_report(project, strict=True)
            self.assertTrue(report["valid"])
            # Both chunked designs fold their per-chunk calls into one accepted
            # attempt each, so accepted counts attempts, not provider calls: eight
            # category calls for the universe, and a spine plus one chapter slice
            # for the single-chapter book.
            # The universe audit folds its cast passes into its attempt too (M136).
            self.assertGreater(provider.cast_passes, 0)
            folded = (len(bf.UNIVERSE_DESIGN_CHUNKS) - 1) + (1 + len(bf._book_design_chunks(1)) - 1) + provider.cast_passes
            self.assertEqual(report["calls"]["accepted"], len(provider.calls) - folded)
            self.assertFalse(any(path.name.upper() == "CLAUDE.MD" for path in project.rglob("*")))
            self.assertFalse(any(path.suffix == ".sh" for path in project.rglob("*")))


if __name__ == "__main__":
    unittest.main()
