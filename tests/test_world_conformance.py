import importlib.util
import json
import tempfile
import unittest
from pathlib import Path


def _decide_locale_style(bf, project, book, locale):
    """A project must decide how the book speaks before anything is translated."""
    path = bf._project_root(project) / "books" / book / "translations" / bf._canonical_locale(locale) / "style.md"
    path.write_text("---\nid: LOC\n---\n\n# Locale Style\n\n<!-- bf:block style -->\nFormal address throughout; guillemets for dialogue; past tense preserved.\n", encoding="utf-8")


MODULE_PATH = Path(__file__).parents[1] / "scripts" / "book_forge.py"
PROMPTS = MODULE_PATH.parents[1] / "assets" / "prompts"


def load_module():
    spec = importlib.util.spec_from_file_location("book_forge_world", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class EraDatingTests(unittest.TestCase):
    """A brief saying contemporary produced a 1950s novel because no era ever
    carried a date."""

    def setUp(self):
        self.bf = load_module()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name) / "world"
        self.bf.init_project(self.project, "World", chorus_models=[])

    def proposal(self, era):
        return {
            "kernel": [{"id": "LAW-0001", "summary": "Memory is property."}],
            "eras": [era], "events": [], "places": [], "factions": [],
            "characters": [{"id": "CHR-0001", "summary": "A diver.", "tier": "L1"}],
            "themes": ["memory"], "style": {"person": "third-limited", "tense": "past"},
            "continuity_material": {"CNT-0001": ["LAW-0001", "CHR-0001"]},
        }

    def codes(self, era):
        return {row["code"] for row in self.bf.validate_universe_design(self.project, self.proposal(era))}

    def test_an_era_without_a_date_is_blocking(self):
        codes = self.codes({"id": "ERA-0001", "name": "The Lull", "summary": "An off-season pause."})
        self.assertIn("era.undated", codes)

    def test_a_dated_era_with_material_facts_passes_that_check(self):
        codes = self.codes({
            "id": "ERA-0001", "name": "The Lull", "summary": "An off-season pause.",
            "when": "2019", "material": ["a bus twice a day", "everyone carries a phone", "cash at the bar"],
        })
        self.assertNotIn("era.undated", codes)
        self.assertNotIn("era.material-thin", codes)

    def test_a_dated_era_with_thin_material_warns_but_does_not_block(self):
        rows = self.bf.validate_universe_design(self.project, self.proposal(
            {"id": "ERA-0001", "name": "The Lull", "summary": "A pause.", "when": "2019", "material": ["a bus twice a day"]}
        ))
        thin = [row for row in rows if row["code"] == "era.material-thin"]
        self.assertEqual([row["severity"] for row in thin], ["warning"])


class PromptContractTests(unittest.TestCase):
    """The instructions the roles are given must name the checks they are for."""

    def read(self, name):
        return (PROMPTS / name).read_text(encoding="utf-8")

    def test_the_technical_editor_checks_the_world_and_not_the_sentences(self):
        prompt = self.read("technical-editor.md")
        for phrase in ("POV character", "Knowledge", "The place", "The era", "act on something the text never gave them"):
            self.assertIn(phrase, prompt)

    def test_the_writer_is_told_what_dialogue_may_not_do(self):
        prompt = self.read("system/writer.md")
        for phrase in ("epigraph", "practical want", "misunderstands", "introduces themselves by their function", "costs the asker"):
            self.assertIn(phrase, prompt)

    def test_the_writer_defines_each_new_term_once_and_caps_the_rest(self):
        """M71 removed the glossing rule and the definite-article ban: both asked
        the writer to withhold a term, and the reader was left without its
        meaning."""
        prompt = self.read("system/writer.md")
        for phrase in ("one plain sentence", "At most three new terms enter a chapter", "used without explanation"):
            self.assertIn(phrase, prompt)
        for removed in ("never by glossing it", "Do not put a definite article"):
            self.assertNotIn(removed, prompt + self.read("writer.md"))

    def test_the_writer_forbids_personification_and_names_the_stakes(self):
        prompt = self.read("system/writer.md")
        for phrase in ("No inanimate thing", "at most two similes", "one named want and one visible obstacle", "the protagonist's situation changed"):
            self.assertIn(phrase, prompt)

    def test_the_style_review_asks_for_a_plain_sentence_not_a_cut(self):
        prompt = self.read("style-review.md")
        self.assertIn("A term used before the text has made clear what it is", prompt)
        self.assertNotIn("A definite article on something", prompt)
        self.assertIn("may be longer than the original", prompt)

    def test_the_designer_requires_a_person_in_each_beat(self):
        prompt = self.read("designer.md")
        self.assertIn("a beat is one thing that happens on the page, in one or two sentences, with a person as its subject", prompt.lower())
        self.assertIn("a mechanism, an institution or an object may not be the subject of a beat", prompt.lower())

    def test_the_technical_editor_rates_a_wrong_number_as_a_note(self):
        prompt = self.read("technical-editor.md")
        self.assertIn("numeric or period discrepancy", prompt)
        self.assertIn("is a `note`", prompt)
        self.assertIn("situation is changed by the end", prompt)

    def test_the_style_review_reads_dialogue_for_the_same_five(self):
        prompt = self.read("style-review.md")
        self.assertIn("states the book's theme", prompt)
        self.assertIn("no practical want", prompt)

    def test_the_auditor_checks_reveals_against_the_arc(self):
        prompt = self.read("canon-auditor.md")
        self.assertIn("reveal schedule", prompt)
        self.assertIn("plant in an earlier chapter", prompt)

    def test_the_translator_is_bound_by_the_locale_style_file(self):
        prompt = self.read("translator.md")
        self.assertIn("binding, not advisory", prompt)
        self.assertIn("title case", prompt)

    def test_the_designer_dates_its_eras(self):
        prompt = self.read("designer.md")
        self.assertIn("`when` is a year or a decade", prompt)

    def test_the_cold_reader_lists_only_unexplained_terms(self):
        prompt = self.read("cold-reader.md")
        self.assertIn("no sentence", prompt)
        self.assertIn("ordinary", prompt)


