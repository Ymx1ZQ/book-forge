# Plan the story before drafting

Use this route for `plan state`.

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
