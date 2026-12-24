"""M164 (cause 4): the locale reader is asked for the verb its noun takes, the tense of
a flashback and a subject left out after a change of subject: three classes a reader
of a pilot project's first Italian chapters found past every read."""
import unittest
from pathlib import Path

PROMPTS = Path(__file__).parents[1] / "assets" / "prompts"


class LocaleReaderPromptTests(unittest.TestCase):
    def test_the_reader_is_asked_the_three_new_questions(self):
        text = (PROMPTS / "locale-reader.md").read_text(encoding="utf-8")
        for phrase in (
            # Collocation, with the pairing made concrete.
            "A noun after a light verb",
            "name to yourself the verb a writer of this language would use with that noun in that sense",
            "a question is *fatta*, never *chiesta*",
            "Go through the passage once for this alone",
            "decide first which sense of the noun the sentence means",
            # An idiom carried over word for word.
            "an idiom of the other language put word for word",
            # The tense of a flashback.
            "a **tense that leaves a flashback**",
            "(in Italian the trapassato)",
            "(in Italian the passato remoto)",
            # A subject left out after a change of subject, and when it is not one.
            "a **subject left out after a change of subject**",
            "to the point-of-view character when the chapter follows one",
            "It is not a finding when the sentence itself settles who acts",
            # Each is graded at least warning.
            "a subject left out that the reader gives to the wrong person, a flashback whose tense slides",
        ):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, text)


if __name__ == "__main__":
    unittest.main()
