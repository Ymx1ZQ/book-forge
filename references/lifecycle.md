# Inspect, pause, and resume work

Use this route for `status`, `pause`, and `resume`.

- `status` is zero-model. Summarize task/run state, transaction recovery,
  accepted calls, tokens, cost, retries, ambiguity, stale causes, and budget
  violations from immutable receipts. An advisory call whose claim the engine
  hands back once it has answered (a passage check, a ledger call, a locale
  read) has a receipt too, with outcome `released`.
- `status` lists the book's open continuity flags under `continuity_flags_open`.
- `status` lists under `facts_due` the closed chapters whose recorded facts have not been checked against their present text; the next `run` checks them (`run.md`).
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
- `--scope prose --chapter CH-…` does the same for one chapter, and also removes its continuity-ledger facts and the flags that quote it. When it is the latest closed chapter in the book's order, `reader-state.md` and `state.yaml` go back to what they held before that chapter closed, read from the promotion journal and checked by hash; the receipt lists them under `restored`, or under `not_restored` when no verified copy is left. Resetting chapters from the last one down leaves the book as it stood after the chapter before them. Each consequence row a close adds to `state.yaml` names its chapter. When no verified copy of the state is left, the reset drops that chapter's rows and keeps the rest. A reset that leaves no chapter closed returns `state.yaml` to the book's opening state, with no consequences and no tail, and puts back the designed entry and exit in `reader-state.md`, recovered from the journal copy the first close replaced. Running it again on a chapter already reset repairs a book whose state still holds a deleted chapter's facts.
- `--scope design` does all of that and additionally reseeds the outline, the chapter contracts, `design.md`, `reader-state.md` and the design audit, and drops the book's `DESIGN-` and `AUDIT-` tasks. Use it when the beats are what needs rewriting, not just the prose.
- `--scope translation --locale <loc>` removes only what that locale derived: its translated chapters, its completed-chapter markers and boundary hashes, and its editions. The manuscript it was translated from, the contracts, the design and every other locale survive. Use it when the locale style, the glossary or `roles.translator` has changed and the existing translation was made under the old decision — `translate run` only translates a chapter whose file is absent, so without this the change never reaches the prose. It requires `--locale` and refuses without one, naming the locales the book has.
- No scope touches the universe canon, `book.yaml`, `book-brief.json`, `continuity.yaml` or the locale aids — glossary, style guide and metadata. Those are input, not output.
- `--yes` is required. Without it the command refuses and changes nothing.
- The receipt names every removed path, dropped task and dropped artifact. Report it rather than summarizing it.

## Restoring a chapter from a commit

`restore --book <id> --chapter CH-… --from <commit> --yes` is zero-model. It puts one closed chapter back as it stood at an earlier commit of the project's repository, in the source language and in every translation. Use it when a chapter was reset and written again and the earlier version is the one to keep.

- The files come back as the commit held them: the manuscript chapter, the translated chapter of each locale the book has a workspace for, the continuity-ledger facts file, and the chapter's `reviews/CH-…/`, `work/CH-…/` and `coldread-state/CH-….md`. A file of the chapter that the commit did not hold is removed.
- In `state.yaml` the chapter's consequence rows are replaced by the rows that named it at the commit, and `closed_chapters` lists it in the book's order. In each locale's `state.yaml` its completed-chapter marker, boundary, boundary hash and recorded source and canon hashes are set to the commit's. The rows and entries of every other chapter stay as they are. A commit from before the rows named their chapter has no rows for it, and the chapter's present rows are dropped.
- When the chapter is the latest closed in the book, the tail the next chapter is drafted from comes back with it, and `reader-state.md` comes back when the chapter was also the latest closed at the commit. Otherwise `reader-state.md` stays as it is and stderr says why.
- The registry is checked first; when the check fails the command refuses and writes nothing. The source row is adopted at the restored text, with a row in `.book-forge/adopted.jsonl`, and keeps the canon pins its commit held, so a canon row changed since that commit makes it and its translations stale, as it does the chapters that were never written again. The translation rows are registered again in the book's order and pinned to the restored files, as `artifacts backfill` registers them. `translate` does not translate the restored chapter again, because each locale records the restored source text as the one it was translated from.
- The chapter's ledger flags and its `checked` mark are dropped, so the next `continuity ledger <book>` reads it again; facts read from the same text are reused without a call. The command prints that next command.
- The book's editions are removed, as by a reset.
- The restored text was checked against the book as it stood at its commit, and the chapters around it may have changed since. The restore therefore leaves two kinds of read due, recorded in `.book-forge/reads-due.json` and named in the receipt's `reads_due`. One is the sequence check of the source, the other the locale reader's read of each restored translation. Each read covers the paragraphs the restore changed, with one on each side. When the chapter had no text on disk, as after a reset, it covers the whole chapter. A text the restore left as it was needs no read. The next `run` performs the source read before it moves past the chapter (`run.md`). The next `translate next` performs each translation's read once the source read is done, because the source read may edit the source. Until then `translate next` lists the chapter under `reads_due`.
- The chapter's facts come back with the hash of the text they were true to at the commit, from `.book-forge/facts-checked.json`. When the commit recorded none, the next `run` checks the restored facts against the whole chapter (`run.md`).
- In the plan, the chapter's tasks that had not succeeded are dropped with their attempts, and those that succeeded stay. Each restored translation has its translate task marked succeeded, so `translate run` neither translates it again nor refuses the next chapter for a missing dependency. A locale whose translation of the chapter the commit did not hold loses that task, and the next `translate run` writes the chapter.