class RepetitionTests(unittest.TestCase):
    def setUp(self):
        self.bf = load_module()

    def test_a_repeated_phrase_is_a_finding(self):
        prose = "# T\n\n" + ("She stood with the window open and waited. " * 3) + "Then the boat left the harbour at dawn."
        rows = self.bf._repetition_findings(prose)
        self.assertTrue(any("window open" in row["evidence"] for row in rows))
        self.assertTrue(all(row["severity"] == "note" for row in rows), "a mechanical count informs, it does not oblige")

    def test_ordinary_prose_produces_nothing(self):
        prose = "# T\n\nShe crossed the square. The bell rang once. A gull turned above the roofs and was gone."
        self.assertEqual(self.bf._repetition_findings(prose), [])

    def test_a_character_name_is_not_a_tic(self):
        prose = "# T\n\n" + " ".join(f"Concetta said something to the {noun}." for noun in
                                     ["baker", "priest", "child", "widow", "sailor", "cook", "boy"])
        self.assertEqual([row for row in self.bf._repetition_findings(prose) if row["evidence"] == "concetta"], [])

    def test_a_recurring_word_informs_without_obliging_the_reviser(self):
        prose = ("# T\n\nA lantern swung by the door. Someone lifted the lantern high. "
                 "Below, a lantern burned out. She bought a lantern in the market. "
                 "The old lantern hung crooked. A lantern is a poor sun.")
        rows = [row for row in self.bf._repetition_findings(prose) if row["evidence"] == "lantern"]
        self.assertEqual([row["severity"] for row in rows], ["note"])
        self.assertEqual([row["fix_required"] for row in rows], [False])


class LocaleStyleGateTests(unittest.TestCase):
    """No translation starts before someone has decided how the book speaks."""

    def setUp(self):
        self.bf = load_module()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name) / "world"
        self.bf.init_project(self.project, "World", "en", chorus_models=[])
        self.book = self.bf.add_book(self.project, "A")["id"]
        self.root = self.bf._project_root(self.project)
        self.bf.add_translation(self.project, self.book, "it")
        self.style = self.root / "books" / self.book / "translations" / "it" / "style.md"

    def test_the_generated_stub_blocks_and_names_the_file(self):
        with self.assertRaises(self.bf.BookForgeError) as caught:
            self.bf._require_locale_style(self.root, self.book, "it")
        self.assertIn("style.md", str(caught.exception))

    def test_an_edited_file_passes(self):
        self.style.write_text("---\nid: LOC\n---\n\n# Locale Style\n\n<!-- bf:block style -->\nFormal address throughout; guillemets for dialogue.\n", encoding="utf-8")
        self.bf._require_locale_style(self.root, self.book, "it")

    def test_english_title_case_in_a_romance_locale_is_a_finding(self):
        problem = self.bf._heading_case_problem("# La Stanza Sopra il Portone\n\nTesto.", "it")
        self.assertIn("title case", problem)

    def test_the_target_language_own_capitalisation_passes(self):
        self.assertIsNone(self.bf._heading_case_problem("# La stanza sopra il portone\n\nTesto.", "it"))

    def test_english_headings_are_left_alone(self):
        self.assertIsNone(self.bf._heading_case_problem("# The Room Above the Gate\n\nText.", "en"))



