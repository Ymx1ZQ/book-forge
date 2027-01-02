# Plan the story before drafting

Use this route for `plan state`, `plan check`, `plan findings` and `plan waive`.

A chapter can pass every check against its own contract and still contradict an earlier chapter: a scene told twice, a second arrival at a house where the character already lives, an object whose origin no reader would believe. The story plan states, for each beat of each chapter contract, what the event needs to be true and what it makes true, so that the contracts can be checked against each other before any chapter is written.

## `plan state <book>`

Builds or refreshes `books/<BOOK>/story-plan.json` and prints a JSON summary:

- `planned`: the chapters asked of the planner in this pass;
- `reused`: the chapters whose entry was kept as it was;
- `calls`: the planner calls made, retries included;
- `events`: the events in the plan;
- `failed`: the chapter that could not be planned and why, or null;
- `unplanned`: the chapters the plan does not cover yet.

One `story-planner` call is made per chapter, in `order`. Each call is given the chapter contract, the canon blocks the contract imports, the universe timeline and `story_state`: the facts left by the chapters before it, with the knowledge items and objects already declared. The role runs on the project model at `high`; `roles.story-planner` in `book-forge.yaml` moves it.

An answer that is not JSON, or that fails its checks, is asked again once with the problems listed. If the second answer fails too, the pass stops at that chapter and reports it under `failed`. The later chapters are not planned, because each one reads the state that chapter leaves. The file keeps the chapters before it and lists the rest under `unplanned`.

## What the file holds

- `knowledge`: each knowledge item, declared once, with an id (`K-0001`), its text and the chapter that declared it.
- `objects`: each object, declared once, with an id (`OBJ-0001`), its text and the chapter that declared it.
- `chapters`: one entry per planned chapter, in order, with its cache `key` and its `events`.

Each event has:

- `id` (`EV-CH-0003-2` for the second beat of CH-0003), `chapter` and `beat`, counted from 1;
- `when` (the year with the month or season), `where`, `who` (CHR ids where canon has the person, names otherwise) and `summary`;
- `motive`: why the acting character does it, empty when the beat has no choice in it;
- `requires`: the facts that must hold before it, each with a `source`;
- `effects`: the facts that hold after it.

Every beat has exactly one event.

## The facts

A fact is an object with `fact`, `subject` and the fields its kind takes:

| `fact` | `subject` | other fields |
|---|---|---|
| `lives` | a person | `value`: where they live |
| `at` | a person | `value`: where they are |
| `knows` | a person | `object`: a knowledge item `K-…` |
| `has` | a person | `object`: an object `OBJ-…`; `value` is `no` once they no longer have it |
| `origin` | an object `OBJ-…` | `value`: where it came from and how |
| `relation` | a person | `other`: the other person; `value`: the state of the relation |
| `habit` | a person | `value`: a standing arrangement; `object`: an optional label, such as `seat in class` |

For example: `{"fact": "lives", "subject": "CHR-0001", "value": "his aunt's house on the quay", "source": "holds"}`.

Replaying the plan folds each event's `effects`, in book order, into a state keyed by the fact, the subject and the third field (`object`, or `other` for a relation). Each key holds the last value set and the event that set it.

## Sources

Each `requires` fact names where it comes from:

- an earlier event id, in an earlier chapter or at an earlier beat of the same chapter;
- an imported canon row or block, such as `CHR-0002` or `CHR-0002#summary`, or a timeline row id;
- `holds`, when the contract's `holds` states it;
- `unstated`, when the beat needs it and nothing establishes it. A fact given with no source is kept as `unstated`.

The planner records what the beats and `holds` say or imply. It does not make the chapters agree with each other: a contradiction between chapters stays in the plan, where the plan check finds it.

## `holds` on a chapter contract

A chapter contract may carry `holds`, a list of sentences. Each is a fact true when the chapter opens that the plan fixes, such as "he has lodged with his aunt since the start of term". The book design keeps the field and the planner reads it. A closed chapter keeps its contract's `holds` when the design is repaired.

## What makes a chapter be planned again

A chapter's entry is kept while its key is unchanged. The key is a hash of:

- the chapter contract;
- the hash of each canon block it imports, with the blocks those import;
- the timeline files;
- the plan entries of the chapters before it, with the items they declared.

A pass over an unchanged book makes no call. An edited contract plans that chapter again, and every later chapter whose input changed with it.

## `plan check <book>`

Refreshes the plan, replays it, asks the plan judge about it, and stores the findings in `books/<BOOK>/plan-logic.json`. It prints a JSON summary:

- `plan`: what `plan state` would print (`planned`, `reused`, `calls`, `events`, `failed`, `unplanned`). A book whose contracts are unchanged makes no planner call.
- `judge`: whether the judge ran (`ran`), its `calls`, the findings it kept and dropped, and why it was `skipped` or `failed`.
- `open`: the open findings by severity (`breaks-logic`, `strains`, `note`).
- `waived` and `gone`: how many findings are waived, and how many the check no longer finds.
- `breaks_logic`: the open `breaks-logic` findings, in full.

