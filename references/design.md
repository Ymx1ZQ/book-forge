# Design universe or book

Use this route only for `design`.

- `design universe` makes one high-reasoning designer call followed by one
  independent canon-auditor call. It creates stable world rules, chronology,
  places, factions, characters, themes, and style blocks.
  The designer is given the universe brief and the brief of every book already
  registered, and the auditor reads the same briefs: a canon row that
  contradicts what a brief states about a person, place, faction, era or event
  is blocking and is repaired against the brief, while detail a brief does not
  state is the designer's to add. The verdict records a hash of the briefs it
  read. `design universe` audits again when a brief has changed since, or when
  the verdict predates this check; a changed brief also holds drafting until
  the universe is audited again.
  After the whole-world pass, the audit reads the cast against the briefs in
  passes of four characters: each pass holds those rows in full, every
  character's id, name and tier, the kernel and the briefs, and compares each
  field with every statement the briefs make about that person. Its findings
  carry the pass in their id (`A-cast-2-F-001`). A pass whose answer cannot
  be read is asked once more, then recorded as unread under `unverifiable`.
  The check enters the briefs hash, so a verdict written before it is
  audited again.
  A repair round is told each cast row's tier, its words now, the tier's
  range and required fields, and how full every tier is. A row may leave out
  the fields its tier does not require, or move up one tier while that tier's
  count stays in range. An answer outside the range goes back with the words to
  cut or add, up to three answers per round.
  A finding that names an id with no row (a character both briefs name who was
  never written) has that row created by the repair. A round that touches the
  cast is also given the next three free character ids: a removed duplicate
  leaves its tier's count, and the repair may fill the tier with a character
  the briefs name who has no row. An answer that leaves a tier outside its
  count goes back with the rows the tier must gain or lose. A row under any id
  the round was not given is ignored.
  A round with more than six rows to rewrite or create asks for them in slices
  of at most six, kept in `round-N/slice-K/`: rows one finding names stay
  together, slices that create rows go first, and each slice reads the canon
  as the slices before it left it and must leave it valid. The round is
  written and audited once, after its last slice. A repair answer that spent
  its ceiling with nothing written is asked again one rung lower, then on the
  fallback model, and every call, a failed one included, is recorded in the
  slice's `calls-repair.json`, and each answer in `raw-repair.txt`,
  `raw-repair-2.txt` and so on.
  A rewritten row is the present row with the answer's fields over it: a field
  the answer leaves out keeps its present text. A row the validator refuses
  for missing content is asked for again with the field it needs. A slice
  still refused after its asks, unreadable, naming none of its rows, or left
  without an answer keeps its rows as they were, and the round goes on with
  the next slice. Its findings go into the next round beside the audit's. A
  round in which no slice changed anything ends the run with the reasons, and
  so does a finding still unrepaired after the last round.
- `design universe --findings FILE` repairs the canon against a review made
  outside the engine, since the canon is never edited by hand. FILE is a JSON
  list of findings, or `{"findings": [...]}`. Each names its rows in
  `repair_scope` or `rows` (`CHR-0001` or `CHR-0001#secret`) and says what is
  wrong in `issue`, or in other text fields (field, canon quote, brief quote,
  fix), which are joined. They join the stored verdict's blocking findings and
  go through the repair rounds above, then the audit runs as usual. A finding
  that names no universe row refuses the file before any call. The audit does
  not re-check the review's own findings: run the review again on the result.
  A finding may name `STYLE-0001`, the style every chapter imports. The round
  rewrites the style object before the canon rows, with the briefs in front of
  the designer, and writes `universe/style.md`. The universe audit also reads
  the style against the briefs, so a style that contradicts a changed brief
  blocks and is repaired like a canon row.
- `design book --book BOOK-ID` makes the same two-call pattern for premise,
  causal arc, entry/exit state, chapter contracts, relation imports, and exact
  obligation targets.
- A chapter that comes before a withheld row's `revealed_in` and writes one of
  the row's `never_write` words (whole word, any case) in its title, summary,
  want, obstacle, turn, beats, plants, reveals or new terms is a blocking
  engine finding, `withheld.leaked`, which names the chapter. The book audit
  adds it to the auditor's findings, so the repair rounds rewrite the chapter.
  A clean verdict does not stand over a design that leaks, so drafting holds
  until `design book` has run. A repaired chapter that still leaks is asked
  for again in place, with the leak quoted.