It refuses a commit that does not resolve, a commit where the chapter is not closed or has no manuscript, and a book that another process is driving. A locale the commit had and the book no longer has is skipped and named on stderr. Without `--yes` it lists the files, rows, registry rows, flags and tasks that would change, and writes nothing. With `--yes` one commit records the restore.

## When the driver was killed

A driver killed mid-call — by the OOM killer, by a closed terminal, by `kill` — leaves the run marked `running`, its task `running`, and its attempt holding a lease that then expires. If the provider had already accepted that call, its outcome is unknown: it may have completed and been paid for.

`resume --resolve-unknown TASK:retry|abandon` is the whole recovery. It settles the stale claim first, so it works whether or not anything has converted the attempt yet; there is no pause step to find. `retry` accepts that the accepted call may be paid for twice, `abandon` gives the task up and blocks whatever depended on it. That decision is the only part a person owns.

`pause --emergency` is for stopping a *live* run immediately and is not part of this. A run that is genuinely running, with a lease that has not expired, still refuses to resume — there is nothing waiting on a decision.


## When a source chapter was fixed by hand

The artifact registry keeps the hash of each source chapter as the pipeline last promoted it. A chapter corrected outside the pipeline makes every later `translate run` stop with `Derived artifact was edited directly: <id>`.

`adopt <artifact-id> --reason TEXT` accepts the file as it now is: it re-registers the current hash, appends the old hash, the new hash and the reason to `.book-forge/adopted.jsonl`, and prints the artifacts that now read as stale. Other source chapters and translations still edited directly do not stop it: it exits 0, lists them under `pending_adopt`, and prints one line naming each with the `adopt` command that accepts it. They keep the hash the registry held, so the next command still finds them edited directly. Every other command, the engine's own adopts included, refuses to run while one is edited directly. The translations of that chapter are among them: confirm each as still valid or translate it again. `adopt <artifact-id> --keep-translations --reason TEXT` is for a wording-only fix: the dependents stay current and their names are written to the journal row as `kept_dependents`. Use it only when the translations are still correct for the new text. Running it again after an adopt without the flag moves the dependents that adopt left stale, even though the file has not changed since. A pending carry is recorded only for the translations of an adopted source chapter. Adopting a translation also accepts it under the locale's present style, glossary and metadata, and after the present text of the previous chapter's translation, so a chapter that reads as stale only because one of them changed is confirmed by adopting it as it stands. A sweep that fixes translations by hand and adopts each one in book order therefore leaves none stale; a translation fixed after the next one was adopted leaves that next one stale. Its source pin moves to the present source only when the adoption changed the translation's text, the source was adopted at its present text, and every source paragraph changed since the pin has its paragraph at the same position changed in the translation. That is a source change carried by hand, and `status` and `translate` both read the translation as current. An adoption that changed other paragraphs leaves the pin where it was. Its result and its journal row list, under `not_carried`, the source paragraphs whose change the translation does not show, or say why that cannot be checked (paragraphs that no longer pair by position, or no earlier text on record). The translation stays stale until a later adopt carries the rest. That adopt is checked against the translation as it stood at the pin, so a carry made in two adopts counts. When a translated paragraph named there already says what the new source says, as after a one-word source change the translation did not need, adopt the source again with `--keep-translations`: it moves the pin of every translation of that chapter to the present source. Each `not_carried` line printed by `adopt` names that command. A translation adopted unchanged, or after a source change the engine made without an adopt, keeps its source pin. Adopting a source chapter in the same way accepts it under the canon it imports as that canon stands now: each import whose row changed since the chapter was pinned is pinned again, and the journal row lists them as `repinned`. This is how a closed chapter is confirmed after a canon repair. A repair never rewrites a closed chapter, so each one that imports a changed row reads as stale, with its translations, until it is adopted as it stands; its translations then read as current again with it. The engine's own adopts (a restore, a continuity repair, a sequence-check edit) keep the canon pins they find. A continuity repair and a sequence-check edit report, under `carry`, each translation they left pinned to an earlier source text, with the source paragraphs it needs, numbered as `not_carried` numbers them. An adopt that changes nothing writes no journal row. `.book-forge/currentness.json` says why each stale row is stale. `causes` lists the rows stale on their own account that it follows: the row itself when one of its own pins moved, otherwise the stale rows upstream of it. `moved` lists, for a row whose own pins moved, the dependencies that moved. Only a `source-chapter` or a `translation-chapter` can be adopted; any other derived file edited by hand is still refused.

Adopting a closed source chapter at a changed text leaves the facts it recorded in `state.yaml` unchecked against that text, and the writer of every later chapter reads them. The next `run` checks them before it drafts or moves past the chapter: one facts-only revision whose note gives the paragraphs the edit changed, before and after, and asks for each fact the prose now contradicts or does not state (`run.md`). `status` lists the chapter under `facts_due` until then. To fix a fact you know is wrong at once, use `revise --facts-only` (`revise.md`).

`translate next` and `translate run` hold the same per-book lock as `advance` and `run`. A second process on the same book exits at once and names the pid already driving it; a lock left by a dead process is taken over.
