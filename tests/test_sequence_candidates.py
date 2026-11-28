"""Deterministic candidates handed to the sequence check beside the repetition ones:
British spellings in a book written in American (M106), and the em dashes of a
chapter's narration past one per 1,000 words (M107). Each is counted on the text
the round reads, so a chapter that was fixed stops sending them."""
import json
import unittest

from test_sequence_check import (
    CASE, DOOR, PROMPTS, READER, SequenceFixture, answer, chapter, finding, load_module,
)


class SpellingCandidateTests(unittest.TestCase):
    def setUp(self):
        self.bf = load_module()

    def found(self, text):
        return {row["word"]: (row["american"], row["sentences"]) for row in self.bf._spelling_candidates(text)}

    def test_british_forms_and_their_inflections_are_found_with_their_sentences(self):
        text = (
            "# Chapter\n\nThe defence rested at noon. Mara realised the colours had faded.\n\n"
            "They travelled north past the theatre and the tyre shop, and the grey kerb ran wet."
        )
        found = self.found(text)
        self.assertEqual(found["defence"], ("defense", ["The defence rested at noon."]))
        self.assertEqual(found["realised"][0], "realized")
        self.assertEqual(found["colours"], ("colors", ["Mara realised the colours had faded."]))
        for british, american in (("travelled", "traveled"), ("theatre", "theater"), ("tyre", "tire"),
                                  ("grey", "gray"), ("kerb", "curb")):
            self.assertEqual(found[british][0], american)

    def test_each_form_is_one_candidate_with_every_sentence_it_occurs_in(self):
        rows = self.bf._spelling_candidates("A grey morning. Another grey hour.")
        self.assertEqual(rows, [{"word": "grey", "american": "gray", "sentences": ["A grey morning.", "Another grey hour."]}])

    def test_a_capital_opening_a_sentence_keeps_its_capital(self):
        self.assertEqual(self.found("Grey light filled the room.")["Grey"][0], "Gray")
        self.assertEqual(self.found("“Colour me surprised,” she said.")["Colour"][0], "Color")

    def test_a_capital_inside_a_sentence_is_a_name_and_left_alone(self):
        self.assertEqual(self.found("She met Lady Grey outside the Centre and read the CENTRE sign."), {})

    def test_dialogue_is_spelled_too(self):
        self.assertIn("neighbour", self.found("“My neighbour has the keys,” he said."))

    def test_words_that_only_look_alike_are_not_candidates(self):
        self.assertEqual(self.found("The greyhound licensed a program at the centrifuge, honestly."), {})

    def test_a_heading_is_not_read(self):
        self.assertEqual(self.found("# The Grey Theatre\n\nShe sat down."), {})


class CapsuleFixture(SequenceFixture):
    def directives(self, *rows):
        path = self.project / "book-forge.yaml"
        config = json.loads(path.read_text())
        config.setdefault("style", {})["directives"] = list(rows)
        path.write_text(json.dumps(config))

    def capsules(self, provider, key):
        return [row["capsule"] for row in self.sequence_capsules(provider) if row["task"] == self.seq(key)]


GREY = "The grey door stood open."


class SpellingCapsuleTests(CapsuleFixture):
    def test_a_book_in_american_hands_its_british_forms_to_every_read(self):
        self.directives("Plain past tense.", "Use American Spelling throughout.")
        provider = self.provider({}, [self.revision(chapter(CASE, GREY))])
        self.close(provider)
        for key in ("1-reader-a", "1-reader-b"):
            (capsule,) = self.capsules(provider, key)
            self.assertEqual(capsule["spelling_candidates"], [{"word": "grey", "american": "gray", "sentences": [GREY]}])

    def test_a_book_that_does_not_ask_for_it_is_not_handed_them(self):
        provider = self.provider({}, [self.revision(chapter(CASE, GREY))])
        self.close(provider)
        for capsule in self.capsules(provider, "1-reader-a"):
            self.assertNotIn("spelling_candidates", capsule)

    def test_a_chapter_with_none_sends_no_key(self):
        self.directives("American spelling.")
        provider = self.provider({}, [self.revision(chapter(CASE, DOOR))])
        self.close(provider)
        (capsule,) = self.capsules(provider, "1-reader-a")
        self.assertNotIn("spelling_candidates", capsule)

    def test_the_round_after_the_edit_is_not_handed_it_again(self):
        self.directives("American spelling.")
        provider = self.provider({"1-reader-a": [answer(finding("Q-01", "The grey door", "The gray door", kind="spelling"))]},
                                 [self.revision(chapter(CASE, GREY))])
        self.close(provider)
        self.assertIn("The gray door stood open.", self.manuscript().read_text())
        (later,) = self.capsules(provider, "2")
        self.assertNotIn("spelling_candidates", later)