- The same words are checked on the prose. A writer's answer that writes one
  before the row's `revealed_in` is refused. So is a translation: the
  translator's answer, the locale reviser's rewrite, the translation repair and
  a changed paragraph carried into a translation are each refused with the row
  and the word, and take the route that step gives any refused answer. A word
  the source chapter writes as well is not refused in its translation, because
  the source is what leaks. A translated chapter that writes one is not promoted,
  whichever step wrote it. `export` lists every exported chapter, source or
  translation, that writes one before its reveal, with the language, the row and
  the word, on stderr and under `withheld_leaks` in its result and manifest; the
  edition is still written. The translation checks and the listing read the
  row as the design holds it now as well as the chapter's stored contract, so a
  word added through `design book --findings` after a chapter closed applies to
  that chapter's translations.
- `never_write` may list words of a target language: a word that appears only in
  a translation is listed as it is written there. Words are matched whole, so
  each inflected form is listed on its own (`vetromare`, `vetromari`). An
  all-lowercase word matches in any case; a capitalised word is a name and
  matches as written or in capitals.
- `design book --book BOOK-ID --findings FILE` repairs a designed book against
  a review made outside the engine, such as the author's notes on the plan.
  FILE has the shape `design universe --findings` takes. A finding names
  chapters of the book (`CH-0008`). It may also name `ERA-` or `EVT-` rows,
  which the round rewrites first, the book's withheld facts (`WH-0002`), and
  other universe rows (`PLC-0003`), which travel with it as context. The round
  rewrites a named withheld fact before the chapters. The designer is given
  the brief, the corrections and the findings, and returns the same ids. The
  withheld checks run on the answer, and a refused answer is asked for again
  once with the problem quoted. The chapters the round then rewrites read the
  corrected facts. To change what a chapter promises, name the chapter that
  plants it. A finding that names an id that is neither a chapter or withheld
  fact of the book nor a universe row refuses the file before any call, and so
  does one that names no chapter, withheld fact or timeline row: send that one
  to `design universe --findings`. The findings join the stored verdict's blocking
  findings, if that verdict judged the design on disk, and the withheld leaks.
  Then they go through the repair rounds, and the audit runs as usual. A
  finding that names only closed chapters changes nothing: it is recorded in
  `books/BOOK-ID/needs-revise.json` with the `revise` command for each chapter,
  as an audit finding of that kind is. Use `design reshape` to add, drop or
  merge chapters.
  Each finding is also kept in `books/BOOK-ID/author-corrections.json` with the
  rows it names, its `fix` and the file it came from. Every later audit pass and repair
  slice reads the corrections that name its chapters, and every audit pass
  reads those that name a withheld fact. A repair keeps them, and
  an audit finding that asks to undo one is answered by keeping it. The `fix`
  is what the author asked for, and the `issue` what was wrong when the author
  wrote it: every reader is told that a chapter doing what the fix asks follows
  the correction, even where the issue read alone would seem to forbid it, so
  write the issue as what is wrong and the fix as what to do. A correction
  without a fix asks for what its issue says. The same issue on the same rows
  sent again with another fix gives the recorded row that fix. A row recorded
  without its fix reads it from the file it came from while that file is in
  the project, and the next recording writes it to the row. Delete a
  row from that file to withdraw a correction. To show the repair a chapter it
  must agree with, cite that chapter's id in the finding's text (`… as in
  CH-0020`). The repair then reads its beats. Name it in `repair_scope` only
  if it should be rewritten. A round asks for its chapters about four at a
  time. Chapters that one finding names together go in the same call, even if
  that call then holds more than four, so a chapter that hands its content to
  another is rewritten in the same answer as the chapter that takes it.
  A call's answer that renumbers a chapter, writes a beat over the length
  limit or fails a contract check is asked for again with the problems quoted
  and the ones fixed before, up to three answers. Each answer is kept as
  `raw-repair-<chapters>.txt`, then `-2` and `-3`. A call still refused, or
  still unanswered, is halved and asked again. A single chapter still refused
  keeps its contract as it was, and the round goes on with the other calls.
  The findings that name it go into the next round beside the audit's. A
  round that rewrote nothing ends the run with the reasons, and so does a
  finding still unrepaired after the last round. Running the same command
  again resumes: corrections already recorded are not recorded twice.
- A book audit asks its window passes, two chapters each read against the
  chapters around them, three at a time. Its schedule passes, which walk the
  book four chapters at a time carrying the promises still open, are asked one
  at a time in book order, each in one of those three places.
- Every book audit pass reads the book brief's premise, plot and reader
  knowledge, and the author's corrections. What they state outranks the canon
  rows, the timeline, the book's withheld facts and the promises its chapters
  plant. A chapter that contradicts them is blocking. A chapter that follows
  them where a canon row, a withheld fact or a promise says otherwise is not a
  finding. The row, the withheld fact or the planting chapter is what the
  finding names. A withheld fact is rewritten in the round. An `ERA-` or `EVT-` row is rewritten in
  the round, with the brief in front of the designer. Any other universe row
  stops the run, the finding is written to `books/BOOK-ID/universe-findings.json`,
  and the error gives the `design universe --findings` command for it. A clean
  verdict reached before the brief was read, or before a correction was added,
  does not stand, so the next `design book` audits again.
