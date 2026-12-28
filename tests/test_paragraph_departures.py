"""M186: a translation refused for its paragraph count names the source paragraph it split or joined."""
import json
import re
import unittest

from test_passages import I2, I3, I4, SOURCE, Provider, load_module
from test_translation_stale import SPLIT, StaleFixture


def italian(text: str) -> str:
    """A stand-in translation: every word a little longer, the lines and blank lines kept."""
    return re.sub(r"[A-Za-z]{4,}", lambda m: m.group(0) + "a", text)


def long(sentence: str, times: int) -> str:
    return "*" + " ".join([sentence] * times) + "*"


# The shape of the chapter that prompted M186: long italic paragraphs between
# short ones made of single lines joined by a single newline.
SHAPED = [
    "# What the Harbour Keeps",
    long("The quay was wet with the night and the harbourmaster walked out first.", 9),
    "\n".join(['*"One," he said.*', '*"One," said the sailors.*', '*"Two."*', '*"Two."*', '*"Three."*', '*"Three."*']),
    long("A sailor near the back said the number again, a beat behind the rest.", 5),
    "\n".join(['*"Seven."*', '*"Seven."*', '*"Eight."*', '*"Eight."*', '*"Nine."*', '*"Nine."*', '*"Ten."*', '*"Ten."*']),
    '*"How many?" a sailor asked.*\n*"All of them, as always," he said.*',
    long("The rope ran along the right side, cold and wet under every hand.", 8),
    '*"Twenty," the harbourmaster said.*\n*"Twenty," the sailors said.*',
    '*The girl was looking at the masts above. "Twenty-two," she said.*\n'
    '*The boy stopped on the plank. "Twenty-one," he said. "You missed one."*',
    '*She turned her grey eyes on him. "Mother counts that one," she said.*',
    long("The boy did not know the name and looked at the water instead.", 8),
    '*"Forty," the harbourmaster said.*\n*"Forty," the sailors said, and stopped.*',
    long("In the earlier nights the counting had stopped well short of the last boat.", 9),
    long("He woke beside her in the room above the chandlery with the window open.", 14),
]
SHAPED_SOURCE = "\n\n".join(SHAPED) + "\n"


def split_at(paragraphs: list[str], index: int, at: str) -> list[str]:
    """Paragraph `index` (1-based) cut in two where `at` is, as a translator's blank line would."""
    head, tail = paragraphs[index - 1].split(at, 1)
    return paragraphs[: index - 1] + [head.rstrip(), tail.lstrip()] + paragraphs[index:]