class EraAsCanonTests(unittest.TestCase):
    """An era that is not a block reaches nobody: the index carried CHR, PLC, FAC,
    LAW, UNI and STYLE, and no ERA at all, while chapters were told to import one."""

    def setUp(self):
        self.bf = load_module()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name) / "world"
        self.bf.init_project(self.project, "World", chorus_models=[])

    def test_an_era_is_written_as_canon_with_its_date_and_its_facts(self):
        outputs = self.bf._universe_design_outputs({
            "kernel": [{"id": "LAW-0001", "summary": "Memory is property."}],
            "eras": [{"id": "ERA-0001", "name": "Now", "summary": "The present season.",
                      "when": "2020", "material": ["a bus twice a day", "everyone has a phone", "cash at the bar"]}],
            "events": [], "places": [], "factions": [],
            "characters": [{"id": "CHR-0001", "summary": "A diver."}],
            "style": {"person": "third-limited", "tense": "past"},
        })
        path = "universe/canon/eras/ERA-0001.md"
        self.assertIn(path, outputs)
        text = outputs[path]
        self.assertIn("<!-- bf:block when -->\n2020", text)
        self.assertIn("- everyone has a phone", text)

    def test_the_era_becomes_importable_and_reaches_the_writer(self):
        canon = self.project / "universe" / "canon" / "eras"
        canon.mkdir(parents=True, exist_ok=True)
        (canon / "ERA-0001.md").write_text(
            "---\nid: ERA-0001\ncontinuity: CNT-0001\n---\n\n# Now\n\n"
            "<!-- bf:block summary -->\nThe present season.\n\n"
            "<!-- bf:block when -->\n2020\n\n"
            "<!-- bf:block material -->\n- everyone has a phone\n",
            encoding="utf-8",
        )
        index = self.bf.rebuild_indexes(self.project)
        self.assertIn("ERA-0001#when", index["blocks"])
        envelope = self.bf.build_envelope(
            self.project, role="writer",
            task_capsule={"id": "CH-0001", "book": "BOOK-0001", "target_words": 900, "beats": ["b"], "pov": "CHR-0001"},
            imports=["ERA-0001#when", "ERA-0001#material"], state={}, tools=[], max_output_tokens=2000,
        )
        blob = json.dumps(envelope["payload"]["context"], ensure_ascii=False)
        self.assertIn("2020", blob)
        self.assertIn("everyone has a phone", blob)



class AuditPayloadTests(unittest.TestCase):
    """A forty-chapter proposal made the auditor spend its whole ceiling thinking:
    input 41478 tokens, reasoning 32000, output 0."""

    def setUp(self):
        self.bf = load_module()
        self.proposal = {
            "premise": "p", "arc": ["a", "b", "c"], "entry_state": {}, "exit_boundary": {},
            "chapters": [{
                "id": "CH-0001", "order": 1, "title": "T", "pov": "CHR-0001",
                "summary": "She visits the grave.", "beats": ["a long staged beat " * 20],
                "plants": ["the grave holds a man"], "reveals": ["the man is his father"],
                "imports": ["UNI-0001#kernel", "CHR-0001#voice", "PLC-0001#summary"],
                "obligations": [], "pivotal": None, "target_words": 2000,
            }],
        }

    def test_the_audit_reads_what_a_continuity_audit_needs(self):
        chapter = self.bf._audit_proposal(self.proposal)["chapters"][0]
        for kept in ("id", "order", "title", "pov", "summary", "plants", "reveals", "obligations"):
            self.assertIn(kept, chapter, kept)

    def test_the_audit_is_not_handed_the_staging_or_the_wiring(self):
        chapter = self.bf._audit_proposal(self.proposal)["chapters"][0]
        self.assertNotIn("beats", chapter)
        self.assertNotIn("imports", chapter)

    def test_the_spine_of_the_book_is_untouched(self):
        trimmed = self.bf._audit_proposal(self.proposal)
        self.assertEqual(trimmed["premise"], "p")
        self.assertEqual(trimmed["arc"], ["a", "b", "c"])

    def test_it_shrinks_the_payload(self):
        import json
        before = len(json.dumps(self.proposal))
        after = len(json.dumps(self.bf._audit_proposal(self.proposal)))
        self.assertLess(after, before // 2)

    def test_the_auditor_is_told_what_it_is_reading(self):
        prompt = (PROMPTS / "canon-auditor.md").read_text()
        self.assertIn("deliberately not its beats or its imports", prompt)


if __name__ == "__main__":
    unittest.main()
