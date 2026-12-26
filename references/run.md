# Write and close chapters

Use this route only for `run`.

The helper selects the next unfinished chapter from stable chapter contracts.
Before it starts, it reads the book's contracts; a contract without `want`, `obstacle` and `turn` (or a valid `chapter_kind` with an `exempt_reason`) stops the run and names the chapter and the missing fields until the contract is repaired.
Nothing is drafted or reviewed from a design the audit has not cleared for that chapter. While the book's `AUDIT-<book>` task has not succeeded with `design_clean`, a chapter is held when the stored verdict is missing, was written by an earlier auditor or judged a design that has changed since, or blocks on a finding whose `repair_scope` names that chapter or one before it in the book's order, an `ERA-` or `EVT-` row, or no chapter of the book. A chapter no finding holds is drafted without the design stage, since a later repair never rewrites a closed chapter. Before a held chapter, `run`, `run --task DRAFT-…` and the chapter stage of `advance` run the design stage (`design book`: re-audit, repair of every blocking finding), then read the book again from its first chapter; when the stage leaves the chapter held, the command stops and names each standing finding with its chapters. A stored blocking verdict is repaired against only while it judged the design now on disk. `bakeoff` promotes nothing and does not wait. Before the book's audit is read, the universe's is: when the engine designed the universe and `universe/design-audit.json` is not `design_clean` under today's auditor, every one of these commands runs `design universe` (re-audit, repair of the canon rows its blocking findings name) before the chapter is drafted, and stops with the standing findings when the canon stays blocked. A clean book verdict stands only while the timeline it read is the one on disk (the record's `timeline` hash): once an era or an event changes, every chapter is held and `design book` audits again. Closing a chapter does not change it.
For an ordinary chapter, the first unit drafts once and the next unit runs two
independent reviews concurrently with the style reviewers, one reviser, and the
sequence check, then promotes. A pivotal chapter runs two blind drafts, one
judge, and then the same review, reviser and sequence check in a single bounded
workflow. A chapter is pivotal when its contract's `pivotal` is `true` or one of
`opener`, `midpoint`, `climax`, `finale`, `user-selected`; the design refuses any
other value except `null`. A blind draft that fails the writer checks is asked
again once with the error, as an ordinary draft is, and the draft that passed is
kept. When the refused output parsed, the repair carries its prose as
`previous_draft`, and the writer changes only what the error names; a draft
outside its length window is also told how many words to add or cut to reach
the target. The two drafts differ in where the turn comes from: variant A from a choice
the viewpoint character makes inside a scene, variant B from pressure outside it.
Neither brief names a register, and the writer is told that the style directives
and the style row win over the brief. A project sets its own briefs in
`book-forge.yaml`, under `"pivotal": {"variant_briefs": {"A": "…", "B": "…"}}`.
The two must differ.

A draft whose narration corrects itself (`—Wait`, `Wait, no`, `Wait:` inside a
sentence, `—no, that was`) is refused with each such sentence quoted, and the
writer's one repair is told which; the same words in dialogue pass. The
reviser's prose and the sequence check's edits are held to the same rule.

A chapter that closes takes its place in `closed_chapters` in `state.yaml` by
the book's order, so a chapter written again after later ones closed is listed
before them. The consequence rows it closes with each name the chapter, and they
replace the rows that already name it, so a chapter reset and written again
closes with its new facts only, placed before the facts of the chapters after
it. The tail the next chapter is drafted from and `reader-state.md` move only
when the chapter is the latest closed in the book; a chapter closed again below
a later one leaves both as the later chapter wrote them.

The writer, the reviewers, the reviser and the judge of a chapter read the
canon blocks its contract imports. They also read the `appearance` block of
each character whose `#summary` it imports, when the canon has one. The block
is added when the call is built and is never written into the contract, so a
contract designed earlier gets it without a redesign. A chapter's
registry row and its translations' canon pins are made from the contract's
imports alone: a closed chapter reads as current as it did, and an edit to an
`appearance` block makes no chapter stale. The translator reads the contract's
imports only.

