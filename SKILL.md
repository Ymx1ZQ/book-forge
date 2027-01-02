---
name: book-forge
description: Design, write, review, resume, translate, audit, and publish token-efficient fiction projects built around an open-ended shared universe. Use for initializing a universe, adding or relating books, developing canon and characters, producing or revising chapters with OpenCode subagents, recovering interrupted runs, creating opt-in context-aware translations, or exporting EPUB and PDF editions.
---

# Book Forge

## Requirement

Every role runs through OpenCode. The engine dispatches with `opencode run --pure --dir … --agent <role> --format json --file <envelope>` and verifies each role's model pin with `opencode --pure debug agent <role>` before the call, so **OpenCode 1.18.18 or newer must be installed and on PATH**, exposing `run` with `--agent`, `--file`, `--format`, `--variant` and `--dir`, and the `debug agent` subcommand. `init` and `runtime sync` also write the project's `opencode.json` and `.opencode/agents/`: the skill configures OpenCode, it does not merely call it.

The capabilities are checked once before the first dispatch and a missing one is reported by name. Run `verify_runtime` to check the pinned model is reachable as well.

## Route protocol

Resolve the directory containing this loaded `SKILL.md` as `SKILL_ROOT`. The
only state-writing executable is `SKILL_ROOT/scripts/book_forge.py`. Invoke it
as `python3 SKILL_ROOT/scripts/book_forge.py --project PROJECT ...`; place the
global `--project` option before the selector.

Choose exactly one route for the current command and read only that one-level
reference before acting:

| Selector | Reference |
|---|---|
| `init` | `references/init.md` |
| `migrate`, `continuity add`, `add-book`, `relate`, `collection` | `references/catalog.md` |
| `continuity ledger`, `continuity flags`, `continuity resolve` | `references/continuity.md` |
| `design` | `references/design.md` |
| `plan state`, `plan check`, `plan findings`, `plan waive` | `references/plan.md` |
| `brief` | `references/brief.md` |
| `run`, `advance` | `references/run.md` |
| `pause`, `resume`, `status`, `reset`, `restore`, `adopt` | `references/lifecycle.md` |
| `audit` | `references/audit.md` |
| `translate` | `references/translate.md` |
| `chorus` | `references/chorus.md` |
| `export` | `references/export.md` |
| `revise`, `humanize` | `references/revise.md` |
| `bakeoff` | `references/bakeoff.md` |

For a multi-command request, finish and checkpoint one command before loading
the next route. Do not read the development plan, unrelated references, whole
manuscripts, or provider logs unless the active route explicitly requires it.
Return the helper's result in concise user-facing language. On an error, stop;
never bypass a block by editing canonical files.

## Product contract

- Make the universe the root object and allow it to contain any number of books.
- Model continuities separately from optional series, sagas, cycles, and reading orders.
- Relate books explicitly without forcing standalone, trilogy, or fixed-length modes.
- Pin primary OpenCode roles to `openrouter/deepseek/deepseek-v4.1-flash-1017` on a reasoning
  effort that model declares: `low`, `medium`, `high`, or `max`; chorus advisors use the configured
  ensemble (`deepseek-v4.1-flash-1017`, `glm-5.3-flash`, `qwen3.8-flash`, `gemini-3.8-flash`, `grok-4.6`) and the
  synthesizer is `chorus.synthesizer` (default `openrouter/google/gemini-3.8-flash` on `high`); `init` asks which models to use and persists the choice in `book-forge.yaml:chorus.models`.
  The sequence-checker, which reads every chapter after the reviser and before promotion, is pinned to
  `openrouter/google/gemini-4-hydrogen` on `high`; `roles.sequence-checker` in `book-forge.yaml` overrides it.
  The plan judge, which reads the whole story plan before drafting, is pinned to the same model on `high`;
  `roles.plan-judge` overrides it.
  A second reader, `openrouter/mistralai/mistral-5-flash` on `high`, reads with the sequence-checker's
  first round and with the locale reader, through the same prompts; `roles.<role>.second_reader` names
  another model (`{model, variant}`) or turns it off (`false`). When the operator's opencode config keeps
  an OpenRouter whitelist, the engine's own calls see it with the catalogue's models added; the
  operator's file and the project's `opencode.json` are left as they are.
  Each role is pinned on its own, model and effort: `roles.<role>` moves that role only, so a new writer
  leaves the reviser on its own pin until `roles.reviser` names it too.
  `opencode.json` and `.opencode/agents/` hold only the models the project's config names (chorus, role pins,
  rewriter chain, style reviewers and their tag rules, synthesizer).
- Minimize tokens through deterministic context packets, explicit imports, and bounded concurrency.
- Let one orchestrator decide work while a deterministic control plane performs every state and canonical write.
- Persist task receipts, hashes, leases, and staged outputs so pause and resume survive process loss.
- Write source manuscripts in English by default.
- Create context-aware translations only when the user explicitly requests a target language.
- Generate EPUB and PDF editions deterministically without model calls.
- Use explicit IDs and dependency indexes for all correctness; no graph retrieval.

