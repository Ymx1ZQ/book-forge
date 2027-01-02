# Translate a book by locale

Use this route only when the user explicitly requests a target locale.

1. `translate add BOOK TAG` creates the isolated locale workspace and makes no
   model call. Never create it implicitly.
2. `translate next BOOK TAG` translates one next chapter; `translate run` walks
   the current source chapters serially.
3. `translate status` is zero-model and reports completion/currentness. A
   chapter whose source changed after it was translated is listed in
   `stale_prose` with its cause, and `current` is false. A chapter whose
   paragraph count differs from its source is listed in `unpaired`: a revision
   of it cannot be carried paragraph by paragraph and translates it whole again.

Each chapter receives source prose, its contract, explicit canon, prior
translated boundary, locale style, glossary, and localized metadata. The normal
path is one low-reasoning translator call; validation permits at most two repairs.
Source prose remains authoritative. The translation keeps the source's
paragraphing, one paragraph for each of its paragraphs, because a revision of
the source is carried into the translation by paragraph position; validation
refuses a translation with a different count. The refusal, which the repair
ask carries, names both counts and the source paragraphs where they part: one
the translation split in two, two it joined, one it dropped, or a paragraph it
added. Each is given by number and opening words, at most three, so the repair
knows where to look. `unpaired` in `translate status` and a revision that cannot
carry its paragraphs name the same paragraphs.
The locale style decides punctuation, never where a paragraph ends: the edition
sets each speech apart in every language.

A revision whose changed paragraphs reached the translation leaves it current.
One that could not reach it, or reached it in part, leaves it stale, and so
does a source edit the continuity reviser or the sequence checker adopted.
`translate next` and `run` take a stale chapter in chapter order with the
untranslated ones. They first carry only its changed paragraphs, as a revision
does. That needs the source text the chapter was translated from on record, the
same number of paragraphs in that text, the present source and the translation,
and at most ten changed paragraphs. Otherwise, or when a paragraph comes back
untranslated, they translate the chapter whole again. The report lists the
first kind under `carried` and the second under `translated_again`.
Publication of the locale, a draft included, is refused until they have. A translation kept through
`adopt --keep-translations` stays current, and so does one carried by hand: a
source edit adopted, then written into the translation and adopted there. The hand carry counts only when every source paragraph the edit changed has its paragraph
at the same position changed in the translation; otherwise the adopt names the paragraphs not carried
and the chapter stays stale. When the translated paragraph already says what the new source says,
`adopt SOURCE-… --keep-translations` moves the pin, and the adopt's line names that command. A
change to canon, glossary, style or metadata regenerates nothing.

The registry ties each translated chapter to the style, glossary and metadata
it was made under. A chapter translated after a hand edit of the style is tied to
the edited style. The terms a chapter appends to the glossary leave the chapters
before it current, because an append changes no row they were made against. A
hand edit of the glossary or the style makes the chapters translated before it
read as stale in `status` telemetry. Adopting such a chapter as it stands
accepts it under the present style and glossary.

## Reading the translation back

A translation used to be one call that nobody read, while the prose had a cold reader, a technical editor, four style reviewers and a reviser. `translation.review` in `book-forge.yaml` turns the read-back on, and it is on unless the project sets it to `false`.

Half of it costs nothing. The glossary is machine-readable, so a term the source uses whose agreed rendering never reaches the translation is an exact finding — no model is asked. `translations/<locale>/checks.yaml` carries what the locale can state as a rule: `forbidden` is a list of `{pattern, reason}`, checked against the delivered translation before it is accepted, so a form the locale bans sends the chapter back for repair the way a wrong number already does. A pattern ignores case unless its row adds `case_sensitive: true`: `stette` must also catch the `Stette` that opens a sentence, but a rule such as `\b(a|da|di)\s+(il|lo)\b` then also matches the `A lo` in `Settore 7-A lo accolse`, so write a rule that capitals would break as case-sensitive. The refusal quotes each match, the sentence around it and the pattern with its case rule, and a number refusal names each number that differs and its sentence on both sides; the translator's next ask receives that text as its repair reason. An absent or empty file is legal; the locale is then checked by the glossary alone.

The suspension mark is the project's rule, because the mark belongs to the language:

```yaml
forbidden:
  - pattern: '—[»”"]'
    reason: a suspended sentence takes the locale's suspension mark, not a dash
```

The other half is the `translation-critic` role: source and translation side by side, plus the style and the glossary, returning findings that each cite the source text, the translated text and the rule broken. A finding citing nothing is set aside and recorded — it names nothing a repair could substitute. Findings at `warning` or `blocking` drive one repair call to the translator, and the repair is held to the same validation the translation was: if it does not pass, the translation that did is kept.

**The critic never runs on the translator's model.** A model rereading its own rendering shares the blind spots that produced it and approves them. `roles.translation-critic` naming the translator's model is refused when the config is read. Left unset, it resolves to the catalogue's judge-grade model, and to another model if the translator already holds that one.

`translate review <book> <locale>` runs the same pass over a translation already on disk, for chapters translated before any of this existed. `--chapter CH-0001` reads back one. It reports, per chapter, the verdict, how many findings by kind, how many were set aside, and whether a repair was applied.

Nothing here stops a run. A critic that cannot be reached, an answer that will not parse, a repair that comes back worse: each is recorded beside the chapter and the run goes on.

### The reader's warnings

Before the critic reads it, the chapter is written again in its language by the locale reviser and read by the locale reader, which is given neither the source nor the glossary. Every slice is also read by the second reader, `openrouter/mistralai/mistral-5-flash` at `high`, with the same envelope. Each of its stumbles quoting a sentence the locale reader already raised is dropped. The others carry `read: second` and follow the same path. A failed second read is printed and does not mark the chapter unread. `roles.locale-reader.second_reader` names another model (`{model, variant}`) or turns it off (`false`). A translation bake-off reads with the locale reader alone, so its scores compare with earlier ones. Each sentence the reader still stumbles on at `warning` or `blocking` goes back to the locale reviser with what the reader said. The paragraphs the reviser changed are then read again, each with one paragraph on each side. When those runs would number at least the chapter's slices, the chapter is read whole, as the first read is, which also asks about names, and its findings replace the earlier ones; a chapter of one slice is always re-read whole. This repeats for at most two rounds, and each later round sends only what the last re-read found. A change made after the last read is read the same way before it is promoted. That covers the repair the critic asks for, the paragraphs a source revision carries into the translation, and a read a `restore` left due (`lifecycle.md`). `translate next` performs a due read on a current chapter once the source's own due read is done, and lists the chapters still waiting under `reads_due`.

The calls of one read run side by side: every slice, and the second reader beside the locale reader. So do the locale reviser's slices. `translation.call_workers` in `book-forge.yaml` sets how many run at once. It is 3 when the project says nothing, and 1 asks the calls one after another. A value that is not a whole number of at least 1 is refused before `translate next` makes any call. The pool never takes more than the four claims the engine allows at once, counting those already held, so three run while the translator holds its own. Each call has its own task: `LOCREAD-<book>-<chapter>-<locale>-P<first paragraph>-R1` for the locale reader, `-R2` for the second reader, and `LOCREV-<book>-<chapter>-<locale>-P<first paragraph>` for a reviser slice; a bake-off's read derives its tasks from its own id the same way. Findings and pieces are joined in paragraph order, so a read gives the same rows, with the same ids, at any pool size. A call that fails is recorded on its own task, and the other calls' answers stand. An `opencode run` holds about 600 MB, which is what the default of three is sized for.

What the reader still stumbles on after the last round is recorded in the chapter's review under `reader_open`, with id, severity, sentence and issue. It does not hold the chapter back. The export lists it per chapter, on stderr and under `reader_open` in its result and in the edition manifest, for as long as the sentence stands in the chapter.

A word a withheld row's `never_write` lists is refused in a translation before the row's reveal: in the translator's answer, the locale reviser's rewrite, the critic's repair and a paragraph carried from a changed source. A carried paragraph that writes one is asked for again with the reason, and is not carried if it still does. A translated chapter that writes one is not promoted. `export` lists any that a hand edit or an older translation left, under `withheld_leaks` (`design.md`).

### How often the cheap checks are right