## Sequence check

The reviser's chapter is read once more before it is promoted, by the
sequence-checker (`openrouter/google/gemini-4-hydrogen` at `high` unless
`roles.sequence-checker` names another pin). It reports what cannot happen as
written: order of events, staging, timeline, plausibility, who knows what,
dialogue attribution, contradictions, restatements, a phrase no native speaker
would say (`idiom`), a character's past given several pieces at once
(`exposition`), and an argument whose losing side is given no true point
(`argument`). The only canon it is shown is the `appearance` block of each
character whose `#summary` the chapter imports, and it reports a look the
chapter gives against that block as a contradiction. Content words that a
counter found three times within 80 words, and two- or three-word phrases found
twice or more in the chapter, are handed to it as candidates; it reports one
only when the repetition reads as careless. When the book's style directives
ask for American spelling, the British forms of a fixed list (defence, colour,
grey, centre, travelled and others that are never another word in American
English) found in the chapter are handed to it as `spelling_candidates`, and it
reports each with an edit to the American form. When the narration holds more
sentences with an em dash (or a spaced `--`) than one per 1,000 words of the
chapter, at least one, every such sentence is handed to it as `dash_candidates`
with `dash_allowance`: it keeps at most that many and reports each of the others
with an edit that replaces the dash with a comma, a colon, parentheses or a full
stop, changing no word. Dashes in dialogue are not counted. Both kinds of
candidate are counted on the text each round reads, so a chapter that was fixed
is not handed them again. The first round reads the chapter
twice, side by side, through the reader lens, which reports where a first-time
reader would stop and the text does not answer, at most 30 findings each. A
third read goes through the same lens on the second reader,
`openrouter/mistralai/mistral-5-flash` at `high`. That model is pinned to the
OpenRouter endpoint that keeps no data. The edits of all three reads are
applied once they have answered. When the second reader's read fails, the round
stands on the other two and records the failure under its `calls`.
`roles.sequence-checker.second_reader` names another model as
`{model, variant}`, or turns the third read off with `false`. Rounds two and three
read it once through the whole check, at most 15 findings, and are handed the
edits the round before applied, with the text each replaced, to check first: an
edit that does not fix its finding, contradicts another sentence, removes what a
later sentence needs or reads worse is reported and repaired like any finding.

Each finding carries an exact-text edit. The engine applies an edit only when
its text occurs once in the chapter, changes something, and stays small (at
most three times the text it replaces, plus 200 characters); an empty
replacement deletes. Then the chapter is read again. Up to three rounds, stopping
at the first one that applies nothing and leaves nothing open; an edit whose text
did not occur exactly once is handed back to the next round to be re-issued. An
edit whose passage an earlier edit of the same round already changed, as when
both reads report the same sentence, is recorded as superseded by that edit and
does not keep the chapter open; the next round is handed it beside that edit and
reports it again if the current text does not resolve it. Each round is recorded in
`books/<book>/reviews/<ch>/sequence.json`, and the promoted manuscript, and the
tail the next chapter is drafted from, carry the edited text. A clean chapter
costs two calls. The same check runs when a style re-revision of a closed chapter
is promoted.

No full round follows the third, so the paragraphs its edits changed are read
again before promotion, each with one paragraph on each side, by the same
checker. The re-read is handed only those paragraphs, joined by a paragraph
holding `[…]` where paragraphs are left out, a `passage` field saying which they
are, and the third round's edits to check first. Its edits are applied as a
round's are, and what they changed is read once more. An edit the second re-read
asks for is not applied: it stays open, as a finding still open after the third
round does. A check therefore costs at most six calls. The re-reads are recorded
in `sequence.json` as rounds with `reread` and the paragraph runs they read.

