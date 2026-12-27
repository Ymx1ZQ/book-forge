# Revise passages of a promoted chapter

Two commands change a chapter that is already promoted without redrafting it.
`revise --note` and `humanize` change whole paragraphs, and every paragraph they
do not name stays byte-identical, in the source and in every translation.
`revise --sequence` changes the exact spans its edits name, and sends its
`exposition` and `argument` findings through `revise` as notes.
`revise --facts-only` rewrites the facts the chapter recorded for the chapters
after it and changes no paragraph.

```text
book-forge revise --book <id> --chapter <ch> --note "<what to change>" [--anchor "<words of the passage>"]
book-forge revise --book <id> --chapter <ch> --notes <notes.json>   # [{"note": "...", "anchor": "..."}, ...]
book-forge revise --book <id> --chapter <ch> --notes <notes.json>   # {"notes": [...], "keep": ["sentence", ...]}
book-forge revise --book <id> --chapter <ch> --keep <keep.json>     # ["sentence", ...]; with or without notes
book-forge revise --book <id> --chapter <ch> --note "<a fact about the book>" --correction   # also recorded as an author correction
book-forge revise --book <id> --chapter <ch> --sequence
book-forge revise --book <id> --chapter <ch> --note "<the facts to rewrite, and what the prose says>" --facts-only
book-forge humanize --book <id> [--chapter <ch>]
```

## revise

The author's note goes to the reviser with the chapter numbered by paragraph.
With `--anchor`, only the paragraphs containing those words may change;
without it, the reviser names the fewest paragraphs the note needs. The
technical editor rules each rewritten paragraph: the note is met, and no fact,
beat, point of view or tense moved. A paragraph it does not pass reverts.

The rewritten paragraphs are counted for em dashes as the sequence check counts
them: one narration sentence with a dash per 1,000 words of the chapter, at
least one; dialogue is not counted. When the rewrite takes the chapter past
that allowance, the reviser is asked once, before the technical editor rules,
to rewrite the sentences over it without the dash. A paragraph that still adds
a dash past the allowance reverts, and `reverted` quotes its sentences.
In a book whose style directives ask for American spelling, the chapter prose the
engine promotes has its spaced em dashes closed up (`word—word`).

An anchor the chapter does not contain is refused before any call. The heading
cannot change. A note that would change a beat of the chapter's contract is
declined: contracts are not versioned yet. A paragraph cannot be removed, so a
cut that spans paragraphs is phrased as a rewrite of each one.

The paragraphs the technical editor passed are read by the sequence check
before they are promoted, each with one paragraph on each side, and the check is
handed what each paragraph said before and the note it answered. Its edits pass
the same gate as in a chapter check, and may reach a neighbour. The paragraphs
those edits changed are read once more, for at most two reads in all. An edit
the second read asks for is not applied and is listed under `sequence_open`, as
is any finding the check left open. A revision is never held back for one.
An edit that adds or merges paragraphs is not kept, because the translations
pair paragraphs by position. `changed` lists the paragraphs the reviser and the
check changed, and each translation carries them all. The read is recorded under
`sequence` in the revision's entry in `passages.json`. When the read does not run,
the revision is promoted as the technical editor passed it. The read is then
left due in `.book-forge/reads-due.json`, and the next `run` performs it.
The read's `exposition` and `argument` findings go to the passage reviser as a
sequence check's notes do, under `passages` in the report. That revision is
read the same way, and the notes its own read raises are recorded without a
further revision.

A note that changed none of its paragraphs is listed in `not_applied`, with
the reason: the technical editor's when its change reverted, otherwise the
reviser's own. Each one also prints a line on stderr. `state` is `revised`
as soon as one note changed the chapter, so read `not_applied` before taking
every note as done.

The reviser is also given the facts the chapter recorded in `state.yaml`, and,
for the latest closed chapter in the book's order, `reader-state.md`. The next chapter's writer reads
them as the story so far. The reviser rewrites each one its change makes untrue
and names the paragraphs that made it untrue. A rewrite is taken only when every
paragraph it names was kept. A taken rewrite changes:
- the fact in `state.yaml` and in `work/<ch>/consequences.json`;
- the reader state in `reader-state.md` and in the chapter's synthetic.

The answer lists the rewritten facts under `facts`. A revision of the last
closed chapter also refreshes the tail the next chapter is drafted from.

## revise --facts-only

