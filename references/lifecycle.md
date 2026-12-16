# Inspect, pause, and resume work

Use this route for `status`, `pause`, and `resume`.

- `status` is zero-model. Summarize task/run state, transaction recovery,
  accepted calls, tokens, cost, retries, ambiguity, stale causes, and budget
  violations from immutable receipts. An advisory call whose claim the engine
  hands back once it has answered (a passage check, a ledger call, a locale
  read) has a receipt too, with outcome `released`.
- `status` lists the book's open continuity flags under `continuity_flags_open`.
- Use ordinary `pause` to drain accepted work safely. Use `--emergency` only
  when the user requests an immediate stop; accepted unfinished calls become
  `outcome_unknown`.
- Resume only with an explicit decision for every unknown task:
  `--resolve-unknown TASK:retry` or `TASK:abandon`.
- A universe or book design, or its audit, is the exception. When its process
  died after the provider accepted a call, the next dispatch settles the claim
  as `retry` would. The answered passes replay from the call cache, and stderr
  names the session that was in flight, which may be paid for twice.
- A task blocked by a failed contract validation requires an explicit
  `--resolve-blocked TASK:retry` before the run resumes; `abandon` is not
  offered for these tasks.
- A retry acknowledges possible duplicate provider cost. Abandon blocks
  dependent tasks. Explain that tradeoff before executing the resolution.
- Use `status --repair-view` only to rebuild the human plan from verified
  machine state, never to bless an edited canonical plan.
- `artifacts backfill` is zero-model. It registers artifact rows for work that
  was promoted before the registry tracked it, and completes rows an earlier
  call site recorded without their dependencies. Run it when a translation or
  publication fails on a dangling dependency, or after upgrading a project whose
  chapters predate the registry. It is idempotent and reports what it changed;
  it never rewrites a hash, which is `reconcile`'s job.

Every command first reconciles incomplete promotion journals. Session memory is
never completion evidence.

## Restarting a book

`reset` is zero-model and destructive. It returns a book to its pre-writing state without leaving the plan claiming work whose output is gone: a hand-deleted manuscript leaves every `DRAFT-` task reporting `succeeded`, so the writer is never re-run and the restart silently does nothing.

- `--scope prose` removes the manuscript chapters, the translated chapters, the reviews, the pivotal-variant work, the cold-read state and the editions; drops every chapter-scoped task; reseeds the book state and each translation workspace; drops the artifact rows whose files are gone and rebuilds the derived views.
- `--scope prose --chapter CH-…` does the same for one chapter, and also removes its continuity-ledger facts and the flags that quote it. When it is the last closed chapter, `reader-state.md` and `state.yaml` go back to what they held before that chapter closed, read from the promotion journal and checked by hash; the receipt lists them under `restored`, or under `not_restored` when no verified copy is left. Resetting chapters from the last one down leaves the book as it stood after the chapter before them. Each consequence row a close adds to `state.yaml` names its chapter. When no verified copy of the state is left, the reset drops that chapter's rows and keeps the rest. A reset that leaves no chapter closed returns `state.yaml` to the book's opening state, with no consequences and no tail, and puts back the designed entry and exit in `reader-state.md`, recovered from the journal copy the first close replaced. Running it again on a chapter already reset repairs a book whose state still holds a deleted chapter's facts.
- `--scope design` does all of that and additionally reseeds the outline, the chapter contracts, `design.md`, `reader-state.md` and the design audit, and drops the book's `DESIGN-` and `AUDIT-` tasks. Use it when the beats are what needs rewriting, not just the prose.
- `--scope translation --locale <loc>` removes only what that locale derived: its translated chapters, its completed-chapter markers and boundary hashes, and its editions. The manuscript it was translated from, the contracts, the design and every other locale survive. Use it when the locale style, the glossary or `roles.translator` has changed and the existing translation was made under the old decision — `translate run` only translates a chapter whose file is absent, so without this the change never reaches the prose. It requires `--locale` and refuses without one, naming the locales the book has.
- No scope touches the universe canon, `book.yaml`, `book-brief.json`, `continuity.yaml` or the locale aids — glossary, style guide and metadata. Those are input, not output.
- `--yes` is required. Without it the command refuses and changes nothing.
- The receipt names every removed path, dropped task and dropped artifact. Report it rather than summarizing it.

## When the driver was killed

A driver killed mid-call — by the OOM killer, by a closed terminal, by `kill` — leaves the run marked `running`, its task `running`, and its attempt holding a lease that then expires. If the provider had already accepted that call, its outcome is unknown: it may have completed and been paid for.

`resume --resolve-unknown TASK:retry|abandon` is the whole recovery. It settles the stale claim first, so it works whether or not anything has converted the attempt yet; there is no pause step to find. `retry` accepts that the accepted call may be paid for twice, `abandon` gives the task up and blocks whatever depended on it. That decision is the only part a person owns.

`pause --emergency` is for stopping a *live* run immediately and is not part of this. A run that is genuinely running, with a lease that has not expired, still refuses to resume — there is nothing waiting on a decision.


## When a source chapter was fixed by hand

The artifact registry keeps the hash of each source chapter as the pipeline last promoted it. A chapter corrected outside the pipeline makes every later `translate run` stop with `Derived artifact was edited directly: <id>`.

`adopt <artifact-id> --reason TEXT` accepts the file as it now is: it re-registers the current hash, appends the old hash, the new hash and the reason to `.book-forge/adopted.jsonl`, and prints the artifacts that now read as stale. The translations of that chapter are among them: confirm each as still valid or translate it again. `adopt <artifact-id> --keep-translations --reason TEXT` is for a wording-only fix: the dependents stay current and their names are written to the journal row as `kept_dependents`. Use it only when the translations are still correct for the new text. Running it again after an adopt without the flag moves the dependents that adopt left stale, even though the file has not changed since. A pending carry is recorded only for the translations of an adopted source chapter. Adopting a translation also accepts it under the locale's present style, glossary and metadata, so a chapter that reads as stale only because one of them changed is confirmed by adopting it as it stands. Its source pin is left alone: a source change counts as carried by hand only when the adoption changed the translation's text. An adopt that changes nothing writes no journal row. Only a `source-chapter` or a `translation-chapter` can be adopted; any other derived file edited by hand is still refused.

`translate next` and `translate run` hold the same per-book lock as `advance`. A second process on the same book exits at once and names the pid already driving it; a lock left by a dead process is taken over.