An `exposition` or `argument` finding carries no edit, because no span edit
gives a scene one piece of a past or the other side its point, and it never
keeps a chapter open. It is placed in the paragraph that holds its quote; one
whose quote is not in the chapter is set aside. Once the chapter is promoted,
each such paragraph goes to the passage reviser with the finding as its note,
one note per paragraph, each kind asked once, and the technical editor rules
the rewrite as it rules a note given to `revise --note`: a paragraph it does
not pass keeps the checked text. That costs at most three more calls: the
reviser, one repair and the technical editor. The notes are recorded under `notes` in `sequence.json`
and, with `origin: sequence`, in `books/<book>/feedback/<ch>.json`; when the
chapter is the last one closed, the tail the next chapter is drafted from is
taken from the revised text. `revise --sequence` sends them the same way. A note
on a paragraph that an author's note (`revise --note`, origin `author`) revised is
set aside instead, recorded under `set_aside` in `sequence.json` with the author's
note, and named on stderr. An
`idiom` finding is a span edit like the others.

Every read of the check is handed `later_reveals`: what the
chapters after this one reveal, in book order, each row under its `chapter`.
What earlier chapters reveal is not listed. A later reveal that would give the
chapter a fact one of its withheld rows still hides is left out: every reveal of
the chapter that row is revealed in, and any sentence that writes one of the
row's `never_write` words. The list stops at 4,000 estimated tokens and keeps
the nearest chapters, so a long book drops the reveals of its farthest ones.

The reads report what the point-of-view character or the
narrator cannot know yet at that point of the story: a count first made, a name
first learned, or an event, a choice or a secret that first happens, or is first
told, in a later chapter. They also report any character, the point-of-view
character or another, who knows, recognises, names or acts on something a later
row says that character does not know yet, or finds, recognises or learns only
later. A fact that already holds there and that the point-of-view character can
know is not a breach, even when a later row is where the reader is told it,
because a row may repeat what an earlier chapter already told; the same holds
for what another character knows, unless a row says that character does not
know it yet or learns it later. A reader-level spoiler of a fact the character
already knows is therefore not reported: a fact the reader must not have early
belongs in a withheld row.
The check reports a breach as a `reveal` finding, a span edit whose issue names
the later chapter by its id; a `reveal` finding whose issue names no chapter of
the list is set aside. Left open, it reaches the reviser with that issue. The
list is part of the call and not of the chapter's dependencies, so a later
contract edited after a chapter closed leaves that chapter current. The writer
is not handed the list: a writer is not given a truth it must not write, which is
why withheld rows hide their facts from it, and the check edits a breach out.

A finding still open after the third round is not promoted. The findings go to
`books/<book>/work/<ch>/sequence-rejected.json`, the revision fails without
blocking, `run` exits 3, and the next `run` or `advance` step revises the
chapter again with each open finding as a warning (`Q-0001`, ...) the reviser
owes a disposition.
A finding the reviser does not accept is settled: later checks of the chapter
drop it while the text it quotes is unchanged, also after a check that passes
when the revision is then refused by the verifier. The file is removed when the
chapter is promoted.

A read left due on a closed chapter is done by the next `run` before it moves
past that chapter. A `restore` leaves one, and so does a passage revision whose
re-read did not run. They are kept in `.book-forge/reads-due.json` with the
paragraphs to read. `run` sends those paragraphs, each with one neighbour, to
the sequence check's re-reads, or the whole chapter when its text changed since
the read was left due. Their edits are adopted as `revise --sequence` adopts
them, and the read is cleared when the check returns.

The facts a closed chapter recorded in `state.yaml` are checked again when its
text changes, because the writer of every later chapter reads them. Each
chapter's facts carry the hash of the text they were last true to, in
`.book-forge/facts-checked.json`, with that text kept under
`.book-forge/source-text/`. A chapter closes with the reviser's prose, from
which it wrote the facts, before the sequence check's edits. A passage revision
whose facts were true to the text before it moves the hash to the text its
reviser left, before its re-read's edits. A hand edit and its adopt, a sequence
check's edit, `revise --sequence`, a style revision, a continuity repair and a
restore all change the text without checking the facts, so each leaves a check
due. A chapter closed before the hash was recorded has none and is due once.