A recorded fact can contradict prose that is already right: a correction made
before facts were rewritten with the prose, or a restore that brings back the
facts a commit held. A plain `revise` cannot correct that fact, because it takes
a fact rewrite only beside a paragraph it changed. `revise --facts-only`
rewrites the fact from the prose and changes no paragraph.

The note names the facts to rewrite and says what the prose states. The reviser
is given the chapter numbered by paragraph, the facts the chapter recorded in
`state.yaml` and the note, with `facts_only` set and `allowed` empty. It returns
each fact the note names, rewritten whole, with the paragraphs that state it.

- A rewrite is taken when it names at least one paragraph and every paragraph
  it names is in the chapter. A taken rewrite changes the fact in `state.yaml`
  and in `work/<ch>/consequences.json`.
- A paragraph in the answer is dropped and named on stderr. The manuscript,
  the translations, the locale state, the tail and `reader-state.md` stay
  byte-identical.
- No technical editor, dash repair or retranslation runs.
- It runs as its own task, `REVISE-FACTS-<book>-<ch>`. Its commit holds the
  changed facts and the revision record in `reviews/<ch>/passages.json`.

The answer lists the rewritten facts under `facts` and each rewrite not taken
under `facts_dropped`, with why. `state` is `facts rewritten` when one was
taken; otherwise it is `unchanged`, and `not_applied` gives the reviser's
reason for each note.

A chapter with no recorded facts is refused before any call. The flag takes no
`--sequence`, no `--correction` and no kept sentences.

## The facts check after a text change