- `design sync-outline --book BOOK-ID` copies each contract's `beats`, `want`, `obstacle`, `turn`, `chapter_kind`, `exempt_reason`, `plants`, `obligations` and `holds` into the matching `outline.yaml` row, keeps the file's JSON formatting, creates no task or receipt, and reports how many fields changed.
- `design reshape --book BOOK-ID --plan <file>` changes the chapter count of a designed book without redesigning it. The plan is `{"chapters": [...]}`, in the new reading order. An entry is `{"from": "CH-0023"}` to keep a chapter (optionally with `set` fields to change in its contract and `absorbs: [ids]` to take over what dropped chapters carried), or `{"new": {...}}` for a chapter inserted. Ids and `order` are renumbered, `outline.yaml`, the contracts, `design.md` and `withheld[].revealed_in` follow, and contract files past the new end are removed. A chapter that is closed or already drafted keeps its id and position and takes no `set`: the plan is refused, naming it. A withheld reveal that points at a dropped chapter nobody absorbs is refused. `reader-state.md` is left as it is. The design audit reopens, so run `design book` afterwards. When a book alternates point of view, insert chapters in pairs.
- Run the helper once. It constructs bounded context, invokes the pinned
  OpenCode agents, validates their JSON contracts, and promotes outputs.
- If validation or the independent audit blocks, report the evidence and stop.
  Never fabricate a clean audit or directly repair canonical files.

## Chapter engagement fields

Every chapter row of a new book carries `want` (what the POV character wants in the chapter), `obstacle` (what stands in the way) and `turn` (`{"kind":"decision|loss|danger|question|reveal","text":"..."}`, how the chapter ends); a `prologue`, `interlude` or `epilogue` may set `chapter_kind` and a non-empty `exempt_reason` instead, and a `chapter_kind` without a reason is refused. A contract without them stops `run` until it is repaired, naming the chapter and the missing fields.

A beat is one thing that happens on the page, in one or two sentences, with a person as its subject, in plain active prose; what the character wants and what stands in the way live in `want` and `obstacle`, not in the beats, and a chapter whose beats use "want" more than once is refused. A beat longer than 450 characters is refused with `chapter.beat-too-long`, and bookkeeping is still refused by `_beat_shape_problems`, including its 900-character limit. A chapter may carry `new_terms`, an optional list of at most three `{"term":"...","definition":"one plain sentence"}` objects naming the coined words the chapter introduces; a value that is not a list, has more than three entries, or lacks a non-empty `term` and `definition` in an entry is refused with `chapter.new-terms`. A chapter may also carry `holds`, an optional list of sentences, each a fact true when the chapter opens that the story plan fixes ("he has lodged with his aunt since the start of term"); a value that is not a list of non-empty sentences is refused with `chapter.holds`. The story planner reads it, and a closed chapter keeps its contract's `holds` through a repair.

## Eras, the timeline and closed chapters

A chapter imports an era for every four-digit year its beats name, so a chapter set now that remembers an earlier year imports both eras. A year that a dated era covers, with no covering era imported, is `chapter.import-era`, naming the era; the design, the repair round and the design stage of a promoted book add the import themselves and print it.

Every book audit pass reads `timeline` (each era's id, `when` and summary, each event's id, era and summary, in order) and each chapter's `dated_beats`, the beats that name a year, whatever its chapters import. The audit and the repair are told which chapters are closed (`state.yaml` `closed_chapters` and the manuscript). A contradiction between a closed chapter and an open one is repaired in the open one; a closed contract is never rewritten by the designer, and changes only by the era import its beats require. No repair rewrites a closed chapter or resets its prose. A blocking finding that names closed chapters only, and nothing a repair rewrites, becomes a warning carrying `needs_revise`. It is written to `books/BOOK-ID/needs-revise.json` with a `revise --book … --chapter … --note "<the change>"` command for each chapter, and printed. It holds no chapter from drafting. The author decides whether the prose changes, and `revise` keeps the chapter's corrections and facts. A finding on the book's own fields names `BOOK-ID#premise` or `BOOK-ID#arc` (a bare `BOOK-ID` names both). It is repaired first in its round: the designer is asked for those fields alone, given the brief and the corrections, and the design is written with them. Every remembered audit pass is then forgotten, since each reads the premise. A blocking verdict holds from drafting only the chapters from the earliest one its findings name to the end of the book; a finding that names a timeline row or no chapter holds them all, as `run.md` describes.