A closed chapter whose manuscript differs from its facts' text has its facts
checked by `run` after that chapter's due read and style recheck. Before `run`
designs, drafts or reviews an open chapter, it checks every closed chapter of
the book, so a chapter closed later in the book is covered too. Each chapter's
check is one step, in book order. The check is one facts-only revision
(`revise.md`) under a note the engine writes:
- when the text the facts were true to can be read (its snapshot, or git), the
  note gives each changed passage as it read before and as it reads now;
- otherwise the note asks for the whole chapter, which the call already carries.

Either way it asks for each recorded fact the paragraphs contradict or do not
state, rewritten from what they say. Rewrites are taken as `revise --facts-only`
takes them, and the hash of the text read is recorded whether a fact changed or
not. Stderr names the facts rewritten, or says that every fact stands. A chapter
with no recorded facts, or whose text changed only between paragraphs, has its
hash recorded with no call. A call that fails records nothing, so the check
stays due, and `run` exits as for any failed step: 3 when the task is ready
again. `status` lists the chapters whose check is due under `facts_due`, with
the number of facts and whether the check reads the changed paragraphs or the
whole chapter.

- With an explicit `--task`, execute only that task.
- With `--next`, execute one workflow unit and return its state.
- When the user asks to finish one chapter, invoke `run --book BOOK-ID` until
  exactly one new chapter closes, checking the result after each unit.
- When the user asks to continue the book, repeat serially while `run` exits 0
  or 3, and stop at the requested boundary or on exit 2.
- `pause` from another shell stops `advance` once the call in flight ends: it
  returns with `halted` naming the pause and the run `paused`, and `resume`
  continues it.
- Never retry an `outcome_unknown` call. Never exceed one validated repair call
  or two concurrent review workers.

`run` exits with one of three codes, and a driver acts on the code:

- `0`: the step finished. Call `run` again for the next one.
- `3`: a task the step claimed failed and is ready again, and the next `run`
  takes it again: it failed without blocking, or it blocked on a failure that
  recovery retries and is back at `pending`. Call `run` again. Stderr gives the error, names the task and
  says how many `run`s in a row have ended on it failing. A sequence check that
  leaves a finding open ends this way.
- `2`: stop and read stderr. This covers a bad argument, an unknown book, a
  configuration error, no work left (`No ordinary chapter draft is ready`), a
  failure that leaves its task blocked after recovery, a pause, another driver on the book, a provider
  limit, an unknown outcome, and a task that spent its retries. An unknown
  outcome and a spent task print the halt message `advance` prints, with the
  command that resolves them.

A run of exit 3 is bounded. The third `run` in a row to end on the same task
failing (`MAX_STAGE_ATTEMPTS`) is exit 2, as `advance` stops a stage after
three failed attempts, and a blocked task that spent its three automatic
retries is exit 2 with the halt message. Runs are counted, not attempts: a call
refused for its content is asked again inside the same `run`, and those asks
count as one run. A `run` that exits 3 marks the attempt it ended on with
`run_again` in `plan.json`, and the count stops at the task's last attempt that
did not fail. A driver that stops on any non-zero exit behaves as it did before
exit 3 existed.

After a failure that followed a claim, `run` recovers as `advance` does before
it answers, so a blocked task with a recoverable failure is back at `pending`
and `run` exits 3 on it, within the three automatic retries recovery allows. A provider limit stays exit 2 even when it fails a
revision without blocking it, because calling again at once meets the same
limit.

A refusal for credit is a provider limit: a 402, or a message saying the call
would exceed the available credits or needs more. OpenRouter checks the account's
credit, which every key shares, as well as the key's own limit, so a key under its
limit is refused when the account is empty or the requests in flight on it hold
what is left. `run` exits 2 on the first one, quoting the provider, and counts no
failed run; run again once the account is topped up or those requests have
finished.