class SpellingPromptTests(unittest.TestCase):
    def test_both_prompts_explain_the_key_and_accept_the_kind(self):
        for prompt in ("sequence-checker", READER):
            with self.subTest(prompt=prompt):
                text = (PROMPTS / f"{prompt}.md").read_text()
                self.assertIn("`spelling_candidates`", text)
                self.assertIn("`american`", text)
                self.assertRegex(text, r'"kind":"[a-z|]*\|spelling[|"]')



def words(count):
    return " ".join(["memory"] * count)


class DashCandidateTests(unittest.TestCase):
    def setUp(self):
        self.bf = load_module()

    def test_past_the_allowance_every_narration_sentence_with_a_dash_is_a_candidate(self):
        first, second = "The door stood open—nobody had closed it.", "She waited -- then she went in."
        sentences, allowance = self.bf._dash_candidates(f"# Chapter\n\n{first} {words(600)}\n\n{second}")
        self.assertEqual((sentences, allowance), ([first, second], 1))

    def test_at_the_allowance_none_is(self):
        self.assertEqual(self.bf._dash_candidates(f"The door stood open—nobody had closed it. {words(600)}"), ([], 1))

    def test_the_allowance_is_one_per_thousand_words_rounded_down(self):
        dashed = " ".join(f"Room {n} was empty—as before." for n in range(3))
        self.assertEqual(self.bf._dash_candidates(f"{dashed} {words(2190)}")[1], 2)
        self.assertEqual(len(self.bf._dash_candidates(f"{dashed} {words(2190)}")[0]), 3)
        self.assertEqual(self.bf._dash_candidates(f"{dashed} {words(3100)}"), ([], 3))

    def test_dashes_in_dialogue_are_not_counted(self):
        text = (f"The door stood open—nobody had closed it. {words(600)} “I didn’t—” She stopped. "
                '"Wait—listen," he said. “Not now—not ever.”')
        self.assertEqual(self.bf._dash_candidates(text), ([], 1))

    def test_a_sentence_with_two_dashes_is_one_sentence(self):
        text = f"The door—open, unlocked—stood there. {words(600)}"
        self.assertEqual(self.bf._dash_candidates(text), ([], 1))

    def test_a_dash_after_a_line_of_dialogue_is_narration(self):
        line = "“Go,” she said—and he went."
        sentences, _ = self.bf._dash_candidates(f"The door stood open—nobody had closed it. {words(600)}. {line}")
        self.assertEqual(sentences[-1], line)

    def test_a_hyphen_or_an_unspaced_pair_is_not_a_dash(self):
        self.assertEqual(self.bf._dash_candidates(f"A well-known road. A two--lane road. {words(600)}")[0], [])


ONE = "The door stood open—nobody had closed it."
TWO = "She waited—then she went in."


class DashCapsuleTests(CapsuleFixture):
    def test_every_read_is_handed_the_sentences_and_the_allowance(self):
        provider = self.provider({}, [self.revision(chapter(ONE, TWO))])
        self.close(provider)
        for key in ("1-reader-a", "1-reader-b"):
            (capsule,) = self.capsules(provider, key)
            self.assertEqual(capsule["dash_candidates"], [ONE, TWO])
            self.assertEqual(capsule["dash_allowance"], 1)

    def test_a_chapter_within_its_allowance_sends_neither_key(self):
        provider = self.provider({}, [self.revision(chapter(ONE, DOOR))])
        self.close(provider)
        (capsule,) = self.capsules(provider, "1-reader-a")
        self.assertNotIn("dash_candidates", capsule)
        self.assertNotIn("dash_allowance", capsule)

    def test_the_round_after_the_fix_is_not_handed_them_again(self):
        provider = self.provider({"1-reader-a": [answer(finding("Q-01", "waited—then", "waited, then", kind="dash"))]},
                                 [self.revision(chapter(ONE, TWO))])
        self.close(provider)
        self.assertIn("She waited, then she went in.", self.manuscript().read_text())
        (later,) = self.capsules(provider, "2")
        self.assertNotIn("dash_candidates", later)


class DashPromptTests(unittest.TestCase):
    def test_both_prompts_explain_the_keys_and_accept_the_kind(self):
        for prompt in ("sequence-checker", READER):
            with self.subTest(prompt=prompt):
                text = (PROMPTS / f"{prompt}.md").read_text()
                self.assertIn("`dash_candidates`", text)
                self.assertIn("`dash_allowance`", text)
                self.assertIn("changes no word", text)
                self.assertRegex(text, r'"kind":"[a-z|]*\|dash"')


if __name__ == "__main__":
    unittest.main()