A blocking book-audit finding whose `repair_scope` names `ERA-` or `EVT-` rows is repaired in the same round, before the chapters: the designer is asked for those timeline rows alone (same ids, none added or removed), with the rest of the timeline and the closed chapters' contracts as facts that stand, so the timeline moves to match a closed chapter, and a closed chapter named beside a timeline row is not reopened. The answer is validated as a universe design, written to `universe/timeline/`, the rewritten eras' canon and `universe/design.json`, and its choices go to `universe/design-decisions.json`. The chapter repair and the re-audit then read the new timeline. The universe audit (`AUDIT-UNI-0001`) is due again, and the next `design universe` audits the rewritten timeline; `advance` and drafting wait only for the book's audit.

## Author brief is mandatory for books

`design book` fails closed without `books/<book>/book-brief.json`. Create it
with `--brief '<json>'` or by editing the file directly. The brief must state
premise, characters, plot, tone, and length notes — the designer must not
invent a story the author never agreed to. The brief fields:

```json
{"schema": 1, "premise": "...", "characters": ["..."], "plot": ["..."], "tone": "...", "length_notes": "..."}
```

## Full canon context

The book designer's envelope carries the whole canon — kernel laws, places,
factions, characters, style summaries — plus the authored
`universe/worldbuilding.md` when present, not just the kernel. The envelope
input budget still bounds the context; overflow hard-fails rather than
truncating.

## Line wrapping

Generated artifacts never soft-wrap prose: one sentence per line, no width
limit, never a break mid-sentence. The helper writes JSON with `indent=2`
(structural) and markdown as single long lines. `status` reports
`wrapped_lines` if a generated markdown artifact contains a mid-sentence
break — fix at the source, never auto-rewrap.

The model, variants, maximum steps, and provider are project-pinned. Do not
forward user-supplied model or variant overrides.

## Chorus (default-on, pre + post)

Every `design` runs the chorus ensemble **twice** unless opted out: **pre-design** (before the designer, same full canon + worldbuilding + brief envelope, advisory-only) and **post-design** (after the auditor, on the designer product — kernel/places/factions/characters/themes for universe; premise/arc/chapters per-chapter beats/POV for book — at per-chapter granularity). Post-design blocks on `blocking|warning` (advisory for `note`). Prints the confirmed model list per pass. Override with `--chorus-models <csv>`; skip pre+post with `--no-chorus`, skip only post with `--no-post-chorus`. To make the designer see the latest chorus report, add `--with-chorus-context` (opt-in). For a standalone pass without designing, use `chorus run [universe|book --book ID]` (pre) or `chorus run --post-design` (post on last product).

## Per-chunk generation (<15KB per chunk)

The designer never emits a 41KB monolith. Output is chunked: each chunk JSON
must be <15KB (`DESIGN_CHUNK_MAX_BYTES=15360`). The helper validates `chunk_bytes(chunk) < 15360`
and `split_proposal_into_chunks` groups kernel/eras/events/places/factions/characters
plus tail (themes/style/continuity_material) into per-category chunks. `max_output_tokens`
is 8192–20000 (see `ROLE_BUDGETS` designer 20000 and envelope 8192). On `finish_reason==length`
the helper retries up to 2 times, then marks the attempt `failed_length` (not `outcome_unknown`).
## Brief gate

`design` is gated by 00-BRIEF (7 questions) — default ON. Provide `universe/design-brief.json` or `books/<book>/book-brief.json` with all 7 answers, or pass `--skip-brief` / "usa default" to bypass. See the brief reference.

## Anti-laziness tiered cast/places

The designer must produce a dense, non-lazy canon:

- **Characters tiered**: L1 1–3 protagonists 250–350w each (combined across summary+voice+appearance+past+want+need+flaw+wound+arc+secret joined with space, word-boundary regex as in `validate.py`; must include want/need/flaw/wound/arc/voice/secret), L2 4–7 secondaries 150–200w combined same count, L3 6–12 ricorrenti 60–90w combined, L4 10–20 comparse 1 line (<20w combined). Total named characters >=22 for 80k (scaled linearly with `length_notes`), e.g. 40k→11, 120k→33.
- **Places tiered**: L1 3–5, L2 5–8, L3 6–12, total >=14.
- **Validation**: `scripts/validate.py` asserts each tier count and word range, checks total thresholds, and runs graph connectivity (every character/place must be reachable via `continuity_material` or textual reference; otherwise `graph.disconnected`).
- **Chunking**: Characters are split into 2 sub-chunks (L1+L2 and L3+L4) each <15KB, validated by `split_proposal_into_chunks` and `split_characters_tiered`.

Proposals failing any tier or graph check are blocked (`tier.*`, `graph.disconnected`).