## Public command surface

Preserve this compact route set while implementing the plan:

```text
book-forge init [--title <title>] [--source-language <bcp47>] [--chorus-models <csv>]  # asks interactively when omitted and TTY
book-forge runtime sync
book-forge chorus <status|synthesize|apply> [--book <id>]
book-forge migrate <check|dry-run|apply|rollback>
book-forge continuity add <name> [--kind <primary|alternate>] [--fork-from <id>] [--import <block>...]
book-forge continuity ledger <book>                      # facts per closed chapter, contradictions with earlier chapters as open flags
book-forge continuity flags [<book>] [--all]
book-forge continuity resolve <flag-id> --reason <text>
book-forge plan state <book>                              # one event per beat of each contract, with the facts it needs and changes, in books/<book>/story-plan.json
book-forge plan check <book>                              # refresh the plan, replay it and judge it; findings by severity in books/<book>/plan-logic.json
book-forge plan findings <book> [--all]                   # open plan findings; --all adds the waived ones and those the last check no longer found
book-forge plan waive <finding-id> --reason <text>        # record a person's waiver; it holds while the check finds the same finding
book-forge add-book <title> [--continuity <id>]
book-forge relate <book...> --type <type> [--import <block>...] [--obligation <text>...]
book-forge collection <add|remove|order> ...
book-forge design <universe|book> [--book <id>] [--brief '<json>'] [--skip-brief] [--no-chorus] [--no-post-chorus] [--chorus-models <csv> [--with-chorus-context]]  # runs pre-chorus + post-chorus (default-on) with per-chapter verification
book-forge design reshape --book <id> --plan <file>  # merge, drop or insert chapters of a designed book; written chapters stay untouched (see references/design.md)
book-forge brief <universe|book> [--book <id>] [--skip-brief]
book-forge run [--book <id>] [--task <id>] [--next]
book-forge advance --book <id> [--locale <tag>]... [--until <design|chapters|translate|export>]  # drives the book to completion, recovering between steps
book-forge pause [--run <id>] [--emergency]
book-forge resume [--run <id>] [--resolve-unknown <task>:<retry|abandon>] [--resolve-blocked <task>:<retry>]
book-forge status [--book <id>|--run <id>|--locale <tag>] [--repair-view]
book-forge artifacts backfill [--book <id>] [--locale <tag>]
book-forge reset --book <id> [--scope <prose|design>] --yes
book-forge restore --book <id> --chapter <ch> --from <commit> [--yes]  # put a closed chapter back as it stood at that commit, in every language; without --yes it lists what would change
book-forge audit [--book <id>|--relation <id>|--continuity <id>] [--max-jobs <n>]
book-forge translate <add|next|run|status> <book> <locale> [--accept-flags]  # run|next refuse a chapter with open continuity flags on it or an earlier one
book-forge export <book> --lang <tag> --format <epub|pdf|all>
book-forge revise --book <id> --chapter <ch> (--note <text> [--anchor <words>] | --notes <file> | --sequence) [--keep <file>] [--correction] [--facts-only]  # --sequence: order, staging, timeline and local repetition, read and edited on a promoted chapter, packed backstory and one-sided arguments revised as notes; --keep: sentences every later revision keeps word for word; --correction: the notes state facts about the book and are recorded in author-corrections.json, which every later draft of the chapter and the design audits read; --facts-only: change no paragraph and rewrite only the chapter's recorded facts the note names, so they say what its paragraphs say
book-forge humanize --book <id> [--chapter <ch>]
```

## Operational invariants

- Let subagents consume task capsules derived from the shared plan; never let them edit it.
- Permit at most two concurrent subagents and only for disjoint declared outputs.
- Treat OpenCode session IDs as an optimization, never as durable completion evidence.
- Suppress redispatch when a matching execution receipt and validated staged output exist; resume promotion instead.
- Declare a task succeeded and current only when its matching promotion receipt exists.
- Treat accepted calls with unknowable outcomes as blocked; never retry them automatically.
- Hard-fail an oversized context packet with a contribution report; never truncate silently.
- Preserve staged and orphaned output until promotion or explicit safe cleanup.
- Keep source prose authoritative and mark derived translations or publications stale after relevant changes.
- Require zero open blocking findings, current state, and a valid receipt before closing a chapter.

## Decide, do not ask

When an audit or the ledger blocks on a choice the brief leaves open, the skill decides: `design` repairs by itself and `continuity repair` edits by itself. Do not stop to ask the author for it. Re-run the command (`design book`, `design universe`, `continuity repair`); each run resumes from what is already paid for. Ask the author only for what no canon can settle: a secret, a payment, a publication, or a change to the brief itself. Report what was decided after the fact.