A review, a design call, a canon audit or the pivotal judge that spends its whole
output ceiling on reasoning and writes nothing is asked again one effort step lower, then once on
the role's fallback model. So is one cut at the ceiling after a few characters of JSON, when its
reasoning was more than twenty times its output. A chapter review whose answer is not contract JSON
is asked again in the same pass on a fresh claim, and the run stops only if that answer cannot be
read either. The fallback model is
Gemini 3.8 Flash at `high` unless the role already runs on it. A project names
another fallback, or turns it off, in `book-forge.yaml`:

```yaml
roles:
  technical-editor:
    fallback:
      model: openrouter/z-ai/glm-5.3-flash
      variant: high
```

`fallback: false` stops the role after its own asks. The receipt of an answer
from the fallback names the pin it fell back from.

What moves a project's models. The top-level `model` in `book-forge.yaml` is the
model of every role that runs on the engine's own pin, and of `opencode.json`.
A short catalogue name (`deepseek-v4.1-flash-1214`) is accepted, and a model the
catalogue does not configure is refused. Each role keeps its own effort. When the
model's ladder lacks that effort, the model's operating point is used instead.
`roles.<role>` (`model`, `variant`) overrides one role and wins over `model`.
The sequence checker and the translation critic keep pins of their own. The
chorus models are listed under `chorus.models`. After any of these edits, run
`runtime sync`. Until then, dispatch refuses every role whose agent file
disagrees with the config.

What a role call's system prompt holds. opencode sends the role's agent file
body first, then a line naming the model and its environment block (working
folder, git status, platform, date). The envelope arrives as the user message.
Nothing else is sent: role calls read a copy of the operator's opencode config
without its MCP servers and its `instructions`, with the title agent disabled,
and never read the operator's `AGENTS.md`, `~/.claude/CLAUDE.md`, or an
`AGENTS.md`, `CLAUDE.md` or `CONTEXT.md` in a folder above the project. The
provider, the model pin, the permissions and the stored credentials are the
operator's.

The agent body of most roles is one line that names the role. The writer, the
reviser, the translator, the locale reviser and their candidates also carry the
craft rules that hold for every prompt they run, from
`assets/prompts/system/<role>.md`: the writer's numbered rules, the reviser's
em-dash rule, the translator's three rules on punctuation, subjects and
references, and the locale reviser's instructions on what to rewrite and what
to keep. Their role prompts in `assets/prompts/` keep only the task: its fields,
its repair and its output contract. The envelope of these roles carries
`agent_prompt_sha256`, so a changed system prompt changes the request hash and
misses the call cache.

A project gets new agent files from `runtime sync`. A role call that finds its
agent file missing, or carrying an older system prompt, runs the same sync
first and says so on stderr.

Do not load a whole manuscript. Context packets contain the chapter contract, explicit canon imports, current state, and only the required previous boundary. The cold-reader receives only the synthetic previous-chapters summary (reader_state compact + previous boundaries synopsis), not the full canon — exactly what a fresh linear reader knows.

## Driving a book to completion

`advance --book <id>` carries a book from where it stands to where it is asked to stop: the design if it is missing, then every chapter, then the translations named by `--locale`, then the editions. `--until` stops it earlier at `design`, `chapters` or `translate`.

Every stage recovers before it dispatches, so the three things that used to need a person at the keyboard no longer do: an attempt whose lease expired and which the provider never accepted is orphaned, a task blocked by a truncated or unparseable answer returns to `pending`, and a run blocked by nothing but those starts again. Each task gets three automatic retries.