A closed chapter whose text changed since its facts were last checked has its
facts checked at the next `run`, before it drafts or moves past the chapter
(`run.md`): a hand edit and its adopt, a sequence check's edit, `revise
--sequence`, a continuity repair, a restore, and a chapter closed before the
check existed. The engine runs `revise --facts-only` with a note it writes. The
note gives the paragraphs that changed, as they read before and as they read
now, or asks for the whole chapter when the earlier text cannot be read or the
changed paragraphs are too long to quote in one attachment of the call. It
asks for each recorded fact the change made untrue: one the paragraphs now
contradict or that only their earlier text stated, or, on the whole chapter,
one it contradicts or that says something happens which it does not show. A
fact that says what a character does not know, does not do or does not
connect, or what the chapter sets up for a later one, stands unless the
chapter contradicts it. The
revision's record in `passages.json` has origin `facts-check`.

A passage revision does not leave a check due when the facts were true to the
text before it, because its reviser rewrites the facts its own change makes
untrue. `revise --facts-only` fixes a fact you know is wrong at once. It answers
only for the facts its note names, so it does not clear a check already due.

## Author corrections

A note that states a fact about the book, not about one wording ("she signs the
report in CH-0032; do not name it here"), is lost with the prose when the
chapter is reset and drafted again. Mark it as a correction: `--correction`
marks every note of the call, and in a notes file a note can carry
`"correction": true` of its own. Before any call, the note is recorded once in
`books/<book>/author-corrections.json`, naming the chapter, as `design book
--findings` records its findings, and the answer lists its ids under
`corrections`. The note is also applied to the prose as any other note is.

Every later draft of the chapter reads the corrections that name it: the
writer, each pivotal variant and a bake-off candidate. The contract half of the
technical review reports prose that contradicts one as blocking, and the
chapter reviser keeps them. The design audits read them as they read every
correction, so the design is audited again before the next chapter is drafted.
A finding of that audit that names only closed chapters changes no prose: it
is listed in `books/BOOK-ID/needs-revise.json` with the `revise` command that
would change each chapter, and it holds nothing. Delete a row from the file to withdraw
a correction.

A correction that renames quotes the old name and the new: `change 'Ada Marsh'
to 'Ada Rowe'`. It retires each word of the old name that it changes, when two
conditions hold: the name it ends at is in the canon, and the old word is
nowhere in the canon. A name renamed twice ends at the last name.

The engine then does four things, whichever chapter the correction was given on:
- It tells every prose role the retired names.
- It replaces a retired name in a draft before the reviews read it, and again
  in the chapter's final text before the chapter closes. Each replacement
  prints a line and is kept in `reviews/<ch>/retired-names.json`.
- Before a chapter is drafted, it replaces retired names in the same way in
  three places: the facts every closed chapter recorded, the tail the next
  chapter is drafted from, and `reader-state.md`.
- It does not rewrite a closed chapter that still uses a retired name. A stderr
  line names that chapter and gives the `revise --correction` command that
  corrects it.

## Kept sentences

An editor can ask that some sentences of a chapter stay as written: a `keep`
list in the notes file, or `--keep <file>` naming a JSON list of sentences, with
or without notes. They are recorded once, in `books/<book>/feedback/<ch>.json`
under `keep`, and every later revision of the chapter reads them there. A
sentence is matched word for word, runs of whitespace counting as one space,
and must stand inside one paragraph; one the chapter does not contain is
refused before any call, with the sentence quoted, and nothing is recorded.

- `revise --note` tells the reviser the kept sentences. A rewritten paragraph
  that held one and no longer holds it is asked once to put it back, in the
  same call that rewrites the dashes over the allowance; a paragraph still
  without it reverts, and `reverted` quotes the sentence.
- `revise --sequence` and the continuity repair skip an edit whose text
  overlaps a kept sentence and report it: `skipped` in the sequence report,
  a line on stderr for both. A skipped sequence edit does not keep the
  chapter open; the continuity flag it answered stays open.
- `humanize` skips a note whose quote overlaps a kept sentence and reports it
  under `skipped`.
- The style re-revision of a closed chapter tells the reviser the kept
  sentences, and a revision that drops one is refused: the chapter keeps its
  prose and the task blocks with the sentence quoted.

A kept sentence the chapter no longer holds, after a reset or a hand edit, is
named on stderr and no longer kept. Remove one from the file by hand.

## revise --sequence

Runs the sequence check a chapter gets before promotion on a chapter already
promoted: up to three rounds, each edit applied only when its text occurs once
in the chapter, changes something and stays small. The manuscript is edited in place, each
edit is recorded with its old and new text in `.book-forge/sequence-repairs.jsonl`,
and the chapter is adopted as its current version, which marks its translations
stale. The report's `carry` names each of them with the source paragraphs it needs,
and `through` the later translations that read stale only because they follow it,
as a continuity repair reports them. An `exposition` or `argument` finding carries no edit: its paragraph then
goes to the passage reviser with the finding as its note (origin `sequence`),
and the report's `passages` is that revision's report. A note on a paragraph an
author's note revised is not sent: the author's note outranks the line read, so
the note is listed under `passages.set_aside` with the author's note it yields to,
and named on stderr. The paragraph is found by the text the author's note wrote
(`revised` in the feedback file), so the link holds when the paragraphs are
renumbered or a span edit changes a few of its words. No reviser follows for
the other findings: one still open after the last round is reported by id with
its reason, and the chapter keeps the edits made so far. The edits of the third
round are read again on their paragraphs, as before promotion (see the sequence
check in `run.md`). It takes the book's advance lock, so it does not run beside `advance`.

Report which edits were applied, which findings stayed open, and which
translations are now stale.

## humanize

A reader that did not write the chapter reads it for the shapes of generated
prose: negated contrasts, closers that explain the scene, sentences built for
effect, rotating epithets, objects acting for people, forced triads, stacked
hedges, paragraphs that restate the one before. It is given the scanner's hits
and looks for the rest. Dialogue is the character's voice and is left alone.
Each note names one paragraph and goes through `revise`. A chapter with no
notes costs one call and is not touched.

## Translations

When the source changed, each translation of the chapter translates again
only the changed paragraphs, with the paragraphs around them as context. The
translation critic checks each new paragraph against the new source; one it
finds wrong is translated once more with its note. When the translation review
is on, the locale reader then reads the new paragraphs, each with one neighbour,
without the source. Its warnings go to the locale reviser, and the paragraphs the
reviser changed are read again, for at most two rounds, as in a chapter's review
(`translate.md`). The chapter is then current against the revised source. A translation whose paragraph count differs from
the source cannot be paired by position: its locale reports `stale`, and
`translate next <book> <locale>` translates the chapter whole again. A
translation whose new paragraphs were not all returned (`partial`) or whose
call failed is stale too: `translate next` carries the changed paragraphs once
more, and translates the chapter whole if they still do not all come back. A
translation already behind its source before the revision, after a continuity
repair for instance, receives every paragraph changed since it was made, or
stays stale for `translate next` when those cannot be paired.

Run `translate review <book> <locale> --chapter <ch>` afterwards for the full
read-back of the chapter in its language.

## Records

- `books/<book>/reviews/<ch>/passages.json`: every revision, with notes,
  before and after of each paragraph, verdicts, refused answers, dispositions.
- `books/<book>/feedback/<ch>.json`: each note with its origin (`author` for
  `revise --note`), its status, the paragraphs it changed and their text as it
  left them (`revised`), and `keep`, the kept sentences.

Report to the user which paragraphs changed, which reverted and why, and the
state of each translation.