class DepartureTests(unittest.TestCase):
    def setUp(self):
        self.bf = load_module()

    def departures(self, source, translated):
        return self.bf._paragraph_departures(source, translated)

    def test_a_two_line_paragraph_split_at_its_newline_is_named(self):
        translated = "\n\n".join(split_at([italian(p) for p in SHAPED], 9, "\n"))
        found = self.departures(SHAPED_SOURCE, translated)
        self.assertEqual([(d["kind"], d["source"]) for d in found], [("split", 9)])
        self.assertTrue(found[0]["newline"])
        self.assertEqual(found[0]["translation"], [9, 10])

    def test_the_refusal_names_it_and_still_gives_both_counts(self):
        translated = "\n\n".join(split_at([italian(p) for p in SHAPED], 9, "\n"))
        value = {"translated_markdown": translated, "glossary_updates": [], "boundary": "b"}
        problem = next(p for p in self.bf._translation_validation(SHAPED_SOURCE, value) if "paragraphs against" in p)
        self.assertIn("15 paragraphs against 14 in the source", problem)
        self.assertIn("source paragraph 9 («The girl was looking at the masts above.", problem)
        self.assertIn("is 2 paragraphs in the translation (its paragraphs 9 and 10)", problem)
        self.assertIn("split where its lines are joined by a single newline", problem)
        self.assertIn(". Keep the source's paragraphing", problem)

    def test_each_short_paragraph_split_is_found_at_the_right_one(self):
        for index, paragraph in enumerate(SHAPED, start=1):
            if "\n" not in paragraph:
                continue
            with self.subTest(paragraph=index):
                translated = "\n\n".join(split_at([italian(p) for p in SHAPED], index, "\n"))
                found = self.departures(SHAPED_SOURCE, translated)
                self.assertEqual([(d["kind"], d["source"]) for d in found], [("split", index)])

    def test_a_long_paragraph_split_mid_sentence_is_found_without_the_newline(self):
        translated = "\n\n".join(split_at([italian(p) for p in SHAPED], 7, ". "))
        found = self.departures(SHAPED_SOURCE, translated)
        self.assertEqual([(d["kind"], d["source"], d["newline"]) for d in found], [("split", 7, False)])

    def test_two_source_paragraphs_joined_into_one_are_named(self):
        paragraphs = [italian(p) for p in SHAPED]
        joined = paragraphs[:7] + [paragraphs[7] + "\n" + paragraphs[8]] + paragraphs[9:]
        found = self.departures(SHAPED_SOURCE, "\n\n".join(joined))
        self.assertEqual([(d["kind"], d["source"]) for d in found], [("joined", 8)])
        value = {"translated_markdown": "\n\n".join(joined), "glossary_updates": [], "boundary": "b"}
        problem = next(p for p in self.bf._translation_validation(SHAPED_SOURCE, value) if "paragraphs against" in p)
        self.assertIn('source paragraphs 8 and 9 («"Twenty," the harbourmaster said.»)', problem)
        self.assertIn("are one paragraph in the translation (its paragraph 8)", problem)

    def test_a_paragraph_dropped_and_a_paragraph_added_are_named(self):
        paragraphs = [italian(p) for p in SHAPED]
        dropped = paragraphs[:10] + paragraphs[11:]
        found = self.departures(SHAPED_SOURCE, "\n\n".join(dropped))
        self.assertEqual([(d["kind"], d["source"]) for d in found], [("dropped", 11)])
        # A long paragraph between two short ones: no split of either neighbour explains it.
        added = paragraphs[:5] + [long("Il vento girò verso il mare, e nessuno parlò.", 6)] + paragraphs[5:]
        found = self.departures(SHAPED_SOURCE, "\n\n".join(added))
        self.assertEqual([(d["kind"], d["source"], d["translation"]) for d in found], [("added", 5, [6])])
        value = {"translated_markdown": "\n\n".join(added), "glossary_updates": [], "boundary": "b"}
        problem = next(p for p in self.bf._translation_validation(SHAPED_SOURCE, value) if "paragraphs against" in p)
        self.assertIn("the translation's paragraph 6 («Il vento girò verso il mare, e nessuno parlò. Il…»)", problem)
        self.assertIn("has no paragraph in the source, after source paragraph 5", problem)

    def test_a_split_after_the_heading_is_not_put_on_the_heading(self):
        source = "# The Quay\n\n*First line of the scene.*\n*Second line of the scene.*\n\nThe end of it.\n"
        translated = "# La banchina\n\n*Prima riga della scena.*\n\n*Seconda riga della scena.*\n\nLa fine.\n"
        found = self.departures(source, translated)
        self.assertEqual([(d["kind"], d["source"]) for d in found], [("split", 2)])

    def test_more_than_three_are_cut_to_three_and_counted(self):
        source = "\n\n".join(f"*Line {n} one.*\n*Line {n} two.*" for n in range(1, 6))
        translated = "\n\n".join(f"*Riga {n} uno.*\n\n*Riga {n} due.*" for n in range(1, 6))
        self.assertEqual(len(self.departures(source, translated)), 5)
        value = {"translated_markdown": translated, "glossary_updates": [], "boundary": "b"}
        problem = next(p for p in self.bf._translation_validation(source, value) if "paragraphs against" in p)
        self.assertEqual(problem.count("is 2 paragraphs in the translation"), 3)
        self.assertIn("and 2 more", problem)

    def test_equal_counts_give_no_departures(self):
        translated = "\n\n".join(italian(p) for p in SHAPED)
        self.assertEqual(self.departures(SHAPED_SOURCE, translated), [])
        value = {"translated_markdown": translated, "glossary_updates": [], "boundary": "b"}
        self.assertFalse(any("paragraphs against" in p for p in self.bf._translation_validation(SHAPED_SOURCE, value)))


class SplitFirst(Provider):
    """Answers the first translation of CH-0002 with a paragraph split, then translates it well."""

    def __init__(self):
        super().__init__()
        self.repairs: list[dict] = []

    def __call__(self, role, envelope, attempt_dir):
        answer = super().__call__(role, envelope, attempt_dir)
        payload = envelope["payload"]
        if role == "translator" and "translated_markdown" in payload["role_prompt"]:
            self.repairs.append(payload["task"].get("repair") or {})
            if len(self.repairs) == 1:
                value = json.loads(answer["text"])
                value["translated_markdown"] = SPLIT
                answer["text"] = json.dumps(value)
        return answer


class RepairAndStatusTests(StaleFixture):
    def test_the_translator_s_repair_is_told_which_paragraph_it_split(self):
        contract = {**self.contract, "id": "CH-0002", "order": 2}
        (self.project / f"books/{self.book}/chapters/CH-0002.json").write_text(json.dumps(contract))
        (self.project / f"books/{self.book}/manuscript/chapters/CH-0002.md").write_text(SOURCE, encoding="utf-8")
        provider = SplitFirst()
        report = self.bf.translate_next(self.project, self.book, "it", provider=provider)
        self.assertEqual(report["chapters"], ["CH-0002"])
        self.assertEqual(len(provider.repairs), 2)
        self.assertIn("5 paragraphs against 4 in the source", provider.repairs[1]["reason"])
        self.assertIn("source paragraph 3 («She read the letter twice.", provider.repairs[1]["reason"])

    def test_status_names_the_paragraph_of_an_unpaired_translation(self):
        self.split_the_translation()
        why = self.locale_state()["unpaired"]["CH-0001"]
        self.assertIn("5 paragraphs against 4 in the source", why)
        self.assertIn("source paragraph 3", why)
        self.assertIn("A revision of the chapter translates it whole again", why)

    def test_a_refused_carry_names_the_paragraph(self):
        self.split_the_translation()
        report = self.bf.revise_passages(
            self.project, self.book, "CH-0001", [{"note": "Drop the negation.", "paragraphs": [3]}], Provider()
        )
        self.assertEqual(report["locales"][0]["state"], "stale")
        self.assertIn("source paragraph 3", report["locales"][0]["why"])


if __name__ == "__main__":
    unittest.main()