The judge is not asked again while the plan, its prompt, its pin, the canon blocks it reads and the timeline are unchanged. It is not asked while the plan leaves chapters unplanned. If its answer is refused, the replay's findings are stored, the judge's earlier findings are kept where their events and quotes are still in the plan, and the next `plan check` asks it again.

## The replay

The replay reads the events in book order and keeps the story state: the effects of the events before, and each fact an earlier event required while the state did not hold it yet. A required fact taken as given this way counts as true from then on.

Values are free text, so they are compared loosely. Each value is normalized first: a CHR id is replaced by the person's canon name, accents and case are folded, punctuation is dropped, and articles are removed. Two normalized values agree when they are equal, when one runs whole inside the other ("the net loft" inside "the room over the net loft"), or when either is empty. The replay flags only values that do not agree. `at`, where someone is, is not compared, because people move between scenes without an event.

| Category | Severity | What it flags |
|---|---|---|
| `precondition` | `breaks-logic` | A required fact whose value does not agree with the state before the event. |
| `knowledge` | `breaks-logic` | A required `knows` the person has not learned yet, unless the contract's `holds` or canon states it. |
| `object-origin` | `breaks-logic` | An object held or given up before the event that gives its origin, or an object given a second, different origin. |
| `object-origin` | `strains` | An object held with no origin anywhere in the plan, once per object. |
| `planned-twice` | `breaks-logic` | An effect already true with the same normalized value: a second arrival (`lives`), learning what is known, a relation started again, the same origin given twice. |
| `planned-twice` | `strains` | An object held again, or a standing arrangement made again. |
| `state-gap` | `strains` | A required fact with the source `unstated` that the state does not already establish (`note` for `at`). |
| `state-gap` | `strains` or `note` | A person on stage (a CHR id in `who`) with no `lives` fact before the event, in its `requires` or in its `effects`, once per person per chapter: `strains` for the chapter's POV, `note` for anyone else. |
| `motive` | `strains` | An event with people on stage and an effect that changes `lives`, `has`, `relation` or `habit` for a person, with no motive. |
| `timeline` | `breaks-logic` | Within a chapter, an event dated wholly before the event before it, when both dates give a month or a season. |
| `timeline` | `strains` | The same with a date that gives only a year, and a chapter whose first event is dated wholly before the last event of the chapter before it. |

A date is read as a year, narrowed by a month or a season where the text names one, in English, Italian, French, Spanish or German. Winter runs from January of its year to February of the next. Two different years make a span of whole years. A date with no year is skipped, and the next event is compared with the last one that had a year. No contract field marks a chapter as a flashback, so a chapter that starts earlier is a single `strains` finding and not one per event. A `prologue`, an `interlude` or an `epilogue` is not compared with the chapters around it.

## The plan judge

The `plan-judge` role reads the whole replayed plan: each event with the state before it for the people, objects and items it names, or one line per event when that would not fit its input ceiling. If the lines do not fit either, it reads windows of whole chapters, each window sharing a chapter with the one before it. It also reads the canon blocks `summary`, `appearance` and `past` of each person on stage, every era's `summary`, `when` and `material`, the timeline, and the replay's findings, which it does not repeat.

It flags what the replay cannot see:

- `planned-twice`: the same scene planned twice in different words;
- `object-origin`: an origin that is possible and implausible for the time, the place and the person;
- `motive`: a motive that does not fit the person;
- `behaviour`: behaviour no one of that age, place, class and era shows;
- `timeline`: a sequence whose dates hold and whose order makes no sense.

Each finding names the events it concerns, quotes the plan's own text and carries a severity. A finding is dropped when it names an event the plan does not have, when its quote is not in the summary, motive, date, place or fact values of the events it names, or when its category or severity is not one of the above. An answer with no `findings` list is asked again once.

The role runs on `openrouter/google/gemini-4-hydrogen` at `high`, a model of another family than the planner's; `roles.plan-judge` in `book-forge.yaml` moves it.

## What `plan-logic.json` holds

- `checked`: `plan_hash`, the plan this check read, and `judge_key`, what the judge read besides the plan, or null when the judge did not read this plan.
- `findings`: every finding, each with `id` (`PL-<book>-0001`), `category`, `severity`, `chapter`, `events`, `facts`, `reason`, `source` (`replay` or `judge`), `signature`, `state`, and `quote` for the judge's.

The severities:

- `breaks-logic`: the story cannot happen as planned;
- `strains`: it can happen, and a reader would stop to doubt it;
- `note`: a person should look at it.

A finding whose events all belong to closed chapters is marked `closed: true`, and a `breaks-logic` one becomes `strains` with `found_severity: breaks-logic`. A closed chapter's prose changes only through `revise`.

The signature is a hash of the finding's source, category, events and fact keys, so a check of the same plan finds the same signatures. A finding keeps its id while its signature is found. A finding the check no longer finds is kept with `state: gone`, so an id is never given to another finding.

## `plan findings <book> [--all]`

Prints `{"book", "findings"}`: the open findings, or with `--all` the waived and gone ones too.

## `plan waive <finding-id> --reason <text>`

Records a person's waiver of an open finding: its `state` becomes `waived`, with the reason and the time. The id names its book. A later check that finds the same signature keeps the finding waived, and one that no longer finds it marks it gone with its waiver kept.