A call an endpoint refuses for its content (403 `data_inspection_failed` or `content_policy_violation`) before writing anything is asked once more, on the same model at the same effort, on the endpoints the catalogue names as the model's `refusal_route`; for DeepSeek V4.1 Flash 1017 that is every pinned endpoint except Alibaba, the cheapest one and the one that inspects output. DeepSeek V4.1 Flash 1214 is pinned to Cloudflare, Fireworks, Parasail and DeepSeek, and rerouted to Fireworks and DeepSeek. A project moves to it by setting `model` (and the chorus entry) in `book-forge.yaml` and running `runtime sync`. The engine's default pin stays 1017. Stderr says so, the refused stream is kept as `provider-events.refused.jsonl` beside the attempt, and the receipt carries `rerouted_to`. A second refusal fails the call as before. A project whose `opencode.json` was written before the route has its runtime regenerated on the first refusal.

It halts on exactly two things, and both are reported by name:

- **An unknown outcome.** The provider accepted the call and we do not know whether it finished, so a retry may pay for it twice. That is a judgement about money: resolve it with `resume --resolve-unknown TASK:retry|abandon`.
  A pass inside a design, a canon audit or a design repair is the exception. When its call goes quiet after the provider opened a session, the pass is asked again the way a silent one is: halved, or asked alone, then set aside unread. Stderr names the session, which may be paid for twice. Nothing comes back to read either way. When the process itself died in such a call, the next dispatch retries the design or audit claim with no `--resolve-unknown`.
- **An exhausted retry budget.** A task failed the same way three times running. Read its last failure before spending a fourth call.

With `--until chapters` or later, a book whose design audit blocks only on later chapters goes to the chapter stage with no repair round first. When the chapter stage reaches a chapter the audit still holds after the design stage has run for it on each of the stage's three attempts, the driver returns without translating or exporting: `halted` says why, and the receipt's `held` maps each open chapter still held to the findings that hold it. `--until design` and `design book` still finish only on a whole-book `design_clean`.

Report the receipt it returns — stages completed, chapter steps taken, editions written — rather than summarizing it.

## Running the driver

`advance` is long: a design makes one call for the spine, one per slice of eight chapters, and an advisory chorus round. Twenty to thirty minutes with nothing on screen is ordinary, and the chorus writes under `.book-forge/chorus/`, not under `.book-forge/runs/`, so quiet there does not mean stopped.

Launch it detached, because a backgrounded process started inside a tool call does not outlive the call:

```
setsid nohup python3 <skill>/scripts/book_forge.py --project . advance --book <id> --until <stage> < /dev/null > /tmp/bf-$(basename $PWD).log 2>&1 &
disown
sleep 10
```

**Do not save `$!` and poll it.** `setsid` forks, so `$!` is the pid of a process that exits immediately and reports the run as dead while it is working. Do not use `pgrep -f` either: every project invokes the engine as `--project .`, so a pattern match finds other books' drivers.

The driver writes its own pid where it can be trusted — `.book-forge/advance-<book>.lock` — and removes the file when it finishes. That is what to poll:

```
pid=$(cat .book-forge/advance-<id>.lock 2>/dev/null) && kill -0 "$pid" 2>/dev/null && echo running || echo finished
```

Name log files after the project, never `/tmp/advance.log`: another book may be running on the same machine, and a shared path means one session's `kill $(cat /tmp/advance.pid)` stops the other one's work.

`advance`, `run` and `translate next|run` refuse to start while another driver holds the same book, and name the pid that holds it. `run` with no `--book` holds every book. Drafting and translating the same book therefore run one after the other, never side by side. Do not work around that: two drivers contend for the same claims, one orphans the other's attempt, and both pay for work that is discarded. A lock left by a dead process is stale and taken over automatically.

It ends by printing what it produced — stages completed, outline chapters, chapter contracts, manuscript chapters, cost, and whether the book is ready to write — so there is nothing to go and check afterwards. Report that line.

A `note, not an error` line about the advisory budget is exactly that. Budgets are advisory and the wall is what the model accepts; never raise one in `book-forge.yaml` to silence it.