The deterministic checks cost nothing and are sometimes wrong: a string rule cannot tell one sense of a word from another, and a glossary row that fixes `trestle` as a jetty has nothing to say about a trestle table. So the findings go to the critic labelled as the machine's, and its answer carries a verdict on each — `holds` when the translation really is missing what the check says, `mistaken` when the check is wrong.

A finding called mistaken is dropped before the repair, so a false positive no longer costs a repair call or risks a needless edit. Silence is not a refutation: a finding the critic does not rule on holds.

`translate review` reports the counts per chapter and across the pass — raised, held, mistaken — and the review file beside each chapter records them with the reason given for each dismissal. When four or more findings are raised and fewer than half hold, the run says so by name, because a check that is mostly wrong is a defect in the check rather than in the book.

### When a review is finished

`translate review` always finds something, because that is what the critic is asked to do. Without a stopping condition the decision of when to stop reading falls to whoever is watching, by feel — CH-0001 of the book this was built for was read back four times and returned 17 findings, then 6, then 12, and nothing could tell three improvements from three inventions.

Every pass now records what it found in a form the next pass can compare: a fingerprint per actionable finding — its kind and the span it quotes, with spacing and case flattened — the hash of the text it read, whether a repair was applied, and the count. It lands in `reviews/<chapter>.state.json`, beside the promoted review rather than inside it, because the repair's outcome is only known after that receipt is written.

`--until-clean` reads a chapter back until one of four things happens, and the report says which: **clean**, no actionable finding left; **no-progress**, a count that did not fall from the pass before; **nothing-applied**, a repair that changed nothing, so the next pass would read the same text and ask the same question; or **cap**, `REVIEW_PASS_CAP` passes. Without the flag it reads once, as before.

Two signals are reported whenever they occur, and stay reported for the whole run once they have. A finding that comes back unchanged after a repair that claimed to apply it means the repair did not land — worse than one that refused, because the refusal was at least recorded. And a verdict of `faithful` beside a finding that changes meaning is a critic contradicting itself in one answer: the findings stand, the verdict is recorded as inconsistent, and the run says so.

## What the glossary is allowed to hold

A glossary row is a name or a coinage whose rendering must not vary anywhere in the book. Everything else the translator learns doing a chapter — an ordinary word it had to think about, a tense it got wrong once, a sentence it would render the same way again — is kept beside the chapter in `translations/<locale>/notes/<chapter>.json` and costs the book nothing.

The distinction is not guessed. The translator returns `kind` on each update, `term` or `note`, because it knows which it meant; the lengths are the backstop for an answer that omits the field or gets it wrong, counted on the row's shortest alternative with glosses stripped, because `the Wall (the tidal bore) / tide-wall / bore` is one name written three ways and counting it raw refuses the book's own coinages.

It matters because a row is not stored, it is *read*: into every translator, critic, reviser and repair call for the rest of the book, and cited as the authority against every later chapter. An ordinary word promoted to a fixed rendering turns a defensible synonym in chapter twelve into a finding. The book this was built for reached 219 rows holding `By then → A quel punto` and whole sentences of prose.

`translate glossary <book> <locale>` re-derives an existing glossary through that rule and reports; `--apply` moves what is not a term into `notes/from-the-glossary.json`. It is a route rather than a one-off script because every project that ran the old behaviour carries the same rows.

## Comparing translators

`bakeoff <book> <chapter> --locale <tag> --models a,b,c` translates one chapter under each model on an identical capsule and promotes none of them. Drafts land in `books/<book>/work/<chapter>/bakeoff-<locale>/<slug>/`.

Scored by the monolingual reader and never against a reference translation: refinement is measured to lower string similarity while human readers rate the result better, so ranking by distance from a model answer orders the candidates backwards. What is counted is what a reader of the target language stumbles on, plus the locale rules the text breaks, per thousand words; ties go to the cheaper model.

A locale rule broken does not disqualify a candidate. The normal path gives a translator two repairs after a validation failure and this route gives none, so a first-attempt rule break would drop a model out of the comparison entirely — which is what happened to the incumbent on the first real bake-off, leaving nothing to compare it against. It is counted as a defect instead. Only an answer nobody can parse is `unusable`.

## Open continuity flags

`translate next` and `translate run` refuse a chapter while the book has open continuity flags on it or on an earlier chapter. The refusal names the flags and `continuity resolve`; `--accept-flags` translates anyway.
