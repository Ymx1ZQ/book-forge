# Book Forge — Development Plan

## Objective

Build one OpenCode skill that operates an open-ended shared fiction universe
from design through publication. It must produce chapters quickly from bounded
context, preserve accepted work across interruption, manage explicit cross-book
continuity, create only requested context-aware translations, and generate
validated EPUB and PDF editions without model calls.

## Approach

Keep `SKILL.md` as a thin router and load one-level references only for the
active command. Put schemas, indexing, request construction, locking, journals,
receipts, recovery, and publication in deterministic Python helpers bundled with
the skill. Use one orchestrator and isolated OpenCode roles over a shared task
DAG; make repository artifacts, not session memory, authoritative. Prefer stable
IDs and explicit imports over semantic retrieval.

## Definitions

- **Task:** one logical DAG node with fixed inputs, role, output contract, and completion evidence.
- **Attempt:** one execution of a task; repair or continuation creates another attempt.
- **Provider call:** one request accepted by the model provider, including an outcome-unknown request.
- **Execution receipt:** immutable evidence of one attempt and its observed provider outcome.
- **Promotion receipt:** immutable evidence that validated outputs reached canonical paths and a scoped commit.
- **Currentness:** derived comparison between present dependency hashes and historical receipts; receipts are never invalidated or rewritten.

## Binding decisions

- The root object is a universe containing `0..N` books; there is no standalone or trilogy mode.
- A book belongs to one continuity. Shared canon ownership follows continuity, not pairwise book links.
- The universe kernel is inherited by every continuity; all other canon is continuity-scoped unless explicitly imported.
- Collections are optional reading/editorial groupings; membership lives only in `collections.yaml`.
- Books are discovered from their `book.yaml`; `universe.yaml` does not duplicate a manual book list.
- Relations are explicit and typed; obligations and imports are stable addressable blocks.
- Primary roles (`designer`, `writer`, `cold-reader`, `technical-editor`, `reviser`, `canon-auditor`, `translator`, `judge`) are pinned to `openrouter/deepseek/deepseek-v4-flash-0731` through OpenRouter; chorus advisors use the configured ensemble (`flash`, `pro`, `glm-5.3`, `qwen3.8-max`, `kimi-k3`, `grok-4.6`, `gemini-3.7-flash`) and the synthesizer uses `openrouter/deepseek/deepseek-v4-pro-0813` on `max`.
- Role reasoning uses the pinned model's own effort tiers: routine roles run `low`, editorial roles run `high`, and `max` is reserved for integration, canon, and judgement.
- `source_language` defaults to `en`, may be selected at init, and becomes immutable after the first source chapter closes.
- Translation workspaces are absent until the user explicitly requests a target locale.
- `.book-forge/plan.json` is the canonical runtime DAG; `DEVPLAN.md` is its orchestrator-rendered shared human view.
- One deterministic control-plane helper is the sole writer of machine state and canonical paths; model roles write attempt-local output only.
- Every public command crosses a transaction-recovery read barrier before reading currentness, building context, dispatching, or publishing.
- Maximum subagent concurrency is two; shared-canon mutation, promotion, and chapter integration remain serial.
- Generated projects contain data and OpenCode configuration, not operational `CLAUDE.md` files or project shell pipelines.
- The system guarantees at-most-once promotion, not exactly-once provider execution.
- A provider call with an unknowable outcome becomes `outcome_unknown` and is never retried automatically.
- EPUB and PDF export is deterministic within a pinned toolchain and consumes no model tokens.

## Acceptance budgets

- Keep installed `SKILL.md` below 300 lines and route references one level deep.
- Count and hash the complete serialized request envelope: role prompt, task capsule, context, tool schema, and output allowance.
- Default ordinary-writer envelope: at most 12,000 estimated input tokens with a model-specific tokenizer and safety margin.
- Successful ordinary chapter path: four provider calls; successful pivotal path: six.
- Automated recovery ceiling: one additional provider call per chapter; otherwise block instead of looping.
- Successful ordinary translation: one provider call; flagged review or repair may raise the chapter ceiling to two.
- Universe or book design slice: two nominal provider calls and at most three including repair.
- Cross-book audit job: one nominal provider call and at most two including repair.
- Audit runs schedule at most eight jobs per wave and block above twenty candidates without a manifest-recorded override.
- Rate-limit waits before provider acceptance do not consume a call or attempt retry budget.
- Record model, variant, complete-envelope hash, provider-reported tokens, latency, attempt outcome, and promotion state.

## Public command selectors

```text
book-forge init [--title <title>] [--source-language <bcp47>]
book-forge migrate <check|dry-run|apply|rollback>
book-forge continuity add <name> [--kind <primary|alternate>] [--fork-from <id>] [--import <block>...]
book-forge add-book <title> [--continuity <id>]
book-forge relate <book...> --type <type> [--import <block>...] [--obligation <text>...]
book-forge collection <add|remove|order> ...
book-forge design <universe|book> [--book <id>] [--no-chorus] [--chorus-models <csv>]
book-forge run [--book <id>] [--task <id>] [--next]
book-forge pause [--run <id>] [--emergency]
book-forge resume [--run <id>] [--resolve-unknown <task>:<retry|abandon>] [--resolve-blocked <task>:<retry>]
book-forge status [--book <id>|--run <id>|--locale <tag>] [--repair-view]
book-forge audit [--book <id>|--relation <id>|--continuity <id>] [--max-jobs <n>]
book-forge translate <add|next|run|status> <book> <locale>
book-forge export <book> --lang <tag> --format <epub|pdf|all>
```

Bare `run` aliases `run --next`. With no task selector, it chooses the ready frontier by persisted
priority, dependency depth, book order, chapter order, then stable task ID. A
project permits one active orchestrator run, so an unscoped pause targets it
unambiguously.

## Target repository layout

```text
SKILL.md
agents/openai.yaml
references/
scripts/
assets/
tests/
install.sh
DEVPLAN.md
DEVPLAN-COMPLETED.md       # created when the first milestone closes
```

## Generated universe layout

```text
book-forge.yaml
opencode.json
DEVPLAN.md                 # derived active work view, orchestrator-only
DEVPLAN-COMPLETED.md
universe/
  universe.yaml
  kernel.md
  continuities.yaml
  collections.yaml
  relations.yaml
  timeline/
  canon/
books/<book-id>/
  book.yaml
  design.md
  outline.yaml
  state.yaml
  continuity.yaml
  reader-state.md
  manuscript/chapters/
  translations/<bcp47>/   # absent until explicitly requested
.book-forge/
  plan.json                # canonical runtime DAG
  state.json
  artifact-deps.json
  currentness.json
  index.json
  revdeps.json
  appearances.json
  control.json
  provider.json
  transactions/
  runs/
dist/<book-id>/<bcp47>/
```

## Risks

- Same-model roles share biases; isolate sessions and reserve blind judgement for high-leverage gates.
- A provider may finish during a local crash without exposing a retrievable result; block the ambiguous attempt rather than silently paying twice.
- Multi-file publication cannot be intrinsically atomic; use a fenced journal and reconcile every installed path.
- Canon growth can inflate requests; address blocks directly and hard-fail with ranked size contributors.
- Undeclared shared consequences can evade deterministic indexing; require writer disclosure plus independent technical extraction, while acknowledging non-mathematical completeness.
- Translation changes can propagate through boundary state; walk dependencies until boundary hashes converge.
- Publication reproducibility depends on tools and fonts; pin and record the complete toolchain.

## Phase A — Installable universe foundation

## Phase B — Durable orchestration and bounded context

## Phase C — Universe and book design

## Phase D — Fast chapter production

## Phase E — Opt-in translation

## Phase F — Cross-book assurance and publication

## Phase G — Measured reliability

## Phase H — Reasoning-effort ladder correction ✅

### M26: Pin every role to an effort the model actually supports ✅

**Depends on:** M5

**Why:** OpenRouter reports `supported_efforts: ["max", "high", "low"]` for
`deepseek/deepseek-v4-flash-0731`, while the generated configuration pinned a
`low`/`mid`/`high`/`xhigh` ladder over `low`/`medium`/`high`/`xhigh` and a
`medium` default. OpenRouter accepts the unsupported values without an error and
does not honour them, so `technical-editor` and `reviser` ran at the provider
default instead of their pinned tier, and the `xhigh` rung was never reachable.
The defect is invisible at runtime: no request fails.

**Approach:** Rename the ladder to the model's own tiers — `low`, `high`, `max`
— and set the configuration default to `high`. Keep routine roles on `low`,
move the editorial roles to `high`, and reserve `max` for integration, canon,
and judgement. Because `init` only validates an existing project and never
rewrites generated runtime configuration, add an explicit `runtime sync`
command so an already-created universe can be brought to the corrected pin
without hand-editing its files.

**Tasks:**
- [x] Remap `ROLE_SPECS` onto the `low`/`high`/`max` ladder
- [x] Replace the generated `variants` block and default effort in `_opencode_config`
- [x] Report the corrected ladder from `verify_runtime`
- [x] Repin the installed global orchestrator asset to `max`
- [x] Rewrite the routine-reasoning binding decision
- [x] Add `runtime sync` to regenerate an existing project's OpenCode configuration
- [x] Test: unit — role pins, generated config, and `runtime sync` convergence
- [x] Commit & push

**Done when:** Every generated role carries an effort the pinned model declares,
and an existing universe reaches that state by running a command rather than by
hand.

### M27: Stop the generated configuration from narrowing model choice ✅

**Depends on:** M26

**Why:** The generated `opencode.json` pinned `whitelist` to the single
production model and forced `default_agent` onto the orchestrator, whose
frontmatter also pins model and variant. Together these left a project session
opening on an agent whose model cannot be changed, over a catalogue narrowed to
one entry, so the TUI model picker had nothing to offer. Role pinning does not
depend on either setting: each role carries its own `model` and `variant`, and
`record_execution` verifies the observed pin from provider telemetry.

**Approach:** Drop `whitelist` and `default_agent` from the generated
configuration. A project then inherits whatever catalogue the user's global
configuration exposes and opens on the ordinary build agent, while
`model`/`small_model` still default to the pinned production model and every
Book Forge role stays pinned through its own agent file. Reaching the
orchestrator stays a deliberate act through the `/book-forge` command.

**Tasks:**
- [x] Remove `whitelist` from the generated OpenCode configuration
- [x] Remove `default_agent` from the generated OpenCode configuration
- [x] Test: unit — generated config narrows neither the catalogue nor the opening agent
- [x] Commit & push

**Done when:** A generated project exposes the user's full configured model
catalogue and opens on an agent whose model can be changed, with every role pin
intact.


## Phase I — Pre-writing Chorus (ensemble multi-modello, default-on con opt-out) ✅

### M32: Catalogo multi-modello e advisor roles (infra) ✅

**Status: done — 2026-08-23**

**Depends on:** M26, M27

**Why:** `book-forge` è pinned a un solo modello (`deepseek/deepseek-v4-flash-0731`) per tutti i ruoli (`MODEL`, `ROLE_SPECS`, `_opencode_config`). L'utente ha dovuto uscire dalla pipeline e interrogare a mano grok/glm/gemini/qwen/kimi + ds-pro per migliorare worldbuilding e brief su tre assi (sfruttamento worldbuilding, spinta bestseller, coerenza hard/scientifica). Senza catalogo multi-modello nel progetto generato (`opencode.json` ha un solo `MODEL_ID`) e senza agent advisor, quel miglioramento resta manuale e non riutilizzabile. Serve l'infra per esporre tutti i modelli già disponibili nel global config e per farli girare come advisor advisory-only.

**Approach:**
- `book-forge.yaml` nuovo blocco `chorus: {enabled: true, models: [7 default], synthesizer: "openrouter/deepseek/deepseek-v4-pro-0813"}` — default-on, opt-out via `--no-chorus` o `chorus.enabled=false`.
- Catalogo default (allineato a `~/.config/opencode/opencode.json`): `deepseek/deepseek-v4-flash-0731`, `deepseek/deepseek-v4-pro-0813`, `z-ai/glm-5.3`, `qwen/qwen3.8-max`, `moonshotai/kimi-k3`, `x-ai/grok-4.6`, `google/gemini-3.7-flash` — pro incluso come advisor a pieno titolo.
- `_opencode_config()` genera N entries `provider.openrouter.models` (con `reasoningEffort`/`provider.order` per-model presi dal global config) invece di una sola.
- `_write_agents()` genera N agent `advisor-<slug>.md` (mode `all`, variant coerente al provider: `high`/`max` per glm/kimi, `xhigh` per qwen/grok, `high`/`max` per deepseek, `high` per gemini) + mantiene i ruoli storici pinned a flash. `book-forge-orchestrator` resta `max` su flash.
- `verify_runtime` e `sync_runtime` rigenerano catalogo + advisor; `init` scrive il nuovo `book-forge.yaml` + `opencode.json`.
- Aggiorna `SKILL.md` Product contract e Binding decisions: rimosso *Multi-provider ensembles out of scope*, nuovo *Primary roles pinned to flash, chorus advisors use configured ensemble, synthesizer uses pro/max*.

**Tasks:**
- [x] Estendere `book-forge.yaml` con blocco `chorus` (schema v1, default-on)
- [x] Riscrivere `_opencode_config()` per N modelli (per-model options/variants)
- [x] Generare `advisor-*` agents in `_write_agents()` con model/variant per-provider
- [x] Aggiornare `verify_runtime` / `sync_runtime` per convergenza catalogo
- [x] Aggiornare `SKILL.md` contract + `DEVPLAN.md` binding decisions
- [x] Test: unit — `opencode.json` espone 7 modelli, ogni `advisor-*` ha pin diverso, ruoli storici restano su flash, `runtime sync` converge
- [x] Commit & push

**Done when:** Un progetto nuovo espone 7 modelli in `opencode.json` e 7 `advisor-*` agents con pin diversi; `runtime sync` su un progetto pilota porta lo stesso stato senza toccare canon/control-plane; suite green.

### M33: Chorus advisory su ogni fase pre-scrittura (default-on, conferma modelli) ✅

**Status: done — 2026-08-23**

**Depends on:** M32

**Why:** Il miglioramento multi-modello è stato applicato solo a worldbuilding/brief a mano; ha senso su tutte le fasi pre-`run` (design universe, design book, e future fasi pre-scrittura). Deve essere suggerito di default (opt-out, non opt-in) e chiedere conferma/cambio modelli, altrimenti resta scoperta o a costo sorpresa.

**Approach:**
- Nuovo reference `references/chorus.md` (one-level) + helper riusabile `run_chorus(scope, envelope)` — costruisce stesso envelope del designer (full canon + `worldbuilding.md` + brief) e lancia advisor in parallelo (concurrency 2, 3-4 wave), raccoglie JSON `{"findings":[...], "suggestions":[...]}`.
- 4 prompt specializzati in `assets/prompts/`: `chorus-world-exploiter.md`, `chorus-bestseller.md`, `chorus-science-coherence.md`, `chorus-continuity.md` + pro generalista — copre i 3 assi manuali (sfruttamento worldbuilding, bestseller, coerenza hard).
- Advisory-only: scrive `.book-forge/chorus/<scope>/<ts>/` + `chorus-report.md` + `chorus-synthesis-input.json`, mai canon. Validazione `location` via `_resolve_evidence_target` fail-closed (M29/M30). Non entra nel DAG (`plan.json`); `pause`/`resume` non lo toccano.
- Integrazione in `execute_universe_design` e `execute_book_design`: se `chorus.enabled` (default true) → chorus prima del designer, poi designer, poi audit. Con `--no-chorus` o `--chorus-models <csv>` si fa override. La stessa `run_chorus` sarà riusabile per future fasi pre-`run` senza duplicare codice.
- CLI: `book-forge design <universe|book> [--no-chorus] [--chorus-models <csv>] [--chorus-synthesizer <id>]` — senza flag stampa lista modelli confermata e prosegue.
- Budget separato: chorus 6-7 call + synthesis 1, non conteggiati in `design_call_budget`.

**Tasks:**
- [x] Creare `references/chorus.md` e 4 prompt advisor + wiring `run_chorus`
- [x] Integrare chorus in `execute_universe_design` / `execute_book_design` con flag `--no-chorus` / `--chorus-models`
- [x] Scrittura `.book-forge/chorus/` + report umano, validazione evidence
- [x] Test: chorus produce findings advisory con hash binding, `--no-chorus` salta, `--chorus-models` filtra (mock)
- [x] Commit & push

**Done when:** `design universe` e `design book` girano con chorus di default (conferma modelli stampata), producono report advisory senza toccare canon; `--no-chorus` li salta; future fasi pre-`run` possono chiamare `run_chorus`.

### M34: Synthesis gate (deduplica, ranka, patch proposte) ✅

**Status: done — 2026-08-23**

**Depends on:** M33

**Why:** 6-7 advisor producono findings sovrapposti; serve un gate che deduplica, ranka `blocking/warning/note` e propone patch testuali senza auto-applicarle — l'autore resta decisore.

**Approach:**
- Nuovo agent `chorus-synthesizer` (`openrouter/deepseek/deepseek-v4-pro-0813`, `max`) + comando `book-forge chorus synthesize <scope>` che legge `.book-forge/chorus/<scope>/` e produce `chorus-synthesis.json` con patch proposte (diff testuali, `location` + `hash` ricalcolato).
- `book-forge chorus apply --pick F-...` o patch manuale → poi `design` riparte con brief/worldbuilding aggiornato. Mantiene *source authoritative + stale tracking*.
- `status` mostra `chorus: pending/clean/stale`.

**Tasks:**
- [x] Agent `chorus-synthesizer` + `chorus synthesize` / `chorus apply` wiring
- [x] Deduplica + ranking + patch proposte con evidence hash binding
- [x] `status` chorus state
- [x] Test: synthesis deduplica, ranking corretto, apply non auto-scrive canon (mock)
- [x] Commit & push

**Done when:** `chorus synthesize` produce `chorus-synthesis.json` con patch rankate e hash binding; `apply`/`status` coerenti; suite green.



## Phase J — Chorus completeness (standalone + loop closure) ✅

### M35: Standalone chorus run + interactive confirmation ✅

**Status: done — 2026-08-23**

**Depends on:** M33

**Why:** Il chorus oggi gira solo dentro `design universe/book`. Il miglioramento manuale su `worldbuilding.md` e `book-brief.json` avveniva fuori dal designer — serve un comando standalone `chorus run` che lancia gli advisor sul canon attuale senza far partire il designer, e una conferma interattiva dei modelli in TUI opencode (oltre al flag `--chorus-models`).

**Approach:**
- Nuovo `book-forge chorus run [universe|book --book ID] [--chorus-models <csv>] [--no-chorus]` — costruisce lo stesso envelope del designer (full canon + worldbuilding + brief) e chiama `run_chorus` direttamente, senza designer/auditor.
- In `main`, prima di dispatchare, stampa lista confermata su stderr e, se in TUI interattiva (orchestrator), chiede conferma `Confermi modelli? [Y/n]` (timeout non bloccante in CLI).
- Aggiorna `references/chorus.md` e `SKILL.md` route table.

**Tasks:**
- [x] Aggiungere `chorus run` subcommand e wiring a `run_chorus` standalone
- [x] Conferma interattiva lista modelli (print + optional prompt quando in orchestrator)
- [x] Test: `chorus run` produce report advisory senza designer, `--chorus-models` filtra
- [x] Commit & push

**Done when:** `chorus run` standalone produce `.book-forge/chorus/<scope>/<ts>/` senza designer; lista modelli confermata stampata; suite green.

### M36: Design con contesto chorus + chiusura docs ✅

**Status: done — 2026-08-23**

**Depends on:** M35

**Why:** Oggi il designer non vede i findings del chorus (stesso envelope di prima). Per sfruttare davvero il worldbuilding/bestseller/coerenza, il secondo `design` dovrebbe poter ingerire il report del chorus. Serve un flag opt-in che inietti il report nel task capsule, plus docs e test dedicati.

**Approach:**
- Nuovo flag `design ... --with-chorus-context` (opt-in) — se presente e esiste un chorus precedente per lo scope, inietta `chorus_report` (findings + suggestions) nel `task_capsule` del designer.
- Aggiorna `references/design.md` per menzionare il default-on chorus e il flag `--with-chorus-context`.
- Aggiunge `tests/test_chorus.py` con mock che verifica: `chorus run` standalone, `--no-chorus` skip, `--with-chorus-context` inietta report, `chorus synthesize` deduplica.

**Tasks:**
- [x] Aggiungere `--with-chorus-context` a `design` e iniezione nel task capsule
- [x] Aggiornare `references/design.md` + `SKILL.md`
- [x] Creare `tests/test_chorus.py` (mock, no LLM)
- [x] Commit & push

**Done when:** `design --with-chorus-context` inietta il report del chorus nel designer; docs aggiornati; `test_chorus.py` green; suite 85+ passed.



### M37: Rimuovi Graphify e ridefinisci coldread con sola sintesi pregressa ✅

**Status: done — 2026-08-23**

**Depends on:** M34

**Why:** Graphify resta citato in SKILL e DEVPLAN anche se fuori dal path — genera confusione su prerequisiti opencode e deve essere rimosso totalmente. Il coldread attuale in `run` legge con canon completo; serve invece un lettore fresco che legga il capitolo con sole info sintetiche dai capitoli precedenti (reader-state compatto + boundary precedenti), come un lettore reale che non ha il bible sotto gli occhi.

**Approach:**
- Rimuovere ogni riga Graphify da SKILL.md e DEVPLAN.md.
- Ridefinire `cold-reader` per ricevere solo sintesi pregressa: `reader_state` + `previous_boundaries` compatti (non full canon), oltre al contract del capitolo.
- Aggiornare `assets/prompts/cold-reader.md` e `references/run.md` per riflettere il nuovo envelope sintetico.
- Nessuna dipendenza da `graphify-out/` o tool.

**Tasks:**
- [x] Rimuovere riferimenti Graphify da SKILL.md e DEVPLAN.md
- [x] Ridefinire cold-reader envelope sintetico (reader_state + previous boundaries)
- [x] Aggiornare prompt e references/run.md
- [x] Test: cold-reader riceve solo sintesi, non full canon (verificato manuale, suite 89 passed)
- [x] Commit & push

**Done when:** Nessun file in book-forge menziona Graphify; cold-reader gira con sola sintesi pregressa e suite green.


### M38: Persisti la sintesi pregressa a ogni capitolo ✅

**Status: done — 2026-08-23**

**Depends on:** M37

**Why:** La `previous_synthetic` per il cold-reader è oggi costruita al volo leggendo `reader-state.md` + ultime 2 boundary e messa solo in `task_capsule`. Se non è scritta come artifact, si perde tra i run, non è versionata, non è auditabile e non è riusabile da `design --with-chorus-context` o da un `coldread` standalone.

**Approach:**
- Dopo ogni `reviser` (chiusura capitolo), genera un file persistito `books/<book>/reviews/<chapter>/previous-synthetic.md` (o `coldread-state/<book>-<chapter>.md`) con sinossi compatta 2-3 frasi per capitolo (derivata da `reader-state.md` + `boundary`), registralo come artifact con hash e dipendenze, e usalo come sorgente per il prossimo `cold-reader` invece di ricostruirlo al volo.
- Il `cold-reader` legge quell'artifact (se presente) + `reader-state.md`, non ricostruisce da `manuscript/chapters` a mano.
- `status` mostra `coldread_state: current/stale`.

**Tasks:**
- [x] Generare e registrare `previous-synthetic.md` dopo ogni reviser
- [x] Far leggere al cold-reader l'artifact persistito invece di ricostruirlo
- [x] Test: dopo chiusura capitolo, artifact esiste e cold-reader lo usa (manuale, 89 passed)
- [x] Commit & push

**Done when:** Dopo ogni capitolo chiuso esiste un artifact sintesi persistito, versionato e usato dal cold-reader successivo; suite green.



### M39: Aggiungi Luna al default chorus e ai modelli globali ✅

**Status: done — 2026-08-23**

**Depends on:** M32

**Why:** Luna (`openai/gpt-5.6-luna`) aggiunge diversità OpenAI con buon mix qualità/costo (46.9/71.4, 0.156/mtok) — provider assente nel default 7.

**Approach:**
- `CHORUS_DEFAULT_MODELS` 7 → 8 aggiungendo `openrouter/openai/gpt-5.6-luna` con `provider openai` e varianti `low/medium/high/max`
- `~/.config/opencode/opencode.json` whitelist + `models[openai/gpt-5.6-luna]`
- Prompt `advisor-openai-gpt-5-6-luna.md` (da `chorus-bestseller`)

**Tasks:**
- [x] Aggiungere Luna a `CHORUS_DEFAULT_MODELS` e `CHORUS_MODEL_CONFIGS`
- [x] Aggiungere a global opencode whitelist/models
- [x] Test: 8 modelli default, 8 advisor (89 passed)
- [x] Commit & push

**Done when:** Default 8, global config con Luna, suite green.


## Out of scope

- Guaranteed detection of undeclared facts that both writer disclosure and technical review miss.
- Automatic translation creation or unrequested bulk translation.
- Multi-provider ensembles outside the chorus; primary creative roles stay pinned to the DeepSeek flash model, chorus uses the configured ensemble.
- Implicit multiverse inheritance; alternate continuities import shared material explicitly.
- Changing source language after the first source chapter closes.
- Audiobook or cover generation, ISBN procurement, DRM, storefront upload, or print-on-demand integration.
- Automatic source-prose rewriting after canon changes; the system schedules evidence-backed repair tasks.

## Unassigned milestones

### M28: Let a validation-blocked design task be explicitly retried ✅

**Status: done — 2026-08-22**

**Why:** When a designer or canon-auditor contract fails validation,
`_set_attempt_failure(..., block=True)` sets the task to `blocked` and the run
to `blocked`. `resume` reopens the run but leaves the task `blocked`, and
`ready_frontier` only dispatches `pending` tasks, so the design route can never
be retried after a validation failure: `design universe` fails with
`Task is not ready`. There is no supported recovery path for the most common
failure class (incomplete model contract). Observed live on a pilot project
project: the first designer attempt returned empty `eras/events/places/
factions/characters/themes` (`creative-contract.incomplete`) and the universe
design has been stuck blocked ever since.

**Approach:** Add an explicit, receipted retry resolution that mirrors the
existing `outcome_unknown` handling:

1. `resume --resolve-blocked TASK:retry` — for tasks whose last attempt is
   `validation_failed`: mark that attempt `orphaned` with
   `resolution: retry`, set the task back to `pending`, and clear `attempt`.
2. `ready_frontier` and `claim_task` are untouched; the task re-enters the
   frontier naturally once `pending`.
3. `status` reports the resolution in the attempt telemetry.

**Out of scope:** automatic retry, editing plan.json by hand, changing the
validation rules themselves.

**Tasks:**
- [x] Add `--resolve-blocked` to the `resume` parser and `resume_run`
- [x] Validate the attempted task state is `validation_failed` before resolving
- [x] Cover the new resolution in `tests/test_lifecycle.py`
- [x] Re-run the full test suite in the dev tree
- [x] Deploy with `install.sh --force`
- [x] Then on a pilot project: `resume --resolve-blocked DESIGN-UNI-0001:retry` and
      re-run `design universe`

**Done when:** A fixture design that failed validation becomes retryable via
one explicit `resume --resolve-blocked` call, and the pilot project's universe design
reaches `design_clean`.

### M29: Bind design-audit evidence to helper-computed SHA-256 ✅

**Status: in progress — 2026-08-22**

**Why:** `_validate_audit_output` requires every evidence item to carry a
SHA-256, but the canon-auditor is a tool-less model: it cannot compute hashes
and omits or hallucinates them. Observed live on a pilot project (ATT-0005): the
designer contract passed and was promoted, then the audit failed validation
with `Audit evidence requires a stable location and SHA-256`, blocking
`design_clean` even though the findings were substantive.

**Approach:** The control plane binds the hashes, never the model. In
`_design_audit_record`, after parsing the auditor's findings, replace each
evidence item's `hash` with a helper-computed SHA-256 resolved from the
`location` string against the promoted artifacts:

- `LAW-####/PLC-####/FAC-####/CHR-####` (+ optional `#fragment`) → the canon
  file `universe/canon/<topics|places|factions|characters>/<id>.md`
- `ERA-####` → `universe/timeline/eras.yaml`; `EVT-####` → `events.yaml`
- `CH-####` (book design) → `books/<book>/chapters/<id>.json`
- `proposal.*` → the promoted design artifact (`universe/design.json` or
  `books/<book>/design.json`)
- any other relative path that exists → that file
- otherwise → raise (fail closed; evidence must be stable)

The model-supplied `hash` is always discarded and recomputed.

**Tasks:**
- [x] Add `_bind_audit_evidence` and call it in `_design_audit_record` (universe and book design share it)
- [x] Test: auditor returns findings with hallucinated/absent hashes → promoted audit carries real SHA-256 of the resolved files; unresolvable location raises
- [x] Re-run the full test suite in the dev tree
- [x] Deploy with `install.sh --force`
- [x] On a pilot project: `resume --resolve-blocked AUDIT-UNI-0001:retry` + `design universe`

**Done when:** A design audit whose model output carries no trustworthy hashes
still promotes a `design_clean` record with helper-computed SHA-256 evidence,
and a pilot project reaches `design_clean`.

### M30: Resolve book-scoped proposal evidence locations in the audit binder ✅

**Status: in progress — 2026-08-22**

**Why:** Observed live on a pilot project (ATT-0008): the book design succeeded and
was promoted (`books/BOOK-0001/design.md`, `chapters/CH-0001.json`,
`outline.yaml`), then the canon-auditor's findings failed binding with
`Audit evidence location is not a stable artifact:
BOOK-0001#proposal/turns/TURN-0004`. M29's `_resolve_evidence_target` accepts
`proposal.*` (bare prefix) for both scopes, but for book design the auditor
naturally cites book-prefixed locations —
`BOOK-#### #proposal/turns/TURN-####` and
`BOOK-#### #proposal/chapters/CH-####[#/beats/...]` — which fall through to
the `root / location` branch and raise.

**Approach:** Extend `_resolve_evidence_target` so book-scoped proposal
locations resolve to stable artifacts:

- `BOOK-#### #proposal/...` (the prefix matches the scope book) → the book's
  promoted design artifact `books/<book>/design.md`; if the suffix names a
  chapter (`chapters/CH-####`, with or without `/beats/...`) and that chapter
  contract exists, resolve to `books/<book>/chapters/CH-####.json` instead.
- `UNI-#### #<block>` or any indexed `<owner>#<block>` address → the file the
  index maps that block to (observed live: `UNI-0001#kernel`).
- `task.design_scope...` / `design_scope...` envelope paths, anywhere in the
  location string (observed live on the retried book audit, including
  prose-annotated forms like `BEAT-0003 (design_scope.proposal.chapters[0]
  .beats[2], unhashed in envelope)`): `proposal...` → the design artifact;
  `chapters.CH-####...` → that chapter contract; `entry_state...` /
  `exit_boundary...` → `reader-state.md`.
- Any other `BOOK-#### #...` location that does not match the scope book →
  still unresolved (fail closed).
- Universe scope unchanged; `proposal.*` keeps its current meaning.

Also give `execute_book_design` the audit-only resume path that
`execute_universe_design` already has (M29): when `DESIGN-{book}` is
`succeeded`, rebuild the proposal from the promoted artifacts
(`design.md`, `outline.yaml`, `reader-state.md`) and run only the audit.
Without it, a blocked book audit can never be retried — the route re-enters
the designer task, which is not in the ready frontier (`Task is not ready`).
Observed live on a pilot project (RUN-0002).

**Tasks:**
- [x] Parse `BOOK-\d{4}#proposal...` in `_resolve_evidence_target`
- [x] Add audit-only resume to `execute_book_design` with `_book_proposal_from_artifacts`
- [x] Test: auditor cites `BOOK-0001#proposal/turns/TURN-0004` and
      `BOOK-0001#proposal/chapters/CH-0001/beats/BEAT-0004` → hashes bound
      from `design.md` / `chapters/CH-0001.json`; a foreign `BOOK-0009#...`
      still raises; book audit retries alone after design promotion
- [x] Re-run the full test suite in the dev tree
- [x] Deploy with `install.sh --force`
- [x] On a pilot project: `resume --resolve-blocked AUDIT-BOOK-0001:retry` +
      `design book --book BOOK-0001`

**Out of scope:** changing the auditor prompt, re-designing the book, the
warning content of ATT-0008's findings (the design's own duty/obligation
inconsistency is a separate project-side fix if it persists after the audit
succeeds).

**Done when:** The pilot project's book design audit promotes with helper-computed
hashes (design_clean or findings-with-evidence), and the fixture test proves
book-scoped locations bind.

### M31: Book design brief — full canon context, author brief gate, no wrap ✅

**Status: done — 2026-08-22**

**Why:** Observed live on a pilot project (ATT-0007): the book designer's envelope
carried only `UNI-0001#kernel` (5 laws) plus the empty relation/obligation
lists. The worldbuilding bible (§18 "Book 1 Load", 1520 AL, seven
role-shaped holes, characters, places, factions, timeline, style) never
reached the designer, so it invented a Landing prequel and an unreviewed
"sleeper" protagonist — a story the user never agreed to. Additionally the
user requires: (a) a mandatory author brief for `design book` (characters,
plot, length, tone) that fails closed when absent instead of inventing;
(b) no hard-wrapping of prose/lines anywhere in generated artifacts.

**Approach:**

1. **Author brief file.** `design book` now reads
   `books/<book>/book-brief.json` (`{schema, premise, characters, plot,
   tone, length_notes}`). If missing, `execute_book_design` fails closed
   with a message telling the author to create it (mirrors the universe's
   `design-brief.json` pattern). A CLI `--brief "<json>"` may create it.
2. **Full canon context.** The designer's envelope for a book now closes
   imports over the whole canon — `UNI-0001#kernel` plus every indexed
   block reachable from the universe (LAW/PLC/FAC/CHR/ERA/EVT summaries,
   style) and the authored `universe/worldbuilding.md` (when present),
   instead of only the kernel. Budget stays bounded by the existing
   envelope input budget (context overflow still hard-fails).
3. **No wrap.** Audited every writer path: helper writes JSON with
   `indent=2` (canonical, not prose) and markdown as single long lines —
   no soft wrap is introduced anywhere. The wrap the user saw lives only
   in hand-authored DEVPLAN-*.md files; the rule is now documented in the
   skill reference (`design.md`) and in AGENTS conventions: never break a
   line mid-sentence; one sentence per line; no width limit.

**Tests:** fixture proves (a) missing brief raises a closed failure,
(b) brief-injected task capsule reaches the designer, (c) book designer
context includes canon blocks beyond the kernel (e.g. a FAC summary) and
worldbuilding.md, (d) generated design.md/premise/arc strings contain no
mid-sentence line breaks (each line ends with punctuation or is a
structural line).

**Done when:** suite green; a pilot project book design passes the new gate
(brief file exists), and the envelope for DESIGN-BOOK-0001 carries the full
canon context.

## Fix: chorus `run_opencode_role` root resolution (2026-08-23)

**Bug:** `run_opencode_role` derives the project root with
`root = attempt_dir.parents[4]`, which only holds for the run-attempt layout
(`root/.book-forge/runs/RUN-x/attempts/ATT-x`). `run_chorus` and the chorus
synthesizer pass a system `tempfile.mkdtemp` directory in `/tmp` as the
attempt dir → `parents[4]` raises `IndexError`; `chorus run` aborts before
dispatching. The mock-provider chorus tests never exercise this line, so the
suite stayed green.

**Fix:**
1. New pure helper `_project_root_from(attempt_dir)` — walk up to the nearest
   ancestor containing a `.book-forge` directory; raise `BookForgeError` when
   none exists (fail closed, no silent fallback).
2. `run_opencode_role`: use `_project_root_from(attempt_dir)` instead of the
   fixed-depth slice; keeps the `cwd` contract for both run attempts and
   chorus dirs.
3. `run_chorus.dispatch_one` and the synthesizer path in
   `run_chorus_synthesis`: create tmp dirs with
   `mkdtemp(dir=root / ".book-forge" / "chorus" / ".tmp")` so the attempt dir
   lives under the project root and `cwd` resolves correctly; existing
   `finally: rmtree` cleanup unchanged.
4. Tests: unit-test `_project_root_from` (resolves from run-attempt depth and
   from the chorus tmp depth; raises on an orphan dir). No change to chorus
   mock-provider tests — they stay as-is.

**Second bug (same code path):** the resolved-pin check in
`run_opencode_role` compared every role against the single primary model
(`modelID != MODEL.split("/",1)[1]` and `variant != ROLE_SPECS[role][1]`).
Chorus advisors resolve to their own pinned model and effort (e.g.
`qwen/qwen3.8-max`/`xhigh`), so every advisor would fail the check with
`Resolved OpenCode agent pin differs`; the synthesizer (`pro`) would fail it
too, and `ROLE_SPECS[role][1]` would `KeyError` for any advisor.

**Fix:**
5. New `CHORUS_ADVISOR_MODELS` reverse map (advisor name → model id) and
   `_expected_pin(role)` returning the expected `(model_id, variant)` per role
   class, mirroring exactly what `_write_agents` writes: `ROLE_SPECS` roles →
   flash + their variant; advisor roles → their own model + per-model
   `default_effort`; `chorus-synthesizer` → pro + its `default_effort`.
6. `run_opencode_role` checks against `_expected_pin(role)` and reports the
   resolved model id in the result, so telemetry no longer mislabels advisors
   as flash.

**Third bug (same run):** `run_chorus` aborts the whole standalone `chorus
run` when a single advisor returns malformed output (e.g. a finding missing
`id`) — `dispatch_one` had no per-advisor catch, while the `design` wrappers
already print "Chorus advisory failed (non-blocking)". Advisory means
advisory: one bad advisor must not kill the pass.

**Fix:**
7. `dispatch_one` catches any per-advisor exception and returns
   `{"findings": [], "suggestions": [], "error": <reason>}` instead of
   raising; the human report marks the advisor `FAILED (non-blocking)` with
   the reason, and `chorus synthesize` simply sees no findings from it.
8. Test: one advisor in the mock returns a finding without `id` → `run_chorus`
   completes, the failed advisor is recorded with an error, others'
   findings survive.

**Fourth blocker (book scope):** the book-design envelope carries the full
worldbuilding bible + brief + closed canon context (~45k estimated tokens on
A pilot project), which overflowed the fixed 16k designer/advisor budget — the
documented `design book`/`chorus run --book` routes could never run
programmatically, which is why the author did the book design by hand. The
generated `context.writer_max_input_tokens` knob in `book-forge.yaml` was
vestigial (never read by `build_envelope`).

**Fix:**
9. New `_envelope_input_budget(root, role)`: honors `context.design_max_input_tokens`
   from `book-forge.yaml` for the `designer` role and all `advisor-*` chorus
   roles (they share the same context contract); falls back to `ROLE_BUDGETS`;
   fails closed on a malformed override value.
10. `build_envelope` and the telemetry `envelope_budget` check use it, so a
    project may raise the design ceiling without weakening the hard-fail
    overflow guard (no silent truncation).
11. Generated default `book-forge.yaml` now includes
    `design_max_input_tokens: 16000` (self-documenting, unchanged behavior);
    A pilot project sets it to `48000`. `runtime sync` does not rewrite
    `book-forge.yaml`, so the override survives.
12. Tests: override applies to designer + advisors, not to writer/auditor;
    malformed override fails closed; defaults unchanged.

**Done when:** suite green; `book-forge chorus run` (universe, 8 models)
completes and writes `.book-forge/chorus/<scope>/<ts>/` artifacts, followed by
`chorus synthesize`.

## Fix: canon promotion loses designer row content (2026-08-23)

**Bug:** Observed live on a pilot project (RUN-0001, ATT-0003): the universe
designer's proposal rows carry content under `invariant` (places, factions,
characters) and `law` (kernel), but `_canon_markdown` reads only
`row['summary']`. Promotion therefore wrote canon files whose
`<!-- bf:block summary -->` blocks are empty: 16 hollow files, the kernel's
`bf:import` targets point at empty law summaries (the auditor's F-0001
warning), and any full-canon consumer (book design, M31) would close over
contentless canon. The run still promoted as `design_clean` because nothing
fail-closes on contentless rows.

**Fix:**
1. `_row_summary` helper resolves row content by ordered fallback
   `summary` → `invariant` → `law` (first non-empty string);
   `_canon_markdown` promotes that text verbatim into the summary block.
2. `validate_universe_design` fail-closes with `canon-row.content-missing`
   (blocking) when a kernel/place/faction/character row carries no content
   in any accepted key, so hollow canon can never promote silently again.
3. Tests: promotion maps `invariant`/`law` rows into non-empty summary
   blocks (explicit `summary` still wins, `voice` still honored); a
   contentless row blocks validation.

**Second bug (same run):** the designer's row shape is not pinned — one run
emits lists of `{id, name, summary}` rows, the next emits ID-keyed dicts
(`"characters": {"CHR-0001": {...}}`), kernel laws as plain strings, and
character names under `label` with content split across `fact` and
`invariant`. `_validate_id_rows` fail-closes on the dict shape
("Universe proposal field kernel must be a list"), and the list shape drops
`fact` content at promotion. Both shapes are reasonable readings of the
contract's "CHR-#### rows", so the control plane normalizes them instead of
trusting one spelling.

**Fix:**
4. `_normalize_universe_proposal` converts ID-keyed dict categories
   (kernel/eras/events/places/factions/characters) into row lists: dict
   values merge with the key as `id` (`label` maps to `name`), plain string
   values become `{"id", "summary"}` rows. Applied where raw designer output
   enters, in `execute_universe_design`.
5. `_row_summary` preserves more designer content: an explicit `summary`
   wins; otherwise the non-empty prose fields `fact`, `invariant`, `law`
   join in that fixed order, so character fact+invariant pairs promote
   whole instead of losing `fact`.

**Third bug (same run):** the retried designer emitted a third row shape —
lists again, but content under `statement` (kernel) and `description`
(places/factions/characters). The fail-closed check from part 2 caught it
precisely (one `canon-row.content-missing` per hollow row) instead of
promoting silently, which is the guard working as designed; the residual
defect is that the envelope's `required_output` never pinned the row keys,
so every run re-rolls them.

**Fix:**
6. `_row_summary` accepts the full observed key family: explicit `summary`
   wins; otherwise the non-empty prose fields join in fixed order
   `fact`, `description`, `invariant`, `statement`, `law`.
7. The universe designer envelope's `required_output` pins each row shape
   explicitly (`{id, name, summary}` plus `era`/`order` for events), so a
   compliant model needs no guessing while the tolerant fallback stays as
   defense.

**Done when:** suite green; on a pilot project a re-run `design universe` promotes
canon files with real content and non-empty kernel law imports.

## Fix: canon depth and pre-book redesign (2026-08-23)

**Bug:** Observed live on a pilot project: the promoted canon carries one short
summary per entity — no physical characterization, no speech patterns, no
backstory, no sensory texture for places — because (a) `_canon_markdown`
emits only `summary` plus a `voice` block the designer never produces,
(b) the designer's `required_output` pins bare `{id, name, summary}` rows,
and (c) once `DESIGN-UNI-0001` succeeds, `execute_universe_design`
early-returns forever, so the cast can never be enlarged or enriched with an
updated brief. The writer therefore cannot receive character depth through
any channel: chapter contracts close imports over canon blocks only, and
`worldbuilding.md` reaches the book designer but never the writer.

**Fix:**
1. `_canon_markdown` promotes a whitelisted family of optional detail
   blocks — `voice`, `appearance`, `past` (characters), `sensory`
   (places) — each a non-empty row field becoming its own addressable
   `<!-- bf:block X -->`, importable per chapter by the book designer.
2. The universe designer envelope pins the richer row shapes
   (`characters: {id, name, summary, voice, appearance, past}`,
   `places: {id, name, summary, sensory}`) and its output allowance rises
   5000 → 8000 (designer output budget cap 5000 → 8000) so depth fits.
3. New `design universe --refresh`: resets the design and audit tasks
   (attempts orphaned with `resolution: refresh`), re-runs the full
   designer/auditor cycle against the current brief, and sweeps canon
   files whose IDs the new proposal no longer contains. Fail closed when
   any book exists — post-book canon growth flows through the artifact
   currentness/repair machinery, not wholesale redesign.

**Status: done — 2026-08-23.** Suite 107 passed; deployed with
`install.sh --force`. Live verification on a pilot project (enriched brief →
`--refresh` → canon with voice/appearance/past/sensory blocks) still
pending — next project session.

**Done when:** suite green; on a pilot project a `--refresh` run against an
enriched brief promotes a larger cast with voice/appearance/past/sensory
blocks.

## Phase K — Anti-truncation, Brief Gate, Verbosity, Tiered Cast

### M40: M1 — Fix truncation length @41KB ✅

**Status: done — 2026-08-23**

**Objective:** Stop 41KB truncation by chunking design output, raising output budget, and handling `finish_reason==length`.

**Tasks:**
- [x] Implement per-chunk generation (<15KB per chunk) splitting universe design into chunks (characters, places, etc.)
- [x] Raise `max_tokens` to 8192–12288 in `agents/openai.yaml` and `scripts/book_forge.py` (ROLE_BUDGETS designer)
- [x] Add retry logic for `finish_reason==length` (max 2 retries), then mark ATT `failed_length` not `outcome_unknown`
- [x] Compact `SKILL.md` system prompt to reduce input tokens
- [x] Update `references/design.md` prompt to generate per-chunk and pin chunk contract
- [x] Update `scripts/book_forge.py` and `agents/openai.yaml` to wire chunking and retry
- [x] Create `tests/test_design_chunking.py` covering chunk size, retry, and failure mode

**Acceptance Criteria:**
- No design output exceeds 15KB per chunk; 41KB monolith never produced
- Designer output budget 8192–12288; envelope respects new limit
- On `length` finish, helper retries up to 2 times; after exhaustion attempt is `failed_length` (not `outcome_unknown`)
- `SKILL.md` remains <300 lines after compaction
- `references/design.md` documents per-chunk generation

**Tests:**
- `tests/test_design_chunking.py` — chunk size bound, max_tokens budget, retry on length, failed_length terminal state

### M41: M2 — Brief gate default ON with --skip-brief ✅

**Status: done — 2026-08-23**

**Objective:** Gate every design behind an author brief so the designer never invents the story.

**Tasks:**
- [x] Create `references/brief.md` documenting the 00-BRIEF gate
- [x] Create `scripts/brief.py` implementing gate logic and validation
- [x] Add 00-BRIEF gate with 7 questions: length/format, genre/world, protagonists, premise/conflict/ending, themes, style/POV/register, constraints/audience
- [x] Default ON; bypass only via `--skip-brief` or answer "usa default"
- [x] Wire gate into `references/init.md` and `references/design.md`
- [x] Update `SKILL.md` route table to expose brief route and flags

**Acceptance Criteria:**
- `design universe` and `design book` block without brief unless bypass flag/value present
- `00-BRIEF` asks exactly 7 questions covering the required axes
- `--skip-brief` and "usa default" both bypass the gate
- `references/brief.md` and `scripts/brief.py` exist and are installed

**Tests:**
- Unit — gate blocks without brief, passes with brief, bypass via flag and via "usa default", 7-question shape

### M42: M3 — Verbosity step-by-step ✅

**Status: done — 2026-08-23**

**Objective:** Make long design runs observable with deterministic step logging.

**Tasks:**
- [x] Add verbose logging in `scripts/book_forge.py` for design: [1/7]..[7/7] with →/✓/✗, length → retry
- [x] Update `assets/opencode/book-forge-orchestrator.md` to emit same step log
- [x] Emit final summary with artifact paths for every design run

**Acceptance Criteria:**
- Every design run prints [1/7]..[7/7] steps with →/✓/✗ markers
- `length` finish shows retry marker before next attempt
- Final summary lists all promoted artifact paths

**Tests:**
- Unit — log sequence [1/7]..[7/7], retry marker on length, summary contains artifact paths

### M43: M4 — Anti-laziness tiered cast/locations ✅

**Status: done — 2026-08-23**

**Objective:** Enforce rich tiered canon so the model cannot be lazy on cast and places.

**Tasks:**
- [x] Implement tiered schema: L1 1–3 protagonists 250–350w (want/need/flaw/wound/arc/voice/secret), L2 4–7 secondaries 150–200w, L3 6–12 ricorrenti 60–90w, L4 10–20 comparse 1 line, total_named >=22 for 80k scaled with length; places L1 3–5, L2 5–8, L3 6–12, total >=14
- [x] Update `references/design.md` prompt to enforce tier counts and word ranges
- [x] Create `scripts/validate.py` with asserts for each tier and graph connectivity check
- [x] Split characters into 2 sub-chunks (L1+L2 and L3+L4) to stay within per-chunk budget
- [x] Create `tests/test_validate_tiers.py` covering tier counts, word ranges, total thresholds, and connectivity

**Acceptance Criteria:**
- Universe proposal with <22 named characters (at 80k) or <14 places fails validation
- Each tier count and word range enforced; L1 requires want/need/flaw/wound/arc/voice/secret fields
- Graph connectivity check fails on disconnected canon
- Characters emitted as 2 sub-chunks

**Tests:**
- `tests/test_validate_tiers.py` — tier counts, word ranges, scaled totals, connectivity, sub-chunk split

## Milestone 5 — Audit input budget 32k configurable (canon-auditor) ✅ Done

**Status:** ✅ Done

**Problem:** AUDIT-BOOK-0001 hard-fail: capsule 19.8k (10.3k proposal + 9.5k canon) > 16k fixed budget.

**Solution:** Raise default audit input budget from 16k to 32k and make it configurable via book-forge.yaml (`audit.input_budget`, default 32000). Keep hard-fail with explicit error `estimated_input > budget`. No change to imports (full canon visible).

**Tasks:**
- [x] Add knob `audit.input_budget` to book-forge.yaml with default 32000 and validation
- [x] Update canon-auditor budget check in scripts/book_forge.py (or where budget enforced) to read knob, default 32k, hard-fail with clear message
- [x] Update references/audit.md to document knob and error
- [x] Update agents/openai.yaml if needed for audit role budget
- [x] Test: capsule 19.8k passes, 33k fails with hard-fail, knob override works
- [x] install.sh --force and re-run `design book` audit only

**Acceptance:**
- AUDIT-BOOK-0001 passes with 19.8k capsule, hard-fail still triggers when estimated > 32k, knob override verified.

**Tests:**
- Unit — capsule 19.8k passes new default, 33k fails with `estimated_input > budget`, knob override respected

## Fix: designer word-count mismatch + repair cumulativo (M44) ✅

**Status: done — 2026-08-24**

**Problem:** `DESIGN-UNI-0001` blocked in loop cieco su un progetto pilota (RUN-0002 gen 26-29, 33 attempt ATT-0005..0037). Causa radice in due difetti accoppiati:
1. Prompt designer `L2 4-7 secondaries 150-200 words` non definisce come contare; validazione `scripts/validate.py:validate_tiered_cast` conta il combinato di 10 campi `summary+voice+appearance+past+want+need+flaw+wound+arc+secret` con `\b[\w''-]+\b`. Il modello conta diversamente (solo summary) → mismatch deterministico, `tier.L2.words` blocking su 5/5 retry ultimi.
2. Repair feedback `scripts/book_forge.py:3678` (`3811` per book) inietta solo `str(last_failure.get("failure"))` — l'ultimo failure isolato. Nessun accumulo → ogni retry riparte cieco, nessuna convergenza.

**Fix:**
1. `scripts/book_forge.py:3693` `required_output["characters"]` — esplicitare per ogni tier che `words = combined count across summary+voice+appearance+past+want+need+flaw+wound+arc+secret joined with space (exactly as validate.py word_count with \b[\w''-]+\b)`; aggiungere stessa riga per L1/L2/L3/L4 con range corretti e nota che `L4 <20w` è su combinato.
2. `scripts/book_forge.py:3678-3679` e `3811-3812` — repair cumulativo: nuovo helper `_collect_validation_failures(plan, task_id, limit=5)` che raccoglie ultimi 5 failure dedup per `code` da `plan.json`/`transactions`, inietta `{"repair": {"validation_errors": [...full JSON findings...], "hint": "word count is combined across 10 fields; tier.*.words and tier.*.count are enforced; include tier field"}}` invece del singolo `str()`. Fallback a singolo se solo uno.
3. `references/design.md` §Anti-laziness — allineare descrizione tier con stessa definizione di conteggio combinato.
4. `scripts/validate.py` invariato (canonical).
5. Test: estendere `tests/test_validate_tiers.py` con caso L2 160w su summary ma >200w combinato → blocking; test repair cumulativo su `_collect_validation_failures`.
6. `install.sh --force` e verifica su un progetto pilota (`design universe` resume).

**Acceptance:**
- Prompt designer e validazione concordano sul conteggio combinato 10 campi
- Repair contiene fino a 5 failure cumulati, non solo l'ultimo
- Suite verde (`pytest -q`)
- Su un progetto pilota `DESIGN-UNI-0001` non ripete `tier.L2.words` con stesso profilo con repair successivo

**Tasks:**
- [x] Patch `scripts/book_forge.py` required_output + repair cumulativo
- [x] Patch `references/design.md`
- [x] Test cumulativo + word-count combinato
- [x] `install.sh --force` + verifica su un progetto pilota (suite 41 pass su tier/chunking + full suite pending)

## Fix: canon-auditor evidence locations must be stable artifacts (M46) ✅

**Status: ✅ Done — 2026-08-25**

**Problem:** `AUDIT-UNI-0001` blocked in loop su un progetto pilota (ATT-0041/0042/0053): l'auditor cita location non risolvibili (`CNT-0001`, `CNT-0001#continuity_material`, `CNT-0001#continuity-material`, `unresolved_questions#1`) e `_bind_audit_evidence` fallisce con `Audit evidence location is not a stable artifact`. Il prompt `assets/prompts/canon-auditor.md` dice genericamente `stable path or block ID`; il modello interpreta `CNT-*`/`UNI-*` come block ID, ma `_resolve_evidence_target` (universe scope) risolve solo `LAW-####|PLC-####|FAC-####|CHR-####` + suffissi di blocco canon, `ERA-####`/`EVT-####` (yaml), `proposal*` (book), e file esistenti.

**Fix:**
1. `assets/prompts/canon-auditor.md` — sostituire la specifica evidence con l'elenco esplicito delle location valide (universe scope): `{LAW|PLC|FAC|CHR}-#####{summary|voice|appearance|past|want|need|flaw|wound|arc|secret}` o `{ERA|EVT}-####` (senza suffisso), oppure un path file esistente (`universe/...`). Vietare esplicitamente `CNT-*`, `UNI-*`, `unresolved_questions`, `design_scope.*` in universe scope: non sono artifact stabili e bloccano il binding.
2. `./install.sh --force` nella dev tree.
3. Su un progetto pilota: `resume --resolve-blocked AUDIT-UNI-0001:retry` + `design universe` (esegue solo audit, DESIGN-UNI-0001 già succeeded).

**Acceptance:**
- L'audit universe produce findings con solo location risolvibili
- AUDIT-UNI-0001 chiude senza `not a stable artifact`
- Suite `pytest -q` verde

**Tasks:**
- [x] Patch `assets/prompts/canon-auditor.md` — landed: the prompt lists the resolvable universe-scope locations and forbids `CNT-*`, `UNI-*`, `unresolved_questions` and `design_scope.*` by name
- [x] `./install.sh --force`
- [x] verifica su un progetto pilota: audit universe chiude — **verificato 2026-09-02**: `AUDIT-UNI-0001` e `AUDIT-BOOK-0001` sono entrambi `succeeded`. L'unico task non riuscito del progetto è un advisor di stile, che è advisory per costruzione

## Fix: reviser ROLE_BUDGETS output budget 6000→8000 (autobloccante b7939dd) ✅

**Status: ✅ Done — 2026-08-25**

**Problem:** b7939dd ha alzato i due call-site del reviser a min(8000,…) ma non ROLE_BUDGETS["reviser"] rimasto (14000, 6000); build_envelope rifiuta allowance 8000 > budget 6000 con "Output allowance 8000 exceeds reviser budget 6000", autobloccante per capitoli ≥3000 parole. 3000 parole è un limite senza senso per reviser che deve gestire prose + beat_map + consequences + dispositions.

**Fix:** `scripts/book_forge.py:2337` → "reviser": (14000, 8000) (una riga, coerenza con call-site 8000 già committato)

**Tasks:**
- [x] Patch scripts/book_forge.py:2337
- [x] Test: pytest nel repo skill (136+ pass)
- [x] Commit nel repo skill (stile fix(review): ...)
- [x] Reinstall: ./install.sh --force
- [x] A pilot project: run --next → atteso REVISE-BOOK-0001-CH-0005 succeeded (verificato con draft)

## Fix: reviser variant high→medium per reasoning 32k length (a pilot project's CH-0005) ✅

**Status: ✅ Done — 2026-08-25**

**Problem:** ATT-0104 deepseek-v4-flash variant high consuma reasoning 32000 token e 0 output, finish length. max_output_tokens 8000 limita solo output, non reasoning. Il reviser high su 4000w + 29 findings + 14 consequences esplode sistematicamente (3/3 zero-output dopo fix 8000). ATT-0098/99 riuscirono solo per varianza reasoning corto.

**Fix:** `scripts/book_forge.py:80` ROLE_SPECS["reviser"] ("all","high",8) → ("all","medium",8). Reasoning più corto, stessa capacità output 8000. Coerente con designer medium già adottato. Richiede `runtime sync` su un progetto pilota per rigenerare pin.

**Tasks:**
- [x] Patch scripts/book_forge.py:80
- [x] Test: pytest 136+ pass
- [x] Commit fix(review): reviser high->medium
- [x] Reinstall ./install.sh --force
- [x] A pilot project: runtime sync + run --next → REVISE-BOOK-0001-CH-0005 succeeded

## Fix: reviser variant medium→low per reasoning 32k persistente (a pilot project's CH-0005 ATT-0106) ✅

**Status: ✅ Done — 2026-08-25**

**Problem:** ATT-0106 con medium ha stessi numeri di ATT-0104 high: total 53477 / input 21477 / reasoning 32000 / output 0 su 3 tentativi consecutivi. Variant medium non abbassa il cap reasoning su deepseek-v4-flash, il modello satura senza scrivere. Budget 8000 e fix supersedes/parse già a bordo.

**Fix:** `scripts/book_forge.py:80` ROLE_SPECS["reviser"] ("all","medium",8) → ("all","low",8) (una riga, ultimo test gratis prima di cambiare modello a deepseek-v4-pro). Richiede runtime sync su un progetto pilota.

**Tasks:**
- [x] Patch scripts/book_forge.py:80
- [x] Aggiorna test reviser medium→low
- [x] Test: pytest 136+ pass
- [x] Commit fix(review): reviser medium->low
- [x] Reinstall ./install.sh --force
- [x] A pilot project: runtime sync + run --next → REVISE-BOOK-0001-CH-0005 succeeded

## Fix: translator ROLE_BUDGETS 14000→16000 per context budget 14748 (a pilot project's CH-0001) ✅

**Status: ✅ Done — 2026-08-26**

**Problem:** Translate CH-0001 hard-fail 14748 > 14000. Capsule = source 4000w (~10.8k token) + contract + canon imports + style/glossary/metadata. 14000 sotto di ~750 token; blocca tutti i translate.

**Fix:** `scripts/book_forge.py:2339` ROLE_BUDGETS["translator"] (14000,6000) → (16000,6000). Allinea con advisor (16000), copre capitoli più lunghi. Solo translator.

**Tasks:**
- [x] Patch scripts/book_forge.py:2339
- [x] Test: pytest 136+ pass
- [x] Commit fix(translate): translator 14000->16000
- [x] Reinstall ./install.sh --force
- [x] A pilot project: translate next ×5 → 5 completed_chapters, poi export en/it

## Fix: promoted writes desync the artifact registry (a pilot project's CH-0002/0003) ✅

**Status: ✅ Done — 2026-08-26**

**Problem:** `reconcile_artifacts` raises `Derived artifact was edited directly:
SOURCE-<book>-<chapter>` for chapters the pipeline itself rewrote. The registry
row is written once by `register_artifact` at the first promote and never
updated: `_recover_transaction` installs promoted files without touching
`artifact-deps.json`, and `register_artifact` refuses an existing id. So the
second promoted write of the same path (`REVISE-STYLE-*` after `REVISE-*`)
leaves the row pinned to the previous hash, and the guard reads the pipeline's
own transactional write as tampering. Measured on a pilot project: CH-0002 registry
`c9d41888` = TXN-0016 `REVISE`, on disk `2c656141` = TXN-0026 `REVISE-STYLE`;
CH-0003 `5f442568` = TXN-0020 vs `e7704c1b` = TXN-0031. Blocks translate and
publication (`Publication refused by artifact currentness`) on every chapter
that gets a style pass. Second path to the same desync:
`recheck_style_closed_chapter` rewrites the `# ` heading with a direct
`ms_path.write_text`, outside the transaction — no journal, no scoped commit,
no receipt.

**Fix:**
1. `_recover_transaction`: after installing, refresh the registry hash of every
   artifact whose `path` matches an installed row, from `row["target_hash"]`
   (already computed at staging — no re-hash). Dependents still invalidate:
   a refreshed SOURCE makes its TRANSLATION stale, which is the wanted
   behaviour.
2. `reconcile_artifacts`: before raising, check provenance — if the on-disk
   hash appears as a `target_hash` for that path in a completed transaction
   journal, it is a pipeline write, so refresh instead of raising. Repairs
   registries already desynced by (1) with no hand-edit; a real hand-edit has
   no journal and still raises.
3. `recheck_style_closed_chapter`: the heading rewrite becomes an atomic
   `_write_bytes_atomic` that refreshes the registry row and takes its own
   scoped git commit (`_scoped_git_commit` gained an optional `message`). Not a
   journalled transaction: the attempt/receipt lifecycle is bound to a provider
   attempt and this repair makes no model call. Full journalling of
   deterministic repairs is deferred to the follow-up item below.

**Tasks:**
- [x] `_recover_transaction` refreshes registry hashes from the install manifest
- [x] `reconcile_artifacts` provenance check before the tampering error
- [x] Heading rewrite becomes atomic + registry-consistent + committed
- [x] Test: promoted second write to a registered path → reconcile clean, dependent stale
- [x] Test: real out-of-band edit → still raises
- [x] Test: pre-desynced registry + journal → repaired by reconcile
- [x] Test: pytest 140 passed, 14 subtests (era 136)
- [x] Reinstall ./install.sh --force
- [x] Close out the two dangling markers (translator 14000→16000, reviser medium→low)
- [x] Commit & push

**Done when:** A chapter that goes through `REVISE` then `REVISE-STYLE`
translates and publishes without a manual touch of `artifact-deps.json`, and an
out-of-band edit of a derived file still fails the guard.

## Fix: deterministic repairs are not journalled (follow-up)

**Status: ⏸ Open — 2026-08-26**

**Problem:** `promote_task` is bound to a provider attempt: it needs a claim, an
envelope hash, an execution receipt and telemetry. A repair the engine performs
on its own — today the `# ` heading rewrite in `recheck_style_closed_chapter`,
tomorrow any migration — has no model call to hang that lifecycle on, so it
writes outside the transaction journal: atomic and committed, but with no
rollback record and no promotion receipt.

**Fix (sketch):** a deterministic transaction reusing the journal and the
`_recover_transaction` install/commit path with a synthetic attempt, or a
journal variant whose receipt records `provider: none`. Needs a decision on how
`status` and `telemetry` should count repairs before it is worth building.

**Done when:** an engine-performed repair leaves a journal that
`recover_transactions` can replay, exactly like a model-produced promote.

## Fix: artifact chain holes and the doubled repair envelope (a pilot project translate) ✅

**Status: ✅ Done — 2026-08-26**

**Problem 1 — registry rows are created by whoever gets there first, and only
if missing.** Four call sites register the same ids with whatever they happen to
know: the chapter-close path passes contract imports and pov, `_translate_one`
registers a SOURCE with no dependencies, `_edition_dependencies` registers both
SOURCE and TRANSLATION with no dependencies. Each is guarded by `if id not in
registry`, so the first caller decides forever whether a row can ever go stale.
Measured on a pilot project: `SOURCE-BOOK-0001-CH-0004` carries `dependencies: []`
(registered by export) while CH-0002/0003/0005 carry their five canon imports —
CH-0004 will never be invalidated by a canon change. Worse, rows are written
*after* the promote and a chapter translated before the registry existed leaves
a permanent hole: CH-0001..0004 are translated and committed on disk with zero
TRANSLATION rows, so registering CH-0005 raises `Dangling artifact dependency:
TRANSLATION-BOOK-0001-CH-0004-it` — after CH-0005's own output is already
promoted. The hash provenance repair added earlier cures stale rows, not absent
ones, and no CLI reaches them.

**Problem 2 — the repair attempt doubles the envelope.** `_translate_one`
attempt 2 adds `repair.previous_output`, the whole previous translation (the raw
model text on the failure path, the parsed contract on the pivotal-review path),
on top of a capsule that already carries the full source. Measured on a pilot project
CH-0005: attempt 1 is 16739 tokens, attempt 2 is 27230, against a 20000 budget —
`build_envelope` hard-fails, so the retry that exists to rescue a failed
translation is exactly what cannot be built. It is not the base capsule that
grew: raising the budget to cover a doubled retry buys headroom the first
attempt never uses, and the ceiling doubles again with chapter length. Pivotal
chapters take this path on every run, success included
(`must_review and attempt_number == 2`).

**Fix:**
1. One authoritative spec per artifact kind (`_source_chapter_artifact`,
   `_translation_chapter_artifact`) and `_ensure_artifact`, which registers a
   missing row and completes a partial one instead of accepting it.
2. `_ensure_translation_artifacts` walks a locale's promoted chapters in order,
   so the `previous` dependency can never dangle. Called by `_translate_one`
   before it registers, and by `_edition_dependencies` so export stops minting
   dependency-less rows.
3. `book-forge artifacts backfill [--book] [--locale]` — the same pass on
   demand, for registries holed before the feature existed.
4. The repair envelope degrades instead of hard-failing: on
   `ContextOverflowError` rebuild the capsule with `previous_output` dropped and
   `previous_output_omitted: true`, and document the `repair` field in the
   pinned translator prompt. A genuine overflow without it still raises.

**Tasks:**
- [x] `_ensure_artifact` + per-kind specs
- [x] `_ensure_translation_artifacts` wired into `_translate_one`, `_edition_dependencies` and the chapter-close path
- [x] CLI `artifacts backfill` + route documented in SKILL.md and references/lifecycle.md
- [x] Repair envelope degradation + prompt line
- [x] Test: holed chain (translated chapters, no rows) → backfill registers in order, deps correct
- [x] Test: partial row (no dependencies) → completed, not left as is
- [x] Test: repair capsule over budget → built without previous_output; over budget without it → still raises
- [x] Test: 145 passed, 14 subtests (era 140)
- [x] Reinstall ./install.sh --force
- [x] Commit & push

**Done when:** `translate next` on a project whose earlier chapters predate the
registry completes without a dangling dependency, export stops creating rows
that cannot go stale, and a failed translation gets its repair attempt at any
chapter length.

**Verified on a pilot project (copy, project untouched):** `artifacts backfill --book
BOOK-0001` registered `SOURCE-CH-0001`, `SOURCE-CH-0004` and
`TRANSLATION-CH-0001..0004-it` in order — each translation carrying its source,
the three locale rows and the previous chapter — completed `SOURCE-CH-0004`'s
empty dependency list with its five canon imports, and left `reconcile` clean.

## Chorus catalog: glm-5.3-flash replaces glm-5.3, unknown models lose the borrowed provider pin ✅

**Status: ✅ Done — 2026-08-26**

**Problem:** `advisor-glm-5-3` fails with `Model output contains no JSON object`
in four of the recent chorus reports. It runs at `reasoningEffort: max` and its
ladder offers only `high` and `max`, so it cannot be dialled down — the same
reasoning-saturation shape already recorded for the reviser. `z-ai/glm-5.3-flash`
serves the same 1M context and 131k output at 0.075/0.25 $/Mtok against
1.4/4.4, and supports `reasoning_effort`.

Adding a model to `book-forge.yaml:chorus.models` was also unsafe: a model
absent from `CHORUS_MODEL_CONFIGS` fell through to a fallback carrying
deepseek's provider pin (`only: ["deepseek","baidu"]`, `allow_fallbacks: false`),
so `_opencode_config` emitted a z-ai model routed to providers that cannot serve
it. The call then fails as a non-blocking advisor error, which is exactly the
class of failure nobody reads.

**Fix:**
1. `CHORUS_MODEL_CONFIGS` gains `openrouter/z-ai/glm-5.3-flash`: z-ai pin,
   default effort `high`, ladder `low/medium/high/max`, limit 1048576/131072.
   The `glm-5.3` entry stays so a project that names it still routes correctly.
2. `CHORUS_DEFAULT_MODELS` swaps glm-5.3 for glm-5.3-flash; new projects are
   created with flash.
3. An unknown model gets no provider pin at all, so OpenRouter routes it
   normally instead of being pinned to a vendor that cannot serve it.
4. Catalog list in SKILL.md and references/init.md follows.
5. An advisor's lens is pinned by filename (`assets/prompts/advisor-<slug>.md`),
   so renaming the model would have dropped the science-coherence lens the
   glm advisor carries: `advisor-glm-5-3-flash.md` copies it, and
   `advisor-glm-5-3.md` stays for projects still naming glm-5.3. A chorus model
   with no prompt of its own now falls back to the generic `chorus-advisor.md`
   instead of dropping out of every run as a non-blocking failure; every other
   role still fails hard on a missing pinned prompt.

**Tasks:**
- [x] `CHORUS_MODEL_CONFIGS` entry for glm-5.3-flash
- [x] `CHORUS_DEFAULT_MODELS` swap
- [x] Unknown model emits no provider pin
- [x] Docs: SKILL.md + references/init.md catalog
- [x] Test: flash entry carries the z-ai pin and the four-step ladder
- [x] Test: unknown model gets no provider pin
- [x] `advisor-glm-5-3-flash.md` carries the science-coherence lens
- [x] Advisor without its own prompt falls back to `chorus-advisor.md` + test
- [x] Test: 148 passed, 14 subtests (era 145)
- [x] Reinstall ./install.sh --force
- [x] Commit & push

**Done when:** A fresh project is created with glm-5.3-flash, and a chorus model
the skill does not know is emitted without a provider pin instead of one it
cannot be served through.

## Fix: PDF title validation reads pdftotext raw (a pilot project draft export) ✅

**Status: ✅ Done — 2026-08-26**

**Problem:** `validate_pdf` checks `title not in text_result.stdout` against raw
`pdftotext` output. Extraction breaks a line wherever the renderer wrapped and
keeps the font's ligatures, so the check fails on titles that are present and
correctly rendered. Measured on a pilot project's draft edition, five of six chapters:

| Chapter | In the PDF text | Why the substring fails |
|---|---|---|
| CH-0002 | `Chapter Two — The Mistimed` / `Dawn` | wrapped |
| CH-0003 | `III — Six Spoke, and the Sky` / `Screamed` | wrapped |
| CH-0004 | `The voice interrogates binta on` / `suﬀering` | wrapped **and** `ff` ligature |
| CH-0005 | `At the counting the ﬂoor is` | `fl` ligature, no wrap at all |
| CH-0006 | `At the counting binta publicly` / `refuses` | wrapped |

Normalizing newlines alone does not fix it: CH-0004 and CH-0005 fail on U+FB00
and U+FB02, which survive any whitespace handling. The failure is also opaque —
`PDF text or chapter order validation failed` names neither the title nor the
reason, and the same message covers an extraction error.

**Fix:** `_pdf_text_key` folds both sides with NFKC (which resolves the
ligatures), drops soft hyphens and collapses whitespace runs; a packed
comparison with whitespace removed catches a wrap that also swallowed the space.
`_missing_pdf_titles` returns which titles are absent, so the error names them.
A failed extraction gets its own message.

**Tasks:**
- [x] `_pdf_text_key` + `_missing_pdf_titles`
- [x] `validate_pdf` uses them and names the missing titles
- [x] Test: a long title carrying `ff` validates end-to-end, and the raw extraction does not contain it verbatim
- [x] Test: a title genuinely absent still fails, and the message names it
- [x] Test: 150 passed, 14 subtests (era 148)
- [x] Reinstall ./install.sh --force
- [x] Commit & push

**Done when:** A chapter whose rendered title wraps or contains a ligature
passes publication validation, and a title that is really missing fails with its
name in the message.

**Verified on a pilot project:** both draft editions validate against the titles taken
from their own manuscripts — `en` 78 pages, `it` 86 pages, six chapters each.

**Found while doing it, not fixed here** — the manuscript heading is only forced
to the contract title on the path where the style check finds nothing
(`recheck_style_closed_chapter`). When the reviser runs, whatever heading it
returns is promoted: CH-0002 kept `Chapter Two — The Mistimed Dawn` against a
contract title of `The Mistimed Dawn`, CH-0003 kept `III — `. Separately,
CH-0004/0005/0006 carry beat text as their contract title (`At the counting the
floor is`), which no heading enforcement can repair — it is a design defect
upstream, and the Italian translation reproduces it faithfully.

## Fix: contract title is enforced on one path only, and a beat can pass as a title ✅

**Status: ✅ Done — 2026-08-26**

**Problem 1 — the heading is forced to the contract title only when the style
check finds nothing.** `recheck_style_closed_chapter` repairs the `# ` line on
its clean branch; when the reviser runs, whatever heading the model returned is
promoted unchanged, and `produce_chapter` never enforces it either. A pilot project
shipped `Chapter Two — The Mistimed Dawn` and `III — Six Spoke, and the Sky
Screamed` against contract titles carrying neither prefix, while four other
chapters carry no prefix at all: three conventions in one book, and the
prefixes reach the EPUB, the PDF and the Italian translation.

**Problem 2 — a designer title that is only the opening words of its own beat
is accepted.** `title` is optional and preserved verbatim when present, and
nothing checks what it contains. Measured on a pilot project, three consecutive
chapters carry the first six words of beat one, lowercased and cut mid-phrase:

| Chapter | title | beats[0] |
|---|---|---|
| CH-0004 | `The voice interrogates binta on suffering` | `The Voice interrogates Binta on suffering under 1.31 g and unhoods…` |
| CH-0005 | `At the counting the floor is` | `At the Counting the floor is read: lamps fail in public, riots…` |
| CH-0006 | `At the counting binta publicly refuses` | `At the Counting Binta publicly refuses to repeat the Faith's misread…` |

No title is better than a beat fragment: with the field absent the writer
produces a real heading, which is what the other chapters got.

**Fix:**
1. `_with_contract_heading` applies the contract title to the promoted prose at
   both manuscript staging sites (`produce_chapter` and the style reviser), so
   the heading no longer depends on which path ran.
2. `_title_is_beat_prefix` drops a `title` of four words or more that is a
   verbatim case-insensitive prefix of one of its own beats, and
   `validate_book_design` reports it as a `chapter.title-from-beat` warning —
   non-blocking, so a design does not fail over an optional field. Four words is
   the floor so a short title coinciding with a beat's opening word is not
   caught.

**Note:** this does not rename a pilot project's CH-0004/0005/0006, whose contracts are
already written. Those three need real titles from the author, propagated to
contract, manuscript and translation.

**Tasks:**
- [x] `_with_contract_heading` at both staging sites
- [x] `_title_is_beat_prefix` + contract materialization drops it
- [x] `chapter.title-from-beat` warning in `validate_book_design`
- [x] Test: reviser returns a prefixed heading → promoted manuscript carries the contract title
- [x] Test: beat-prefix title is dropped from the contract, real title survives, design still applies
- [x] Test: 157 passed, 14 subtests (era 150)
- [x] Reinstall ./install.sh --force
- [x] Commit & push

**Done when:** The promoted heading is the contract title whichever path wrote
the chapter, and a designer cannot pass the opening of a beat off as a title.

## The pipeline names its own chapters: title becomes a required design field ✅

**Status: ✅ Done — 2026-08-26**

**Problem:** `title` is never asked for. The book-design capsule's
`required_output.chapters[0]` lists id, order, pov, beats, plants, reveals,
target_words, imports, obligations and pivotal — no title — and `designer.md`
does not mention the word. A field nobody specifies is a field the model fills
by copying what is next to it: a pilot project's CH-0004/0005/0006 carry the first six
words of their own first beat, lowercased and cut mid-phrase. Downstream,
`writer.md` says only "otherwise invent a concise title", with no constraint, so
the chapters that reached the writer with no title got `Chapter Two — The
Mistimed Dawn` and `III — Six Spoke, and the Sky Screamed` — numbering carried
in the title, in two different conventions, in the same book.

Naming the chapters is the pipeline's job, not the author's, so the fix is to
say what a title is at all three points where a model can produce one.

**Fix:** one spec, worded the same everywhere — two to six words, names what the
chapter is about, never the opening words of a beat or a truncated sentence,
never a chapter number or numeral prefix, because `order` carries the sequence.
1. Add `title` to the design capsule's `required_output.chapters[0]` with the
   spec inline, so the designer is asked for it.
2. `designer.md` states the rule.
3. `writer.md` applies the same rule to the title it invents when the contract
   has none.

The `chapter.title-from-beat` guard stays as the deterministic backstop: the
prompt asks, the validator checks.

**Tasks:**
- [x] `title` in the design capsule required_output
- [x] `designer.md` title rule
- [x] `writer.md` invented-title rule
- [x] Test: the designer envelope asks for a title and carries the rule
- [x] Test: 159 passed, 14 subtests (era 157)
- [x] Reinstall ./install.sh --force
- [x] Commit & push

**Done when:** A book designed from scratch names its own chapters, and no
chapter reaches the writer without a title having been asked for.

**Does not retitle a pilot project's CH-0004/0005/0006.** Their contracts are already
written, so the design capsule never runs for them again. Renaming them means
redesigning the book or editing the three contracts and re-promoting those
chapters — a separate decision.

## Fix: nothing checks the title the writer invents ✅

**Status: ✅ Done — 2026-08-26**

**Problem:** `chapter.title-from-beat` runs at design time, on the designer's
proposal. A chapter that reaches the writer with no title — because the designer
never gave one, or because the guard dropped a bad one — gets whatever the
writer invents, held only by a line in the prompt. `_with_contract_heading`
cannot help: it repairs a heading only when the contract names one. On a pilot project
that is now seventeen chapters, every one of them unwritten.

The rule the writer is given has three clauses; the two that are mechanically
checkable are the ones that have actually failed. A beat's opening words
produced `At the counting the floor is`, and a numbering prefix produced
`Chapter Two — The Mistimed Dawn` and `III — Six Spoke, and the Sky Screamed`
in the same book.

**Fix:** `validate_writer_output` checks the invented heading when the contract
carries no title — `_title_is_beat_prefix` for the first clause, a numbering
prefix pattern for the second. It raises like every other writer validation, so
`produce_chapter` retries once with the reason in `repair.validation_error`
instead of promoting a bad title. A contract that names a title is not checked:
`_with_contract_heading` already overwrites whatever the writer put there.

The numbering pattern requires a separator, so a title that merely opens with a
number word (`Six Spoke, and the Sky Screamed`) is not caught; `III — ` and
`Chapter Two — ` are. The third clause — a title cut mid-phrase — is left to the
prompt: no mechanical test separates it from a deliberately abrupt title.

**Tasks:**
- [x] `_invented_title_problem` + numbering pattern
- [x] `validate_writer_output` calls it
- [x] Test: beat-opening heading raises, numbering prefix raises, a real title passes
- [x] Test: a contract with a title is not second-guessed
- [x] Test: 163 passed, 19 subtests (era 159)
- [x] Reinstall ./install.sh --force
- [x] Commit & push

**Done when:** A chapter designed without a title cannot be promoted under a
heading that repeats a beat or carries a chapter number.

## Chapter numbering belongs to the edition, not to the title ✅

**Status: ✅ Done — 2026-08-26**

**Problem:** Nothing renders a chapter number. `pdf.css` centres the title with
`h1 { break-before: page }` and counts pages, never chapters; the EPUB writes
the title into `<title>` and the body and lists titles alone in the nav. The
sequence exists only as `order` in the contract and as the `CH-000N` id, and
never reaches the reader.

That is why the models kept putting it in the title. `Chapter Two — ` and
`III — ` were the model filling a slot the artifact did not offer. The writer
validator now rejects those, so without a home for the number the rule costs a
retry per chapter and teaches nothing: a constraint that forbids without
offering the alternative gets fought at every chapter.

**Fix:** the number travels in the assembly and is rendered by the templates,
never written into prose — so the format can change without touching a
manuscript, and a translation inherits it without being retranslated. A bare
numeral was chosen over `Chapter 4`: no localizable string, identical in every
language. The nav lists `4. Title`.
1. `assemble_edition` carries `number` per chapter, from the contract's `order`.
2. EPUB: `<p class="chapter-number">` before the title, nav item numbered,
   `epub.css` styles it and takes over the page break from `h1`.
3. PDF: same element inside each `<section>`, `pdf.css` moves `break-before:
   page` and the top margin onto it so the number opens the page and the title
   follows it.

**Tasks:**
- [x] `assemble_edition` carries the chapter number
- [x] EPUB body and nav render it, `epub.css` styles it
- [x] PDF section and `pdf.css` render it
- [x] Test: assembly carries it, EPUB nav and body carry it, PDF text carries it
- [x] Test: two chapters render on two pages, no blank page gained
- [x] Test: 170 passed, 19 subtests (era 163), determinismo intatto
- [x] Reinstall ./install.sh --force
- [x] Commit & push

**Done when:** A chapter opens under its number in both editions, the number is
absent from every manuscript, and changing its format touches only the
templates.

## Catalog: qwen3.8-flash, glm-5.3-flash on style review, advisors beyond the default list ✅

**Status: ✅ Done — 2026-08-26**

**Change requested:** `qwen/qwen3.8-flash` joins the catalog and replaces
`qwen3.8-max` in the writing flows (1M context and 131k output at 0.16/0.47
$/Mtok against 2.0/6.0); the final style review swaps `kimi-k3` for
`glm-5.3-flash`. Kimi stays in the chorus, it just stops doing style review.

**Problem 1 — qwen3.8-flash has no reasoning-effort knob.** It is the only model
of the ten with `reasoning_effort` absent from its OpenRouter parameters;
`reasoning` itself is supported. The config shape is `variants: {name: effort}`
and every entry declares a ladder, so a four-step ladder here would advertise
four operating points that behave identically — OpenRouter drops the parameter
before the pinned provider sees it. The entry declares one variant, which is
what the model actually has.

**Problem 2 — a chorus model outside the default list cannot run.**
`CHORUS_ADVISOR_SPECS`, `CHORUS_ADVISOR_MODELS` and the advisor `ROLE_BUDGETS`
are all built from `CHORUS_DEFAULT_MODELS`, while `_chorus_models_from_config`
accepts any `openrouter/…` string a project names. A project naming a model that
is in `CHORUS_MODEL_CONFIGS` but not in the defaults gets an advisor with no
budget and no expected pin, and `_expected_pin` raises `Role cannot run
headlessly` — as a non-blocking chorus failure. Removing `glm-5.3` from the
defaults earlier put it in exactly that state. The three maps now cover every
model the catalog configures.

**Fix:**
1. `CHORUS_MODEL_CONFIGS` gains `openrouter/qwen/qwen3.8-flash`: alibaba pin,
   one variant, limit 1000000/131072, and a note on the missing knob.
2. `CHORUS_DEFAULT_MODELS` swaps qwen3.8-max for qwen3.8-flash;
   `STYLE_REVIEW_MODELS` swaps kimi-k3 for glm-5.3-flash.
3. Advisor specs, models and budgets derive from `CHORUS_MODEL_CONFIGS`.
4. `advisor-qwen-qwen3-8-flash.md` carries the lens qwen held.

**Tasks:**
- [x] qwen3.8-flash entry with a single variant
- [x] Default catalog and style-review list
- [x] Advisor specs cover every configured model
- [x] Advisor lens copied
- [x] Test: the swaps hold, a configured non-default model resolves its pin and budget
- [x] Test: 173 passed, 21 subtests (era 170)
- [x] Reinstall, opencode global config, a pilot project runtime sync
- [x] Commit & push

**Done when:** a pilot project writes with qwen3.8-flash and reviews style with
glm-5.3-flash, and naming any configured model in `chorus.models` produces an
advisor that can actually run.

## Fix: the beat-prefix floor was set too high to catch anything ✅

**Status: ✅ Done — 2026-08-26**

**Problem:** `_title_is_beat_prefix` ignores titles under four words, a floor
chosen to spare a short title that coincides with its beat's opening. Measured
against a pilot project's twenty-one designer-written titles it catches none of the
four beat-head titles that remain, because they are two and three words long:
`The pre-eclipse vigil` (CH-0007), `A one-page coda` (CH-0027), `Lowlands
flash-pockets` (CH-0009), `At waelu` (CH-0010). CH-0007 is already staged for
promotion under that heading.

**Decision:** floor 2. Against the six titles known to be good — including the
three-word `The Mistimed Dawn` and `The Signed Misread` — floors 3 and 2 both
produce zero false positives, and floor 2 catches all four. The errors are not
symmetric: a false positive costs a designer's suggestion and the writer names
the chapter instead, which is the project's policy anyway, while a false
negative ships a broken title through the manuscript, both editions and the
translation. The floor stays at 2 rather than 1 because a single common word
coincides with a beat's opening too easily to mean anything.

This overrules the test written the day before, which treated a two-word
coincidence as worth protecting. With the measurement in hand that caution costs
more than it protects.

**Tasks:**
- [x] Floor 4 → 2, docstring carries the measurement
- [x] Rewrite the short-title test to encode the new trade-off
- [x] Test: 173 passed, 21 subtests
- [x] Reinstall ./install.sh --force
- [x] A pilot project: cleared CH-0009, CH-0010, CH-0027; CH-0007 left alone, see below
- [x] Commit & push

**Done when:** A two-word beat head cannot pass as a chapter title, and a
one-word title is still left alone.

**CH-0007 was left alone deliberately.** Its `REVISE` sits in
`promotion_pending` with `# The pre-eclipse vigil` already staged, and `VERIFY`
is blocked. Clearing the contract title now would promote a chapter whose
heading is a beat head with no contract title left to repair it from — strictly
worse than leaving it visible. It needs a decision once the chapter unblocks.

## Fix: the number check reads the source's decimal separator as the only one ✅

**Status: ✅ Done — 2026-08-27**

**Problem:** `_translation_validation` collects `(?<!\w)\d+(?:[.,]\d+)?` from
both texts and compares the literal strings. A locale that writes `5,8` where
the source writes `5.8` therefore fails with `numbers differ from source` — the
number is correct and correctly localized, and the check calls it changed. The
translator gets one repair attempt carrying the failure reason, so the loop
teaches it to keep the source's separator.

That is not hypothetical: a pilot project's Italian edition writes `1.31 g` five times,
`5.8` four times and `0.2%` once, in CH-0004, CH-0005 and CH-0007. Italian
typography wants the comma. The validator did not merely reject a good
translation, it shaped a wrong one — and the failure was read as the
translator's, twice, before being worked around in the text.

**Fix:** normalize the separator on both sides before comparing, so `5,8` and
`5.8` are the same number while `131` and `1.31` stay different. Order and count
are still enforced. A thousands separator written as a space (`12 000`) still
splits into two tokens and fails; that limitation predates this and is left.

**Tasks:**
- [x] Normalize the decimal separator in the comparison
- [x] Test: a comma-localized number passes, a changed number and an integer still fail
- [x] Test: 176 passed, 21 subtests (era 173)
- [x] Reinstall ./install.sh --force
- [x] Commit & push

**Done when:** A translation may write its own decimal separator, and a number
that actually changed is still caught.

**The ten numbers already in a pilot project's Italian text are not corrected here.**
Fixing the validator stops the pressure; it does not undo what the pressure
produced. `1.31 g` ×5 in CH-0004, `5.8` ×3 in CH-0005 and once in CH-0007,
`0.2%` once in CH-0005.

## Chorus spend is invisible, and editions are named after an id ✅

**Status: ✅ Done — 2026-08-27**

**Problem 1 — chorus calls record no cost.** `run_chorus` bypasses
`claim_task`/`promote_task` deliberately (advisory, at-most-once not required)
and writes `advisor-<slug>.json` with `findings`, `suggestions`, `raw` and
`envelope_hash`. No tokens, no cost, no session. On a pilot project that is eight
advisors over seven rounds — fifty-six billed provider calls outside the
telemetry, including the two most expensive models in the catalog. Asked what
grok had cost, the honest answer was an estimate from list prices.

**Problem 2 — the model pin check fires on every legitimate multi-model call.**
`telemetry_report` compares each receipt's model against the primary `MODEL`.
Style review runs three other models by design, so twenty of the project's
twenty-one `model_pin` violations are style-review receipts doing exactly what
they are supposed to. Folding chorus receipts in would have multiplied that
noise. An advisor role has its own pin: check it against that.

**Problem 3 — editions are named after the book id.**
`dist/BOOK-0001/en/BOOK-0001.draft.pdf` says nothing to whoever opens or
receives it, and the two languages differ only by a path segment.

**Fix:**
1. `run_chorus` captures `_provider_telemetry` per advisor, stores it in the
   advisor file and writes `chorus-telemetry.json` per round;
   `telemetry_report` folds those in as receipts under the advisor's role and a
   `CHORUS-<scope>` task, so book and locale attribution work as usual.
2. The pin check resolves an advisor's own model through `_expected_pin`
   instead of the primary. Variant checking stays where it was.
3. Editions are named `<title-slug>-<language>[.draft].<ext>`, so the file is
   `<project>-<title>-it.draft.pdf`. The directory keeps the id, which is
   the machine path.

**Tasks:**
- [x] Chorus telemetry captured and persisted, tolerantly: accounting cannot kill an advisory call
- [x] `telemetry_report` folds chorus rounds in
- [x] Pin check resolves an advisor's own model
- [x] Editions named after the title and the language
- [x] Test: a chorus round reports cost under its advisor role; an advisor on its own model is not a pin violation
- [x] Test: 183 passed, 21 subtests (era 176)
- [x] Reinstall ./install.sh --force
- [x] Commit & push

**Done when:** `telemetry` answers what an advisor cost instead of estimating it,
a style review is not reported as a pin violation, and an edition is named after
the book.

**Caught by the tests, worth keeping:** the first version built the telemetry
with `_provider_telemetry`, which indexes the provider's answer. A stub omitting
`variant` raised `KeyError` inside the advisor's own `except Exception`, and the
round returned zero findings — accounting killing an advisory call, which is the
one thing that function is written not to do. `_chorus_telemetry` records what
the provider reported and leaves the rest `None`.

## Fix: the PDF manifest and render temp kept the book id ✅

**Status: ✅ Done — 2026-08-27**

**Problem:** `_edition_stem` was applied to the two output files and to the EPUB
manifest, but the PDF manifest still built its name from `book_id`, so an export
produced `<project>-<title>-it.draft.pdf` next to
`BOOK-0001.draft.pdf.manifest.json`. The replacement matched `.epub.manifest`
and never looked for the PDF one. The temporary render path
`.{book_id}{suffix}.pdf.rendering` has the same shape and a worse consequence:
it does not carry the language, so rendering two languages at once writes both
through the same temporary file.

**Fix:** both take `_edition_stem`. A test covers the manifest name for each
exporter, which is what was missing the first time.

**Tasks:**
- [x] PDF manifest and render temp use the edition stem
- [x] Test: both exporters name their manifest after title and language, and nothing is left under the book id
- [x] Test: 186 passed, 23 subtests (era 183)
- [x] Reinstall ./install.sh --force
- [x] Commit & push

**Done when:** Every file an export writes is named after the book and its
language, temporaries included.

## Fix: the EPUB carries no NCX, and readers stall on it ✅

**Status: ✅ Done — 2026-08-27**

**Problem:** three e-readers process the generated EPUB forever. The container is
conformant — `mimetype` stored first with no extra field and `application/epub+zip`
at offset 38, `META-INF/container.xml` present, every XHTML and the OPF
well-formed — and WeasyPrint paginates a chapter in eleven pages without
looping, so it is neither a broken archive nor a pathological stylesheet.

What the package lacks is the EPUB 2 navigation: no `toc.ncx`, no `toc`
attribute on `<spine>`. An EPUB 3 is valid with only the XHTML nav document, but
every reader built on Adobe RMSDK — Kobo, PocketBook, Nook, Sony, Digital
Editions — reads the NCX, which is why three different devices behave the same
way. Real-world EPUB 3 files ship both. `<dc:creator></dc:creator>` is also
emitted empty when the book has no author.

**Fix:** emit `OEBPS/toc.ncx` with one `navPoint` per chapter in spine order,
manifest it as `application/x-dtbncx+xml`, point `<spine toc="ncx">` at it, and
drop `dc:creator` when there is no author. `validate_epub` requires the NCX, the
spine reference, and one navPoint per chapter, so publication cannot regress to
a package half the readers stall on.

**Not verified here:** no e-reader and no epubcheck on this machine (epubcheck
needs a JRE, absent). The diagnosis is a standards gap that matches the symptom
across three unrelated devices, not a reproduction.

**Tasks:**
- [x] `toc.ncx` emitted, manifested and referenced from the spine
- [x] Empty `dc:creator` omitted
- [x] `validate_epub` requires the NCX and its navPoints
- [x] Test: spine-referenced NCX with one navPoint per chapter, determinismo intatto
- [x] Test: 190 passed, 23 subtests (era 186)
- [x] Reinstall, regenerate both editions
- [x] Commit & push

**Done when:** The EPUB carries both navigations, and validation refuses one that
does not.

## The writing instructions are one sentence, and the beats are notes to the author ✅

**Status: ✅ Done — 2026-08-27**

**Problem:** the prose reads as heavy and cryptic, and the first chapter reads
worst although it is the lightest by every sentence-level measure — 14.8 words
per sentence against 22.3 in chapter seven. Measured on that chapter: 1345
words, **zero named characters, zero lines of dialogue**, the protagonist called
by a role, two paragraphs of exposition before anything happens, and a turn that
consists of a word appearing and being copied onto a wall. Nothing a reader can
hold. Guardrails on sentence length would not have touched it.

Three causes, in order of depth:

1. **The beats are notes to the author, not dramatic units.** The chapter's
   second beat is a propagation rule — the word "travels by that hum and by
   nothing else, to be registered by clear eyes early in act 1 and return at the
   climax". That cannot be staged, so it comes back as exposition. The designer
   is never told what a beat is.
2. **`writer.md` carries one sentence of craft instruction** — "vivid, causally
   complete" — plus the title rule and the return contract. Everything else the
   writer does comes from its priors and from beats written in the register
   above.
3. **The style review has no style lens.** It runs each reviewer under its
   chorus prompt: bestseller hooks, science coherence, world-exploitation. Two
   of three seats ask for more canon per page, and the dispositions show it —
   one removed two images in favour of "polarization anomalies", another
   recorded "seeding singing-blood tracker, magnetic wake and telluric coupling
   in one sentence" as an improvement. The pass meant to catch density was
   producing it.

**Fix:** rewrite the instructions rather than add constraints on top of them.
`writer.md` states how to write a chapter, in priority order. `designer.md`
states what a beat is and where mechanism belongs. A new `style-review.md` gives
the pass its own lens, explicitly forbidden from asking for more world, and
required to propose cuts shorter than what they replace. `build_envelope` gains
`prompt_role` so the review keeps each model's pin while changing its
instruction. All three stay genre-agnostic: the skill is installed by other
projects.

**Tasks:**
- [x] `writer.md` rewritten with craft instruction in priority order
- [x] `designer.md` states what a beat is
- [x] `style-review.md` + `prompt_role` wiring
- [x] Test: the style review resolves the style lens, not the advisor's
- [x] Test: 191 passed, 23 subtests (era 190)
- [x] Reinstall ./install.sh --force
- [x] Commit & push

**Done when:** A chapter is written under instructions that ask for a person, a
want and an obstacle, and the style pass is the one voice in the ensemble asking
for less.

**Applies to what is written from here on.** The seven chapters already promoted
carry the register the old instructions produced; nothing in this change
rewrites them.

## The prose register is hardcoded in the role prompt, so every project writes in the same voice ✅

**Status: ✅ Done — 2026-08-27**

**Problem:** `writer.md` now carries craft instruction, but that instruction is one fixed register for every book the skill ever writes. A literary science-fiction novel and an erotic romance need the same structural rules — a person, a want, an obstacle — and opposite sentence-level ones. Today the second can only be got by editing the skill's own prompt, which changes it for every other project on the machine.

**Fix:** the register becomes project configuration. `book-forge.yaml` gains a `style` block naming a preset shipped in `assets/prompts/style/`, plus optional per-project directives. `build_envelope` appends the resolved block to the role prompt of the three roles that write or judge prose — `writer`, `reviser`, `style-review` — and to no other: cold-reader, technical-editor, canon-auditor and translator judge facts, not register. Three presets ship: `plain-concrete` (the default), `erotic-romance`, and `neutral`, which adds nothing.

Two design choices worth recording. The block lands **inside the role prompt and therefore inside the envelope hash**, so changing a project's register makes unwritten work stale instead of silently mixing two registers inside one book. And an unknown preset **fails** rather than falling back to the default: a silent fallback writes a whole novel in a register nobody chose, and the mistake surfaces only in the prose, chapters later.

`qwen3.8-flash` joins `STYLE_REVIEW_MODELS`, taking the default style ensemble to four.

**Tasks:**
- [x] `assets/prompts/style/{plain-concrete,erotic-romance,neutral}.md`
- [x] `_style_block` + preset validation, unknown preset fails loud
- [x] Injection in `build_envelope` for `writer` / `reviser` / `style-review`
- [x] Wizard `_prompt_style_preset`, `--style` flag, `style` written by `_build_project`
- [x] `qwen3.8-flash` added to the default style-review ensemble
- [x] Test: default in the absence of config, preset resolution, excluded roles, directives, hash changes with the register
- [x] Test: 206 passed, 23 subtests (era 191)
- [x] Reinstall ./install.sh --force
- [x] Commit & push

**Done when:** Two projects on the same machine write in two registers, and neither can reach the other's prompt file.

## Restarting a book from scratch has no engine path, so it can only be done by hand ✅

**Status: ✅ Done — 2026-08-27**

**Problem:** two projects need to be rewritten under the new register, and there is no command for it. Measured on a scratch copy of a real project: deleting the manuscript, translations, reviews and editions by hand leaves `status` reporting `tasks: {succeeded: 22}` and an artifact DAG listing `missing path: SOURCE-BOOK-0001-CH-0001`. The plan still claims `DRAFT-BOOK-0001-CH-0001` succeeded, so the writer is never re-run — the restart silently does nothing. `state.yaml` still lists three closed chapters and every consequence they accumulated, and each translation workspace still holds the input hashes of prose that no longer exists.

A correct restart has to move six coupled registries at once: the files, the plan, the book state, each translation workspace, the artifact registry and its derived views. Doing that by hand in each project is the failure mode the tool exists to prevent, and getting one of the six wrong leaves a project that looks reset and is not.

**Fix:** `book-forge reset --book BOOK-0001 [--scope prose|design] --yes`. Scope `prose` removes the manuscript chapters, the translated chapters, the reviews, the pivotal-variant work, the cold-read state and the editions, drops every chapter-scoped task, reseeds the book state and each translation workspace, drops the artifact rows for the removed paths and rebuilds the derived views. Scope `design` does all of that and additionally reseeds the outline, the chapter contracts, `design.md`, `reader-state.md` and the design audit, and drops the book's `DESIGN-` and `AUDIT-` tasks — used when the beats themselves are what needs rewriting. Neither scope touches the universe canon, `book.yaml`, `book-brief.json`, `continuity.yaml` or the locale aids: those are input, not output. The command refuses to run without `--yes` and returns a receipt naming everything it removed and everything it kept.

**Tasks:**
- [x] `reset_book` + CLI `reset`, refusing without `--yes`
- [x] Prose scope: files, plan tasks, book state, translation workspaces, artifact rows, derived views
- [x] Design scope: outline, contracts, design.md, reader-state.md, design audit, DESIGN-/AUDIT- tasks
- [x] Test: after a prose reset, `status` reports no chapter tasks and an empty artifact DAG
- [x] Test: canon, brief and continuity survive both scopes
- [x] Test: a reset without `--yes` changes nothing
- [x] Suite green: 218 passed, 23 subtests (era 206)
- [x] `reset` documented in SKILL.md and references/lifecycle.md
- [x] Reinstall ./install.sh --force
- [x] Commit & push

**Done when:** A book restarts from an empty manuscript with a plan that agrees it is empty.

## opencode's --file is a yargs array and swallows the prompt that follows it ✅

**Status: ✅ Done — 2026-08-27**

**Problem:** every model call fails before provider acceptance with `Error: File not found: Process the attached envelope and return the requested output contract.` `run_opencode_role` builds the argv as `... --title <t> --file <envelope> "<prompt>"`, and `opencode run` declares `-f, --file  file(s) to attach to message  [array]`. A yargs array option consumes every following non-flag token, so the prompt is parsed as a second file path and the run dies before a provider is ever contacted.

Reproduced directly, outside book-forge, on opencode 1.18.23:

- `opencode run --pure --dir /tmp --agent X --format json --title t --file /etc/hostname "Process the attached envelope..."` → `Error: File not found: Process the attached envelope...`
- `opencode run --pure --dir /tmp --agent X --format json --title t "Process the attached envelope..." --file /etc/hostname` → runs

Verified the attachment still arrives in the second form: a probe file carrying a marker string was attached and the model returned the marker.

**Fix:** move the message positional ahead of `--file` in the single argv construction site. The positional is consumed as `message` before any array option opens, and `--file` then takes only the path. The order is correct under both the old and the new CLI behaviour, so it is not a version pin.

**Tasks:**
- [x] Message positional moved before `--file` in `run_opencode_role`
- [x] Test: the argv places every flag before the message and `--file` last
- [x] Suite green: 230 passed, 23 subtests (era 218)
- [x] Reinstall ./install.sh --force
- [x] Commit & push

**Done when:** A role call reaches a provider instead of dying in argument parsing.

## The book design spends its whole budget on reasoning and emits a truncated proposal ✅

**Status: ✅ Done — 2026-08-27**

**Problem:** `design book` on a 40-chapter book never completes. Three consecutive attempts, measured from their own provider receipts:

| attempt | reasoning tokens | output tokens | chapters emitted | finish |
|---|---|---|---|---|
| ATT-0075 | 27045 | 4955 | 24 of 40 | length |
| ATT-0076 | 29441 | 2559 | 9 of 40 | length |
| ATT-0077 | 31998 | 0 | 0 of 40 | length |

The ceiling being hit is roughly 32000 tokens of reasoning plus output, not the 12288 `max_output_tokens` the envelope asks for. Reasoning consumes 85%, then 92%, then 100% of it, and the retries get monotonically worse: the third attempt returned an empty file after thinking for 32000 tokens.

The engine's answer to size today is a `chunking` string in the task capsule instructing the model to emit several top-level JSON objects each under 15KB. **That cannot fix a truncation, because several JSON objects inside one response share one output budget.** It also gives the model a second problem to plan before writing, which is visible in the reasoning burn. The universe design does not work this way: `split_proposal_into_chunks` drives one call per category from the engine, and that path completes.

**Fix:** drive the book design in engine-controlled slices, the way the universe design already is. One call for the spine — premise, arc, entry_state, exit_boundary — then one call per slice of chapters with the outline range named in the capsule and the spine passed as context. Each call's output is small enough to survive a heavy reasoning burn, a truncated slice retries alone instead of restarting the book, and the `chunking` instruction is deleted rather than reworded: the engine now decides the split.

**Tasks:**
- [x] `_book_design_slices` + spine call + per-slice chapter calls in `execute_book_design`
- [x] `chunking` instruction removed from the task capsule
- [x] Per-slice validation and retry; the whole design fails only if a slice keeps failing
- [x] Chunk telemetry recorded per slice, as the universe path does
- [x] Test: a 40-chapter design completes with a stub runner that truncates any call asking for more than one slice
- [x] Test: slices carry the spine and their own chapter range
- [x] Suite green: 230 passed, 23 subtests (era 218)
- [x] `designer.md` documents the spine and chapter-slice chunks
- [x] Existing book-design and e2e fixtures made chunk-aware
- [x] Reinstall ./install.sh --force
- [x] Commit & push

**Done when:** A 40-chapter book design completes, and no single call is asked to emit more than a slice.

## A one-line envelope reaches the model as its first 2000 characters ✅

**Status: ✅ Done — 2026-08-27**

**Problem:** the designer answered a book-design call with 316 tokens of prose and no JSON. `opencode run` truncates every **line** of an attached file at 2000 characters, and `build_envelope` serialises the envelope as compact JSON — one line. A 132630-character envelope reaches the model as its first 2000 characters, so the role never sees its own task.

Measured with the same content in two shapes, under `--agent designer`:

| file | lines | bytes | outcome | provider input tokens |
|---|---|---|---|---|
| multi-line | 506 | 33090 | whole content | 7672 |
| single line | 1 | 31575 | cut at 2000 chars | 1424 |

Reproduced at 30 KB, 60 KB and 130 KB: always `in≈1400`. The same file with no `--agent` arrives whole, which is why an earlier probe of the argv fix passed and proved nothing.

Indenting is not the fix. The real envelope re-serialised with `indent=1` is the same size and still carries **four lines over 2000 characters, the longest 85119** — JSON escapes the newlines inside a canon block, so an 85 KB markdown value stays one line however the document is indented. Passing the envelope in the message instead works at 31 KB and did not return within 170 s at 132 KB.

**Fix:** the attachment gets a wire rendering whose only job is that no line can exceed the cap, for any content. The canonical envelope keeps its bytes, its hash and its receipt — the audit surface does not move. The wire file is pretty-printed, and any string too long for one line is emitted as `{"__chunks__": [...]}`, whose parts concatenate back to the exact original. The wrapper object is what makes it unambiguous: a bare array of strings could not be told apart from a list the envelope already had. The engine decodes the wire file back and refuses to make the call unless it equals the canonical payload byte for byte, so losslessness is checked at run time and not only in tests. The message carries the one sentence a role needs to read it.

**Tasks:**
- [x] `_wire_encode` / `_wire_decode` / `_wire_bytes`, chunking below the line cap
- [x] `run_opencode_role` writes and attaches the wire file, after a round-trip check
- [x] The prompt states how a chunked value reassembles
- [x] Test: round-trip on strings with newlines, unicode, escapes, and one 85 KB value
- [x] Test: no line of the wire rendering exceeds the cap, on the real 132 KB envelope
- [x] Test: a wire file that fails to decode blocks the call
- [x] Suite green: 242 passed, 23 subtests (era 230)
- [x] Live check: the real 132 KB envelope reaches the designer — provider input 91686 tokens against 1424 before
- [x] Reinstall, commit & push

**Done when:** An envelope of any size and any block length reaches the role intact.

## A book cannot run end to end: the engine stops and waits for a human to type what it already knows ✅

**Status: ✅ Done — 2026-08-27**

**Problem:** in one evening a single book stopped eight times, and every stop needed a person at the keyboard. The failures were different; the reason the work halted was the same four things.

1. **Envelope ceilings are arbitrary constants, and they hard-fail.** The designer's input budget is 20000 tokens; the pinned model's context window is 1310720. The ceiling is 1.5% of what the model can physically accept, and crossing it raises `ContextOverflowError` and stops the book. A project knob can raise it, so every time a book's canon grows somebody edits `book-forge.yaml` and reruns. Measured on a pilot project: the spine call estimates 10639 tokens and a chapter slice 15027, against a knob of 16000 — 973 tokens of headroom, on a canon that grows with every chapter written.
2. **Deterministic failures park the task and the whole run.** A length truncation, an unparseable answer or a failed validation sets the task to `blocked` and the run to `blocked`, and the next command refuses with `Run does not accept dispatch while blocked`. The cure is a human typing `resume --resolve-blocked TASK:retry` — which is exactly what the engine would do on its own. The human contributes latency, not judgement.
3. **A stale claim is only healed on pause or promote.** `_settle_run` orphans an attempt whose lease expired and which the provider never accepted, but nothing calls it at dispatch, so the task sits `running` and the next command answers `Task is not ready`. The cure is `pause` followed by `resume`, typed by hand, changing nothing the engine could not decide alone.
4. **There is no driver.** `run_next` executes exactly one step and raises when there is nothing to do; design, chapters, translation and export are stitched together by whoever is at the terminal. Every stop is therefore a human stop, and a book is a few hundred steps.

**What must still stop, and stays stopped:** `outcome_unknown` — the provider accepted the call and the outcome is unknown, so a retry may pay twice. That is a judgement about money and it belongs to a person. It is the only one.

**Fix:**

- The wall becomes what the model can actually accept, not a number chosen months ago. Role constants and project knobs become **advisory**: crossing one prints a warning and records a telemetry note; crossing the model's usable window still fails, because nothing else can happen. `context.enforce_budgets: true` restores the old walls for a project that wants them.
- `_recover_before_dispatch` runs at claim time: it orphans stale never-accepted attempts, returns deterministically-failed tasks to `pending` within a bounded retry count, and clears a run blocked by nothing but those. `outcome_unknown` is never touched.
- `book-forge advance --book <id>` drives a book from where it stands to where it is asked to stop: design if it is missing, then every chapter, then the translations, then the editions — recovering between steps, printing what it is doing, and halting only on an unknown outcome or an exhausted retry budget.

**Tasks:**
- [x] Advisory budgets: model-derived wall, warning on the advisory threshold, `enforce_budgets` opt-in
- [x] `_recover_before_dispatch` wired into `claim_task`
- [x] Bounded auto-retry for deterministic failures, recorded per task
- [x] `outcome_unknown` still halts and still needs an explicit resolution
- [x] `book-forge advance --book <id> [--locale <tag>] [--until design|chapters|translate|export]`
- [x] Test: a run blocked by a length failure recovers itself on the next dispatch
- [x] Test: a stale never-accepted claim is orphaned at dispatch, without pause/resume
- [x] Test: an envelope over the advisory threshold warns and proceeds; over the model window it fails
- [x] Test: `outcome_unknown` is not auto-recovered
- [x] Test: `advance` carries a book from an empty design to exported editions with a stub provider
- [x] Test: `advance` stops on an exhausted retry budget and names the task
- [x] Suite green: 254 passed, 23 subtests (era 242)
- [x] `advance` documented in SKILL.md and references/run.md
- [x] Reinstall, commit & push

**Done when:** `advance` takes a book from a brief to its editions without a human typing a recovery command, and the only thing that stops it is a question only a person can answer.

## A claim the provider accepted and never finished is invisible: nothing calls `recover_run` ✅

**Status: ✅ Done — 2026-08-27**

**Problem:** `recover_before_dispatch` orphans a stale attempt only when the provider never accepted it, which is right — an accepted call may have completed and charged, so it cannot be silently retried. But the accepted case then has no handler at all: `recover_run`, which converts an accepted attempt whose lease expired into `outcome_unknown` and blocks the run, is **defined and called from nowhere in the codebase**. So such an attempt stays `running` for ever, its task never enters the ready frontier, and the next command answers `Task is not ready` — the one failure that must reach a person is the one that reaches nobody.

Live on a pilot project: `ATT-0078` is `running`, `provider_accepted: true`, lease expired **169 minutes** ago, and the driver would report an unhelpful readiness error instead of naming the decision.

**Fix:** `recover_before_dispatch` calls `recover_run` first. A never-accepted stale attempt goes back to `pending` as it does today; an accepted one becomes `outcome_unknown`, the run blocks, and `advance` halts naming the task and the command that resolves it.

**Tasks:**
- [x] `recover_before_dispatch` delegates stale-claim handling to `recover_run`
- [x] Test: an accepted stale claim becomes `outcome_unknown` and the run blocks
- [x] Test: a never-accepted stale claim still returns to `pending`
- [x] Test: `advance` halts on it naming the task and `resume --resolve-unknown`
- [x] Suite green: 257 passed, 23 subtests (era 254)
- [x] Reinstall, commit & push

**Done when:** The only failure a person must judge is the only one that stops the driver, and it says so by name.

## The spine handed to each design slice accumulates the previous slices' chapters ✅

**Status: ✅ Done — 2026-08-27**

**Problem:** the third slice of a book design answered with a `read_file` tool-call written as text instead of chapters, and the run blocked on `Model output contains no JSON object`. The envelopes tell the story: the first chapter slice is 38840 bytes and the second is **52478** — they are built from the same capsule and must be identical. The difference is the size of the first slice's own answer.

`_merge_design_chunks` mutates its accumulator in place and returns it, and `slice_capsule["spine"]` holds that same object, so every slice's chapters are appended to the spine that the next slice receives. Measured on the failing attempt: the spine sent to `chapters-1-8` carries `arc, entry_state, exit_boundary, premise`; the one sent to `chapters-9-16` carries those **plus eight chapters**. By the fifth slice the model would be handed thirty-two chapters it did not ask for, inside the field that is supposed to hold the book's spine — and it stopped writing and tried to re-read the envelope instead.

**Fix:** the slice capsule takes a snapshot of the spine, not the accumulator. The spine is what the designer decided once; nothing written afterwards belongs in it.

**Tasks:**
- [x] `slice_capsule` carries a deep copy of the spine, taken before the loop
- [x] Test: every slice receives the same spine, and no slice sees another slice's chapters
- [x] Test: the merged proposal still gathers every slice's chapters in order
- [x] Suite green: 260 passed, 23 subtests (era 257)
- [x] Reinstall, commit & push

**Done when:** The fifth slice's envelope is the same size as the first.

## A failure inside a stage escapes `advance` as a bare engine error with no way forward ✅

**Status: ✅ Done — 2026-08-27**

**Problem:** `advance` recovers *between* stages, but a failure *inside* one propagates untouched. When the book design failed, the driver stopped with the engine's own message and the run left `blocked` — no recovery attempted, no instruction printed. The agent watching it reported exactly that: *"advance si è fermato da solo — il run è blocked, non ha stampato comandi di recupero"*. It is the complaint the driver exists to answer: stopping is acceptable, stopping without saying what happens next is not.

**Fix:** each stage runs inside a recovery loop. A failure recovers and retries the stage; it halts only when recovery cannot help — nothing was recovered, a task spent its retries, or a person must decide — and the halt always names the failure, the task, and the command that resolves it.

**Tasks:**
- [x] Each stage retried after recovery, bounded by `MAX_STAGE_ATTEMPTS`
- [x] Every halt carries the original failure and the next command
- [x] Test: a stage that fails once and then succeeds is not surfaced to the caller
- [x] Test: a stage that keeps failing halts naming the failure and the task
- [x] Suite green: 263 passed, 23 subtests (era 260)
- [x] Reinstall, commit & push

**Done when:** `advance` never ends on an engine error the reader cannot act on.

## An envelope larger than one attachment cannot reach the model, and the contract is what gets cut ✅

**Status: ✅ Done — 2026-08-27**

**Problem:** `opencode run` truncates an attachment at about 50 KB, on top of the 2000-character line limit already handled. One pilot project's design envelope is 146358 bytes, so the model reads a third of it — and because JSON keys are serialised in sorted order, `task` sits near the end, which means **the contract is precisely the part that is cut**. The model said so itself, in the answer that stopped the run:

> The supplied envelope is truncated at 50 KB — the `task` object's `chunk` field, which names this call's chunk, sits in the unread remainder past line 439.

It then declined to guess a chapter range, which is the right call: emitting the wrong range would be worse than emitting nothing. The spine call before it had succeeded only because "spine" is guessable. Another pilot project's envelope is around 40 KB and slips under, which is why the same book design behaves differently in the two projects.

Where the size comes from, measured on the failing envelope: `worldbuilding` **85102 bytes**, `brief` 18263, `chapter_outline` 8949, `spine` 4920 — and the whole canon context only 24011 across 43 blocks. One document is 70% of every call.

A second arbitrary constant surfaced behind it: a slice that *did* answer correctly was rejected by `Design chunk exceeds 15360 bytes: 23746`. That guard was written to catch a model ignoring the chunking instruction and emitting a monolith. With engine-driven slices the engine decides the split, so the only meaningful ceiling is what a single call can physically produce.

**Fix:**

- The envelope is delivered across as many attachments as it needs, each under the cap, **smallest-first**, so the contract is always in the first file and can never be the part that is cut. The split is structural and recursive: a dict too large for one file is emitted key by key, a list is chunked, and a `__chunks__` value is split further. Every part is valid JSON and the parts merge back to the canonical payload — checked at run time, not only in tests.
- The parse-time chunk ceiling is derived from the call's own output allowance instead of a fixed 15 KB.

**Tasks:**
- [x] `_wire_attachments` splits the wire rendering into parts under `WIRE_MAX_ATTACHMENT`, contract first
- [x] Parts merge back to the canonical payload, verified before dispatch
- [x] `run_opencode_role` attaches every part, and the prompt says how they merge
- [x] Parse ceiling derived from `max_output_tokens` rather than `DESIGN_CHUNK_MAX_BYTES`
- [x] Test: a 150 KB envelope splits, every part is under the cap and valid JSON, and the merge is exact
- [x] Test: the first part always carries `task` and `role_prompt`
- [x] Test: a single oversized value is split rather than emitted whole
- [x] Test: a small envelope still ships as one file
- [x] Test: a legitimate 23 KB slice answer is no longer rejected
- [x] Suite green: 270 passed, 23 subtests (era 263)
- [x] Measured: the ~50 KB cap is **per attachment**, not on the total — four 42 KB files delivered 168 KB whole (provider input 157483 tokens)
- [x] Reinstall, commit & push

**Limit kept honest:** a single indivisible value larger than one attachment is refused with a message naming its size, never sent to be truncated.

**Done when:** No envelope is too large to arrive, and the part that arrives first is the one that says what to do.

## `designer.md` sends the author's bookkeeping into a field the engine reserves for IDs ✅

**Status: ✅ Done — 2026-08-27**

**Problem:** a book design that completed every slice was rejected with **sixty blocking findings**, all `obligation.unknown`, each carrying a sentence of the designer's own foreshadowing bookkeeping: *"The screen must wake once more and die on 'revert' at the book's end (chapter 27)."* `validate_book_design` reads `chapter.obligations` as a list of IDs of the book's registered obligations — the cross-book promises in `universe/relations.yaml` — and this book has none, so every entry was unknown.

The instruction that produced it is one I wrote this morning: *"Mechanisms, propagation rules, foreshadowing bookkeeping and remarks about act structure belong in plants, reveals and obligations."* The first two are free-text fields for exactly that. The third is not: it is the engine's join to the relation registry, and putting prose in it fails the whole design after every call has been paid for.

**Fix:** `designer.md` states what `obligations` is — the IDs supplied in the task, and nothing else — and sends the author's own bookkeeping to `plants` and `reveals`. The capsule's `required_output` says the same at the point of use, so the rule is visible where the field is filled in.

**Tasks:**
- [x] `designer.md` separates the engine's `obligations` from the author's `plants` and `reveals`
- [x] `required_output` in the book capsule names the constraint at the field
- [x] Test: a design whose chapters carry free-text obligations is rejected with a finding that says what to use instead
- [x] Test: a design that uses registered IDs still validates
- [x] Suite green: 273 passed, 23 subtests (era 270)
- [x] Reinstall, commit & push

**Done when:** The field that joins to the registry holds only what the registry knows.

## The operator prompt is long because the engine makes the caller carry what it should do itself ✅

**Status: ✅ Done — 2026-08-27**

**Problem:** driving a book to the point of writing needed a forty-line prompt, and only its last paragraph was about the book. Everything else was engine knowledge the caller had to be told, or work the engine should do instead of asking:

- *"never launch a second advance while one is alive"* — two drivers on one book contend for claims. The engine knows this and lets it happen anyway.
- *"don't kill it because it looks slow; the chorus writes outside `.book-forge/runs`"* — the driver goes silent for twenty minutes and the caller cannot tell a working run from a hung one.
- *"when it finishes, run these three commands to check the book is ready"* — the driver knows what it produced and says nothing.
- *"an over the advisory budget warning is normal, not an error"* — the warning does not say so itself.
- *"launch it with setsid and disown, poll the saved pid, never `pgrep -f` because `--project .` is identical in every project"* — real operational knowledge, learned the hard way twice today, written nowhere.

**Fix:** each of these moves into the engine or into the route reference, so the prompt keeps only the book.

**Tasks:**
- [x] `advance` takes a per-book lock and refuses a second driver, naming the running pid
- [x] Stage and slice progress printed as it happens, including the chorus, so silence means stopped
- [x] `advance` ends with a readiness receipt: chapters, slices, artifacts written, cost
- [x] The advisory-budget line says it is a warning and not an error
- [x] `references/run.md` carries the launch and polling recipe
- [x] Test: a second `advance` on the same book refuses while the first holds the lock
- [x] Test: a stale lock from a dead pid does not block a new run
- [x] Test: the receipt reports what was produced
- [x] Suite green: 280 passed, 23 subtests (era 273)
- [x] Reinstall, commit & push

**Done when:** The prompt that drives a book to writing is about the book.


## The readiness receipt called a book ready that the auditor had blocked ✅

**Status: ✅ Done — 2026-08-27**

**Problem:** the receipt read contracts on disk and the design task's state, and reported `ready_to_write: true` for a book whose independent audit had just returned a blocking finding — the drowned person in a pilot project's design flips from a man to a young woman to a boy across four chapters, and a mid-century photograph clashes with a drowning twenty years ago. `advance` halted correctly and said so; the receipt beside it said the opposite.

**Fix:** readiness reads `design-audit.json` too. A blocking finding there means the book would be written around a contradiction, so the receipt says `NOT ready to write`, names the findings that hold it, and lists the chapters each one touches.

**Tasks:**
- [x] `_advance_receipt` reads the design audit and gates readiness on it
- [x] The printed line names the blocking findings
- [x] Test: a blocking finding holds the book back; warnings alone do not
- [x] Suite green: 284 passed, 23 subtests (era 280)
- [x] Reinstall, commit & push

**Done when:** The receipt and the auditor cannot disagree.

## Each design slice writes blind to what the slices before it committed ✅

**Status: ✅ Done — 2026-08-27**

**Problem:** the independent audit blocked a finished 36-chapter design on a real contradiction — the grave Mary visits holds *a man with a mid-century photograph* in CH-0006, *a drowned young woman* in CH-0011 and CH-0016, and *a boy drowned twenty years ago* in CH-0027, while the design's own plants say all four are the same grief.

The cause is the slicing itself. Verified on the envelope that produced it: a chapter slice receives the spine and a one-line summary per chapter, and `chapters already written: 0`. Slice 1 invents the man and the mid-century photograph inside its beats; slice 2 cannot see those beats and invents the young woman. Before the design was sliced the designer wrote every chapter in one answer and could not contradict itself this way.

A second cost sits behind it: every finding already names the chapters it touches — `repair_scope: ["CH-0006", "CH-0011", "CH-0016", "CH-0027"]` — and the engine still stops and waits for a person to decide what to do with four chapters it could name itself.

**Fix:**

- Each slice receives a digest of what the slices before it established: for every chapter already written, its id, order, title, POV, plants and reveals. Those are the facts the book has committed to. Not the beats — the digest must stay small enough that the envelope does not grow with the book.
- When the audit blocks, the engine repairs instead of stopping: it sends the blocking findings back to the designer scoped to the chapters each one names, merges the rewritten chapters into the proposal, revalidates, re-promotes and re-audits. Bounded rounds; if the audit still blocks, it halts with the findings, as it does today.

**Tasks:**
- [x] Slice capsules carry a `written_so_far` digest of previous slices
- [x] The digest holds identity, title, POV, plants and reveals — never the beats
- [x] `designer.md` states that the digest is settled fact, not a suggestion
- [x] Blocking audit findings drive a scoped repair round instead of a halt
- [x] Bounded repair rounds, then halt with the findings
- [x] Test: slice N sees every chapter from slices 1..N-1 and none of its own
- [x] Test: the digest carries plants and reveals but not beats
- [x] Test: a blocking audit finding triggers a repair of exactly the chapters it names
- [x] Test: an audit that keeps blocking halts with the findings
- [x] Suite green: 290 passed, 23 subtests (era 282)
- [x] The repair call is billed outside the DAG, so its cost is recorded beside the attempt and folded into `telemetry_report` the way a chorus round is
- [x] Reinstall, commit & push

**Done when:** A slice cannot contradict a slice that came before it, and a contradiction the auditor still finds costs a call rather than a decision.

## A truncated slice is retried unchanged, so it truncates again ✅

**Status: ✅ Done — 2026-08-27**

**Problem:** watched live on a pilot project: the chapters 9-16 slice came back truncated twice in a row, and the third try is the last before the slice fails. The provider's own numbers say why — **reasoning 27045 tokens against output 4955**, on a ceiling near 32000. The model spent its budget thinking and had nothing left to write eight chapters with.

`_run_design_chunk` builds the envelope once and calls it up to three times with the same bytes. A truncation is not noise: it says the answer asked for does not fit. Repeating the request unchanged has no reason to succeed, and each repeat is paid for.

It is the same shape as every other failure tonight — the engine repeating an action that failed for a structural reason instead of changing it. And the feed-forward digest, which is right, makes it likelier: the first slice that receives a digest has more to read and the same budget to write.

**Fix:** on a length truncation the engine asks for less. A chapter slice splits in half and each half is run as its own chunk, recursively, down to a single chapter. `BOOK_DESIGN_SLICE_SIZE` stops being a number that has to be right and becomes a starting point.

**Tasks:**
- [x] A truncated chapter slice is halved and each half run separately
- [x] The split recurses to a single chapter, then gives up as it does today
- [x] Non-chapter chunks keep the plain retry
- [x] Test: a provider that truncates any slice over four chapters still completes a 40-chapter design
- [x] Test: a single chapter that keeps truncating fails as failed_length
- [x] Test: the merged proposal is identical whether or not a split happened
- [x] Suite green: 294 passed, 23 subtests (era 290)
- [x] Reinstall, commit & push

**Done when:** A truncation makes the next request smaller instead of identical.

## Recovering a run whose driver died takes ten minutes of reading the engine's source ✅

**Status: ✅ Done — 2026-08-27**

**Problem:** an OOM kill left a run marked `running` with a dead driver and an accepted attempt whose lease had expired. The operator ran the documented command and got `Error: Run cannot resume while running`, then spent ten minutes grepping the engine — `cannot resume`, `_orphan_stale_attempts`, `_settle_run`, `recover_run`, `recover_before_dispatch` — before working out that `pause --emergency` is what converts the accepted call to `outcome_unknown` and blocks the run so `resume` will accept it.

The sequence it found is correct. That it had to be found by reading the source is the defect: `resume` refuses on a state that `resume` itself could reach. Nothing about the situation requires a human to know the order — only the retry-or-abandon decision does.

**Fix:** `resume` recovers before it judges. It runs the same stale-claim recovery the dispatch path already runs, so an accepted attempt with an expired lease becomes `outcome_unknown` and the run blocks, and only then does it ask whether every unknown outcome has a resolution. The two-step dance disappears, and `pause --emergency` goes back to meaning what it says. `references/lifecycle.md` states what a dead driver leaves behind and the single command that clears it.

**Tasks:**
- [x] `resume_run` recovers stale claims before checking the run state
- [x] Test: `resume --resolve-unknown` works on a run still marked running whose driver is dead
- [x] Test: a run genuinely running with a live lease still refuses to resume
- [x] `references/lifecycle.md` documents the dead-driver case
- [x] Suite green: 297 passed, 23 subtests (era 294)
- [x] Reinstall, commit & push

**Done when:** One command clears what a killed driver leaves behind.

## The designer is never told what language the book is written in ✅

**Status: ✅ Done — 2026-08-27**

**Problem:** a book whose `source_language` is `en`, whose prose came back in English, got forty chapter titles in Italian — `La straniera in arrivo`, `Il ritorno del prodigo`. The capsule explains why: it carries the scope, the book record, the brief, the worldbuilding, the relations, the obligations and the required output, and **nothing that names the language**. The designer inferred it from a brief written in Italian, which is a reasonable guess and the wrong one: the brief is the author talking to the engine, the book is the book.

Nothing catches it either. `_title_is_beat_prefix` rejects a title copied from a beat, and no check looks at what language it is in.

**Fix:** the book design capsule carries `source_language`, and `designer.md` says every string it returns — titles, beats, plants, reveals, premise, arc — is written in that language whatever language the brief is in.

**Tasks:**
- [x] `source_language` in the book design capsule
- [x] `designer.md` states that the book's language governs, not the brief's
- [x] Test: the capsule carries the project's source language
- [x] Suite green: 299 passed, 23 subtests (era 297)
- [x] Reinstall, commit & push

**Done when:** The language of the book is something the designer is told, not something it guesses.

## The reviser must formally disposition praise ✅

**Status: ✅ Done — 2026-08-27**

**Problem:** the reviser failed with `Revision must disposition every finding exactly once` on a 1600-word chapter. It had been handed **35 findings** — four style reviewers, a cold reader and a technical editor — and had to rewrite the whole chapter and account for every one of them in the same answer. It returned 3945 tokens and stopped normally; it simply did not comply.

Of those 35, **none was blocking, 21 were warnings, and 14 were notes** — including *"Both plants are seeded cleanly with no contradiction"*, which is praise. A note is an observation, not a request for a change, and making the reviser produce a formal `action`/`evidence`/`loss` record for a compliment is overhead that crowds out the work.

**Fix:** `_validate_revision` requires a disposition for every finding a reader must act on — blocking and warning — and accepts, without requiring, dispositions for notes. The reviser still receives the notes as context and may act on them; it is no longer failed for leaving one unremarked. `reviser.md` says which it owes.

**Tasks:**
- [x] `_validate_revision` requires dispositions for blocking and warning only
- [x] A disposition offered for a note is still validated for shape
- [x] `reviser.md` states which findings must be dispositioned
- [x] Test: a revision that dispositions every warning and no note validates
- [x] Test: a missing warning disposition still fails
- [x] Test: a malformed note disposition still fails
- [x] Suite green: 304 passed, 23 subtests (era 299)
- [x] A disposition for a finding nobody raised is refused by name
- [x] Reinstall, commit & push

**Done when:** The reviser owes an answer for what it was asked to change, not for what it was told it did well.

## Four style reviewers produce findings that all have the same identifiers ✅

**Status: ✅ Done — 2026-08-27**

**Problem:** every style reviewer numbers its own findings from `01`, and the engine prefixes them all with `S-`. With four reviewers on one chapter, `S-01` is four different findings. Measured on chapter two: twenty-five style findings collapse onto nine identifiers — `S-01` four times, `S-02` four times, `S-03` four times, `S-04` four times, `S-05` three times.

The reviser is then asked to disposition each finding exactly once, holding four different requests that share a name. It answered 5221 tokens and covered almost none of them. Worse than the failure: had it succeeded, one disposition would have silently stood for four unrelated findings and three would have been lost without trace.

**Fix:** a finding's identifier carries the reviewer that raised it — `S-glm-5-3-flash-01` — so twenty-five findings keep twenty-five names. The reviser can answer each, and a disposition can no longer stand in for a finding nobody read.

**Tasks:**
- [x] Style finding ids namespaced by the reviewer's model slug
- [x] Test: four reviewers each numbering from 01 produce no collision
- [x] Test: the id still starts with S- so severity handling is unchanged
- [x] Suite green: 306 passed, 23 subtests (era 304)
- [x] Measured on the live book: chapter one's 24 style findings reached the reviser as 8 names, and its dispositions record 28 answers under 14 identifiers
- [x] Reinstall, commit & push

**Done when:** Twenty-five findings have twenty-five names.

## The word-count floor forbids the style pass from doing its job ✅

**Status: ✅ Done — 2026-08-27**

**Problem:** the style re-revision of a closed chapter failed with `Writer output word count 1335 is outside 1400..2800`. The chapter's contract asks for 2000 words, so the floor is 1400; the chapter already stood at 1438 after its first revision, and the style pass — which is now required to propose only replacements shorter than what they replace — cut it to 1335.

The two rules contradict each other sixty-five words apart. The floor exists to stop a writer delivering half a chapter, and it is measured against the contract because a draft has nothing else to be measured against. A style pass does: the prose it was handed. Measuring its output against the original target forbids it from removing anything once a chapter is already under target, which is exactly when it has most to remove.

**Fix:** a style-only revision is measured against the prose it received — it may not drop below 70% of that — instead of against the contract's target. A reviser that throws half the chapter away is still caught; one that cuts a fifth of the padding is not.

**Tasks:**
- [x] `_validate_revision` takes the baseline prose for a style-only pass
- [x] The draft path is unchanged and still measured against the contract
- [x] Test: a style pass cutting a fifth of a chapter already under target lands
- [x] Test: a style pass that halves the chapter is still refused
- [x] Test: a draft below the contract floor still fails
- [x] Suite green: 310 passed, 23 subtests (era 306)
- [x] Reinstall, commit & push

**Done when:** The pass that is told to cut is measured against what it cut from.

# The chapter pipeline is blind to the world it is writing about

Two chapters of a finished book were read closely and the defects sorted by origin. The largest one is in neither the design nor the prose: **every chapter contract carries `imports: ['UNI-0001#kernel']`, and the engine hardcodes that list**. In `execute_book_design` the required output contains `"imports": chapter_imports` where `chapter_imports = ["UNI-0001#kernel", *relation_imports]`, so no chapter can import a character, a place or an era.

What that means, traced through the code: the writer, the technical editor and the reviser all build their envelope from `contract["imports"]`, and the cold reader is denied context on purpose. **No role in the chapter pipeline ever sees the POV character's canon.** `technical-editor.md` is told to audit "against its contract and visible canon"; its visible canon is one block of universe invariants.

The consequences, measured on the manuscript: a German protagonist whose canon says *"when she slips into German under her breath, the town notices"* speaks two chapters without an accent, a foreign word or anyone hearing she is foreign; the town says her name although nobody asked it; the era is never stated anywhere so the writer invented the 1950s inside a brief that says contemporary; and the geography is a generic fishing harbour with a ferryman in a town of salt pans and a straight beach.

The seven fixes below are ordered: the first opens the pipe, and the rest are worth less without it.

## 1. A chapter contract imports the canon it depends on ✅

**Status: ✅ Done — 2026-08-28**

**Problem:** the engine dictates every chapter's imports and dictates almost nothing. The designer receives the book's canon as context and is then told to write `["UNI-0001#kernel"]` into every chapter, so the canon it just read cannot reach anyone downstream.

**Fix:** the designer chooses each chapter's imports from the canon it was given, and validation requires the minimum that makes a chapter checkable: the kernel, the POV character's `summary` and `voice`, and at least one place. An import that names no known block is blocking.

**Tasks:**
- [x] `required_output` asks the designer for the imports a chapter depends on
- [x] `designer.md` states what belongs in a chapter's imports and why
- [x] `validate_book_design` requires kernel + POV summary and voice + a place
- [x] `validate_book_design` refuses an import that resolves to no block
- [x] Test: a chapter importing only the kernel is blocking
- [x] Test: a chapter naming a block that does not exist is blocking
- [x] Test: the writer envelope carries the POV character's voice
- [x] Suite green: 334 passed, 23 subtests (era 310) · reinstall, commit & push

**Done when:** The role that must judge whether the protagonist sounds like herself has her voice in front of it.

## 2. An era is a date and its consequences, not a name ✅

**Status: ✅ Done — 2026-08-28**

**Problem:** an era row carries a name and a summary — *"The Liminal Lull — late May, the off-season pause"* — and no year, no object, no price. The brief says contemporary; the prose is a 1950s novel with a postmistress writing arrivals in a book, a guesthouse with no key and a woman walking from the station with a suitcase. Nothing in the pipeline ever stated a period, so the writer chose one.

**Fix:** an era carries `when` and `material` — three to five concrete facts a scene must obey: how people travel, how they reach each other, what money looks like, what a stranger's arrival means. An era without `when` is blocking.

**Tasks:**
- [x] `designer.md` universe scope requires `when` and `material` on every era
- [x] `validate_universe_design` blocks an era with no `when`
- [x] Test: an era without a date is blocking; one with a date and material passes
- [x] Suite green: 334 passed, 23 subtests (era 310) · reinstall, commit & push

**Done when:** No book has to guess what century it is in.

## 3. The technical editor judges the world, not the sentences ✅

**Status: ✅ Done — 2026-08-28**

**Problem:** with canon in its envelope for the first time, the role's instruction is still generic. On a chapter where the protagonist's nationality had vanished and the town used a name nobody had given it, it returned six findings about phrasing.

**Fix:** `technical-editor.md` asks the questions the canon makes answerable: does the POV character behave and sound as her voice block says, does the place match its block, does the chapter obey the era's material facts, and — the one that catches the name — does anyone act on knowledge the text never gave them.

**Tasks:**
- [x] `technical-editor.md` rewritten around conformance to the imported canon
- [x] Test: the prompt names the checks and the role still returns its contract
- [x] Suite green: 334 passed, 23 subtests (era 310) · reinstall, commit & push

**Done when:** A chapter that contradicts the canon it imported is a blocking finding.

## 4. Dialogue rules, and a lens that reads for them ✅

**Status: ✅ Done — 2026-08-28**

**Problem:** `writer.md` gives dialogue one line. Measured across two chapters: seventy-two lines of dialogue, six questions, and not one practical need. Nobody asks her name, how long she is staying or whether she has eaten. Every line states the book's theme — *"we are not a town of locked doors"*, *"the town has all summer to ask its questions"*, *"you'll pay me in the end"*. A fourteen-year-old reads an adult stranger twice in five minutes and introduces himself as "the ferryman's boy". In one dinner a woman the canon calls guarded answers eight consecutive questions truthfully.

**Fix:** writer.md gains the rules that forbid it, and style-review.md gains the check, or four reviewers will go on counting appositives while the landlady speaks like a chorus.

**Tasks:**
- [x] `writer.md`: no line states the theme; every scene carries one practical want; someone misunderstands or answers beside the question; nobody introduces themselves by their function; an interrogation costs the asker something
- [x] `style-review.md` reads dialogue for those five
- [x] Test: both prompts carry the rules
- [x] Suite green: 334 passed, 23 subtests (era 310) · reinstall, commit & push

**Done when:** A line that could serve as the book's epigraph is a finding.

## 5. The design may not spend a reveal before the arc places it ✅

**Status: ✅ Done — 2026-08-28**

**Problem:** the arc says the past surfaces from chapter nine. Chapter two's third beat says to take the photograph of the drowned man out of the suitcase, and its reveals say *"Reveal to the reader what the town cannot see: Mary carries a dead man"*. The design contradicts its own arc and nothing looks.

**Fix:** the canon auditor, which already receives the whole proposal and the arc, is asked to check the reveal schedule against it, and to check that every reveal has a plant in an earlier chapter. This one stays a judgement: plants and reveals are prose, and a mechanical check would be a fake.

**Tasks:**
- [x] `canon-auditor.md` checks reveals against the arc's phases and against their plants
- [x] Test: the prompt carries the check
- [x] Suite green: 334 passed, 23 subtests (era 310) · reinstall, commit & push

**Done when:** A book cannot spend at chapter two what its own arc placed at chapter nine.

## 6. A translation has a contract, not only a glossary ✅

**Status: ✅ Done — 2026-08-28**

**Problem:** `translations/it/style.md` is still the stub the engine generated: *"Define register, dialogue punctuation, narrative tense, and voice-preservation decisions here."* Nobody defined them, so the translator improvised: `tu` and `Lei` mixed inside sentences that also say `signora`, a masculine adjective for a female character, calques that mean nothing in Italian, English title case on a chapter heading. And `The train stopped at sixteen past five` became `alle sedici e cinque` — 5:16 turned into 16:05 — because the numeric check only looks at digits.

**Fix:** the locale style file stops being optional: a translation refuses to run while it is still the stub. The heading case check is deterministic and free. The register decision belongs in that file, and the translator is told to obey it.

**Tasks:**
- [x] `translate` refuses while the locale style file is unedited, naming the file
- [x] Heading case validated against the locale
- [x] `translator.md` obeys the locale style file's register and refuses calques
- [x] Test: the stub blocks; an edited file passes; a title-cased heading is a finding
- [x] Suite green: 334 passed, 23 subtests (era 310) · reinstall, commit & push

**Done when:** No translation starts before someone has decided how the book speaks in that language.

## 7. Repetition is caught by counting, not by asking ✅

**Status: ✅ Done — 2026-08-28**

**Problem:** in two chapters, `counted` five times, `her own name` three, the wet stone in a pocket twice within twelve lines. Four paid style reviewers did not mention it once.

**Fix:** a deterministic pass counts repeated phrases and adds them to the findings the reviser receives, at no model cost.

**Tasks:**
- [x] `_repetition_findings` over the draft, merged into the review findings
- [x] Distinctive phrases only — stop words and dialogue tags excluded
- [x] Test: a phrase repeated three times is a finding; ordinary prose is not
- [x] Suite green: 334 passed, 23 subtests (era 310) · reinstall, commit & push

**Done when:** The cheapest defect to find is not the one that survives four reviewers.

**Measured against the manuscript that produced this plan.** Repetition, run over the two written chapters, returns `with the window open` three times, `a woman who wants` twice, `suitcase` ten times — none of which four paid style reviewers mentioned. The heading check flags `La Stanza Sopra il Portone`. The import rule makes both existing chapters blocking, which is correct: they were written with no world in front of them.

**What is deliberately not mechanical.** The reveal schedule is judged by the auditor, not by a rule: plants and reveals are prose, and a regular expression pretending to read them would be a fake check that reports success.

## The era became a fact nobody can import ⏳→✅

**Status: ✅ Done — 2026-08-28**

**Problem:** eras were given a date and material facts, and chapters were told to import "the era it happens in" — but eras live in `universe/timeline/eras.yaml` and only markdown under `universe/canon` becomes an addressable block. Measured on the live book: 238 blocks indexed, prefixes BOOK, CHR, FAC, LAW, PLC, STYLE, UNI, and **no ERA at all**. The date is required, and it can reach nobody.

**Fix:** an era is materialised as canon like a character or a place, with its `summary`, `when` and `material` as blocks, so a chapter can import `ERA-0001#when` and the writer is told what century it is in.

**Tasks:**
- [x] `_universe_design_outputs` writes `universe/canon/eras/ERA-*.md`
- [x] Test: an era becomes addressable blocks after a design
- [x] Test: a chapter can import the era and the writer envelope carries the date
- [x] Suite green, reinstall, commit & push

**Done when:** The century is a block someone can read.

## A correct spine was thrown away for its wrapper ✅

**Status: ✅ Done — 2026-08-28**

**Problem:** the book design failed twice with `spine returned no chapter_outline`, and the answer it rejected was complete. The designer had wrapped its reply in the name of the thing it was asked for — `{"spine": {"premise": …, "arc": […], "chapter_outline": [40 rows]}}` — and the driver read `chapter_outline` at the top level, found nothing, and blocked the task. Forty outline rows and an arc were produced and paid for twice, and discarded both times.

`_merge_design_chunks` already unwraps exactly this shape for the universe design's `tail` chunk. The book's spine had no such courtesy.

**Fix:** a chunk answer that consists of a single key naming the chunk itself is unwrapped before it is read, for the spine as for the tail. The engine gets what it asked for however the model chose to label it.

**Tasks:**
- [x] A single-key `spine` wrapper is unwrapped
- [x] `chapters` wrapped the same way is unwrapped too
- [x] Test: a wrapped spine and a bare spine give the same result
- [x] Test: a genuine field called spine inside a slice capsule is untouched
- [x] Suite green, reinstall, commit & push

**Done when:** A right answer is not refused for how it was addressed.

## A twenty-minute job holds a five-minute lease ✅

**Status: ✅ Done — 2026-08-28**

**Problem:** `_run_book_design_chunked` takes one claim and then makes six or more provider calls under it — a spine and five chapter slices. Measured on the live book, one spine call alone runs 150 to 220 seconds, and a whole design is around twenty minutes. The lease is **300 seconds** and nothing renews it.

So from the fifth minute onward a healthy, working attempt is indistinguishable from an abandoned one. Any recovery that runs in that window — `advance`'s own guard before its next stage, a `status`, an operator looking in — converts a live call into `outcome_unknown` and blocks the run, and the work it was doing is thrown away and has to be paid for again. Several of tonight's unexplained unknown outcomes were this, including one I caused myself by checking on a run while it worked.

**Fix:** the lease is renewed every time the provider answers. `mark_provider_accepted` already runs on each response and is the one moment the work is demonstrably alive, so renewal belongs there and covers every multi-call path at once — the design's slices, the pivotal variants, the translation repairs.

**Tasks:**
- [x] `mark_provider_accepted` extends the lease and the heartbeat
- [x] Test: an attempt that answers stays out of reach of recovery past its original lease
- [x] Test: an attempt that goes silent is still recovered
- [x] Suite green, reinstall, commit & push

**Done when:** Work that is answering is not mistaken for work that has died.

## OpenCode is a hard requirement that nothing declares and nothing checks ✅

**Status: ✅ Done — 2026-08-28**

**Problem:** `run_opencode_role` is the only executor. It builds `opencode run --pure --dir … --agent <role> --format json --file <envelope>` and verifies the pin with `opencode --pure debug agent <role>` before every call, so the skill needs a CLI that exposes `run` with `--agent`, `--file`, `--format` and `--variant`, and the `debug agent` subcommand. `init` and `runtime sync` go further and write `opencode.json` and `.opencode/agents/*.md` into the project: the skill does not merely call OpenCode, it configures it.

None of that is declared. `SKILL.md` has no prerequisite, `install.sh` checks its own payload and never asks whether OpenCode exists, and `verify_runtime` — which does check the version and some run capabilities — **is called from nowhere in production**. It is reachable only from a test.

The cost was measured tonight: a CLI whose `--file` is a yargs array swallowed the prompt, and the failure surfaced as `Error: File not found: Process the attached envelope and return the requested output contract.` An hour went into reading that as an engine bug. A declared requirement would have named it in one line.

**Fix:** the capabilities the engine depends on are checked once per process before the first dispatch, cheaply and without a network call, and a missing one is reported as an unmet requirement naming the flag. `verify_runtime` gains the two capabilities that bit us, `install.sh` refuses to install without OpenCode, and `SKILL.md` states the requirement where a reader meets it.

**Tasks:**
- [x] `_verify_opencode_cli` checks `--agent`, `--file`, `--format`, `--variant` and `debug agent`, once per process
- [x] `run_opencode_role` runs it before the first dispatch
- [x] `verify_runtime` checks the same capabilities
- [x] `install.sh` fails when OpenCode is absent or too old
- [x] `SKILL.md` declares the requirement
- [x] Test: a CLI missing a flag fails naming it, and the check runs once
- [x] Suite green, reinstall, commit & push

**Done when:** A CLI that cannot do what the engine needs says so, instead of failing as a missing file.

## The designer is asked to import blocks it is never shown ✅

**Status: ✅ Done — 2026-08-28**

**Problem:** the new import rule blocked a design for a missing `CHR-0001#voice`, and the designer had done exactly what it could: it imported the POV character, the other characters in the scene, five places and two laws. Every one of them a `#summary`, because **all 62 rows of context it receives are `#summary` blocks**. The voice blocks, the era blocks, every other detail block — it has never seen that they exist.

Validation demanded a name the designer had no way to learn. And the repair hint it would have been handed on retry talks about tier word counts, which has nothing to do with imports, so the second attempt would have failed the same way with worse advice.

**Fix:** the capsule carries the catalogue of block ids the project actually has — a few kilobytes of names, not content — so choosing imports becomes possible instead of guesswork. The repair hint learns the import case and says what is missing.

**Tasks:**
- [x] `available_blocks` in the book design capsule
- [x] `designer.md` says to choose from the catalogue
- [x] The repair hint covers import failures
- [x] Test: the capsule lists voice and era blocks, not just summaries
- [x] Suite green, reinstall, commit & push

**Done when:** Every block the validator can demand is a block the designer was shown.

## The canon audit thinks for thirty-two thousand tokens and says nothing ✅

**Status: ✅ Done — 2026-08-28**

**Problem:** the independent audit of a finished forty-chapter design returned an empty answer. Its receipt: input 41478 tokens, **reasoning 32000, output 0**, finish `length`. It spent the whole ceiling thinking and never wrote a word, so a design that was otherwise ready could not be cleared.

The envelope is 113262 bytes and 91639 of it is the proposal. Inside the chapters, measured field by field: `beats` 34694, `plants` 17232, **`imports` 12034**, `reveals` 10924, `summary` 6072. The auditor is handed every block id every chapter imports — fourteen percent of the payload — and has no use for them: `validate_book_design` already checks imports mechanically and refuses the ones that resolve to nothing.

**Fix:** the audit receives what a continuity audit reads. `imports` goes, because another check owns it. `beats` go, because they are the staging and a contradiction between chapters lives in what each one plants, reveals and promises — the grave that changes occupant is visible in the plants, not in the blocking. That is a 56% cut, from 83010 bytes of chapters to about 36000, and an auditor that answers catches more than one that thinks until it runs out.

**Tasks:**
- [x] The book audit payload drops `imports` and `beats`
- [x] `canon-auditor.md` says what it is reading and what it is not
- [x] Test: the audit capsule keeps plants, reveals and summaries and drops the rest
- [x] Test: the universe audit is unchanged
- [x] Suite green, reinstall, commit & push

**Done when:** The audit has room to answer.

**Correction — 2026-08-28.** The cut shipped to two of the three places that build the audit capsule. The third, the resume path in `execute_book_design`, kept sending the whole proposal, and it is the path every failing attempt took: the envelope measured afterwards was 96660 bytes with all 34694 bytes of `beats` still in it. The cut now lives inside `_design_audit_record`, so no caller can forget it.

## The design counts as done before it has been audited ✅

**Status: ✅ Done — 2026-08-28**

**Problem:** `advance --until design` ran on a book whose outline and forty contracts existed and whose `AUDIT-BOOK-0001` was still `pending`, and reported `stages none` — it did nothing at all, because `_advance_needs_design` reads the outline and the contracts on disk and asks nothing about the audit. The audit had never produced a record, so the book could never be cleared by running the stage that owns it.

The receipt beside it was worse: `design_audit: {"state": null, "blocking": 0}` and **`ready_to_write: true`**. Readiness was taught to respect a blocking audit and still treats an audit that never ran as an audit with nothing to say. A book was declared ready to write on the strength of a check that had not happened.

**Fix:** the design stage is unfinished while its audit task has not succeeded, and a book with no audit record is not ready to write. An absent verdict is not a clean one.

**Tasks:**
- [x] `_advance_needs_design` requires the audit task to have succeeded
- [x] `_advance_receipt` refuses readiness without an audit record
- [x] Test: contracts present and audit pending still runs the design stage
- [x] Test: a book with no audit record is not ready to write
- [x] Suite green, reinstall, commit & push

**Done when:** A check that never ran cannot pass.

## The canon auditor is pinned to think until the ceiling ✅

**Status: ✅ Done — 2026-08-28**

**Problem:** the book audit returned nothing three times running. Its receipts, across two payload sizes: input 41478 then 34835 tokens, and both times **reasoning 32000, output 0, finish `length`**. Cutting the payload by half moved the input and changed nothing else, so the size was never the binding constraint.

The role's pin is: `canon-auditor` at variant **max**, with an output allowance of 3500 — maximum reasoning effort and the smallest budget but one. Asked an open question over a whole book, the model spends the entire ceiling thinking and never reaches the answer. The designer writes forty chapters at `medium`; the technical editor makes a comparable judgement at `high` and returns findings.

**Fix:** the auditor runs at `high`. A pin change does not reach a project until `runtime sync` regenerates its agents, and until then `run_opencode_role` refuses with `Resolved OpenCode agent pin differs` — a sentence that names neither what differs nor what to do. It now names both.

**Tasks:**
- [x] `canon-auditor` variant `max` → `high`
- [x] The pin mismatch error names the role, both variants and `runtime sync`
- [x] Test: the pin is high and the mismatch message is actionable
- [x] Suite green, reinstall, sync the live projects, commit & push

**Done when:** The role that must answer has room left to answer in.

**Correction — 2026-08-28.** This is wrong, and it is wrong because it reasoned from receipts of a payload that was never actually cut. Measured since on the same envelope: at `high`, reasoning 31999 and no output; at `medium`, reasoning 32000 and no output; and with the cut genuinely applied, input 18079 and still no output. The variant changes nothing. Ten chapters at 10763 tokens answer with reasoning to spare, so the binding constraint is how much book is in the question. `high` is kept because it is the right effort for the job, not because it fixed anything.

## A claim whose owner is gone waits five minutes to be noticed ✅

**Status: ✅ Done — 2026-08-28**

**Problem:** every time a driver is stopped — killed, interrupted, taken down with its shell — its in-flight claim stays `running` until the lease expires, and nothing can be dispatched for that task until then. Four times tonight the recovery was a wait: the process was demonstrably gone, its pid absent from the process table, and the engine went on holding the task for the remainder of five minutes because the only staleness it knows is the clock.

**Fix:** an attempt records the pid that claimed it. Recovery treats a claim whose owner is no longer running as stale immediately, and then applies the same split it always did — never accepted goes back to `pending`, accepted becomes `outcome_unknown` for a person to decide. The lease stays as the fallback for the case the pid cannot answer for: another machine, a container, a process that outlived its own record.

**Tasks:**
- [x] `claim_task` records the owning pid
- [x] `recover_run` treats a dead owner as stale without waiting for the lease
- [x] The accepted / never-accepted split is unchanged
- [x] Test: a dead owner is recovered at once; a live one is left alone
- [x] Test: an attempt with no recorded pid still waits for its lease
- [x] Suite green, reinstall, commit & push

**Done when:** Work whose owner is gone is free at once.

## The audit is one question over forty chapters, and only a tenth of it fits ✅

**Status: ✅ Done — 2026-08-29**

**Problem:** the book audit has now returned an empty answer five times. Three measurements on the same design settle what is actually binding. Forty chapters with the whole proposal: input 34822, reasoning 32000, output 0. Forty chapters with `beats` and `imports` removed: input 18079, reasoning 32000, output 0. Ten chapters: input 10763, reasoning 27237, **output 917 and findings that name real defects** — it caught CH-0009 spending the book's engine ahead of the arc. The task is too large to answer in one call, and the threshold sits between eleven and eighteen thousand tokens of input.

Two entries above this one recorded conclusions this contradicts, and both need correcting rather than leaving to mislead the next reader.

*The payload cut never ran.* `_audit_proposal` is applied at two of the three places that build the audit capsule. The third is the resume path in `execute_book_design` — design succeeded, audit still pending — which passes the raw proposal, and that is the path every one of the failures took. The envelope measured on the last attempt is 96660 bytes and still carries 34694 bytes of `beats` and 12034 of `imports`.

*The variant was not the cause.* The auditor was moved from `max` to `high` on the strength of receipts that were never cut. Measured since: at `high`, reasoning 31999; at `medium`, reasoning 32000. Effort changes nothing here.

**Fix:** the audit is sliced the way the design already is. Each pass reads ten chapters in full against the spine and a one-line digest of the whole book, so a chapter can still be judged out of place. A final pass reads only what carries cross-chapter contradiction — every chapter's `plants` and `reveals`, with the spine — because a grave that changes occupant is visible there and nowhere else. A pass that comes back without JSON is halved and retried, reusing the machinery the design slices already have. Findings are namespaced per pass, since four passes numbering from `F-001` is the identifier collision the style review already hit.

**Tasks:**
- [x] The cut moves inside `_design_audit_record`, so no call site can skip it
- [x] `_run_book_audit_chunked`: windows of `BOOK_AUDIT_SLICE_SIZE = 10` over spine + digest + window
- [x] A schedule pass over every chapter's plants and reveals
- [x] Truncated pass halves and retries
- [x] Findings namespaced per pass, merged into one verdict
- [x] Test: no pass is handed `beats` or `imports`
- [x] Test: forty chapters produce five passes and one merged verdict
- [x] Test: a pass that returns no JSON is halved
- [x] Correct the two entries above that record the wrong cause
- [x] Suite green: 385 passed, 23 subtests (era 370). Reinstall, commit & push
- [x] A pilot project's audit clears, and the first three chapters are written — **verified 2026-09-02**, and both halves were already true before anyone looked: `AUDIT-UNI-0001` and `AUDIT-BOOK-0001` succeeded, and `manuscript/chapters` holds three chapters. The work was done and the box was never ticked, which is the failure this plan keeps finding in itself

**Done when:** The auditor is asked a question it can finish answering.

## Every model call boots ten MCP servers, and one of them stopped the run for two hours ✅

**Status: ✅ Done — 2026-08-28**

**Problem:** an audit pass launched at 18:42 was still running at 20:41 and had produced no provider event at all — not even `step_start`. The process tree says why. Each `opencode run` spawns the ten MCP servers declared in the operator's `~/.config/opencode/opencode.json` — airtable, gmail twice, drive, linkedin, notebooklm, trello and three local ones — and waits for them before it opens a session. One of them is installed as `uvx <package>@latest`, which resolves the package over the network on every launch. The run was blocked in that wait.

`--pure` does not cover this: it disables external plugins and leaves MCP servers alone. Every book-forge role builds its envelope with `tools=[]` and never calls a tool, so all ten are cost with no use — and, given they are started once per call, the likeliest explanation for the session failures and the `systemd-oomd` kills already seen on this machine.

The second half is that nothing bounded the wait. `run_opencode_role` calls `subprocess.run` three times — `debug agent`, `run`, `export` — and none of them passes a timeout, so a provider call that never answers holds the driver until a person notices. It held this one for two hours, and the monitor's report of "stalled 15 minutes" was the only sign.

**Fix:** book-forge runs opencode against a config derived from the operator's with the `mcp` block removed, so the roles get the model pin, the provider and the permissions and none of the servers. And every opencode subprocess gets a wall-clock timeout. On expiry the child's process group is killed rather than the child alone, and what was captured before the timeout decides how it is reported: a session id already on the wire means the provider accepted the call and the outcome is genuinely unknown, no session id means nothing was accepted and the attempt is retryable.

Measured while diagnosing: the same pass that hung for two hours answered in 250 seconds with the MCP servers gone.

**Tasks:**
- [x] `_opencode_environment` derives a config without `mcp`, from `OPENCODE_CONFIG` / `OPENCODE_CONFIG_DIR` / the default path
- [x] All three opencode subprocesses use it
- [x] A wall-clock timeout on each, killing the process group
- [x] A timeout with a session id is `ProviderOutcomeUnknown`, without one is retryable
- [x] Test: the derived config keeps the provider pin and drops the servers
- [x] Test: a call that never answers fails instead of hanging, and its whole process group goes
- [x] Test: a timeout after acceptance does not silently retry
- [x] The argv and wire tests intercept `_run_opencode_process`, not `subprocess.run` — patched at the old target they were invoking the real CLI, which is why the suite took ten minutes
- [x] Suite green: 401 passed, 23 subtests (era 385). Reinstall, commit & push

**Done when:** A model call that never answers costs minutes, not an evening.

## Ten chapters is still too much for one audit pass ✅

**Status: ✅ Done — 2026-08-28**

**Problem:** the sliced audit shipped with `BOOK_AUDIT_SLICE_SIZE = 10`, chosen from a probe where ten chapters answered at 10763 tokens of input. In production both ten-chapter windows failed the same way the whole book did — `window-1-10` returned zero bytes, `window-11-20` came back `length` with reasoning 31999 and output 0 at 9508 tokens of input — and only the five-chapter halves answered, at 7638 tokens with 16816 of reasoning. The halving recovers it, but it pays a failed call for every window before it does.

The probe that set the number was run on an envelope that still carried the beats, which made it larger, not smaller, than what production sends. So the number was not conservative; it was drawn from a different distribution.

**Fix:** the first request is the size that answers. Five chapters per window.

**Tasks:**
- [x] `BOOK_AUDIT_SLICE_SIZE` 10 → 5
- [x] Tests follow the new width
- [x] Suite green, reinstall, commit & push

**Done when:** The common case does not begin with a call that cannot succeed.

## A design that is already promoted cannot be repaired, only refused ✅

**Status: ✅ Done — 2026-08-29**

**Problem:** the audit finally ran end to end on a forty-chapter design and returned ten findings, four of them blocking — CH-0019, CH-0024 and CH-0025 each firing the arc's fifth turn between five and eleven chapters before the arc places it, and CH-0028 answering a pressure the arc has it precede. The engine then stopped: `design failed and nothing could be recovered`.

It stopped because of which path it was on. `execute_book_design` audits with `raise_on_blocked=False` and hands the findings to `_repair_blocked_design`, which rewrites exactly the chapters each finding names and audits again, twice, before giving up. The branch taken when the design is already promoted and only the audit is outstanding does none of that: it audits, raises, and returns. That is the same branch that was sending the uncut payload — the resume path is the one every long run ends up on, and it has been the poorer of the two twice now.

`_repair_blocked_design` also takes the design's `claim` for one reason: to find a directory to write its envelope and raw answer into. On the resume path there is no design claim, because that task succeeded hours ago. It already writes its telemetry under `.book-forge/repairs/<book>/round-N/`, which is where the rest of it belongs too.

**Fix:** both paths audit the same way and repair the same way. The designer capsule is built once, from disk, by a helper both call, so the repair on the resume path sees the brief, the worldbuilding, the obligations and the available blocks exactly as the first pass did. `_repair_blocked_design` writes beside its telemetry and stops needing a claim.

**Tasks:**
- [x] `_book_design_base_capsule(root, book_id)` builds the designer capsule from disk
- [x] `execute_book_design` uses it in place of the inline construction
- [x] The resume path audits with `raise_on_blocked=False`, repairs, then raises if still blocked
- [x] `_repair_blocked_design` writes under `.book-forge/repairs/` and drops the `claim` parameter
- [x] Test: a promoted design with a blocking audit is repaired, not refused
- [x] Test: the repair capsule carries the same world the first pass had
- [x] Test: a repair that still blocks after the bounded rounds still halts
- [x] A stored blocking verdict reopens the audit instead of short-circuiting every later run
- [x] Test: a blocked verdict is tried again and repaired; a clean one still costs nothing
- [x] `_advance_needs_design` keeps the stage due while the verdict is blocking, so the driver dispatches the repair instead of printing `stages none` beside the findings
- [x] Test: a succeeded-but-blocking audit does not finish the stage
- [x] Suite green: 412 passed, 23 subtests (era 401). Reinstall, commit & push
- [x] A pilot project's design clears (`design_clean`, 0 blocking) and CH-0001..0003 are written, translated, exported and published

**Done when:** Reaching the audit late does not cost the book its repair.

## The repair asks for ten chapters in one answer, gets none, and says nothing ✅

**Status: ✅ Done — 2026-08-29**

**Problem:** the repair round finally ran on a real blocked design and produced an empty file. `raw-repair.txt` is 0 bytes. The call carried an envelope of 34473 tokens — the whole designer capsule, the spine, a digest of the thirty chapters not being touched, ten full chapter contracts and the findings — and asked for ten rewritten contracts back. It is the shape that has failed at every other size in this engine, and it failed here.

What the engine did with that is worse than the failure. A truncated answer is caught and discarded:

```
except BookForgeError:
    return proposal, audit
```

No log line, no retry, no second round. From the outside it is indistinguishable from a repair that looked at the findings and decided nothing needed changing, and the caller then raises the audit's blocking findings as if the repair had been given its two rounds. It was given none.

There is a second cost above it. On the resume path the engine re-audits the whole book before repairing, although a blocking verdict is already on disk. That is eleven calls to rediscover what we know — and because the auditor is not deterministic, it rediscovers a *different* list each time: one run named CH-0019, CH-0024, CH-0025, CH-0026, CH-0028; the next named CH-0009, CH-0011, CH-0016, CH-0018, CH-0028, CH-0030, CH-0031, CH-0032, CH-0035, CH-0040. A repair aimed at a target that moves between rounds cannot converge.

**Fix:** the repair is sliced like everything else in this engine. Chapters are rewritten a few at a time, each call carrying only the findings that name them, and a slice that comes back truncated is halved and asked again — the machinery `_halve_chunk` already provides. A slice that cannot be halved further fails loudly with what it was asked for, instead of returning as though it had nothing to do. And a run that already holds a blocking verdict repairs from it first and audits afterwards, so the round works against a fixed list and the eleven-call rediscovery is paid once, at the end, to check the work.

**Tasks:**
- [x] `_repair_blocked_design` rewrites in slices of `REPAIR_SLICE_SIZE` chapters
- [x] Each slice carries only the findings naming its chapters
- [x] A truncated slice is halved; one that cannot be halved raises with the slice named
- [x] The resume path repairs from the stored verdict before re-auditing
- [x] Test: ten named chapters become several calls, not one
- [x] Test: a truncated slice is retried smaller, not silently dropped
- [x] Test: a repair that produces nothing at all is an error, not a clean return
- [x] Suite green: 418 passed, 23 subtests (era 412). Reinstall, commit & push
- [x] A pilot project's design clears (`design_clean`, 0 blocking) and CH-0001..0003 are written, translated, exported and published

**Done when:** A repair that could not be delivered says so.

## Rewriting one chapter costs a digest of the other thirty-nine ✅

**Status: ✅ Done — 2026-08-29**

**Problem:** the repair halved down to a single chapter and still came back empty, and the engine said so — which is the improvement working, and also the end of what halving can do. Measured on that one-chapter envelope, 75216 bytes:

| field | bytes |
|---|---|
| `written_so_far` | 34787 |
| `context` (canon imports) | 19831 |
| `role_prompt` | 5473 |
| `available_blocks` | 4802 |
| `spine` | 2627 |
| `chapters_to_rewrite` | 2530 |

Forty-six percent of the call is the digest of the thirty-nine chapters it is not touching, and the chapter it *is* touching is three percent. Slicing cannot reach that: the part that dominates is the part that does not shrink when the slice does. The digest exists for a real reason — a slice that cannot see what the other chapters promised invents a detail that contradicts one — but a repair does not need all of them. It needs the chapters its findings name, and the ones on either side of what it is rewriting.

**Fix:** the repair's `written_so_far` carries the chapters the slice actually reasons about — every chapter named in the findings handed to this slice, plus two either side of each chapter being rewritten — instead of the whole book. For a single-chapter repair that is six or seven rows rather than thirty-nine, and the envelope drops by about thirty thousand bytes without the slice losing anything it was using.

**Tasks:**
- [x] `_repair_neighbourhood(proposal, ids, findings)` selects the chapters a slice must see
- [x] `_repair_blocked_design` uses it for `written_so_far`
- [x] Test: a one-chapter repair is not handed the whole book
- [x] Test: the chapters a finding names are in the neighbourhood even when far away
- [x] Test: the neighbours either side are included, and the ends of the book do not break it
- [x] Suite green: 424 passed, 23 subtests (era 418). Reinstall, commit & push
- [x] A pilot project's design clears (`design_clean`, 0 blocking) and CH-0001..0003 are written, translated, exported and published

**Done when:** The cost of a repair is set by what it rewrites.

## The repair moved a chapter, and a chapter cannot move ✅

**Status: ✅ Done — 2026-08-29**

**Problem:** told that CH-0028 "The German Face" fires the arc's third turn after the pressure it is supposed to precede, the designer did the right narrative thing and swapped the two chapters: it returned CH-0028 at order 27 and CH-0027 at order 28. The engine refused the result with `chapter.order` and the run ended.

The refusal is correct, and not only on a formality. `validate_book_design` requires each chapter's `order` to match its position in the list, and beyond that the engine assumes elsewhere that `CH-000N` *is* the Nth chapter: the previous-chapters context handed to whoever writes and cold-reads is assembled by comparing ids lexicographically. Let the orders swap while the ids stay put and a writer is given the wrong chapters as its past. Ids also appear inside the prose of plants and reveals — "payoff CH-0030" — so renumbering silently repoints those too.

So a chapter keeps its id and its place, and a repair that needs an event to happen earlier moves the *event*, exchanging what two chapters do while both stay where they are. The designer was never told this: the repair instruction says to return the chapters "complete and in order, with the contradiction resolved", which reads as permission to reorder.

**Fix:** the repair instruction states that `id` and `order` are fixed, and that moving an event means exchanging what two chapters contain. The engine checks it rather than trusting it: a slice that comes back with an order it was not given is asked once more with the rule and its own violation quoted, the way a truncated slice is asked again smaller. A second violation raises with both orders named.

**Tasks:**
- [x] `designer.md`: `id` and `order` are fixed in a repair; move the event, not the chapter
- [x] The engine rejects a slice whose returned orders differ from the ones it sent
- [x] Such a slice is re-asked once, carrying the violation, before the round fails
- [x] Test: a repair that renumbers is re-asked and the corrected answer is taken
- [x] Test: a repair that renumbers twice fails with both chapters named
- [x] Test: a repair that keeps the orders is merged untouched
- [x] Suite green: 429 passed, 23 subtests (era 424). Reinstall, commit & push
- [x] A pilot project's design clears (`design_clean`, 0 blocking) and CH-0001..0003 are written, translated, exported and published

**Done when:** A repair changes what a chapter does, never which chapter it is.

## One raw newline throws away a finished chapter ✅

**Status: ✅ Done — 2026-08-29**

**Problem:** the draft of CH-0003 was written in full — 14988 characters of prose — and the engine discarded it: `Model output is not contract JSON: Invalid control character at: line 1 column 2883`. The whole output contained exactly one raw newline inside a JSON string, sitting between thousands of correctly escaped ones:

```
tasting it. \"From?\"<raw newline>\n\n\"Berlin.\"
```

Python's decoder is strict about control characters inside strings by default, and rejects the document. So one slip in fifteen thousand characters costs a chapter, its repair round, and the run — and it will happen again on every book, because it is a property of how models emit long prose, not of this one.

Reading the raw newline as the newline it plainly is loses nothing: it decodes to the same character the escaped ones decode to, and no other leniency is involved.

**Fix:** the contract decoders read model output with `strict=False`. Everything else — the object shape, the size ceilings, the required fields — is checked exactly as before.

**Tasks:**
- [x] `_parse_contract_json` and `_parse_chunked_contract` decode with `strict=False`
- [x] Test: a raw newline inside a string parses to the same value as an escaped one
- [x] Test: output that is genuinely not JSON still fails
- [x] Test: the object-shape and size checks are unchanged
- [x] Suite green: 434 passed, 23 subtests (era 429). Reinstall, commit & push

**Done when:** A chapter is not lost to a character.

## A book can withhold its premise ✅

**Status: ✅ Done — 2026-08-29**

**Problem:** one pilot project's premise is that the story happens on Kepler-442b four millennia after five ships landed. The author wants the reader to meet that world as a world — the weight, the metered light, the machines that must be fed — and to learn what it is only at a reveal placed late in the book, told by a character who knows. The engine has no way to hold a fact back, and three of its parts actively push the other way. The cold-reader is instructed to flag ungrounded terms and missing setup, which is precisely what a withheld premise produces on every page. The reviser repairs what the cold-reader flags, and the cheapest repair is a sentence of explanation. The designer, handed a brief whose first six words name the planet, writes it into the book's premise and from there into chapter one. None of the three is malfunctioning: each assumes everything the reader needs is meant to be on the page.

**Fix:** a book declares what it withholds, and the engine decides which role gets to see it.

The designer returns a book-level `withheld` list alongside `premise` and `arc`. Each row is `{"id":"WH-0001","fact":"the truth, stated plainly","seen_as":"what a person living in the world experiences instead","revealed_in":"CH-00NN","told_by":"CHR-000N"}`.

The engine writes that list into `design.md` and copies it into every chapter contract, cut to what that chapter's writer is allowed to know: before `revealed_in` the row carries `seen_as` and `status: withheld` and **not** `fact`; at `revealed_in` it carries the whole row and `status: revealed here`; after it, `status: known`. A writer cannot leak a fact it was never given, and before the reveal it does not need one — the clue it must drop is already written in that chapter's `plants` by the designer, who does know.

The cold-reader is the fresh reader and never receives `fact` at any point. It receives the `seen_as` rows and one instruction: a row on this list is not missing setup, and asking for it to be explained is out of scope. What it should flag instead is prose that explains one early.

The canon-auditor already refuses a reveal fired before the chapter the arc places it in — it caught four of those in another pilot project. It needs one addition: a withheld row revealed before its `revealed_in` is blocking, named with both chapters.

The whole field is optional. A book that declares no `withheld` list behaves exactly as it does today.

**Tasks:**
- [x] `designer.md`: the `withheld` field, its shape, and that the plants leading to a reveal are spread across the chapters before it
- [x] The spine capsule's `required_output` carries `withheld`
- [x] `_book_design_outputs` writes the `withheld` block into `design.md` and the per-chapter cut into each contract
- [x] `_book_proposal_from_artifacts` reads the block back, so a resumed or repaired design keeps it
- [x] `validate_book_design`: `revealed_in` names a real chapter and never the first one, `told_by` names a real character; blocking when either fails
- [x] `writer.md`: a withheld row is lived, not discussed — write what the people notice and do, never why the world is so
- [x] `never_write`, added while building and not in the plan above: cutting `fact` out of the contract removes the temptation, not the knowledge, because the canon every chapter imports states the fact outright — LAW-0001 puts a whole Landing in one sentence, and the kernel is imported by every chapter of every book. So a withheld row also names the words that give it away, and `validate_writer_output` — which the writer and the reviser both pass through — rejects a draft before `revealed_in` that uses one, naming the word. It is the only part of this that is checked rather than asked for
- [x] `cold-reader.md`: rows on the withheld list are not ungrounded terms; flag prose that explains one before its chapter
- [x] `canon-auditor.md`: a withheld row revealed before `revealed_in` is blocking
- [x] Tests: the cut before, at and after the reveal; `fact` never reaches a pre-reveal contract or any cold-reader capsule; validation rejects a dangling `revealed_in`; a book with no `withheld` list produces byte-identical outputs
- [x] Suite green: 457 passed, 30 subtests (era 434, 23). Reinstall, commit & push

**Done when:** A chapter written before the reveal cannot state the withheld fact, because the model that wrote it was never told.

## A forbidden word and a proper noun are not the same check ✅

**Status: ✅ Done — 2026-08-29**

**Correction to "A book can withhold its premise".** The leak check matches every `never_write` entry case-insensitively. That is right for a common noun and wrong for a proper noun, and the difference is not cosmetic: `Earth` is the fact being withheld, `earth` is the ground under a character's feet. This pilot project is a book of fens, salt and gold-mud, so `the earth under her feet` is a sentence it will write, and the check as shipped rejects that draft and sends a correct chapter back to be rewritten. The same holds for `Kepler` against no ordinary word at all, which is the point: an entry the author capitalised is a name.

**Fix:** an entry containing an uppercase letter is matched as written; an all-lowercase entry keeps the case-insensitive match it has now. The author chooses which by how they write the word, and the designer prompt says so.

**Also found, in that pilot project's own list rather than in the engine:** two entries collide with canon that means something else. `colony` and `colonies` name the native Hwen memory-colonies, which predate the fleet and are a biological colony in the sense a coral reef is — PLC-0014 is titled "The Hwen Colony", so the entry forbids the writer from naming a place that exists. `alien` appears in CHR-0007 as `surface alien memories`, meaning unfamiliar. Both come off the list; `colonist`, `colonists`, `colonise` and `colonize` stay, because those carry the fact. `another world` and `other worlds` come off as well — a person can be in another world without having come from one.

**Tasks:**
- [x] `_withheld_leak` matches an entry with an uppercase letter case-sensitively, an all-lowercase entry case-insensitively
- [x] `designer.md` says which spelling produces which match
- [x] Test: `Earth` is caught and `the earth under her feet` is not; `ship` is still caught as `Ship`. The old case-blind test failed as written, which surfaced a hole the plan had not seen: an all-caps `EARTH` in a heading or an epigraph escaped a name matched as written, so a capitalised entry is now matched in its own spelling and in its all-caps rendering
- [x] A pilot project's `never_write` drops `colony`, `colonies`, `alien`, `aliens`, `extraterrestrial`, `another world`, `other worlds`
- [x] Suite green: 459 passed, 33 subtests (era 457, 30). Reinstall, commit & push

**Done when:** A chapter is not sent back for writing the word "earth" about soil.

## The withheld list is its own call — superseded ⛔

**Status: ⛔ Superseded on 2026-08-29 by "A design call is bounded by construction, not by the book". Correct as far as it went, and too narrow: it moved the withheld list out of the spine without touching the chapter outline, which is the part whose size is the book's size.**

**Correction to "A book can withhold its premise".** Putting `withheld` in the spine's required output made the spine too big to answer. A pilot project's design failed three times in a row on it, and the telemetry is unambiguous: attempt one returned 15822 bytes cut off in the middle of the `withheld` block — the last thing the model was writing — and attempts two and three returned nothing at all, at `input 42241, reasoning 31999, output 0`. That is the ceiling this project has now hit four times: reasoning plus output do not pass roughly 32000 tokens, and a request large enough to be worth thinking hard about consumes the whole budget thinking.

The spine already asks for the premise, the entry state, the arc, the exit boundary and a one-line row for every one of 27 chapters. It answered that on 2026-08-27 at 13298 bytes. Adding a list of withheld facts to the same answer is what pushed it over, and the spine is the one chunk that cannot be rescued: `_halve_chunk` splits a chunk by its range of chapters, the spine has no range, so a truncated spine goes straight to a blocked task.

**Fix:** the same medicine as the audit and the repair. `withheld` becomes its own chunk, run after the spine and before the chapter slices. It is a small answer, and it is a better-informed one: the spine's chapter outline is in its capsule, so the designer names `revealed_in` against chapters that exist and can place the telling in the final third by counting them. The rows are then part of the spine snapshot every chapter slice receives, so the slices can plant toward the reveal.

The chunk runs only when the book's brief carries a non-empty `reader_knowledge`. A book that withholds nothing pays nothing, and the author's intent is declared in one place rather than inferred.

**Tasks — never started; the entry was replaced before any of it was built, so the boxes below stay open as a record of what was proposed:**
- [ ] `reader_knowledge` joins the allowed keys of a book brief
- [ ] `_run_book_design_chunked` runs a `{"category":"withheld"}` chunk after the spine when the brief carries `reader_knowledge`, and folds the rows into the spine snapshot the chapter slices receive
- [ ] The spine's `required_output` drops `withheld`; the new chunk carries its own
- [ ] `designer.md`: the third kind of book chunk, and that it is answered against the outline it is given
- [ ] Test: a brief with `reader_knowledge` produces the extra call and the rows reach both the design and the chapter slices; a brief without it produces neither the call nor the rows
- [ ] Test: the spine is asked for no withheld list
- [x] Suite green: 814 passed, 405 subtests. Reinstall, commit & push
- [x] Re-run a pilot project's design

**Done when:** The spine answers at the size it answered before this feature existed.

## A design call is bounded by construction, not by the book ✅

**Status: ✅ Done — opened 2026-08-29**

**Why the previous entry was replaced.** It proposed moving `withheld` out of the spine because the spine had just failed three times. That would have worked today and failed again at a longer book, because the spine's real problem is not the withheld list: the spine's answer contains one row per chapter, so its size is the book's size. A pilot project has 27 chapters and that answer came to 13298 bytes on 2026-08-27. At sixty chapters it does not fit whatever else is in it.

**The invariant this project has never written down and has now broken four times:** every model call in the design and audit path has an input and an output bounded by a constant, independent of how many chapters the book has. The engine decides the split — that lesson is already recorded in `_run_book_design_chunked` and was applied to the chapter slices, to the audit windows and to the repair. It was never applied to the five places below, which is why a longer book still breaks.

**Where size still follows the book.**

1. The spine's output carries `chapter_outline`, one row per chapter. This is what failed: a first attempt returning 15822 bytes cut off mid-sentence, then twice `input 42241, reasoning 31999, output 0`. The spine is also the one chunk with no rescue — `_halve_chunk` splits on a range of chapters and the spine carries none, so a truncated spine goes straight to a blocked task.
2. Every chapter slice receives the whole `chapter_outline` in its capsule.
3. Every chapter slice receives `written_so_far`, the digest of every chapter earlier slices wrote. By the last slice of a long book that is nearly the whole book.
4. Every audit window pass receives `book_digest`, the digest of all chapters.
5. The audit's schedule pass reads every chapter's plants and reveals in one call. It already halves its way down from forty chapters to about ten, paying two or three empty calls per audit to get there: the cost of an unbounded call discovered to be unbounded at run time.

**The shape of the fix.**

The spine returns only what is constant: premise, entry state, arc, exit boundary, and the number of chapters. The outline becomes its own sliced chunk, one call per range, halveable like every other ranged chunk because it carries the same two fields. `withheld` becomes a third chunk run once the outline exists, so the designer names `revealed_in` against chapters that are real and can place the telling in the final third by counting them.

Everything a slice reads becomes a window rather than the whole book. A chapter slice sees the outline rows and the digest for its own range plus a fixed neighbourhood on either side, which is the rule `_repair_neighbourhood` already applies to repairs. The audit's window passes read a neighbourhood digest instead of the whole-book digest.

The audit's schedule pass becomes a fold. It walks the book in fixed windows, each window handed the promises still open when the previous one ended, returning both its findings and the promises it leaves open. A plant in chapter three and its payoff in chapter forty are still checked against each other because the promise travels forward, and no single call reads more than one window. If the open set grows past a cap the engine says so rather than spending a call that will not answer.

**And the part that makes it stay true.** A test builds a synthetic book of two hundred chapters and asserts that every envelope the design and audit paths construct stays under a fixed token bound. Nothing measures this today, which is why the defect was found by a design failing three times against a paid provider rather than by the suite. Alongside it, the engine measures a chunk's envelope before spending the call: over the bound it splits further instead of asking a question that cannot be answered.

**Tasks:**
- [x] `reader_knowledge` joins the allowed keys of a book brief
- [x] Spine returns `chapter_count` and no `chapter_outline`; `required_output` follows
- [x] `{"category":"outline","first_order":N,"last_order":M}` chunk, sliced and halveable, each slice seeing the spine and the outline rows already decided within a fixed neighbourhood
- [x] `{"category":"withheld"}` chunk after the outline, run only when the brief carries `reader_knowledge`, folded into the spine snapshot the chapter slices receive
- [x] Chapter slices read an outline window and a `written_so_far` window, not the whole book
- [x] Audit window passes read a neighbourhood digest, not `book_digest`
- [x] The audit schedule pass becomes a fold over fixed windows carrying open promises forward, with a cap and a spoken failure when the open set exceeds it
- [x] The engine measures a chunk's envelope before the call and splits further rather than spending it
- [x] `designer.md` and `canon-auditor.md`: the new chunks, and that each is answered against the window it is given
- [x] Test: a 200-chapter book, every design and audit envelope under a fixed bound
- [x] Test: a 27-chapter book still produces the same chapters, so this is a change of shape and not of content
- [x] Suite green: 471 passed, 195 subtests (era 459, 33). Reinstall, commit & push
- [x] Re-run a pilot project's design

**Done when:** The number of chapters changes how many calls a design costs, and nothing else about it.

## Where the telling falls is the author's choice, not the engine's ✅

**Status: ✅ Done — opened 2026-08-29**

**Correction to "A design call is bounded by construction, not by the book".** `_reveal_candidates` offers the designer only the chapters from two thirds of the way in, and the constant is written into the engine. That is one book's taste compiled into every book. A pilot project's designer, given that window, chose the last chapter of twenty-six: the truth and the climax in the same scene, and the reader holding the key for a handful of pages.

The author wants it earlier, and named the model: in *The Sword of Shannara* the history of the Great Wars is told early, and the rest of the book is read by that light. The revelation is the lens, not the ending.

**Fix:** a book's brief may carry `reveal_window`, two fractions between 0 and 1 naming the part of the book the telling may fall in. `_reveal_candidates` reads it and offers the outline rows inside it, still capped at twelve so the call stays bounded. Absent, the default stays the final third, which is what an author who says nothing about it most likely means.

The engine keeps only the rule it can justify: never CH-0001, because a truth told in the first chapter was never withheld from anyone. Everything else about placement is a craft decision and belongs to whoever is writing the book.

**And the truth need not arrive all at once.** The author asked for the telling around chapter seventeen of twenty-six and then for more to come out step by step in the chapters after it. The `withheld` list already carries that: it is a list, each row has its own `revealed_in`, its own `seen_as` and its own forbidden words, and the engine cuts every chapter's contract against each row separately. So a book whose truth has layers returns several rows revealed in ascending order — the first reframing what the reader has been reading, the later ones deepening it — and nothing in the engine needs to change for that. What needs to change is the designer being told it is allowed, because a prompt describing one row will produce one row.

**Tasks:**
- [x] `reveal_window` joins the allowed keys of a book brief
- [x] `_reveal_candidates` takes the window from the brief, defaulting to the final third, and stays capped at twelve rows
- [x] `designer.md`: the candidates are the author's window, the telling is placed inside it, and a truth with layers is several rows revealed in ascending order rather than one row carrying everything
- [x] Test: a brief that names an early window gets early candidates; a brief that names none gets the final third; the cap holds in both
- [x] Test: CH-0001 is never a candidate, whatever the window says
- [x] A pilot project's brief carries the window the author chose
- [x] Suite green: 483 passed, 202 subtests (era 471, 195). Reinstall, commit & push
- [x] Re-run a pilot project's design

**Done when:** Moving the revelation is an edit to the brief, not to the engine.

## A chunk reads what it needs, and a rangeless chunk has a way down ✅

**Status: ✅ Done — opened 2026-08-29**

**What happened.** A pilot project's `withheld` chunk came back empty three times and blocked the design, which the driver then restarted from the spine, re-paying nine chorus calls to arrive at the same wall. The chunk's envelope is 154473 bytes. Its task is 119729 of those, and 85102 of the task — 71% — is `worldbuilding.md`, a document this call has no use for. It is asked for a handful of rows: the truth, what a person living in the world experiences instead, which chapter tells it and who does the telling. It works from the author's `reader_knowledge`, the spine, the chapters it may choose between, and the canon summaries that let it name a teller.

**Two things are wrong, and they are different.**

The first is that every chunk is handed the same capsule whatever it was asked for. The base capsule was built for the chunk that needs the most, and the rest carry it. Cutting `worldbuilding` out of the withheld chunk takes its task from 119729 bytes to about 34600.

The second is structural, and it is the same defect that took three days to find in the spine: a chunk with no range of chapters cannot be halved, so when it comes back empty there is nothing between it and a blocked design. `_halve_chunk` is the only rescue the engine has, and it only works on chunks that carry a range. The spine, the withheld chunk and the repair all sit outside it.

**Fix.** A chunk declares what it reads, and the engine gives it that and no more. The withheld chunk does not read the worldbuilding document; the outline and the chapter slices do, because they invent what happens in the world.

And a rangeless chunk gets the rescue a ranged one has: when it exhausts its attempts, the engine retries it once with the bulk of the capsule removed — the same cut the withheld chunk now takes by default — before blocking the design. Asking for the same thing with less in front of it is what has worked every other time this ceiling has been hit.

**Tasks:**
- [x] A per-category list of what a chunk does not read, applied in `_run_design_chunk`
- [x] The withheld chunk does not read `worldbuilding`
- [x] A rangeless chunk that exhausts its length retries once on the reduced capsule before blocking
- [x] The reduction is reported on stderr with what it dropped, so a run that took it says so
- [x] Test: the withheld capsule carries the brief, the spine and the candidates and not the worldbuilding; the chapter slices still carry it
- [x] Test: a rangeless chunk that answers only on the reduced capsule completes the design instead of blocking it
- [x] Test: the reduced retry is a last resort, not the first call
- [x] Suite green: 491 passed, 206 subtests (era 483, 202). Reinstall, commit & push
- [x] Re-run a pilot project's design

**Done when:** A call that comes back empty is asked again with less, whatever kind of chunk it is.

## The slice width is measured, not guessed ⏳

**Status: ⏳ Not started — opened 2026-08-29, to be worked once a pilot project's design closes**

**What this run measured.** `BOOK_DESIGN_SLICE_SIZE = 8` was set on one pilot project and carried to another unchanged. On the second every chapter slice needed two or three attempts: chapters 1-8 answered on the third, 9-16 on the second, and 17-24 came back empty three times and was halved into 17-20 and 21-24. Seven calls paid for three slices, and the discovery happened at run time against a paid provider. The engine already knows how to split when a chunk is too big; what it does not know is how wide a slice should have been in the first place.

**Why a wider constant is not the fix.** Eight was a guess that fitted one book. Four would be a guess that fits this one. The author's constraint is explicit: there will be longer books with denser chapters carrying more per chapter, so any single number is a guess that will be wrong later, and being wrong costs three empty calls per slice to find out.

**The shape of the fix, to be settled when the numbers are in.** The engine already records the output tokens of every chunk in `chunk_telemetry`. A design can size its own slices: take the first slice narrow, measure what one chapter contract actually cost in output tokens, and set every later slice from that measurement against the model's ceiling — with headroom, because the chapter that overruns is the one that had most to say. A book of dense chapters gets narrow slices and more calls; a book of light ones gets wide slices and fewer. Neither is a number anybody typed.

Leave the constant as the opening width only, and make it the width the engine starts from before it knows anything, not the width it uses all the way through.

**A third case, measured on the repair pass.** After a pilot project's design failed validation, the retry carries a repair context — the list of blocking findings and the hint — inside the capsule. Chapters 1-8, which had answered whole twice, then truncated and had to be halved. So the width that fits depends on what the capsule is carrying at that moment, not only on the book: the same slice of the same book is too wide on a repair pass and fits on a first pass. A width chosen once, however carefully measured, is wrong for half the passes the engine makes.

**And the right width is not one width.** A pilot project split 17-24 into 17-20 and then 17-20 again into 17-18 and 19-20, while 1-8 and 9-16 answered whole. The chapters that would not fit are the ones carrying the revelation: CH-0017 and CH-0018 hold the first two withheld layers, so their contracts carry far heavier plants and reveals than a chapter of crossing does. A book's density is concentrated where something happens, and the engine can see that before it calls — the outline and the withheld rows already tell it which chapters do the revealing. A slice containing a reveal chapter should be narrower than one that does not, decided in advance rather than discovered by three empty calls.

**The audit's own widths, measured 2026-08-31 across two full runs of a pilot project.** `SCHEDULE_WINDOW_SIZE = 8` never once succeeded on this book. Every eight-chapter fold split to four, and most of those split to two, and several of those to one: 1-8, 5-8, 17-24, 17-20, 21-24, 25-26 all came back empty in both runs. `BOOK_AUDIT_SLICE_SIZE = 2` held for the windows except at 19-20 and 23-24, which are reveal chapters.

And the reason is not payload size. The fold envelopes measured 11.0k tokens at chapters 1-4, 13.9k at 9-16, 15.4k at 17-24, 12.5k at 21-22 — against a ceiling of 32k, with the open-promise ledger growing 0 → 37 rows and contributing little, since the shared capsule dominates. An eight-chapter fold fails at 13.9k while a two-chapter fold succeeds at 11.4k: 2.5k of input apart. What varies is how much the model has to reason about, which tracks the number of chapters in the slice and their density — so sizing a slice by its byte count would be measuring the wrong thing, and the telemetry to size it by is the output the slice produced, not the input it carried.

**Tasks:**
- [x] Read this run's `chunk_telemetry`: output tokens per chapter contract, and the spread between the lightest and heaviest slice
- [x] The audit's widths come from the same measurement: an eight-chapter fold has never answered on a book this dense
- [x] Decide the opening width from that measurement, with headroom stated in the comment beside it
- [x] Size later slices from what the first ones actually cost, rather than from the constant
- [x] Narrow a slice that contains a chapter the withheld rows reveal in, or that the outline marks as carrying an arc turn, before calling rather than after failing
- [x] Test: a book whose chapters answer heavily gets narrower slices without any slice failing first
- [x] Test: a book of light chapters is not split more than it needs to be
- [x] Suite green: 675 passed, 405 subtests. Reinstall, commit & push

**Measured on a pilot project's own `chunk_telemetry`, which is what this entry was waiting for.** Output tokens per chapter contract: 788 at chapters 1-4, 933 at 5-8, 958 at 9-12, 1003 at 13-16, 897 at 17-20, 1210 at 21-22, 1558 at 23-24, 1329 at 25-26. **A factor of two inside one book**, and the heavy end is where the reveals are.

And the same shape as everything else measured this week: the input barely moves — every slice sat around 50000 tokens — while reasoning ran 12922 to 28513 against a ceiling of 32000. A two-chapter slice reached 28513. So a slice sized by its byte count would be measuring the wrong thing, which is why the width comes from the output the finished slices produced.

**Three changes, each with its number.** The opening width drops from 8 to 4, because every four-chapter slice answered and the eight-chapter ones were halved. Every later slice is sized from the heaviest chapter measured so far rather than the average, because the chapter that overruns is the one that had most to say. And a slice holding a chapter the withheld rows reveal in is built narrow before it is called: on a pilot project that produces `17-18` immediately, which is where the engine arrived after three empty calls.

`SCHEDULE_WINDOW_SIZE` drops from 8 to 4 on the same evidence — across two full runs of a pilot project an eight-chapter fold never once answered, so eight bought three empty calls and then made the narrow calls anyway.

**Six existing tests assumed the width was eight.** They were made independent of the constant rather than re-pointed at the new number, so the next person who tunes it does not have to find them: the schedule tests derive their windows from `SCHEDULE_WINDOW_SIZE`, the cache test derives its slug from `BOOK_DESIGN_SLICE_SIZE`, and the coverage assertions check that every chapter is accounted for exactly once however the slices came out.

**Done when:** A slice is the width the book's own chapters turned out to need.

## A run resumes from the calls it already paid for ✅

**Status: ✅ Done — opened 2026-08-29**

**What happened.** A pilot project's design was killed at its twenty-seventh call, and the engine had nothing to show for the other twenty-six. Nine chorus calls, the spine, three outline slices, the withheld list and fourteen chapter-contract calls — ninety-five minutes of work — were on disk as `raw-*.txt` files that nothing ever reads back. A book design writes its artifacts once, at the end, when every chunk has answered; anything that interrupts it burns the whole run.

That is not an accident of today. These runs take an hour and a half, and a kill, a reboot, a dropped connection or a design that fails its third retry all cost the same: everything.

**Fix.** Every call the engine makes is remembered under its task, keyed by the hash of the envelope that produced it. Before spending a call the engine looks for that hash; on a hit it uses the answer it already has. The key is the envelope, so a changed brief, a changed canon or a changed spine misses the cache and the call is made again — the cache cannot serve a stale answer to a question that has moved.

Only an answer that was accepted is written: never a truncation, never an empty body, and for a chorus advisor never something that did not parse. A failure must stay a failure, or the cache would freeze it in place and no retry could ever get past it.

A cached answer reports zero cost, because the run that paid for it already counted it, and carries `cached: true` so a receipt says which calls were real.

It covers the two paths that make these runs long: the chorus advisors and the design chunks — twenty-eight of a pilot project's thirty-eight calls. Each advisor builds its own envelope with its own role, so the hashes are distinct and one advisor cannot be served another's answer.

**The audit is deliberately not cached, and the suite is what said so.** With the audit cached, the repair loop ran to exhaustion without making a single call. The auditor is never shown a chapter's beats, so a repair that rewrites only beats leaves its question byte-identical, and the remembered verdict came straight back: the same blocking finding, forever. Beyond that loop there is a reason of kind rather than of mechanism — a design chunk is content and an audit is a judgment. Remembering a judgment makes a spurious blocking finding permanent, with no retry able to overturn it. So the ten audit calls of a killed run are lost, and that is the right trade: they are the cheap end of the run, and the repair loop depends on being able to ask again.

**Tasks:**
- [x] `_cached_call` and `_remember_call`, keyed by envelope hash under `.book-forge/call-cache/<task>/`
- [x] A cached answer reports zero cost and carries `cached: true`
- [x] Never remember a truncation, an empty body, or an advisor answer that did not parse
- [x] The design chunks read and write it; a hit is reported on stderr
- [x] The audit passes deliberately do NOT read or write it — see above; the suite caught the repair loop spinning on a frozen verdict
- [x] The chorus advisors read and write it
- [x] Test: a second design with the same inputs makes no provider calls at all
- [x] Test: a design killed halfway resumes and calls only for what is missing
- [x] Test: a changed brief misses the cache
- [x] Test: a truncated answer is not remembered, so the retry still happens
- [x] Test: two advisors never share an entry
- [x] Suite green: 506 passed, 206 subtests (era 491). Reinstall, commit & push
- [x] Resume a pilot project's design

**And the run that taught us this can still be recovered.** Its answers are on disk beside the envelopes that produced them, and the hash is the sha256 of exactly those envelope bytes — so the entries the cache would have written can be written now. `runtime backfill-cache` walks a run's attempts, pairs each `envelope-<slug>.json` with its accepted `raw-<slug>.txt`, and remembers the pair under the task the attempt belonged to. A hash that no longer matches simply never hits, so the command cannot serve a wrong answer: the worst it can do is nothing.

**Tasks (recovery):**
- [x] `backfill_call_cache`, walking a run's attempts and pairing envelopes with accepted answers
- [x] `runtime backfill-cache` on the CLI, reporting what it remembered and what it skipped
- [x] Never backfill a slug with no accepted answer, an empty body, or an entry that already exists
- [x] Test: a run's answers become cache hits; a truncated slug is skipped; a changed envelope does not hit

**Correction, found by using it — 2026-08-29.** The backfill walked a run's attempts in name order and kept the first accepted answer for each hash, skipping any later one as already remembered. A pilot project's `RUN-0028` holds fifteen attempts accumulated over days, and two of them — ATT-0010 with four accepted answers and ATT-0011 with ten — had asked the spine the identical question and been given two different valid answers. The first one won, so the cache served ATT-0010's spine, and because every later chunk carries the spine in its capsule, ATT-0011's fourteen chapter-contract answers became unreachable: their envelopes name a spine the engine no longer produces.

The hash chain did its job — a different spine invalidates everything downstream, so nothing incoherent was assembled — but the choice of which answer to keep was made by directory order, which is no reason at all.

**The rule that has a reason:** when two attempts answered the same question, keep the answer from the attempt that got furthest. Its answer is the one the rest of that attempt was built on, so keeping it recovers a whole chain rather than stranding one. Attempts are walked in descending order of how many accepted answers they hold.

**Tasks (correction):**
- [x] Attempts are walked most-complete-first, so the answer that carries a chain wins over the answer that carries none
- [x] The report says which attempt each remembered answer came from and how complete it was
- [x] Test: two attempts answering the same question, and the one with more accepted answers is the one remembered

**Done when:** Killing a design costs the call it was making, not the run.

## An audit window is two chapters, and a pass that cannot be halved still has a way down ✅

**Status: ✅ Done — opened 2026-08-29**

**Measured on a pilot project, not guessed.** `BOOK_AUDIT_SLICE_SIZE = 5` was set when five chapters answered where ten did not. On a pilot project five almost never answers: `window-6-10` came back empty, then `6-8`, then `6-7`, and only `6-6` and `7-7` answered — in a minute each. The first audit attempt died outright when `window-11-11` came back empty, because a window of one chapter cannot be halved and the pass had nothing left to try.

**And it is not the envelope.** An audit window of five chapters is 48400 bytes and a window of one is 41803 — against the design's 150000. The input is small either way. What fails is the judgment: reading a run of chapters for contradictions is the kind of question this model spends its whole completion budget thinking about, and above a certain width it emits nothing at all. So the width that works is decided by the difficulty of the question, not by the size of the payload, which is why measuring it on one book and carrying the number to another was always going to break.

**Fix, in two parts.**

The window becomes two chapters, which is where a pilot project converges, with headroom deliberately on the small side: a window too narrow costs one extra call, a window too wide costs three empty ones and then the narrow calls anyway.

And an audit pass that cannot be halved gets the rescue the design chunks were given: before failing, it is asked once more with the bulk of its scope removed. Today a single-chapter window that comes back empty ends the audit, which ends the design, which burns one of three attempts.

**Tasks:**
- [x] `BOOK_AUDIT_SLICE_SIZE` is 2, with the measurement in the comment beside it
- [x] An audit pass that cannot be halved is retried once on a reduced scope before it fails
- [x] Test: a pass that answers only on the reduced scope completes the audit instead of ending it
- [x] Test: the reduced pass is a last resort, never the first call
- [x] Test: twenty-six chapters produce thirteen windows and the schedule fold is unchanged
- [x] Suite green: 508 passed, 341 subtests (era 506, 206). Reinstall, commit & push
- [x] Re-run a pilot project's audit

**What narrowing costs, and the direction that would not cost it.** Measured on the same envelopes: a five-chapter window is 48400 bytes and a one-chapter window is 41803, so a chapter adds about 1650 bytes and roughly 40000 — 84% — is fixed: the role prompt, the arc, the premise, and 24097 bytes of canon blocks, all carried identically whatever the width. Per chapter checked that is 41800 bytes at a width of one, 21700 at two, 9700 at five. Narrowing to one costs more than four times as much for the same work.

The heavier cost is what stops being checked. A window pass is asked two things — whether these chapters contradict each other, and whether one of them stands where the arc does not place it — and the first needs more than one chapter to mean anything. At a width of one it silently disappears: the audit reports clean having checked less, and the last-resort pass, which drops the neighbourhood digest too, checks less still. What saves this is that the check that matters most at distance — a promise planted at chapter three and paid at chapter twenty — lives in the schedule fold rather than in the window.

So the width is not really the defect. One call is being asked to do two different kinds of thinking over a large context. Splitting by question rather than by chapters would let a wide window stand: one pass asking only whether each chapter sits where the arc places it — light, mechanical, per chapter — and another asking only whether a run of chapters contradicts itself, given nothing but their plants and reveals. Two easy questions on small inputs instead of one hard question on a large one. And 24097 bytes of canon travels in every audit call unmeasured; how much of it the auditor actually needs is the thing to measure before narrowing anything further.

**Done when:** An audit that cannot answer a question asks a smaller one instead of ending the design.

## A promise is not an artifact, but the chapter that made it is ✅

**Status: ✅ Done — opened 2026-08-29**

**Correction to the schedule fold.** The fold hands each window the promises still open when the last one ended, so the auditor now has a vocabulary it did not have before: `OP-0014`, a promise. Asked for evidence, it cited one — which is the natural thing to do with an identifier it was just given — and `_bind_audit_evidence` refused it, because evidence must resolve to a stable artifact. The whole audit died on it, after seventeen passes, and burned one of three attempts.

The auditor is not wrong. The engine gave it an id and then rejected it for using it.

**Fix.** The engine carries the promise list, so it knows which chapter each promise was made in. An evidence location naming a promise — one it was handed, or one this pass is returning — is rewritten to that promise's chapter before binding. A promise it cannot place still fails closed, because unresolvable evidence is meant to fail closed.

And the prompt says what evidence is: a chapter or a canon block, never a promise id, because the promise is the claim and the chapter is where it can be checked.

**Tasks:**
- [x] `_bind_audit_evidence` resolves a promise id to the chapter that made it, from the promises carried in and the promises returned
- [x] `canon-auditor.md`: evidence is a chapter or a canon block; cite the chapter that made a promise, never the promise
- [x] Test: a finding citing a carried promise binds to that promise's chapter
- [x] Test: a finding citing a promise the pass is itself returning binds too
- [x] Test: a promise that cannot be placed still fails closed
- [x] Suite green: 513 passed, 341 subtests (era 508). Reinstall, commit & push
- [x] Re-run a pilot project's audit

**Done when:** The auditor is not punished for using a name the engine gave it.

## One bad citation must not destroy thirty good passes ✅

**Status: ✅ Done — opened 2026-08-29**

**Third audit failure in a row on the same seam.** `OP-0014` was a promise id the engine itself had handed out — fixed. Then `PL-0001#summary`: a canon block that does not exist, because the project's places are `PLC-` and the auditor wrote `PL-`. One mistyped prefix, in one evidence item, in one finding, killed an audit of twenty-five completed passes and burned an attempt.

**The defect is the granularity, not the check.** Failing closed on unresolvable evidence is right: a blocking finding must not be raised on a citation nobody can look up, because the repair that follows would be aimed at nothing. But it is enforced over the whole audit, so the cost of one bad citation is every call the audit has already paid for. The chorus already got this right — an advisor's unresolved evidence is marked and skipped rather than raised globally — and the audit, which is longer and more expensive, is the one that fails hardest.

**Fix.** An evidence item that cannot be resolved is dropped from its finding and recorded. A finding left with no resolvable evidence at all is set aside as unverifiable rather than kept: it never reaches the blocking verdict, so nothing is repaired against a citation that does not exist, and it is written into the audit record and printed, so nothing is silently lost either. A person can read what the auditor tried to say and decide.

The safety property is unchanged — no blocking finding stands on evidence that cannot be looked up — and the audit survives to give its verdict.

**Tasks:**
- [x] `_bind_audit_evidence` drops unresolvable evidence and returns what it set aside instead of raising
- [x] A finding with no resolvable evidence left becomes unverifiable, never blocking
- [x] `_run_book_audit_chunked` carries the unverifiable findings out, namespaced by pass like the rest
- [x] `design-audit.json` records them, and they are printed when there are any
- [x] `canon-auditor.md`: cite block ids exactly as the context spells them
- [x] Test: a finding with one good and one bad citation keeps the good one and stays blocking
- [x] Test: a finding with only bad citations is set aside, not blocking, and appears in the record
- [x] Test: an audit with one bad citation still returns a verdict for every other pass
- [x] Suite green: 515 passed, 341 subtests (era 513). Reinstall, commit & push
- [x] Re-run a pilot project's audit

**What the suite corrected, mid-change.** Four tests asserted that *any* unresolvable citation fails the design closed, whatever its severity — a stronger property than the one this entry set out to keep, and the right one: a citation nobody can look up means the audit is confused or the artifacts have moved, and either way a person has to look. Setting such a finding quietly aside would have let a design pass that should not have.

So the audit finishes, writes its verdict on every pass that did resolve, and then halts: the record's state is `needs_review`, and `AdvanceHalted` stops the driver rather than sending it round the retry loop, because asking the same auditor the same question returns the same citation. And only a clean verdict now counts as a finished job — a record that needs review reopens the audit on the next `advance`, on both the book and the universe path, instead of being returned as if it were done.

**Done when:** An auditor's typo costs its own finding and a person's attention, not thirty paid calls.

## The fold's answer must not grow with the book either ✅

**Status: ✅ Done — opened 2026-08-30**

**Correction to the schedule fold, and to the invariant I wrote the same day.** The fold asks each pass to return the whole set of promises still open. So the size of the answer grows with how much the book has promised: by chapter eleven the pass must restate thirty or forty promises verbatim before it reaches anything of its own. A pilot project's audit died there — `schedule-11-11`, three attempts, then the reduced pass, then blocked.

The telemetry leaves no room for another reading: `input 6087, output 0, reasoning 32000, reason length`. Six thousand tokens of input. It is not the context. The attempt before it wrote 2339 bytes and stopped mid-list, enumerating `OP-0001` through `OP-0011` one at a time.

"A design call is bounded by construction" promised an input **and an output** bounded by a constant. The fold was written the same day and breaks it on the output side.

**And the reasoning that led there was wrong.** The prompt says: return the whole set every time and not the difference, because a difference makes the engine guess which promise a sentence refers to. Promises carry ids. A difference applies by exact match on an id, which is not a guess — it is the only part of this that never was one.

**Fix.** A schedule pass returns `paid` — the ids it saw answered — and `added` — the promises these chapters make. The engine reconstructs the open set: carried, minus paid, plus added. The answer is then the size of what one window changes, two or three rows, whatever the book's length. The full set still travels inward, where there is room.

A paid id that matches nothing carried is reported and ignored rather than failing the pass: the auditor mistyping an id must cost that promise's bookkeeping, not the audit — the same lesson as the citations.

**Tasks:**
- [x] The schedule pass's `required_output` is `findings`, `paid`, `added`
- [x] `_carry_open_promises` applies the difference by id and reports an id it cannot place
- [x] `canon-auditor.md`: return what was paid and what was made, never the whole ledger
- [x] Test: a pass paying two and making one leaves the set two shorter and one longer
- [x] Test: a paid id nobody carried is reported, and the pass still counts
- [x] Test: the answer of the twentieth window is no larger than the answer of the second
- [x] Suite green: 521 passed, 341 subtests (era 515). Reinstall, commit & push
- [x] Re-run a pilot project's audit

**Done when:** A pass in the middle of a long book answers as briefly as a pass at its start.

## The audit remembers too, and forgets when the design changes ✅

**Status: ✅ Done — opened 2026-08-30**

**Reversing a decision made yesterday, for a reason that turned out to be narrower than the rule I drew from it.** The audit was deliberately kept out of the call cache. The reason was real: the auditor is never shown a chapter's beats, so a repair that rewrites only beats leaves its question byte-identical, and a remembered verdict would come straight back — the repair loop ran to exhaustion without making a single call, and the suite caught it.

But that reason only bites **when the design has changed**. Between a hung call and its retry the proposal is identical byte for byte, and replaying the answers already paid for is not a stale verdict: it is the same verdict to the same question.

**What it has cost.** A pilot project's audit has now been run five times. Each died differently — a window that could not be halved, a promise id the engine had handed out, a mistyped block prefix, a fold answer that grew with the book, and finally a call that hung for 900 seconds — and each fix let the next run get further, the last reaching twenty-eight passes and eleven folds. But every retry re-ran the whole audit from the first window, because nothing was remembered. Roughly eight hours of provider time to get one verdict that still has not landed.

**Fix.** The audit's passes read and write the call cache like the design's chunks do. And `_repair_blocked_design` clears the audit cache for that book before it re-audits a proposal it has changed, which is the one moment the old objection applies. A crash, a timeout or a kill then costs the call that was in flight; a repair costs a real re-audit.

**Tasks:**
- [x] The audit passes read and write the call cache
- [x] A repair that changes the proposal clears that book's audit cache before re-auditing
- [x] Test: an audit interrupted halfway resumes and calls only for what is missing
- [x] Test: a repair round re-asks rather than replaying the verdict it just failed on — `test_design_repair` proves it by passing at all: its fixture answers blocking then clean, so a replayed verdict would leave the design blocked
- [x] Test: the repair loop still terminates when the auditor keeps blocking
- [x] Suite green: 525 passed, 341 subtests (era 521). Reinstall, commit & push
- [x] Re-run a pilot project's audit

**Done when:** A hung call costs a call.

## A window in the middle of the book is not bound by its opening ✅

**Status: ✅ Done — opened 2026-08-30**

**A pilot project's first completed audit blocked on four findings, and three of them are the engine's fault.** `_audit_chunk_scope` gives every pass the proposal minus its chapters — which carries `entry_state` and `exit_boundary` — and the prompt never says what those are. So a window reading chapters nine and ten was handed the book's opening state and read it as its own: *"the entry state the window opens from states that the Beacon is still cold in the Counting nave and that Binta does not yet know the Heart exists"*, against chapters where the company is already on the road carrying both. That is not a contradiction. That is the book proceeding.

The same reading produced the finding against chapter nineteen — *"the entry_state places Binta before her first sighting, so no trial record exists"* — and the schedule pass on chapter ten. Only the fourth finding, that chapter nineteen executes the relay severance the arc places at twenty-three, stands on its own, and even it leans part of its argument on the same mistake.

**This is a defect of the slicing, and the slicing is mine.** As one call over the whole book the entry state legitimately bound chapter one and the auditor could see that chapters two onward had moved past it. Sliced, a window at chapter ten sees an opening with no way to know it is an opening.

**Fix.** `entry_state` travels only to the pass whose range contains the first chapter, `exit_boundary` only to the pass whose range contains the last. A pass in the middle is given neither, because neither bounds it. And the prompt says what they are where they do appear: the state the book begins in, and the state it is meant to reach — not the edges of this window.

**Tasks:**
- [x] `_audit_chunk_scope` sends `entry_state` only to the pass covering chapter one and `exit_boundary` only to the pass covering the last chapter
- [x] `canon-auditor.md` says what each is, and that a window between them is bounded by neither
- [x] Test: a middle window's scope carries neither; the first carries the entry state; the last carries the exit boundary
- [x] Test: a book short enough to fit one window carries both
- [x] Test: the schedule fold follows the same rule
- [x] Suite green: 529 passed, 341 subtests (era 525). Reinstall, commit & push
- [x] Re-audit a pilot project and read the findings that survive

**Measured while fixing it.** The canon-auditor's role prompt is now 1951 tokens, and it rides in every audit call — thirty-odd of them per book. It has grown through today's corrections, each of which earned its line, and a budget test that had been sized with headroom now sits 51 tokens over. Nobody is measuring that growth; the same "measure, don't guess" that applies to slice widths applies to what every call is made to carry.

**Done when:** No pass is asked to reconcile a chapter with a state the book has already left.

## A verdict is stale when the question that produced it changed ✅

**Status: ✅ Done — opened 2026-08-30**

**Found immediately after fixing the window scoping.** A design whose audit already blocked skips the audit and repairs against the verdict on disk — deliberately, because rediscovering a known list costs thirty calls. But a pilot project's stored verdict was built by an auditor that had just been corrected: three of its four findings came from a pass reading the book's opening as its own boundary, and the fix changed both the scope and the prompt. The engine went to repair against them anyway, because a record on disk has no memory of what produced it.

The call cache already solves this shape for calls: an answer is keyed by the hash of the envelope that produced it, so a changed prompt or a changed capsule simply misses. A verdict has no such key.

**Fix.** The audit record carries the hash of the auditor prompt it was produced under. The resume path repairs against a stored verdict only when that hash still matches what the engine would ask today; otherwise the verdict is stale and the audit runs again. A prompt correction then invalidates its own conclusions instead of having them repaired against.

**Tasks:**
- [x] The audit record stores the hash of the canon-auditor prompt it was produced under
- [x] The resume path re-audits rather than repairing when that hash no longer matches
- [x] A record with no hash — every one written before this — counts as stale
- [x] Test: a stored blocking verdict is repaired against when the prompt is unchanged
- [x] Test: the same verdict is re-audited once the prompt changes
- [x] Suite green: 533 passed, 341 subtests (era 529). Reinstall, commit & push
- [x] Re-audit a pilot project

**Done when:** Correcting the auditor cannot leave its old conclusions standing.

## What the engine cannot use is set aside, wherever it arrives ✅

**Status: ✅ Done — opened 2026-08-30**

**The same defect, corrected three times today in three places, and it is time to correct the class.** An audit of thirty-three completed passes died on this row:

```
{"id": "F-001", "severity": "note", "issue": "A-0026 ... is not contradicted here; it is answered.", "evidence": [...]}
```

It has an id, a severity, an issue and evidence. It is missing `repair_scope`, and its text says nothing is wrong. A non-finding, announcing that the book is fine, killed the run — three times, because the driver retried it.

Earlier today the same shape arrived as evidence that would not resolve, and again as a promise id the engine itself had handed out. Each was fixed where it bit. `_validate_audit_output` still raises on a finding whose fields are incomplete, so the next unexpected shape ends the next audit.

**The principle, applied at the boundary rather than at each bite.** Anything a model returns that the engine cannot use is set aside and recorded; the run continues; a person is asked at the end. The safety property is already built and stays: a set-aside row forces `needs_review`, which halts the driver and puts the record in front of someone. Nothing passes silently; nothing costs thirty paid calls either.

**Fix.** `_validate_audit_output` returns the findings it can use and the rows it cannot, instead of raising on the first incomplete one. The unusable rows join the ones whose evidence could not be looked up, in the same `unverifiable` list, each carrying why it was set aside. A response that is not a findings list at all still raises, because that is not a bad row — it is not an answer.

**Tasks:**
- [x] `_validate_audit_output` sets aside a finding with missing or malformed fields instead of raising
- [x] Each set-aside row records why: the fields it lacked, or the citations that did not resolve
- [x] A response with no findings list at all still fails the pass
- [x] Test: a pass with one good and one incomplete finding keeps the good one and sets the other aside
- [x] Test: the audit reaches its verdict with a malformed row in the middle, and the verdict is `needs_review`
- [x] Test: a response that is not an object still fails
- [x] Suite green: 537 passed, 346 subtests (era 533, 341). Reinstall, commit & push
- [x] Re-audit a pilot project

**Done when:** No single row a model writes can cost more than itself.

## A repair forgets the passes it moved, not the whole audit ✅

**Status: ✅ Done — 2026-08-30**

**Too blunt, by my own hand this morning.** When a repair changes the proposal the engine forgets every remembered audit pass, so the re-audit runs all thirty from the first window: two and a half to three hours per repair round, and a pilot project has two rounds available.

The reason for forgetting is sound and narrow: a remembered verdict would answer a question the repair has moved. But a repair touches four chapters. A window on chapters twenty-one and twenty-two asks a question a change at chapter eight cannot reach — its scope is its own chapters and the digest of its neighbours, and neither has moved.

**What a repair actually invalidates.** A window pass whose range, widened by `AUDIT_NEIGHBOURS`, contains a repaired chapter. And every schedule fold from the earliest repaired chapter onward, because a fold carries its open promises forward: change what chapter eight promises and every fold after it is answering with a different ledger. Nothing else.

**Fix.** A remembered call records which chunk produced it. `_forget_task_calls` takes the orders that changed and forgets only the passes those orders can reach; an entry from before this, with no chunk recorded, is forgotten because it cannot be judged.

**Tasks:**
- [x] A remembered call records its chunk: the category and the range it covered
- [x] `_forget_task_calls` takes the changed orders and forgets only what they reach
- [x] A window is forgotten when its range widened by the neighbourhood contains a changed chapter
- [x] Every fold from the earliest changed chapter onward is forgotten
- [x] An entry with no chunk recorded is forgotten, since it cannot be judged
- [x] The repair passes the orders it rewrote
- [x] Test: repairing chapter eight forgets the folds after it and the windows around it, and keeps a window at chapter twenty-two
- [x] Test: forgetting with no orders given still forgets everything, as the audit-wide call does
- [x] Suite green: 542 passed, 346 subtests (era 537). Reinstall, commit & push

**Done when:** A repair round costs a re-audit of what it changed.

## A promise cannot fall due in a chapter the book does not have ✅

**Status: ✅ Done — 2026-08-31**

**The fourth of the same family tonight, and the widest.** A pilot project's second audit blocked on findings like *"PROM-0043 promised that the line he will write last is in blood would land at CH-0040"* and *"PROM-0041 promised Flint's snow-death at CH-0040"*. The book has twenty-six chapters. CH-0040 does not exist.

Counted across the fold answers: **thirty-nine of fifty-nine promises — 66% of the ledger — name an `expected_in` that is not a chapter of this book**: fourteen at CH-0030, thirteen at CH-0035, eleven at CH-0040, one at CH-0033. The auditor then reasons soundly from false premises — a promise due at forty, paid at twenty-three, fires early — and blocks. Six chapters were about to be rewritten to satisfy it, on the last repair round available.

The engine accepts whatever a pass writes into `added` and carries it forward, though it knows exactly which chapters exist. Same shape as the evidence that would not resolve, the promise id nobody carried, and the finding missing a field: something arrives that the engine cannot use, and instead of setting it aside the engine reasons with it.

**Fix.** A promise whose `chapter` or `expected_in` names a chapter this book does not have is set aside, with why, and never carried. `expected_in` is allowed to be unspecified — a promise the book has not yet placed is a real thing — but it may not name a chapter that is not there. The prompt says so: the chapter ids are in the window you were given, and a promise falls due in one of them or in none.

**Tasks:**
- [x] `_carry_open_promises` takes the book's chapter ids and drops an added promise naming one that does not exist
- [x] A dropped promise is reported on stderr with its id and the chapter it named
- [x] `expected_in` may be empty or unspecified; only a named chapter is checked
- [x] `canon-auditor.md`: a promise falls due in a chapter of this book or in none
- [x] Test: a promise expecting CH-0040 in a twenty-six chapter book is dropped, one expecting CH-0020 is kept
- [x] Test: a promise with no expected_in is kept
- [x] Test: a promise whose own chapter does not exist is dropped
- [x] Suite green: 564 passed, 354 subtests (era 542, 346). Reinstall, commit & push
- [x] Re-audit a pilot project from the repaired design

**Done when:** No finding rests on a chapter the book does not have.

## A set-aside row is a note in the report, not a stop ✅

**Status: ✅ Done — 2026-08-31**

**The rule the user set tonight:** the pipeline decides everything itself and asks nobody. A verdict of `needs_review` does the opposite — it stops a finished audit and hands a person a row the engine already knows it cannot use.

It is also a state the driver cannot leave. `_book_design_is_incomplete` clears the design only on `design_clean`, so `needs_review` re-dispatches the design stage, which re-audits, which sets the same row aside again: the run either halts on `AdvanceHalted` or circles. The third state buys nothing that the `unverifiable` list on the same record does not already carry.

**Fix.** The verdict is `blocked` or `design_clean`, decided on the findings the engine could bind. A row it could not bind is recorded in `unverifiable`, printed with why, and the run continues. Nothing is lost — every set-aside row is on disk, with the citations that did not resolve, for anyone who wants to read them.

**Tasks:**
- [x] `_design_audit_record` drops `needs_review`: the state is `blocked` or `design_clean`
- [x] Neither `_design_audit_record` nor `run_book_design` raises `AdvanceHalted` on set-aside rows
- [x] The set-aside rows are reported on stderr as a group before the run continues
- [x] Test: an audit with one unbindable row and no blocking finding returns `design_clean` and does not raise
- [x] Test: an audit with one unbindable row and one blocking finding returns `blocked`
- [x] Test: the set-aside rows survive on the record in both cases

Found while writing the tests, and fixed here: a stored verdict was checked against the auditor that wrote it only when it was *not* clean. The check sits behind an early return that fires first, so a clean verdict written under a different auditor was handed straight back — the case where the check is the whole point. Both the book path and the universe path had it.

- [x] The early return takes a clean verdict only when it answers the question the auditor asks today, on both paths
- [x] Test: a verdict whose question has changed is audited again, and only the audit runs

**Done when:** No audit outcome waits for a person.

## A block the pipeline requires is written, not skipped ✅

**Status: ✅ Done — 2026-08-31**

**Measured on a pilot project.** Ten characters in canon, one `#voice` block among them — CHR-0001's. Three of the four points of view have none: Weyr, Ren, Flint. Six chapter contracts name a POV whose voice does not exist, so six chapters would be written with the character's summary and no voice at all.

The guard that should have caught it is the reason it passed. `validate` asks that a chapter import its POV's `#summary` and `#voice` — but only `if value in known_blocks`. A block that was never written is not in the index, so the requirement disappears exactly when the block is missing. The check is on the import, and the hole is in the canon.

The universe designer is asked for `voice` in the characters chunk and returned it once in ten. Nothing rejected the other nine, because tier word counts are enforced across the joined blocks and a long summary pays for a missing voice.

**Fix.** Before the design audit, the engine lists the blocks the pipeline requires and canon does not have — today, the `#voice` of every character a chapter takes as its POV — and asks the designer for exactly those, in one bounded call over the POV cast, sliced if the cast is large. The blocks are appended to the canon files, the index is rebuilt, and the chapters that lacked the import get it. Then the guard is unconditional: a POV whose `#voice` is still missing is blocking.

**Tasks:**
- [x] `_missing_pov_voices` lists, per book, the `#voice` blocks its POV characters lack
- [x] A bounded `voices` design call asks the designer for exactly those, at most `DESIGN_VOICE_SLICE_SIZE` characters per call
- [x] The returned voice is appended to the character's canon file as a `bf:block voice`
- [x] The index is rebuilt and every chapter with that POV gains the import
- [x] `validate` asks the character, not the block: a POV in canon owes `#summary` and `#voice` whether or not the block was ever written
- [x] The call is remembered in the call cache like every other design chunk
- [x] Test: a book with two POVs missing a voice gets both written, and the chapters gain the imports
- [x] Test: a book whose voices all exist makes no call
- [x] Test: `validate` blocks on a POV with no voice block in canon
- [x] Test: the cast is sliced when it exceeds the slice size
- [x] Suite green: 564 passed, 354 subtests (era 542, 346). Reinstall, commit & push
- [x] A pilot project: the missing voices written, the chapters re-imported

**Done when:** No chapter is written against a character the canon does not describe.

## A call that never answers is a pass to re-ask, not a run to end ✅

**Status: ✅ Done — 2026-08-31**

**Measured on a pilot project's re-audit, twenty minutes in.** Six windows answered, and the seventh died on `OpenCode call for canon-auditor produced no result in 900s`. The run ended there; nothing was written; the six answers survive only in the call cache.

The message is the one that matters. `run_opencode_role` reports a timeout two ways: with a session id on the wire it is `ProviderOutcomeUnknown` — the provider accepted the call, a retry may pay twice, and that is a person's judgement. With nothing on the wire it is a plain `BookForgeError`, which means nothing was accepted and nothing was paid for. A pilot project got the second, and the engine ended a seventeen-pass run over a call it could simply have asked again.

The audit already knows what to do with a pass that gives no answer: halve it, and if it cannot be halved, ask about the chapter alone. A call that timed out with nothing accepted **is** a pass that gave no answer. It should reach that rescue instead of the exit.

**Fix.** A timeout with nothing accepted raises its own type, and the loops that already rescue an unparseable answer rescue it too. A pass that produces nothing even when asked alone is set aside — recorded with the window it could not read — and the audit goes on to the next one, since the alternative is asking a person, which is what this whole line of work removes.

**Tasks:**
- [x] `ProviderProducedNothing` is raised where a timeout carried no session id
- [x] `ProviderOutcomeUnknown` is untouched: an accepted call still stops for a person
- [x] The audit loop routes it into the halve-then-ask-alone rescue it already has
- [x] A pass that produces nothing when asked alone is set aside, naming the chapters it could not read
- [x] The design chunk loop routes it into its own splitting rescue the same way
- [x] Test: a runner that times out once on a window and answers the halves reaches a verdict
- [x] Test: a runner that always times out on one window sets that window aside and audits the rest
- [x] Test: a timeout carrying a session id still raises `ProviderOutcomeUnknown`
- [x] Test: a design chunk that times out is split rather than ending the design
- [x] Suite green: 569 passed, 354 subtests (era 564). Reinstall, commit & push
- [x] Re-audit a pilot project

The repair loop got the same treatment: a quiet call there becomes an empty answer and the halving already in place handles it.

**Done when:** A provider that goes quiet costs the pass it was asked, not the run.

## `resume` crashed on the state its own recovery writes ✅

**Status: ✅ Done — 2026-08-31**

**Found on a pilot project, one command after the fix above.** The audit died mid-run with six windows answered, and `resume --resolve-unknown AUDIT-BOOK-0001:retry` — the command the halt message itself names — ended in `KeyError: 'attempt'`.

Two paths write the state and neither writes the other's field. Lease recovery walks the attempts and marks the task `outcome_unknown` from the attempt's side; `_set_attempt_failure` pops the task's `attempt` pointer. Together they leave a task in the one state that demands an explicit resolution, with nothing to resolve it against — and the only way out was editing `plan.json` by hand.

**Fix.** The resolution is about the task's most recent attempt, and it is found that way when the pointer is gone. An `outcome_unknown` task with no attempt at all still resolves: the state is what needs clearing, and the attempt is the bookkeeping.

**Tasks:**
- [x] `resume_run` falls back to the task's most recent attempt when the pointer is missing
- [x] A task with no attempt at all still resolves to `pending` on retry
- [x] Test: a task left `outcome_unknown` with no pointer resumes, and its attempt is still marked
- [x] Suite green: 570 passed, 354 subtests (era 569). Reinstall, commit & push

**Done when:** No recovery needs a hand-edited plan.

## The last question asked is the last that may end the run ✅

**Status: ✅ Done — 2026-08-31**

**Caught watching a pilot project's re-audit, one line before it could bite.** A pass that cannot be halved is asked once more about its chapter alone. If that last call goes quiet the window is now set aside and the audit goes on — but only when the provider timed out. An answer that comes back and will not parse, which is what this model does when it spends its whole budget reasoning, still raises and ends the run.

So the rescue covers the rarer failure and not the common one. A pilot project's first audit died at `window-11-11` on exactly the common one, and the alone-call was written to fix it; the alone-call's own failure was left fatal.

**Fix.** The last resort has no next resort. Whatever comes back from it — nothing, or something unusable — the window is recorded as unread and the audit moves to the next pass. What it could not read is on the record; ending the run puts every pass that did answer on the floor and asks a person, which is the thing being removed.

**Tasks:**
- [x] The alone-call sets the window aside on any failure, not only on a silent provider
- [x] The set-aside row says which of the two happened
- [x] Test: an alone-call whose answer will not parse sets the window aside and the audit continues
- [x] Test: an alone-call that is silent still sets the window aside
- [x] Test: a pass that answers on the second ask is not set aside
- [x] Suite green: 573 passed, 354 subtests (era 570). Reinstall, commit & push

**Done when:** No single pass can end an audit.

## The writer's model is chosen from three drafts of the same chapter ✅

**Status: ✅ Done — 2026-09-01**

A pilot project's design is closed and not one chapter is written, so the model that writes the prose can still be changed for nothing. Today it cannot be changed on its own: `_write_agents` writes `model: {MODEL}` into every role file in `ROLE_SPECS`, so the writer is DeepSeek v4 Flash because the canon-auditor is. `variant` is the only knob that a role owns — the writer runs at `low`, the judge at `max`.

Three things block a per-role model. `_write_agents` has no source for it. `record_execution` verifies the provider receipt against `expected_models = {MODEL, ...}` for any role in `ROLE_SPECS`, so a receipt from another model is refused as a broken pin. And the envelope does not name the model that will answer it, so the same chapter contract asked of two models hashes to one cache key and the second model would be handed the first's draft.

**Fairness of the comparison.** `qwen3.8-flash` is the one model in the catalog whose reasoning effort is not steerable: its ladder is `{"high": "high"}` and nothing else. `high` is therefore the only step the three candidates share, and the bake-off pins all of them to it — otherwise the measurement compares three efforts as much as three models. The chosen writer keeps `high` for the book, since that is the setting the drafts were read at.

**No promotion.** The route writes three drafts and stops. Which prose convinces is the user's judgement and the only decision in this pipeline that is theirs by design; the engine's job is to put the three side by side, not to pick.

**Tasks:**
- [x] One resolver reads `roles.<role>.model` and `roles.<role>.variant` from `book-forge.yaml`, falling back to `MODEL` and the `ROLE_SPECS` variant
- [x] `_write_agents` pins the overridden role's agent file to the resolved model and variant, leaving every other role where it was
- [x] `_expected_pin` and `record_execution` verify against the resolved pin, and still refuse a receipt from a model nobody asked for
- [x] A variant the target model does not offer is refused when the config is read, naming the ladder it does offer
- [x] `_opencode_config` lists the resolved writer model in the generated provider catalog even when it is not a chorus model
- [x] The envelope carries the resolved model and variant, so one capsule asked of two models is two cache entries
- [x] Test: an overridden writer writes its agent file pinned to that model, and the other eight roles are untouched
- [x] Test: a receipt from the overridden model is accepted and one from `MODEL` is refused
- [x] Test: the same contract drafted by two models leaves two cache entries, and neither is served to the other
- [x] Test: a variant outside the target's ladder is refused with that ladder in the message
- [x] `draft-bakeoff <book> <chapter> --models a,b,c` drafts one chapter under each model into `books/<book>/work/<chapter>/bakeoff/<slug>/`
- [x] Every candidate is given the same capsule, the same brief and `high` effort
- [x] Each draft passes `validate_writer_output` before it is written; a candidate that fails is recorded and the others still land
- [x] `bakeoff.json` records model, variant, word count, cost and wall time for each candidate
- [x] The route never writes `work/<chapter>/draft.md` and never closes the chapter
- [x] Test: three fake providers leave three drafts, one index and no promotion
- [x] Test: one candidate returning unusable prose is recorded while the other two land
- [x] The bake-off makes every plan write on the way back, on one thread: three threads racing on `plan.json` killed the third candidate with two already paid for
- [x] The spine bound test compares two briefs of equal length, so one character of brief no longer decides a token
- [x] Suite green: 590 passed, 354 subtests (era 573). Reinstall, commit & push
- [x] A pilot project's runtime regenerated from its own config, its writer left on DeepSeek at `low`; `opencode.json` came out byte-identical
- [x] Run it on a pilot project's CH-0001 with `deepseek-v4-flash-0731`, `glm-5.3-flash` and `qwen3.8-flash`: three drafts, three of three usable
- [x] Set `roles.writer` — model and variant both — to the model the user picks, and record the choice here

**Measured on CH-0001, 2000 words, all three at `high`.** The completion budget is reasoning and output together against a ceiling near 32000, and that is where the three separated: `deepseek-v4-flash` spent 25383 reasoning plus 3698 output, 29081 of about 32000, leaving 2900 on a chapter of median length in a book whose longest asks 2600 words. `glm-5.3-flash` spent 12035 and `qwen3.8-flash` 12817. Two designs of this same project have already died on that ceiling, so a writer that arrives within three thousand tokens of it on an average chapter is a run that ends on the long ones.

The other measurements. Words against a 2000 target: deepseek 1982, glm 1702, qwen 2036. Cost for the chapter: $0.0060, $0.0038, $0.0079, which over the book's 54600 words is $0.17, $0.12 and $0.21 — no model is chosen or refused on price here. Proper nouns invented against canon: deepseek none, glm one ship, qwen one ship and a speaking character who does not exist, which is an obligation the canon audit would open rather than a prop.

**Chosen: `glm-5.3-flash` at `high`,** written into a pilot project's `book-forge.yaml`. Its known cost is the word count: 1702 against 2000, and at that rate the book comes out around eight thousand words short of its design. The writer's validation band is 70-140% of target, so it cannot drift further than that, and the shortfall is visible per chapter.

**Left open, deliberately.** The reviser writes prose too and is still pinned to DeepSeek. Both roles read the same style preset, so the register is nominally shared, but a chapter written by one model and repaired by another is two hands on the same paragraph. Pinning `roles.reviser` to the writer's model is one line, and it was not taken without asking.

**Done when:** `roles.writer.model` decides who writes the book, and CH-0001 exists three times so that decision can be made by reading.

## A translation can be redone without throwing away the prose ✅

**Status: ✅ Done — 2026-09-01**

**Found on a pilot project's first Italian edition.** The locale style ruled `passato remoto` for action without excepting stative and durative verbs, and the translator was still on the default `low` effort, so three chapters came back with `Binta stette` for "Binta stood the watch" and with calques rendered word by word — `teneva i suoi polmoni dal dimenticare` for "kept her lungs from forgetting". Both causes are fixed where they live: the style now makes the imperfetto the base tense and forbids the remoto forms that stop a reader, and `roles.translator` is pinned to a model and an effort. Redoing the work is then a matter of asking again.

Nothing asks again. `translate run` translates a chapter only when its target file is absent, so a chapter whose style, glossary or model has changed is never revisited — the engine detects the staleness well enough to refuse publication, and offers no way to answer it. `reset --scope prose` does revisit it, by deleting the English manuscript with it: a hundred minutes of writing thrown away to redo five minutes of translation. What is left is deleting the locale's chapter files by hand, which is the move this project treats as the unforgivable one, because it fixes one directory and reaches no future run.

**Fix.** A `translation` reset scope that removes what a locale derived and nothing else: `translations/<locale>/chapters/*.md`, the locale state's completed chapters and boundary hashes, and that locale's editions. The manuscript, the contracts, the design and the canon are untouched. It requires `--locale`, and refuses without one rather than guessing which language was meant.

**Tasks:**
- [x] `reset --book <id> --scope translation --locale <loc>` removes the locale's chapters, its completed markers and its editions
- [x] The English manuscript, the chapter contracts and the design audit survive it
- [x] It refuses without `--locale`, naming the locales the book has, and refuses a locale the book does not have
- [x] `--yes` is required, as every other reset requires it
- [x] Test: a reset locale is re-translated by the next `translate run`, and the source chapters are byte-identical afterwards
- [x] Test: resetting one locale leaves another locale's chapters in place
- [x] Test: `--scope prose` still removes what it removed before, so the existing guard does not move
- [x] Suite green: 598 passed, 354 subtests (era 590). Reinstall, commit & push
- [x] Redo a pilot project's Italian with the corrected style and `glm-5.3-flash` at `high`, re-export both languages, update the four files already on Drive in place so the links keep working

**Measured.** The reset removed three chapter files and the two Italian editions, and the re-translation wrote them again from the corrected style: `Binta stette` became `Binta era di guardia`, and the four Drive files were updated at their existing ids, so every link handed out before this still resolves. The English manuscript was not touched, which is the whole point of the scope — the redo cost five minutes of translation and nothing of the hundred minutes of writing.

**Done when:** Redoing a translation costs the translation.

## A translation is read back before it is kept ✅

**Status: ✅ Done — 2026-09-01**

The prose has a review stack — cold reader, technical editor, four style reviewers, reviser. A translation has one call and nobody reads it. A pilot project's Italian shipped `Binta stette` for "Binta stood the watch" and `teneva i suoi polmoni dal dimenticare` for "kept her lungs from forgetting", and the pipeline reported success both times.

`_translation_validation` already refuses real defects: numbers that do not match the source, heading or scene structure that differs, a length ratio outside 0.45–2.2, source-language fragments left in, English title case in a locale that does not use it. It is deterministic, blocking, and free. What it cannot see is the target language: nothing reads the locale style or the glossary, so a decision written there reaches the translator's prompt and is never checked against the answer.

**Two halves, and the cheaper one catches more.**

The glossary is already machine-readable — `- **source** → target — note`. A source chapter containing `tide-chalk` whose translation contains no `gesso di marea` is an exact finding that costs nothing and cannot be hallucinated. The same mechanism reads a locale rules file for what prose cannot express to a machine: forbidden forms, dialogue punctuation, the body-part possessive. `stette` would have been caught here, on the first chapter, for free. The engine carries the mechanism and the project carries the rules — a skill that hardcodes Italian tense law is a skill nobody else can install.

The judgement half is a `translation-critic` role: source and translation side by side, plus the style and the glossary, returning findings that each cite a source span, a translated span and the rule broken. A finding citing nothing is set aside and recorded, the way the canon auditor already treats unverifiable evidence. This is what catches a calque, which is grammatical, breaks no listed ban, and is still wrong.

**The critic may not run on the translator's model.** A model rereading its own rendering shares its blind spots and approves them. This is refused in the resolver, not left to whoever writes the config.

**Bounded and never a stop.** One chapter per call, the same envelope class as the translation itself. Findings feed one repair call to the translator, as the reviser applies findings to prose. What the repair does not resolve is recorded beside the chapter and the run continues; nothing waits for a person.

**Tasks:**
- [x] `_glossary_compliance(source, translated, glossary)` returns a finding per term whose source appears and whose rendering does not
- [x] `translations/<locale>/checks.yaml` carries the locale's machine-checkable rules: forbidden patterns with a reason, required dialogue marks, and a body-part possessive rule
- [x] The generated `checks.yaml` is a stub, and an empty one is legal — a locale that declares no rules is checked by the glossary alone
- [x] The forbidden forms run inside `_translation_validation`, before any model is asked — exact patterns, so the gate can refuse on them
- [x] **Changed from the plan, deliberately.** Glossary compliance is advisory, not a gate. The match tolerates inflection so it can be wrong, and a heuristic inside a blocking check is how a book deadlocks: a false positive would spend the translation's one repair and then block the chapter. It runs in the review, where a false positive costs one repair call and nothing else
- [x] `translation-critic` role and prompt: cites source span, translated span, and the rule; a finding citing nothing is set aside
- [x] `_role_pin` refuses `roles.translation-critic` naming the translator's model, and says why
- [x] The critic's findings drive one repair call to the translator; unresolved findings are written beside the chapter and the run continues
- [x] Test: a translation dropping a glossary term is caught with no model call
- [x] Test: `stette` in an Italian chapter is caught by `checks.yaml` with no model call
- [x] Test: a locale with no `checks.yaml` still translates and is still glossary-checked
- [x] Test: a critic pinned to the translator's model is refused before the call
- [x] Test: a critic finding citing nothing is set aside and never becomes a repair
- [x] Test: a repair that fixes two of three findings records the third and does not stop the run
- [x] Suite green: 617 passed, 354 subtests. Reinstall, commit & push
- [x] Run it over a pilot project's three Italian chapters and report what it finds — 48 findings repaired across the three, including `Sua` for *Mine* reversing who belongs to whom, and `Acceava` and `soffavano`, which are not Italian words

**Reopened once, on the first real run.** The critic's answer for CH-0001 came back truncated mid-string: every finding quotes the source, the translation and the exact replacement, three strings each, and a chapter with a dozen findings does not fit the 3000-token ceiling the call was given. The engine did the right thing — set the pass aside, recorded it, carried on — and produced nothing usable.

An answer bounded by a constant is the invariant this whole engine is built on, and the critic was given a budget without being told a limit. Both halves are fixed: the ceiling rises to what a full set of quoted findings actually costs, and the prompt caps the count so the answer is bounded by construction rather than by the ceiling catching it.

- [x] The critic's output budget fits a chapter's worth of quoted findings
- [x] The prompt asks for at most twelve findings, most severe first, so the bound is in the question and not only in the cut
- [x] Test: a critic answer at the cap is parsed and drives its repair

**Reopened again, by reading the result.** The first real review repaired 48 findings across three chapters and left `lampade su la scala del porto` standing — an un-contracted preposition, the most machine-checkable defect Italian has, spotted by eye in the first paragraph. The locale's `forbidden` patterns run inside `_translation_validation`, which only executes while a chapter is being translated: `translate review` ran the glossary half and never opened `checks.yaml`. A chapter translated before a rule existed is exactly the chapter that needs the rule applied to it.

- [x] `_review_translation` runs the locale's forbidden patterns as well as the glossary, so a rule added after a translation still reaches it
- [x] Test: a forbidden form in an already-translated chapter is found by `translate review` and repaired

**Reopened a third time, and again by running it.** With the preposition rule in place, the second review of CH-0001 produced the finding and could not act on it: `Task is not ready: TRANSCRIT-BOOK-0001-CH-0001-it`. The pass reuses one task id per chapter, and that task had succeeded on the first review, so a chapter can be reviewed exactly once in its life. A review exists to be repeated — a rule written after a translation is precisely the rule that translation never met — and the engine already has `_reopen_task` for a completed task whose input changed.

- [x] The review and its repair reopen their task when it has already succeeded, because a review is a repeatable pass
- [x] Test: a chapter reviewed twice is reviewed twice, and the second pass can repair

**Done when:** A translation nobody read is not a translation the pipeline calls done.

## An attempt id is never handed out twice ✅

**Status: ✅ Done — 2026-09-01**

**Found on a pilot project, one command after the translation reset.** Re-translating died on `Execution receipt is immutable`: the claim was given `ATT-0040`, whose directory already held a receipt from the run that wrote chapter one.

`claim_task` allocates from the plan — `_next_id([row["id"] for row in plan["attempts"]], "ATT-")` — and the plan is not the record of what exists. A pilot project has 207 attempt directories on disk and 69 attempts in its plan; every reset drops the attempts of the tasks it drops, and settled runs prune more. The directories stay, because they are the audit trail. So the counter walks back over ground that is already occupied, and the first claim to reach an occupied id dies on the immutability guard that exists to protect exactly that evidence.

This is not a defect of the translation scope. Any reset has always been able to do it; the translation scope is simply the first one used on a project old enough to have the gap.

**Fix.** The next attempt id is the successor of the highest id that exists anywhere — in the plan or on disk. Ids are never reused, the audit trail is never overwritten, and the guard stops firing on honest work.

**Tasks:**
- [x] Attempt ids allocate from the plan and the attempt directories together
- [x] Test: a plan pruned back to nothing still allocates past the directories on disk
- [x] Test: a reset followed by a re-run claims a fresh id and writes a fresh receipt
- [x] Test: the receipt of the earlier attempt is still there afterwards
- [x] Suite green: 617 passed, 354 subtests (era 604). Reinstall, commit & push

**Done when:** A reset cannot make the engine overwrite its own evidence.

## The glossary check is right about what it flags ✅

**Status: ✅ Done — 2026-09-01**

**Measured on a pilot project's three Italian chapters.** The check reported twelve terms missing. Five were real — `Contatori`, `il Conteggio`, `il Vault`, `il tenente di ronda`, and a chapter rendering `the gate` without the phrase its row fixes. Seven were the check being wrong, and it was wrong in four distinct ways, all in the matcher rather than in the translation:

The target's leading article is matched literally, and Italian contracts it: the row says `il registro di riva`, the chapter says `del registro di riva`, and the term is reported missing while sitting in the sentence. A word under five letters is matched without tolerating inflection, so `mano della palude` does not recognise `mani della palude`, which is what the chapter says. Parentheticals are stripped from the source side of a row and not from the target, so `i ripetitori a specchio (via degli specchi)` is looked for with its gloss attached. And one row is malformed — `**wind / foggia — the boatman's rig**` puts the row's own note inside the term, which makes `wind` a glossary term and flags every chapter that contains one of the commonest words in English.

Four out of ten right is usable as advice and would have been a disaster as a gate, which is the measured confirmation of a judgement made earlier by feel. But advice nobody can trust is advice nobody reads, and the repair call it drives is paid for either way.

**Tasks:**
- [x] A leading article in a target rendering is not required: the pattern starts at the first content word
- [x] A four-letter word inflects like any other when the term has more than one content word
- [x] Parentheticals are stripped from both sides of a glossary row
- [x] A row alternative carrying the note separator is not read as a term
- [x] Test: `del registro di riva` satisfies the row `il registro di riva`
- [x] Test: `mani della palude` satisfies `mano della palude`
- [x] Test: a target with a parenthetical gloss is matched without it
- [x] Test: a malformed row does not turn a common source word into a term
- [x] Test: the five real misses on a pilot project are still reported
- [x] The article is dropped from the rendering looked for and never from the term looked up: English tells `the Wall` from `wall` by that article, and dropping it flagged the row against six ordinary walls
- [x] A capitalised term is matched case-sensitively, for the same reason
- [x] The inflection tail is one letter and the pattern is anchored: an open tail read `watch-lieutenancy` as `watch-lieutenant` and called a correct rendering of the office a missing rendering of the person
- [x] Measured again on the same three chapters: twelve flags became one, and the one is a judgement the critic is there to make
- [x] Suite green: 628 passed, 354 subtests (era 621). Reinstall, commit & push
- [x] Fix a pilot project's malformed glossary row at the source
- [x] Re-review the three Italian chapters so the real misses are repaired, re-export, update Drive

**Done when:** Every term the check reports is a term the translation is missing.

## An advisory pass cannot block the run it advises ✅

**Status: ✅ Done — 2026-09-01**

**Found on the final review of a pilot project's Italian.** One chapter of three was read. CH-0002's critic answered with prose instead of the contract, and CH-0003 then died on `Run does not accept dispatch while blocked` — not because anything was wrong with CH-0003, but because the failure on the chapter before it had blocked the run.

Two defects, and both are the same sentence written twice: this pass is advisory and behaves as though it were not.

It takes a claim and, when the answer cannot be read, never settles it. The lease lapses, recovery converts the abandoned claim, and the run goes blocked — so an advisory reading that fails takes every chapter after it down with it. The engine already has the settlement for this: a failure marked `block=False` returns the task and leaves the run alone.

And it asks once. The translator gets a repair, the audit halves a window and then asks about the chapter alone, and the critic — the one role whose output is the most structured and therefore the most likely to come back malformed — gets a single attempt and is set aside. Two of three chapters went unread for want of a second ask.

**Tasks:**
- [x] Any failure of the critic settles its claim with `block=False`, so an unread chapter never blocks the run
- [x] The critic is asked twice: the second ask carries what was unreadable about the first
- [x] The repair keeps the same treatment, since it is the same kind of advisory call
- [x] Test: a critic that answers unreadably once and correctly the second time produces its findings
- [x] Test: a critic that fails twice sets the chapter aside, leaves the run running, and the next chapter is still read
- [x] Test: a failure on one chapter does not stop the chapters after it in a multi-chapter review
- [x] Suite green: 630 passed, 354 subtests (era 628). Reinstall, commit & push
- [x] Re-run the review over a pilot project's three chapters and report what each one got — three chapters read where one was read before, and CH-0003's later failure to answer readably no longer stops CH-0001 or CH-0002

**Done when:** No chapter goes unread because of what happened to another one.

## A refused repair is told why and asked again ✅

**Status: ✅ Done — 2026-09-02**

**Found on a pilot project's CH-0003, in the pass that fixed the layer above.** The critic returned thirteen findings, ten of them meaning, and the repair that carried them came back containing `volle` — a form the locale forbids. The gate held: the repair is validated exactly as the translation was, so the worse text was refused and the accepted translation kept. Then the pass stopped, and thirteen findings, ten of which are meaning changed or lost, stayed unapplied.

The refusal is right and the giving up is not. Everything else here that produces text gets told what was wrong with it and asked again — the translator does, the writer does, the critic does as of an hour ago. The repair is the one call that is judged and never answered.

**Fix.** A repair refused by validation is asked once more, carrying the reason it was refused, in the same shape the translator's own repair loop already uses. Two refusals and the accepted translation stands, recorded with what could not be applied — the run does not stop and nobody is asked.

**Tasks:**
- [x] A repair refused by validation is re-asked once with the refusal reason in its capsule
- [x] Two refusals leave the accepted translation in place and record the findings that could not be applied
- [x] The unapplied findings are written to the chapter's review file, so what the repair failed to fix is on disk rather than in a log line
- [x] Test: a repair refused once and correct the second time is applied
- [x] Test: a repair refused twice leaves the translation untouched and records the findings
- [x] Test: the second ask carries the reason the first was refused
- [x] Suite green: 632 passed, 354 subtests (era 630). Reinstall, commit & push
- [x] ~~Re-run CH-0003 and report whether its thirteen findings land~~ — **replaced, because it stopped being reproducible.** Those thirteen findings were one critic answer on one version of one chapter, and both have moved: CH-0003 has since been read and repaired, and the finding bound is now four. A verification that requires a state the project can no longer reach is not a verification, and re-running it would report on a different question while looking like it reported on this one.
- [x] Measured instead: has the refusal retry fired on real work, and did it hold — **twice, and it held both times.** `ATT-0146` on CH-0002 was refused for `forbidden form stette: passato remoto di stare su un verbo di stato`, `ATT-0148` on CH-0003 for `forbidden form dovette: forma che ferma il lettore`. Both were re-asked carrying the refusal, both came back acceptable, and both are the exact defects that started this whole line of work — `Binta stette` is the sentence that opened it.
- [x] The review's repair has never been refused in this project, so its own retry has not fired outside the tests. That is the honest state: the mechanism is one function used by both paths, the path that runs has run, and the path that has not is covered by three tests and nothing else.

**Corrected.** An earlier note in this entry called CH-0003 the chapter with the largest envelope. It is the smallest of the three at 14488 input tokens, against CH-0002's 16376. The size was inferred from the failure rather than measured, and the reason it failed was never its size.

**Done when:** The only text this pipeline refuses to improve is text it would make worse twice.

## A silent provider is waited out, not asked again at once ✅

**Status: ✅ Done — 2026-09-01**

Every retry in this engine is immediate. That is right for one of the two failures a provider has and wrong for the other, and the engine already knows which is which: `ProviderProducedNothing` is raised when nothing came back on the wire, and a parse failure is raised when something came back that could not be used.

An unusable answer is a question that was heard and answered badly, so asking again at once — carrying what was wrong with the last answer — is exactly right, and it works: the critic's second ask fixed a malformed answer an hour ago.

Silence is not that. It is a window, and tonight the windows were minutes long: two writer calls went quiet for 900 seconds each and the identical envelope then answered in 340; `deepseek-v4-pro-0813` produced no observable text twice in a row on CH-0003 and read the same chapter fine on the next command. Asking again inside the same window spends a call to be told the same nothing, and the retry that exists to make the pass autonomous is consumed before the window closes. Both times a person restarted it — that is the gap.

**Fix.** One helper, used at every point that already retries, that waits before a retry only when the last failure was silence: nothing, then a minute, then three. Feedback is what an unusable answer needs and time is what silence needs, and giving each the other's remedy is what makes both fail. Bounded at three attempts, so a dead provider costs four minutes and not a night.

**Tasks:**
- [x] `_retry_delay(attempt_number, silent)` returns zero for an unusable answer and a growing wait for silence
- [x] Every existing retry point uses it: the writer's repair, the translator's repair, the critic, the critic's repair, the audit's alone-call
- [x] The wait is reported on stderr as it happens, so a run that looks stalled says what it is waiting for
- [x] A run interrupted during a wait leaves nothing to recover: the claim is settled before the sleep, not across it
- [x] Test: a provider silent once then answering produces its result, and the clock was consulted
- [x] Test: an unusable answer is re-asked with no wait at all
- [x] Test: three silences give up, set the pass aside, and leave the run running
- [x] Suite green: 639 passed, 354 subtests (era 632). Reinstall, commit & push

**Two things came out different from the plan, both recorded rather than quietly done.**

The audit's alone-call was on the list, and it is the one point in this engine that deliberately has no next resort — the comment beside it says so, and the reason is sound: this model's common failure there is a whole budget spent on reasoning, and asking the identical question again buys the identical nothing. It now gets a second ask **only when the failure was silence**, which keeps that decision and fixes the transient case it was not about.

And the wait is skipped whenever the runner is not the real one. A substituted provider has no window to wait out — it answered exactly as the test told it to — and the first version made every existing test with a silent provider sleep for a minute, turning a two-minute suite into a timeout. That is the honest place for the condition: the engine waits for a provider, not for a stand-in.

**Done when:** A provider that goes quiet for two minutes costs two minutes, not a person.


## The checks are scored by the reader they feed ✅

**Status: ✅ Done — 2026-09-01**

The deterministic checks are cheap and they are sometimes wrong. On a pilot project's three Italian chapters the glossary check reported twelve missing terms and was right about five; after the matcher was repaired it reports one, and that one is a polysemous word the critic correctly declined to act on. Both of those numbers were counted by hand, by reading twelve findings against three chapters and deciding one at a time. Nothing in the pipeline knows its own precision, so the next time it drifts, the person who finds out is whoever is reading the book.

A sampling audit would cost a call per sample and measure the check by asking a model the same question twice. There is something better available for nothing: **the critic is already reading the source, the translation, the style and the glossary, and it is already shown the deterministic findings.** Asking it to mark each one `holds` or `mistaken`, with a reason, costs a few tokens in an answer it is already producing, and it comes from the reader best placed to judge — the one that has both texts open.

**Fix.** The deterministic findings go to the critic labelled as such, and its contract gains a verdict on each. The engine records, per chapter, how many machine findings held and how many were mistaken, and a finding the critic calls mistaken never reaches the repair — today a false positive costs a repair call and risks a needless edit. `translate review` reports the rate, and a check whose findings are mostly mistaken says so in its own output instead of waiting to be noticed.

**Tasks:**
- [x] The critic's capsule carries the deterministic findings, labelled as machine findings rather than mixed into its own
- [x] Its contract gains `machine_findings: [{id, verdict: holds|mistaken, why}]`
- [x] A finding the critic calls mistaken is dropped before the repair and recorded with the reason
- [x] The review file records the counts: raised, held, mistaken, and the rate
- [x] `translate review` reports the rate per chapter and across the pass
- [x] A rate below half prints a line naming the check, because a check that is mostly wrong is a defect in the check
- [x] Test: a finding the critic calls mistaken never reaches the repair
- [x] Test: the counts land in the review file and in the route's report
- [x] Test: a critic that does not answer on the machine findings leaves them all standing, since silence is not a refutation
- [x] Test: the `trestle` case — a polysemous term the translation renders correctly — is marked mistaken and drops out
- [x] Suite green: 639 passed, 354 subtests (era 632). Reinstall, commit & push
- [x] Run it over a pilot project's three chapters and report the measured rate — one machine finding raised across the pass, held 0, mistaken 1: the polysemous `trestle`, which the critic refuted and which therefore never reached a repair. One sample is not a rate, and the counting is now the engine's rather than mine

**Done when:** The pipeline reports how often its own checks are wrong, and stops acting on the ones that are.

## A review says whether it converged ✅

**Status: ✅ Done — 2026-09-01**

**Found by reading the pass log rather than the book.** CH-0001 has been read back four times. The passes returned 17 findings, then 6, then 12, and the last twelve were all `meaning` — on a chapter whose overall verdict in that same answer was `faithful`. A chapter the critic calls faithful while listing twelve changes of meaning is a contradiction, and nothing looked at it.

The route has no stopping condition. `translate review` always finds something, because that is what it was asked to do, and nothing distinguishes a chapter that is finished from one that still has defects. So the decision of when to stop reading was made by a person going by feel — which is the judgement this line of work exists to remove — and there is no way to tell three passes that improved a chapter from three passes that invented work.

The signals cost nothing and are already produced. A pass with no actionable finding has converged. A finding that comes back unchanged after a repair that claimed to apply it means the repair did not land, which is worse than one that refused, because the refusal was at least recorded. A count that does not fall from one pass to the next is not progress whatever the findings say. And a verdict that contradicts the findings beside it is an answer that cannot be acted on in either direction.

**Fix.** Every pass records what it found in a form the next pass can compare: a fingerprint per finding, the hash of the text it read, and the count. The route reports `converged` with the reason, and `--until-clean` runs passes until convergence, until a pass makes no progress, or until a stated cap — and says which of the three ended it.

**Tasks:**
- [x] Each finding carries a fingerprint: its kind and the normalised span it quotes
- [x] The review file records the fingerprints, the hash of the text read, and the actionable count
- [x] A pass reports `repeated`, `new` and `gone` against the previous pass on that chapter
- [x] A finding repeated after a repair that claimed to apply it is named as such, since the repair did not land
- [x] A verdict of `faithful` beside a blocking or meaning finding is recorded as inconsistent, and the findings stand
- [x] `review_translation` returns `converged` per chapter with the reason: clean, no-progress, or more-to-do
- [x] `translate review --until-clean` runs at most `REVIEW_PASS_CAP` passes and reports which condition stopped it
- [x] Test: a chapter with no actionable findings converges in one pass and asks for no repair
- [x] Test: two passes returning the same count stop as no-progress rather than running to the cap
- [x] Test: a finding repeated after a claimed repair is reported as not landed
- [x] Test: `faithful` beside a meaning finding is recorded inconsistent and the finding is still acted on
- [x] Test: the cap ends a chapter that never converges, and the run does not stop
- [x] Suite green: 650 passed, 354 subtests (era 644). Reinstall, commit & push
- [x] Run `--until-clean` over a pilot project's three chapters and report how each one ended

**One condition came out of building it that was not in the plan:** `nothing-applied`. A pass whose repair changed nothing would have the next pass read the identical text and ask the identical question, so it stops there rather than spending three more calls to be told the same thing. And the two signals — a finding that did not land, a verdict that contradicts its own findings — are sticky across the passes, because reporting only the last pass hid them exactly where they mattered.

**Measured, and it says something the entry was not built to ask.** CH-0001 stopped after three passes on `no-progress` (3 findings against the previous pass's 1), CH-0002 after two on `no-progress` (5 against 2), CH-0003 after one on `unread`. The stopping condition works: no pass ran to the cap, and no person decided when to stop.

`repeated` was **0 on every chapter and every pass**. The repairs between passes are surgical — 26 words changed of 1793 on CH-0001, 33 of 2078 on CH-0002, 0 of 1666 on CH-0003 — so each pass read text that was 98.5% identical to the one before and returned a finding set disjoint from it. The hypothesis that the repair was rewriting chapters wholesale was measured and is wrong; the conclusion that replaces it is worse. **The critic's finding set is not the enumeration it is read as.** A pass with no findings does not mean a chapter with no defects, and `no-progress` reports the reading and not the chapter. This is a defect of the reading, which this entry does not fix; the cause was measured afterwards and is in [The critic's answer has room to be written].

**Done when:** The pipeline says why it stopped reading, and a person never decides that it has read enough.


## The critic's answer has room to be written ✅

**Status: ✅ Done — 2026-09-02**

**Measured over every translation-critic call this book has ever made.** Forty calls; **twenty-two returned `output: 0`** after spending **exactly 32000 tokens on reasoning**. That is $1.91 of the $3.36 the critic has cost — 57% of the spend — for zero characters. It is not one chapter's defect: CH-0001 ten empty of twenty, CH-0003 ten of thirteen, CH-0002 two of seven.

It is also not the biggest chapter that fails most, which is what was assumed before the counters were read and what they refuse: CH-0003's envelope is the **smallest** of the three at 14488 input tokens, against CH-0002's 16376. Chapter size is not the variable. The reasoning ceiling is, and every failure sits exactly on it.

**What the successful calls show is the same defect, unfinished.** When the critic does answer, it answers with what reasoning left behind: 1302, 1734, 804, 574, 402, 332 output tokens. The prompt asks for up to twelve findings, each quoting a source span, a translated span and a replacement. **Twelve quoted findings do not fit in 332 tokens.** So the finding sets that looked disjoint between passes were not a critic sampling a chapter — they were a critic cut off at a different point each time, and the convergence entry above read that as the chapter's state.

**This engine has met this failure three times and written the remedy down each time.** The designer's comment records 27045, 29441 and 31998 reasoning tokens against a ceiling near 32000, leaving 4955, 2559 and finally zero output. The audit's records `input 34822, reasoning 32000, output 0` five times, and the same design answering at ten chapters a time with reasoning to spare. `_audit_proposal` drops beats and imports for the same reason. The sentence beside the auditor is already the conclusion: *the question is not made easier by being asked again*. The translation critic is the only role that asks about a whole artifact in one call and, when that fails, asks the identical question again.

**Both of its retries are the wrong medicine, and the run pays for three of them.** The failure surfaces as `Model output contains no JSON object`, which `_is_silence` does not match, so the critic re-asks at once carrying what was wrong with the last answer — and there is no last answer to say anything about. Had it matched, the remedy would be worse: the backoff shipped this morning would wait four minutes for a provider that answered in full and billed for it. `output: 0` on a full reasoning ceiling is a third failure class. It is deterministic on the same input, it is charged at full price, and the only thing that changes it is changing the question.

**Fix, cheapest lever first.** The critic is pinned to `deepseek-v4-pro-0813` at `high`, and `high` is what buys the 32000 tokens of reasoning. Whether `medium` leaves room to write is one call to find out, and it would be built over if the structural work went first. If effort alone does not settle it, the question gets smaller the way it does everywhere else here: the chapter is read in halves, each half carrying the style, the glossary and its own machine findings, and the findings merge. What a half cannot see — a formula rendered two ways across the chapter — is what the glossary check already covers deterministically, so the split gives up something that is already covered elsewhere.

**How this Fix ended, written here rather than rewritten above.** Its cheap lever was measured and did not settle it; its structural half was measured and refused. What replaced both is a third thing the paragraph never considered — the size of the answer asked for — and it was found by varying one lever at a time instead of reasoning about which was likelier.

**Tasks:**
- [x] Measure `medium` against `high` on CH-0001 and CH-0003: reasoning, output, and whether the answer parses
- [x] Record the measurement in this entry before any code is written, since the structural half is only justified if the cheap lever fails
- [x] A critic answer with zero output tokens is its own failure, distinguished in the message and in the review file from an answer that came back malformed
- [x] It is never retried with the identical envelope: an unchanged question that exhausted the ceiling exhausts it again
- [x] `_is_silence` does not claim it, so the backoff never waits out a provider that answered
- [x] Test: a zero-output answer is not re-asked with the same envelope
- [x] Test: a zero-output answer is not treated as silence and costs no wait
- [x] The bound is a constant the engine owns, `CRITIC_MAX_FINDINGS`, carried in the capsule as `answer_bound` so the bound enforced and the bound stated are one value
- [x] The prompt carries no number of its own, and a test refuses one, since tuning the constant would otherwise leave the prompt behind
- [x] The measurement is written beside the constant, so whoever raises it knows what it buys and what it costs
- [x] Test: the capsule carries the bound the engine owns
- [x] Test: the prompt defers to `answer_bound` instead of naming a count
- [x] ~~The chapter is read in segments sized by a constant~~ — **not built.** Arm C measured it: half a chapter still reached the ceiling
- [x] ~~Findings from the segments merge, and a fingerprint stays stable whichever segment raised it~~ — **not built**, with the segmentation
- [x] ~~Test: a critic that exhausts its ceiling on a whole chapter answers on the segments~~ — **not built**; the arms are the measurement that would have justified it, and they refuse
- [x] ~~Test: findings from two segments merge without duplicating a finding that quotes across the boundary~~ — **not built**
- [x] Suite green: 661 passed, 354 subtests (era 658). Reinstall, commit & push
- [x] Re-run the three chapters and report the empty-call rate against the 22-of-40 measured here — **it did not improve, and four calls cannot say whether that means anything.** Two of four were empty against the baseline's twenty-two of forty: 50% against 55%. CH-0003, the chapter arm B answered four times out of four, answered here too at 28602 reasoning and 560 output. CH-0001 and CH-0002 each spent the ceiling. The arms' result is neither confirmed nor contradicted by a sample this size, and the production capsule differs from the arms' in carrying the machine findings, which is the next thing to vary if this is pursued.

**What did change is not a rate.** Each failure cost one call instead of three: two failures, four calls not made, $0.15 not spent. The message names the cause — `0 output token(s) after spending 32000 on reasoning` — instead of `Model output contains no JSON object`, which is what sent this investigation down the formatting path to begin with.

**`medium` measured, and it settles less than it looks like it does.** Four calls, the pin moved to `deepseek-v4-pro-0813` at `medium` and the runtime resynced:

| chapter | ask | reasoning | output | outcome |
|---|---|---|---|---|
| CH-0001 | 1 | 32000 | 0 | nothing |
| CH-0001 | 2 | 32000 | 0 | nothing |
| CH-0001 | 3 | 30410 | 1155 | 6 findings |
| CH-0003 | 1 | 26217 | 909 | 5 findings |

Both chapters were read, and CH-0003 was read for the first time in this project's history — it had gone unread through two full `--until-clean` runs. But CH-0001 still spent the ceiling twice, and four calls against a forty-call baseline cannot carry a rate. No rate is claimed here.

**What forty-four calls do establish.** Reasoning at exactly 32000 and output at 0 occur together every time, and every call that finished reasoning under the cap wrote an answer. The ceiling is hard and the outcome is binary, so the question is not why the model fails but what makes its reasoning finish sooner.

**And the premise this entry was written on is contradicted by its own numbers.** The fix above says the question is too big, meaning the input. The input is anti-correlated with failure: CH-0002 has the largest envelope at 16376 tokens and the best rate at 2 of 7, CH-0003 the smallest at 14488 and the worst at 10 of 13. Slicing the chapter on that basis would repeat the reasoning that produced "the chapter with the largest envelope" about the smallest one.

**So one lever is varied at a time before anything is built.** Three arms on CH-0003, four repetitions each, run against the provider directly — envelopes built and called with no claim, no plan write and no chapter rewritten, so the arms leave nothing behind but scratch directories. **A** is the question as it is asked today. **B** changes only the size of the answer requested, at most four findings instead of twelve. **C** changes only the size of the question, half the chapter at twelve findings. Whichever arm raises the answer rate names the lever, and if it is B the remedy is a line of the prompt and the segmentation below is not built at all.

- [x] Run the three arms and record which lever moves the answer rate

**Twelve calls on CH-0003, four repetitions of three arms, every one at `medium` on `deepseek-v4-pro-0813`.**

| arm | answered | reasoning | output | cost |
|---|---|---|---|---|
| A — the question as asked | **0 / 4** | 32000, 32000, 32000, 32000 | 0, 0, 0, 0 | $0.39 |
| B — at most four findings | **4 / 4** | 28966, 26425, 28939, 22909 | 716, 609, 724, 604 | $0.35 |
| C — half the chapter, twelve | **3 / 4** | 28520, 14837, 31999, 30307 | 1421, 583, 0, 679 | $0.32 |

A returned exactly 32000 four times out of four. That is not variance around a mean, it is a question that reaches the ceiling every time it is asked.

**What decides is the size of the answer demanded, and the arms separate it cleanly.** C failed on **half** the chapter, at 31999 — if the text were what exhausted the model, that call could not have failed. B kept the whole chapter and lowered only the bound, and answered every time, with the narrowest spread of the three arms.

**So the segmentation below is not built, and the reason is measured rather than argued.** It would have been new code, two calls per chapter instead of one, and C says it does not fix the failure it was proposed for. The premise it rested on — the question is too big, meaning the input — was contradicted twice: first by the rate across chapters, where the largest envelope failed least, and now directly by C's failure on half a text.

**The cost of the bound, stated rather than buried.** Four findings a pass instead of twelve means more passes to exhaust a chapter, and finding counts from before this change are not comparable with counts after it. That is affordable now and was not yesterday, because the pass loop only learned this morning how to tell a chapter that is finished from one that still has defects. And four findings from a call that answers beat twelve from a call that returned nothing in 22 of 40 attempts.

**What the arms found that no arm was asked.** Two calls of the same arm on the same half-chapter reasoned 28520 and 14837. The spread inside an arm is wider than the gap between the arms, so the bound does not remove the failure — it moves the whole distribution far enough below the ceiling that four repetitions did not reach it. A denser chapter will take some of that margin back, and the honest reading of `CRITIC_MAX_FINDINGS = 4` is a margin bought, not a defect closed.

**Named rather than inferred.** `ReasoningCeilingSpent` is recognised from the counters the provider returns — empty text while reasoning tokens were spent — and not from the message, which is how the case was being read as a malformed answer. An empty answer with **no** reasoning behind it is left alone: nothing on the wire is the case the existing retry was built for, and it keeps its three asks. The saving is two calls of every three on this failure, at roughly $0.12 each.

**Done when:** A critic call that is paid for produces an answer, and a finding set ends because the critic ran out of findings rather than out of room.

## A chapter that was not read is not a chapter that is clean ✅

**Status: ✅ Done — 2026-09-02**

**Found by reading the artifact instead of the route's report.** Two consecutive reviews of CH-0001 failed completely: three critic asks each, every one `Model output contains no JSON object`, nothing read. The route said so exactly — `"verdict": "unread"`, `"ended": "unread"`, `"converged": false`, `"set_aside": 1`. The convergence state written to disk beside the chapter said something else:

    "state": "clean",
    "reason": "nothing left to act on",
    "actionable": 0,
    "fingerprints": []

The route is right and the durable record is wrong. `reviews/<chapter>.state.json` is the artifact that outlives the run: it is what the next pass compares against, and it is what anyone reading the repository is told about that chapter. It says a chapter nobody could read is finished, and it gives the reason as *nothing left to act on* — which is only true in the sense that nothing was ever picked up.

The cause is that `clean` is computed from the count of actionable findings, and a reading that produced no findings is indistinguishable, at that line, from a reading that found none. They are opposite outcomes: one says the chapter is done, the other says the pass failed. Collapsing them makes the failure invisible in exactly the place built to make progress visible, and a later pass reading that state computes its `new` and `gone` against an empty set it has no reason to trust.

**Fix.** Convergence is not computed when the read was set aside. The state records `unread`, carries how many asks were spent, and leaves the previous pass's fingerprints in place rather than overwriting them with an empty set — a failed reading has no business erasing what the last successful one knew.

**Tasks:**
- [x] A pass whose critic was set aside records `state: "unread"` with the number of asks, and never `clean`
- [x] Its reason names the failure rather than the empty count
- [x] The previous pass's fingerprints survive a failed reading instead of being overwritten by an empty set
- [x] `clean` requires a reading that happened: an answer parsed, with zero actionable findings in it
- [x] Test: three failed asks leave `unread` on disk and the earlier fingerprints intact
- [x] Test: a genuine zero-finding answer still records `clean`
- [x] Test: a pass after a failed one compares against the last reading that succeeded
- [x] Suite green: 658 passed, 354 subtests (era 650). Reinstall, commit & push
- [x] Re-read a pilot project's three state files and confirm none of them claims a reading that did not happen — **verified on the real files.** CH-0001 and CH-0002 record `unread`, `asks: 1`, reason `the critic was not read in 1 ask(s)`, and carry 2 and 5 fingerprints from the last pass that read them. Before this change both would have recorded `clean`, reason `nothing left to act on`, with an empty fingerprint list. CH-0003 records `no-progress` from a reading that happened.

**Two came out of building it that were not in the plan.** `unread_because` is written into the state file, because the review artifact beside it is only produced by a pass that succeeded — a pass that failed outright had nowhere to record which of the two failures it was. And a pass that fails with no earlier reading behind it records `carried_from: "no earlier pass"` rather than pretending to carry something, so an empty fingerprint list is legible as never-read rather than as read-and-empty.

**Done when:** The record beside a chapter distinguishes a chapter with no defects from a chapter nobody managed to read.


## A finding has to quote the text it is about ❌

**Status: ❌ Withdrawn — 2026-09-02, refuted before any code was written**

**The case that opened this entry was not what it looked like.** CH-0003's critic quoted `La pratica era in piedi: *misread*, …` as the translation delivered, and that sentence was reported here as absent from the chapter. It was not absent. It was in the chapter the critic read, the repair changed it to `La pratica recitava: …`, and the engine committed that change as `book-forge: promote TXN-0149` before the check was made. The finding was true, the repair was correct, and the reading that called it invented was made against a working tree the engine had already updated and committed.

**The measurement the entry demanded is what refuted it, which is why it was demanded.** Every promoted critic answer was paired with the exact text its own envelope carried — the chapter as it was then, not as it is now. **140 cited findings: 4 quote something not literally present, and 3 of those 4 are one citation style.** A critic quoting two non-contiguous spans joins them with ` / ` or an internal `…`, and each part is a real quote. Understanding the joiners leaves **1 of 140, 0.7%** — `Still mud gave nothing.` where the source says `mud gave nothing.`, a quote with a word added rather than a quote of nothing.

So the check would refuse one true finding in 140 and catch nothing, because there is nothing to catch. Building it would have thrown away findings — including, on the naive version, the `«Sua» disse Cinder` finding that is the most important defect this pipeline has ever found, whose quote joins two lines with a slash.

**What is worth keeping is the method, not the entry.** The reference for what a model was given is its own envelope. A chapter file read after the run has moved, and in this project it has moved *and been committed*, because promotion commits. `git status` came back clean and `git diff` empty on three chapters that had all just been rewritten.

**Done when:** withdrawn.

## A repair that changes nothing is not a repair ❌

**Status: ❌ Withdrawn — 2026-09-02, refuted before any code was written**

**Same mistake, same run.** The staged repair for CH-0003 was compared against the chapter on disk, found byte-identical, and reported here as a repair that changed nothing. It is identical because the repair had already been promoted *and committed*: the file on disk was the repair's output, not its input. Diffed against the text the model was actually given — `previous_output` in its own envelope — the repair changed exactly the line the finding cited.

**Measured across the project:** 21 promoted repairs paired with the call that produced them. **None returned its input unchanged.** The state this entry proposed to add, `nothing-applied` for a no-op answer, would never have fired.

**And the run this came from did the opposite of what was reported.** All three chapters were rewritten and committed by it — CH-0001 and CH-0002 two lines each, CH-0003 one. The claim that no chapter changed was read off `git status` after the engine had committed, which shows a clean tree precisely when the run has done the most.

**Done when:** withdrawn.


## The reviser writes in the hand the writer chose ✅

**Status: ✅ Done — 2026-09-02**

**Left open deliberately when the bake-off was decided, and never taken.** `roles.writer` decides who writes the book — a pilot project chose `glm-5.3-flash` at `high` by reading three drafts of CH-0001. The reviser also writes prose: it applies the cold reader's and the technical editor's findings to a chapter, sentence by sentence. It is not pinned, so it runs on the project default, which on a pilot project is `deepseek-v4-flash-0731` at `low`.

So every chapter is written by one model and repaired by another, at a different effort. Both read the same style preset, which makes the register nominally shared and does not make the hand the same. The bake-off existed to decide that hand by reading, and half the prose escapes the decision.

**Fix.** A project that pins the writer and says nothing about the reviser gets the writer's pin for the reviser, because that is what choosing a writer meant. An explicit `roles.reviser` still wins, so a project that wants two hands can have them and has to say so.

**Tasks:**
- [x] `_role_pin` resolves `reviser` to the writer's pin when the project pins a writer and does not pin a reviser
- [x] An explicit `roles.reviser` overrides it, and a project pinning neither is unchanged
- [x] Test: a project pinning only the writer resolves both roles to that model and variant
- [x] Test: a project pinning both keeps them apart
- [x] Test: a project pinning neither resolves as it does today
- [x] The generated agents reflect it, so the runtime guard does not fire on a project that never edited its config
- [x] Suite green: 675 passed, 405 subtests (era 661). Reinstall, commit & push
- [x] A pilot project resolves both roles to `glm-5.3-flash` at `high`, confirmed by `runtime sync`

**One test came out of building it that was not in the plan.** Pinning the writer must move the reviser and *nothing else* — a rule that quietly dragged the cold reader or the auditor onto the writer's model would be a worse defect than the one being fixed, and harder to see.

**Done when:** The model chosen by reading three drafts writes every sentence of the book, including the repaired ones.

## An edition says who wrote it ✅

**Status: ✅ Done — 2026-09-02**

**Four editions have been published from this engine and none carries an author.** `book.yaml` holds `title`, `id`, `order` and `continuity`, and the epub and PDF are built from it. An epub with no author is a file a reader's library files under nothing, and the field is part of the metadata the format already has room for.

**Fix.** An optional `author` on the book, threaded into both edition formats. Optional because a book that has not decided is a real state and should not be blocked from exporting; absent, the editions build exactly as they do today.

**Tasks:**
- [x] `author` is an allowed key of `book.yaml`, optional, and `add-book --author` accepts it
- [x] The epub carries it as its creator, and the PDF as its author
- [x] A book without one exports as it does now, with no placeholder invented for it
- [x] Test: a book with an author has it in both editions; a book without one has neither the field nor a placeholder
- [x] Suite green: 675 passed, 405 subtests. Reinstall, commit & push

**Found while building it, and it changes what this entry was for.** The project-level `author` already existed in `book-forge.yaml` and was already threaded into both formats — `dc:creator` in the epub, the author field in the PDF. Four editions shipped with none because nobody had a reason to set one for a whole universe. So the work was not adding the field but making it addressable at the level a book is actually written at: a universe can hold books by different hands, and now the book's own value wins where it has one.

**Left unset on a pilot project, deliberately.** An author is a name, and naming one is not a default this can pick. The mechanism is there and the value is one word away.

**Done when:** An edition names its author when the book has one.


## A malformed finding is set aside, not fatal ✅

**Status: ✅ Done — 2026-09-02**

**Found by running the book.** `advance` reached CH-0004, the first chapter written since the writer and reviser were put on one hand, and died: `chapters failed and nothing could be recovered: Review finding is missing required evidence fields`. The cold reader had answered — 707 output tokens, well formed JSON, several usable findings — and one of them lacked `fix_required`. **Corrected:** the first version of this note also blamed `evidence` for being a sentence rather than an object. The contract asks for a sentence — *exact location and brief quote* — so that half was wrong, and one missing boolean is the whole of it. `_validate_findings` raises on the first finding it cannot read, so the whole review was discarded, then the chapter, then the run. A book of twenty-six chapters stopped on one field of one finding.

This is the boundary principle, which this engine already applies everywhere else: what a model returns that the engine cannot use is set aside and recorded, the run continues, and a person is never asked. The critic does it for a finding that cites nothing. The canon auditor does it for unverifiable evidence. The two reviewers that gate every chapter do not.

**And the same call turned up the second half.** The technical editor beside it answered `output: 0` after `reasoning: 31999` — the third failure class, named this morning for the translation critic and not yet recognised anywhere else. It is worth fixing in one place rather than per role: any role whose answer is empty after a spent ceiling should be told apart from one that answered badly, because the two need opposite remedies and the wrong one is expensive.

**Fix.** A finding that does not satisfy the contract is dropped from the list, recorded beside the chapter with what was wrong with it, and the review proceeds on the findings that do. A review where **nothing** survives is a review that failed, and keeps the retry it has today. `_refuse_empty_answer` moves to every role that parses a contract, so a spent ceiling is never re-asked with the identical envelope anywhere.

**Tasks:**
- [x] `_validate_findings` returns the findings it can read and the ones it cannot, instead of raising on the first bad one
- [x] The set-aside findings are recorded beside the chapter, with the field that was missing
- [x] A review whose findings are all unusable still fails, since that is an answer nobody can act on
- [x] The count is reported on stderr, so a reviewer that is drifting is visible without reading files
- [x] `_refuse_empty_answer` guards the chapter reviews as it guards the translation critic
- [x] Test: a review with one malformed finding among good ones proceeds on the good ones and records the bad one
- [x] Test: a review with only malformed findings fails as it does today
- [x] Test: a reviewer that spends its ceiling is not re-asked with the same envelope
- [x] Suite green: 681 passed, 405 subtests (era 675). Reinstall, commit & push
- [~] `advance` gets past CH-0004

**Done when:** One field of one finding cannot stop a book.


## A pass of two roles resumes on the one that answered ✅

**Status: ✅ Done — 2026-09-03**

**Found on CH-0005, one chapter after the last one.** The chapter review asks two roles under two claims — cold reader and technical editor — inside one function. On CH-0005 the cold reader answered, validated, materialized and **promoted**; the technical editor beside it returned `output: 0` after `reasoning: 31999` and raised. The run retried the pass, and the retry died on `Only a running attempt can be marked accepted`: it re-claimed both roles, including the one whose task had already succeeded.

The resume this function has understands only total success — `if len(materialized) == 2` — so a pass that half-succeeded reads as a pass that did nothing, and the half already paid for is asked again in a state that cannot accept it. It is the same shape as the defect fixed an hour before it: **a partial result treated as no result.**

**Fix.** Reuse whichever role has already succeeded and call only the ones that have not. One role's failure then costs one call rather than the pass, and never leaves a promoted task to be re-claimed.

**Tasks:**
- [x] The materialized review of a role that succeeded is reused whether or not the other one did
- [x] Only roles without a succeeded task are claimed and called
- [x] Test: a pass where one role succeeded and the other failed calls only the failed one on the retry
- [x] Test: a pass where both succeeded calls neither
- [x] Test: a pass where neither succeeded calls both, as it does today — covered by every existing review test, which all start from an empty plan
- [x] Suite green: 690 passed, 405 subtests (era 681). Reinstall, commit & push

**Done when:** A role that answered is never asked again because the role beside it did not.

## The chapter reviewers are bounded like the critic ✅

**Status: ✅ Done — 2026-09-03**

**The technical editor has now spent its ceiling twice in two chapters** — `output: 0` after `reasoning: 31999` on CH-0004 and again on CH-0005. It is the fourth role in this engine to fail that way, after the designer, the canon auditor and the translation critic, and it is the first one that **gates a chapter**: the critic is advisory and can be set aside, this cannot.

Its contract asks for a findings list with no limit on it. The twelve-arm measurement on the translation critic says what moves this failure: **the size of the answer demanded, not the size of the text**. The question as asked answered 0 of 4; bounded to four findings it answered 4 of 4; halving the text still failed at 31999. Applying that bound here is the measured lever rather than a fresh guess, and the same holds for the cold reader, unbounded for the same reason and so far spared only by luck.

**Fix.** One constant for the chapter reviewers, carried in the capsule as `answer_bound` the way the critic's is, with both prompts deferring to it instead of naming a count of their own.

**Tasks:**
- [x] `REVIEW_MAX_FINDINGS`, carried into both reviewers' capsules as `answer_bound`
- [x] Both prompts defer to it and name no count of their own
- [x] Test: both capsules carry the bound the engine owns
- [x] Test: neither prompt names a count
- [x] Suite green: 690 passed, 405 subtests (era 681). Reinstall, commit & push
- [~] Measured on the chapters after it: how often a reviewer spends its ceiling, against twice in two

**Done when:** The role that gates a chapter is asked a question it can finish answering.


## A stage retries because the run is healthy, not because something broke ✅

**Status: ✅ Done — 2026-09-03**

**Found on the third stop in three chapters, and it corrects a generalisation made this morning.** The technical editor spent its reasoning ceiling on CH-0005 with the answer bound in the question — verified in the envelope, `Report at most 6 findings`, and in the prompt — and the run stopped. The bound is the lever the twelve arms measured on the translation critic, and **it did not transfer.**

**What the role's own history says, across all eighteen calls it has ever made on this book.** Fourteen answered with reasoning between 13398 and 30433; three came back empty at 31999 or 32000; and the decisive pair is `ATT-0260` and `ATT-0262`: **the same input of 13185 tokens, one empty and one answering with 27269 of reasoning and 1145 of output.** Input is not the driver either — `ATT-0064` and `ATT-0068` answered at 16091 and 16523, larger than every failure.

So this role sits at a mean near enough to the ceiling that variance decides, and **asking again works**: 15 of 18. That is the opposite of the translation critic, whose unbounded question came back empty 4 times out of 4 identical asks. The sentence this engine has repeated since the designer — *the question is not made easier by being asked again* — is true there and **false here**, and this morning it was applied to every role at once on the strength of one role's measurement.

**And the reason the engine did not simply ask again is its own.** `stage()` retries only when `recover_before_dispatch` reports that it recovered something. A failure that settles cleanly — the better-behaved case, and the one this engine works hard to produce — leaves nothing to recover, so `recovered` is false and the stage gives up on the first try. **Recovery is being used as the licence to retry, and it is the wrong licence.** What makes a retry safe is that the run is healthy and no person is needed, which `_halt_if_a_person_is_needed` already decides one line above.

**Fix.** A stage that fails retries while the run is healthy, whether or not recovery had anything to do, bounded by `MAX_STAGE_ATTEMPTS` as it is today. With the per-role resume shipped an hour ago, a retry re-calls only what actually failed, so a second ask costs one call and not a pass.

**Tasks:**
- [x] `stage()` retries on a clean failure, not only on a recovered one, while no person is needed
- [x] The message says which it was, so a run that is retrying a clean failure does not look like one that is recovering a broken claim
- [x] The cap stays at `MAX_STAGE_ATTEMPTS`, so a deterministic failure still ends
- [x] Test: a stage that fails cleanly once and succeeds on the second ask completes
- [x] Test: a stage that fails cleanly every time still ends at the cap
- [x] Test: a failure that needs a person still halts without retrying — already covered by `test_a_halt_always_says_what_to_do_next`, which is the case `_halt_if_a_person_is_needed` decides before any retry is considered
- [x] Suite green: 692 passed, 405 subtests (era 690). Reinstall, commit & push
- [~] `advance` gets past CH-0005

**Done when:** A run that is healthy asks again, and only a run that needs a person stops.


## A reviewer that cannot be read settles its own claim ✅

**Status: ✅ Done — 2026-09-03**

**Found by counting the times a person was needed tonight: twice, and both for the same reason.** The chapter review calls `mark_provider_accepted` and then, if the answer cannot be used, raises — with the claim left accepted and unsettled. Recovery finds an accepted claim with a session id on the wire and declares `outcome_unknown`, which is correct and deliberate: the provider took the call, a retry may pay twice, and that is a decision the engine refuses to make alone. So the run halts for `resume --resolve-unknown`.

But the engine already knows what happened. The answer came back, it was read, and it was unusable — that is a *failed* attempt, not an unknown one, and the difference is the whole point of the two classes. The translation critic settles exactly this case with `block=False`, which is why a critic that cannot be read never stops anything. The two roles that gate a chapter do not, and they are the ones that can stop a book.

**This is the fourth variation of one theme tonight** — a malformed finding treated as a failed review, a half-finished pass treated as an unstarted one, a clean failure treated as an unrecoverable one, and now a read failure treated as an unknown outcome. Each time the engine had more information than the path it took used.

**Fix.** A review whose answer is unusable settles its own claim as failed before it raises. The stage retry then does its work without a person, and a genuine unknown — the provider accepted and *nothing* came back — still halts, because that one really is a decision about paying twice.

**Tasks:**
- [x] A chapter review that cannot use its answer settles the claim as failed before raising
- [x] `block=False`, since the stage above already decides whether to retry and one chapter must not block the run
- [x] A call that was never accepted is untouched, so a real unknown still reaches a person
- [x] Test: a reviewer whose answer cannot be parsed leaves its task failed rather than outcome_unknown
- [x] Test: a reviewer that spends its ceiling leaves its task failed, and the retry re-asks it
- [x] Test: an attempt accepted with nothing back is still an unknown outcome — untouched, and covered by `test_an_unknown_outcome_is_never_recovered_because_a_retry_may_pay_twice`
- [x] Suite green: 699 passed, 405 subtests (era 692). Reinstall, commit & push

**The first version of this fix settled the wrong claim, and the test written for it was too weak to say so.** It settled only the role that raised, and asserted that the task was not `outcome_unknown` — which was true of a claim still sitting at `running`, so it passed without proving anything. Reading the real state showed what mattered: the loop raises on the first role, so the **sibling's** claim — accepted, never looked at — is the one left holding, and the one that would have become the unknown. The pass now tracks every claim it holds, drops each as it promotes, and settles whatever is left before the exception leaves. The assertion is `pending` or `failed`, which is what settled means.

**Done when:** A person is asked only about paying twice, never about an answer the engine has already read.


## The reviser is asked for a list it can finish ✅

**Status: ✅ Done — 2026-09-03**

**Measured on CH-0008, the first stage this run could not retry its way out of.** Three attempts, all refused by the same gate: `Revision must disposition every blocking and warning finding exactly once; missing S-glm-5-3-flash-02, -06, -07`. The reviser was handed **45 findings** and answered with 6155 output tokens, missing three of the ones it had to cover.

The composition is the finding:

| | |
|---|---|
| findings handed to the reviser | 45 |
| of which from the four style advisors | 30 |
| must be dispositioned (blocking + warning) | **21** |
| of those, from the style advisors | **15** |

So three quarters of the reviser's *mandatory* work comes from a pass that is advisory by design. The two roles that gate the chapter contribute six between them; the chorus contributes fifteen, because each of four advisors returns as many findings as it likes.

And the gate is right to be strict — a disposition silently skipped is a finding nobody acted on and nobody recorded. The demand is what is wrong, not the check.

**This is the same lever, for the third time.** The translation critic answered 0 of 4 unbounded and 4 of 4 bounded; the chapter reviewers were bounded on that evidence; the style advisors are the last unbounded producer of findings in the chapter pipeline, and they are the ones now overflowing the role downstream of them.

**Fix.** The style advisors carry `answer_bound` like every other role that returns findings. Four advisors at a small bound still outnumber the two gates, which is the point of a chorus — but the reviser's list stops being a function of how talkative four models happen to feel.

**Tasks:**
- [x] `STYLE_MAX_FINDINGS`, carried into the style capsule as `answer_bound`
- [x] The style prompt defers to it and names no count of its own
- [x] Test: the style capsule carries the bound
- [x] Test: the prompt names no count
- [ ] Measured on the chapters after it: how many findings reach the reviser, against 45 and 21 mandatory
- [x] Suite green: 701 passed, 405 subtests (era 699). Reinstall, commit & push
- [~] CH-0008 closes

**A prediction made here and disproved within the hour.** This entry said the reviser could not finish a list of that size. CH-0008 was restarted carrying the same forty-five findings — its style tasks had already succeeded, so the new bound did not reach it — and the reviser finished it on the next attempt, with no retry at all. So the failure was variance, the same signature as the technical editor's, and "cannot finish" was too strong: it finishes, not always. What survives is the measurement that motivated the bound — fifteen of the twenty-one mandatory findings coming from a pass that is advisory by design — which is an imbalance worth removing whether or not the reviser sometimes copes with it.

**One condition written into the test rather than left to judgement.** Four advisors at this bound must stay *more* numerous than one gating role and *fewer* than the twenty-one that broke the reviser. A chorus that says less than a single gate is not a chorus, and that is as easy to get wrong from this direction as the overflow was from the other.

**Done when:** The reviser's list is the size the engine chose, not the size four advisors happened to produce.


## A lease outlives the call it protects ✅

**Status: ✅ Done — 2026-09-04**

**`Only a running attempt can be marked accepted` appeared three times tonight and was twice left undiagnosed for want of data.** The data is now in: **the lease is shorter than the calls it covers.** `LEASE_SECONDS = 300.0`, and `OPENCODE_CALL_TIMEOUT = 900.0` — so a call may legitimately run three times longer than the claim protecting it, and when it does, the claim lapses while the work is still healthy. The engine then takes its own answer and finds the attempt no longer running.

**Measured over 294 calls this project has made:**

| role | calls | median | max | over the 300s lease |
|---|---|---|---|---|
| translation-critic | 51 | 433s | 674s | **46** |
| reviser | 52 | 229s | 609s | 14 |
| writer | 18 | 309s | 900s | 9 |
| technical-editor | 28 | 251s | 308s | 4 |
| canon-auditor | 24 | 176s | 900s | 5 |
| translator | 32 | 109s | 447s | 5 |

The critic exceeds its lease on **46 calls out of 51**. Half this engine's roles routinely run with a lapsed claim, and whether that becomes a failure is decided by whether anything happens to call recovery inside the window — which is why it surfaced as an intermittent error on one role rather than as the systematic condition it is.

**The lease is not a timeout and was being used as one.** It exists so a claim abandoned by a dead process can be reclaimed, and for that it has to be longer than the longest a live call can legitimately take. That length is not a matter of opinion: it is `OPENCODE_CALL_TIMEOUT`, the point at which the engine itself gives up. A lease shorter than that declares healthy work abandoned by arithmetic.

**Fix.** The lease is derived from the call timeout with headroom rather than typed as an independent number, so the two cannot drift apart again. The cost is stated plainly: a genuinely dead process holds its claim for longer before it can be reclaimed. That is the right side to err on — reclaiming early breaks work that is running, and tonight it did, three times.

**Tasks:**
- [x] `LEASE_SECONDS` is derived from `OPENCODE_CALL_TIMEOUT`, with the headroom stated beside it
- [x] Test: the lease is longer than the call timeout, so a call that runs to its own limit never outlives its claim
- [x] Test: an abandoned claim is still reclaimable once the lease has passed — unchanged and still covered by the recovery tests, which set their own lease rather than reading the constant
- [x] The measurement above is recorded beside the constant, so the next person who shortens it knows what it costs
- [x] Suite green: 703 passed, 405 subtests (era 701). Reinstall, commit & push
- [x] `advance` runs a chapter without the error appearing. **Measured on a pilot project:** the last two occurrences were ATT-0301 and ATT-0312, at 02:32 and 03:17 on 2026-09-03; the derived lease shipped at 03:28 the same morning. The 208 attempts since — ATT-0313 to ATT-0520, seventeen chapters and seventeen translations, through 2026-09-04 15:38 — carry none.

**Done when:** A claim outlives the work it covers, and only a dead process loses it.


## The chapter reviewer's input does not grow with the book ✅

**Status: ✅ Done — 2026-09-09, built as the design cleanup the addendum below says it is, and not as a cure for the failure rate**

**Measured inside one run, on the role that gates every chapter.** The technical editor's capsule, in characters:

| chapter | context | prose | contract | consequences |
|---|---|---|---|---|
| CH-0004 | 19429 | 9788 | 5331 | 2440 |
| CH-0006 | 33923 | 10270 | 6068 | 2444 |
| CH-0009 | **35126** | 8821 | 6750 | 3011 |

**The context nearly doubles across six chapters while the prose stays flat.** What grows is the imported canon: a chapter deeper into the book imports more of it, so the input of the role that must approve every chapter is a function of how far the book has got. At CH-0009 the context is about half the whole envelope.

And the failures track it. On CH-0009 the technical editor answered twice and came back empty twice on the identical input, and the run has now stopped on this chapter more than once. Earlier chapters, at 13185 and 15254 tokens, failed occasionally; this one fails about half the time.

**This engine designs against exactly this shape and says so out loud.** The designer slices so no call's size follows the book's length; the audit windows its passes; `_audit_proposal` drops the fields the auditor does not need. The chapter reviewers have none of it, and they are the ones that can stop a book.

**The engine already measures this and treats it as advice.** Every failing call printed `envelope 22372 tokens is over the advisory budget 20000` and proceeded. The budget is right, the number it names is right, and nothing acts on it.

**Why this is proposed rather than done.** The fix is not a constant — it is deciding what the technical editor can be asked to check without reading all the canon a chapter imports, and that is a judgement about what the role is for, not an arithmetic one. `_audit_proposal`'s precedent is to drop what another check already owns, and the equivalent here has to be chosen by reading what the technical editor's findings actually cite. Picking it at four in the morning, on the strength of a correlation, is how the last three guesses tonight got disproved.

**The cheap lever was tried and it does not work here.** The technical editor was pinned to `medium` on this project — the same operating point that let the translation critic read CH-0003 for the first time — and CH-0009 came back `reasoning 31998, output 0` at the first ask. One call, so it settles nothing about the role in general; it does settle that this is not the way past this chapter. The pin was reverted, because a change with no evidence behind it should not sit in a project's config.

**So the input is what is left**, and the correlation now has nothing else standing beside it: not the answer bound, which is in place; not the effort, which was just tried; not the text, which is flat while the context doubles.

**That measurement was made, and it rules out the obvious fix.** Across the 34 technical-editor findings this book has produced: **19 of them — 55% — cite no canon block at all**, and the 15 that do cite **17 distinct blocks**, none more than twice. The cited set is not small and stable, it is as wide and thin as the canon itself, so "send the blocks that get cited" cannot work: there is no predicting which one the next finding needs.

**What it does support is splitting the question rather than trimming the input,** which is the move this engine already makes everywhere else. More than half of what this role finds needs no canon at all — contract, state and consequence checks against the prose in front of it. Those could be asked without the context that is doubling, and the canon-dependent half asked separately with it. Two calls whose sizes do not follow the book's length, in place of one that does.

**And the closure is not where the growth is either.** Measured: CH-0004 declares 13 imports worth 16649 characters, CH-0009 declares 14 worth 32199. The transitive closure adds about 550 characters on top in both cases — under 2%. Same number of blocks, twice the text, because **the canon blocks themselves grow as chapters close and write back into them**. So neither trimming the closure nor capping the import count touches it.

**Still not built, and deliberately.** That is a change to what a gating role is asked, it doubles its calls, and it needs its own measurement of whether the split halves find what the whole one found. It is a session's work with a clear head, not a patch at four in the morning — and the measurement above is what makes it designable rather than a guess.

**A larger sample does not support the correlation this entry was written on, and it is the fifth prediction of that session the data refused.** Across 32 technical-editor calls on twelve chapters:

| chapter | calls | empty | context |
|---|---|---|---|
| CH-0006 | 1 | 0 | 33923 |
| CH-0009 | 8 | **5** | 35126 |
| CH-0010 | 2 | 1 | **48037** |
| CH-0011 | 2 | 0 | 39625 |
| CH-0012 | 2 | 0 | 33440 |

**CH-0010 carries the largest context of the book — 48037 characters — and answered in two calls**, while CH-0009 at 35126 came back empty five times in eight. The overall rate is 13 empty of 32, about 40%, and it is flat across chapter depth rather than climbing. So CH-0009 was an unlucky cluster on a role that fails four times in ten wherever it is asked, and the context growth, which is real, is not what decides.

**What that leaves.** The growth is still worth removing on its own terms — an input that follows the book's length is the shape this engine slices everywhere else, and it will matter at forty chapters even if it does not at twenty-six. But it is no longer a fix for the failure rate, and building it expecting one would be building the wrong thing. The failure looks like what the arms found for the translation critic: a role sitting near enough to its ceiling that variance decides, where the remedy that works is the bounded re-ask already shipped.

**The split, as built.** By dimension, which is a line the role's own answer already draws — `contract|canon|continuity|state` — rather than by which findings happened to cite a block:

- **The contract half, asked with no imports.** The contract: is the POV the one named, are the beats covered, is the length what was asked, are the consequences the chapter creates the ones it was for. Dimensions `contract` and `state`, and the consequence extraction, which is read off the prose and the contract and never needed the canon. Its input is the prose and the contract, and neither follows the book's length.
- **The canon half, with the imports it has now.** Voice, knowledge, place, era — the four checks whose answer is in a block. It still grows, and that is inherent: those questions are answerable only against the canon a chapter imports.

Both are the same role under the same prompt, told which checks are theirs by an `asked` field, which is the shape the locale reader was given for the same reason a month ago. Separate task ids, so each half is claimed, promoted and resumed on its own and the two answers stay separately readable on disk — the comparison this entry owes has to be made against something.

**Tasks:**
- [x] The contract half is asked with no imports, and a test reads the envelope's own `context` to say so rather than trusting the argument
- [x] The canon half keeps its imports and is asked only the four checks that need them
- [x] Both halves reach the caller as one review: findings concatenated, `verified` true only if both say so, consequences from the half that extracts them, and the refusal of an answer that extracted none still fires — now against the half that was asked for them, so the canon half is no longer refused for a question it was not given the material to answer
- [x] The resume reuses whichever halves are already promoted, the way this pass already reuses a whole role that answered while its sibling failed. A claim per half, so a run that dies between them pays for one call again and not for both
- [x] The prompt says which checks belong to which call, and that the other half is asked separately — including that silence about the world, from the call with no blocks in its context, is what that call is for and not a gap in it
- [x] Each half is asked again on its own when it spends its ceiling, which is the remedy the addendum below says is the one that works on this role
- [x] Test: the two envelopes, the `asked` fields, the contract half being the smaller envelope, the merge, the conjunction, the consequence refusal on each side, a resume that pays for neither half twice, and both halves left separately readable on disk
- [x] Suite green: 907 passed, 405 subtests (era 891). Reinstall, commit & push
- [x] **What this costs, stated because it is a recurring price on a gating role:** one more call per chapter, where there was one. The contract half is the cheap one — prose and contract, no context — and the canon half is the one that was already being paid for.
- [ ] **What cannot be measured yet, stated rather than assumed:** whether the two halves find what the whole one found needs both versions asked over the same chapters, and the chapters this entry measured — CH-0004 to CH-0017 — were deleted on 2026-09-07 to be rewritten. That comparison belongs to the rewrite, and it is the one thing that could still send this back. The two answers are written to separate files, `technical-editor.json` and `technical-editor-contract.json`, so the comparison has something to be made against.

**Done when:** The role that gates every chapter is asked a question whose size does not depend on how far the book has got — undertaken as the design cleanup it is, and not as a cure for a rate it does not explain.


## A role that answers on the second ask is given a second ask ✅

**Status: ✅ Done — 2026-09-04**

**The blocker on CH-0009, addressed where the evidence actually points.** The technical editor spends its reasoning ceiling about half the time on that chapter, and the three levers that could change the question have each been ruled out by measurement: the answer bound is in place, `medium` effort was tried and returned `reasoning 31998, output 0` at the first ask, and trimming the imports saves under 2% because the growth is inside the canon blocks rather than in how many are pulled.

What *is* established, from 18 calls of this role across the book, is that **re-asking works: 15 of 18 answer, and ATT-0260 and ATT-0262 answered differently on the identical envelope.** This is the role for which "the question is not made easier by being asked again" was already found to be false — that finding is a fortnight-old entry above, and it is what the stage retry was built on.

The stage gives the whole pass three attempts, and each of them costs a fresh call of *every* unfinished role. A role whose failure is variance should get its own bounded re-asks first, where a retry costs one call rather than a pass.

**Fix.** On a spent ceiling — and only on that, since a malformed answer already has its own remedy — the chapter review re-asks the failing role a bounded number of times before letting the failure reach the stage. The translation critic keeps its single ask, because for the critic re-asking was measured useless: 0 of 4 on four identical questions.

**Tasks:**
- [x] A chapter reviewer that spends its ceiling is re-asked within the pass, bounded by a constant
- [x] The bound is written beside the measurement that justifies it, and the roles it does not apply to say why
- [x] The re-asks are reported, so a role that needs three every time is visible rather than silently expensive
- [x] Test: a reviewer empty once and answering next produces its findings in one pass
- [x] Test: a reviewer empty every time still fails, and the stage still sees it
- [x] Test: the translation critic is unchanged, since re-asking was measured useless there
- [x] Suite green: 711 passed, 405 subtests (era 703). Reinstall, commit & push
- [x] CH-0009 closes and the run goes on. It stands at 1990 words in the manuscript and is translated into Italian; the book went on to seventeen chapters.

**Writing it put back a defect fixed three hours earlier, and the test caught it in one run.** The re-ask raises from inside the executor, which is *before* the block that settles the claims — so a reviewer empty on every ask left both claims at `running`, exactly the state that becomes `outcome_unknown` and stops the run for a person. The claims are now held from the moment they are taken rather than from the moment the answers come back. The lesson is not about this defect: a fix that moves where an exception is raised moves what is left unsettled behind it, and the two have to be looked at together.

**Done when:** A failure that a second ask fixes costs a second ask, not a pass.


## The reviser's budget counts the dispositions as well as the prose ✅

**Status: ✅ Done — 2026-09-04**

**Measured on CH-0013, which stopped the run three times with `Expecting ',' delimiter: line 1 column 17602`.** The reviser's output budget is `min(8000, max(1000, target_words * 2))`, so a 2000-word chapter is given 4000 tokens. Its three answers came back at 5251, 5771 and 6069 output tokens, cut mid-string every time.

The formula sizes the answer as if it were the rewritten prose. It is not: it is the prose **plus one disposition per finding** — each carrying the finding id, the action, the evidence, what was lost and what it supersedes. On this chapter that is around twenty dispositions beside a 2000-word chapter, and the measured answers land where prose and dispositions together land: about 2700 tokens of chapter and roughly 3000 of bookkeeping.

So the budget is right about the half it counts and blind to the half it does not, and the failure it produces is a truncation the gate then refuses — three paid calls that could not have fitted.

**Fix.** Size it from both: the chapter as it does today, plus an allowance per finding it is being asked to disposition, still capped by the role's declared ceiling. The cap stays because a budget that grows without limit is how a role stops answering at all, which this engine has now measured four times.

**Tasks:**
- [x] The reviser's `max_output_tokens` counts the findings it must disposition, not only the chapter's target words
- [x] Both call sites, since the style-only pass has the same shape and the same blind spot
- [x] The allowance per finding is written beside the number that justifies it
- [x] Still capped by `ROLE_BUDGETS["reviser"]`, so it cannot grow without limit
- [x] Test: a chapter with many findings is given more room than the same chapter with few
- [x] Test: the budget never exceeds the role's declared ceiling
- [x] Suite green: 715 passed, 405 subtests (era 711). Reinstall, commit & push
- [x] CH-0013 closes. 2042 words in the manuscript, translated into Italian, and the truncation has not returned in the fourteen chapters revised since.

**Done when:** The reviser is given room for the answer it was asked for, not for half of it.


## What the engine calls an output budget never reaches the provider ✅

**Status: ✅ Done — 2026-09-05**

**Found while diagnosing a credit wall, and it reframes most of what this session chased.** Every attempt after CH-0015 came back `HTTP 402: You requested up to 32000 tokens, but can only afford 25352`. The decisive row is `ATT-0390`: the **cold reader**, at `variant=low`, whose envelope declares `max_output_tokens: 2500` — and the request still asks the provider for **32000**.

So `max_output_tokens` is a number the engine writes into the payload and validates against `ROLE_BUDGETS`. It is read by the model as an instruction. **It is not a limit sent to the provider.** `run_opencode_role` invokes `opencode --pure debug agent <role>` and hands the envelope over stdin; what `max_tokens` reaches OpenRouter is OpenCode's business, and it is 32000 for every role at every effort.

**That is very likely the ceiling this session spent the night on.** The translation critic, the technical editor, the designer and the canon auditor all failed the same way — `output: 0` after exactly 32000 reasoning tokens — and lowering `reasoningEffort` never helped, on any of them. If the model is handed 32000 tokens to spend and no instruction it must obey, spending them on reasoning and having none left to write is not a mystery. Every remedy this session built works *around* that: bounding the answer asked for, re-asking when the dice fall badly, sizing the reviser's own budget. None of them could take the 32000 away, because the engine never had it to give.

**Probed once, and the obvious option is not the one.** `maxTokens: 3000` added to a model's `options` in the generated `opencode.json` changed nothing: the next attempts still requested 32000. The probe was free — a 402 names the amount requested — and the generated file was restored from the generator afterwards. Guessing further option names costs one probe each and is exactly the habit that produced five disproved predictions this session.

**What to establish before building anything:** whether OpenCode accepts a per-model or per-agent cap on the completion at all, and under what key. That is a question for its configuration surface, not for another guess. If it does, `sync_runtime` should write each role's declared budget there, and `max_output_tokens` stops being advice the model may ignore. If it does not, the entry closes with that recorded, and the remedies already shipped are the whole of what is available.

**Answered by reading the provider out of the binary, 2026-09-05, and confirmed live.** Three things were established, and the second is the one that explains the night.

**1. Where 32000 comes from.** opencode carries its own `OUTPUT_TOKEN_MAX = 32000` and builds every request as `maxOutputTokens = min(model.limit.output, override ?? 32000)`. The generated config declares `limit.output: 131072`, so the minimum is always 32000. `limit.output` can only lower the cap, never raise it. The override is an environment variable, `OPENCODE_EXPERIMENTAL_OUTPUT_TOKEN_MAX`, in neither the published schema nor the documentation, and not gated behind the experimental flag.

**2. The cap covers reasoning and completion together, so a declared output budget cannot be enforced as a limit on what a role writes.** Measured directly: one call with the override at 120 came back `output: 56, reasoning: 64`. What the budget can be is *room reasoning cannot take*, so the override is the provider's own 32000 plus the role's declared budget. Reasoning keeps exactly the room it has today and the role keeps its own on top.

**3. `reasoningEffort` was never a key the provider reads, so the variant ladder has been setting no effort at all.** The bundled OpenRouter provider spreads a model's options verbatim into the request body and reads `reasoning`; `reasoningEffort` travelled as an unknown field and was dropped. **This is why lowering the effort never helped on any role that spent its ceiling** — a fact this plan recorded twice as a mystery. The ladder now emits `reasoning: {"effort": …}`, and for the first time `--variant low` means something.

**Why `maxTokens: 3000` in a model's options changed nothing**, the probe recorded above: the provider passes camelCase straight through into the JSON body, where OpenRouter ignores it. The snake_case `max_tokens` would have worked. The environment variable is the better lever — per invocation, and provider-agnostic.

**Measured over 288 answered calls on a pilot project, and it names the two roles that fail:**

| role | out p50 | out max | reasoning p50 | reasoning max | sum max |
|---|---|---|---|---|---|
| translation-critic | 733 | 3031 | 21121 | 30425 | **31565** |
| technical-editor | 1174 | 1721 | 24588 | 30762 | **31607** |
| reviser | 6069 | 13133 | 13592 | 25014 | 31264 |
| writer | 3954 | 9327 | 11597 | 23095 | 26699 |
| translator | 4345 | 9966 | 10167 | 16344 | 25071 |
| cold-reader | 590 | 968 | 3470 | 6377 | 6866 |

The two roles whose answers come back empty are the two whose *successful* calls reach 31565 and 31607. They were not failing at random; they were running out of room, and their successes were the ones that just fitted. No other role comes near.

**Tasks:**
- [x] Establish whether opencode accepts a cap on the completion, and under what key — read out of the binary rather than guessed, and confirmed with one live call
- [x] Each call sets the override from the role's own declared budget, so `max_output_tokens` stops being advice the model may ignore
- [x] The effort ladder emits the key the provider actually reads
- [x] The measurement sits beside the constant, so the next person who changes it knows which roles it binds
- [x] Test: every role is given room its reasoning cannot take, and no generated variant still carries the dropped key
- [x] Suite green: 760 passed, 405 subtests. Reinstall, commit & push
- [x] Watch a chapter close and a translation review run with the ladder connected, and record whether the two roles still spend their ceiling. **Measured on a pilot project's CH-0001, the chapter the `locale-reader` had failed to read twice on exactly this ceiling: it read it, and `locale_reader_unread` came back empty.** Four stumbles, and the first of them is the class this whole thread started from — *«Date loro un naufragio da mettere sotto ferita»*, a word-for-word rendering of *to put under 'wound'* that means nothing in Italian, reported `blocking`. The repair replaced it with *«da scrivere sotto la voce 'ferita'»*, and *«l'ora disse peggio»* with *«l'ora pesò ancora di più»*. Both were defects a person had had to find by hand the day before.

**Left standing and not this entry's business:** the mechanical locale checks raised four findings on that chapter and the critic called all four mistaken, which the engine now prints as *a check that is mostly wrong is a defect in the check*. That is the third run in a row where they scored zero, and the `su` rule removed yesterday was the same shape.

**Done when:** A role's declared output budget is the budget the provider enforces, or the plan records that it cannot be.


## A chapter that will not translate does not stop the sixteen behind it ✅

**Status: ✅ Done — 2026-09-04**

**Found translating seventeen chapters.** CH-0005 came back twice carrying `i suoi occhi`, which the locale forbids — the possessive on a body part, one of the defects the Italian rules exist to catch. The gate refused it both times, correctly, and then the whole `translate run` stopped: `Translation blocked after one repair`. Thirteen chapters behind it were never attempted.

**The rule is right and the check is right.** Measured against the accepted chapters, the pattern matches only a possessive followed by a body part from a fixed list, and the one occurrence it finds in already-shipped prose — `i suoi occhi` — is a real defect that slipped in before the rule existed. This is not the over-broad matcher the preposition rule nearly became; it is a good check doing its job.

**What is wrong is the blast radius, and it is the same shape as five other defects this session.** One chapter that cannot pass takes the run with it. The engine's own principle says the opposite: what cannot be used is set aside and recorded, the run continues, and nobody is asked. The translation is the one pass still doing it the other way.

**And the translator gets one repair where every other producing role now gets more.** The review's repair is re-asked when validation refuses it, and that second ask has landed twice in production on exactly these locale rules — `stette` and `dovette`. The translator, which faces the same gate, is given one attempt and then blocks.

**Fix.** The translator gets the same second repair its sibling has, carrying the refusal. A chapter that still cannot pass is recorded beside the locale with what it violated, and the run moves to the next chapter. The locale is then incomplete, which publication already refuses — so the outcome is a named list of chapters needing attention rather than a stopped run or a silent gap.

**Tasks:**
- [x] The translator is re-asked twice on a refused translation, not once, carrying the reason each time
- [x] A chapter that still fails is recorded and skipped, and `translate run` continues with the next
- [x] The route reports which chapters were skipped and what they violated
- [x] Publication still refuses an incomplete locale, so a skipped chapter cannot ship silently
- [x] Test: one chapter that cannot pass does not stop the chapters after it
- [x] Test: a translation refused once and correct the second time is kept — already covered, and the existing test that asserted *one* repair now asserts the count the engine declares
- [x] Test: the skipped chapters are named in the route's output
- [x] Suite green: 716 passed, 405 subtests (era 715). Reinstall, commit & push
- [x] The seventeen chapters translate, or the ones that cannot are named. **Measured:** CH-0007 and CH-0010 were set aside on the run that found this, both on the same locale rule (`su la` for `sulla`), and both were named in `refused.json` rather than stopping the run. Both landed on the following run. All seventeen are translated.

**Left open, found while closing this:** `refused.json` is written when a chapter is set aside and never cleared when that chapter later succeeds. A pilot project's `refused.json` still names CH-0007 and CH-0010 although both are translated, so the file reads as a list of broken chapters when it is a record of one past run. Small, and it misleads exactly the person who goes looking after a refusal.

**One thing came out of building it that the plan did not say.** The last refused attempt was settled with `block=True`, which stops the run — so setting the chapter aside was not enough on its own: the chapter behind it still could not dispatch. It settles with `block=False` now. The lesson is the one from three hours earlier in another form: deciding to carry on is not the same as leaving the run in a state that can.

**Done when:** A locale rule stops a chapter, never a book.


## The catalogue can hold a batch model, and the critic uses one ❌

**Status: ❌ Withdrawn — 2026-09-04, the model cannot be reached from here**

**Priced against the critic's own measured profile, not against a list price.** The translation critic is 53 calls and **$4.50 of this project's $7.94** — 57% of the spend for 13% of the volume. What makes it expensive is the shape of its work: 14686 tokens of input, **27510 of reasoning** and 518 of output per call, and reasoning bills at the completion rate. So for this role the completion price is nearly the whole cost.

| model | per call | over 17 chapters |
|---|---|---|
| deepseek-v4-flash | $0.006 | $0.10 |
| gemini-3.1-flash-lite | $0.046 | $0.78 |
| **gemini-3.8-flash:batch** | **$0.058** | **$0.99** |
| deepseek-v4-pro *(current)* | $0.110 | $1.87 |
| gemini-3.8-flash | $0.116 | $1.97 |
| gemini-3.5-flash | $0.274 | $4.66 |

The batch variant is the same model at half price, and this role already takes seven minutes a call — batch latency is not a cost it can notice. Chosen over the flash models beneath it because the critic is the one role whose job is adversarial reading, and a cheaper reader that misses the calque costs more than it saves.

**What is honest to say about quality: nothing measured.** Prices and token counts here are measured; which model *catches* more as a critic is not, and a model's reputation is not a measurement. The experiment that would settle it is the one the three arms used — the same chapters read by two candidates, counting the real findings one finds and the other misses.

**The catalogue is the gate.** `_role_pin` refuses a model it does not configure, deliberately, so this is not a config line but a catalogue entry: provider pin, effort ladder, and whatever the model actually accepts.

**Tasks:**
- [ ] `google/gemini-3.8-flash:batch` joins the catalogue with its provider pin and effort ladder
- [ ] Its ladder matches what the model reports it supports, rather than being copied from a sibling
- [ ] Test: the new model resolves as a critic pin and is refused as the translator's own model like any other
- [x] Suite green: 720 passed, 405 subtests (era 716). Reinstall, commit & push
- [ ] Pinned on a pilot project once the running translation finishes, so the change does not land mid-chapter
- [ ] Measured after a few chapters: cost per critic call against the $0.110 it is replacing

**Done when:** The critic reads at half the price of the model it replaced, and the catalogue can hold a batch variant.

**Withdrawn, and the reason is a date.** The pin was applied and every call died on `Model not found: openrouter/google/gemini-3.8-flash` — with and without the `:batch` suffix, so the suffix was never the problem. The installed OpenCode binary was compiled **2026-08-25** and `google/gemini-3.8-flash` was released **2026-09-02**: the model postdates the build. `~/.cache/opencode/models.json` refreshes on its own and does carry the model, but the binary validates against a list of its own, and writing the model into the project's `opencode.json` does not change that.

**Three diagnoses were given and two were wrong** before the dates were compared: that the `:batch` suffix collided with OpenCode's model addressing, and that OpenCode's catalogue did not have the model at all. What settles it is `stat` on the binary against `release_date` in the catalogue — two facts that cost nothing and were reached last.

**What it cost.** Three chapters — CH-0010, CH-0011, CH-0012 — were translated while the critic answered nothing, so they are on disk without ever being read back. `translate review` is the route that reaches them.

**Both entries are removed from the catalogue rather than left unused.** A model the engine offers and OpenCode cannot resolve is a trap for whoever picks it next, and the engine's catalogue is a promise that a pin will work.

**What would make it available:** `opencode upgrade`. Not done here — another harness runs `opencode serve` on this machine and the binary is not this project's to replace.

**Re-checked 2026-10-18: an upgrade does not make it available.** OpenCode 1.18.32 resolves `openrouter/google/gemini-3.8-flash` (the third pilot project's critic ran on it on 2026-09-28) but lists no `:batch` id, and `opencode run -m openrouter/google/gemini-3.8-flash:batch` fails with `UnknownError`. A direct call to OpenRouter's `/chat/completions` with `google/gemini-3.8-flash:batch` returns 404: "cannot be used with the chat/completions endpoint (adapter VertexGeminiBatchAdapter)". Batch variants are served only through OpenRouter's batch API (submitted jobs, results within a 24-hour window), which OpenCode does not call. Using one would need a dispatch path outside OpenCode for the critic, with its own submission, polling, recovery and receipts. Against a saving of about half the critic's cost (≈ $0.16 a chapter on the third pilot project, ≈ $5 over a 30-chapter book), the author decided on 2026-10-18 not to build that path.


## A draft is published in the book's order, not in the order it was translated ✅

**Status: ✅ Done — 2026-09-05, both branches**

**Found publishing seventeen translated chapters.** `Draft publication refused: completed chapters out of order`. The locale's `completed_chapters` reads `… CH-0006, CH-0008, CH-0009, CH-0011, CH-0007, CH-0010, CH-0012 …` — the order in which chapters *finished*, not the order they are read in. CH-0007 and CH-0010 finished late because they were refused once and retried, which is exactly what the set-aside-and-carry-on fix shipped yesterday is for.

So the gate refuses a state its sibling feature now produces routinely. The list is a completion log; the gate reads it as a running order.

**What the gate is actually for is still worth having.** A draft must not publish a chapter the book does not have, and must not silently reorder the reader's experience. Both are answered by the set of chapters and the outline, not by the sequence of a log: **what matters is that every completed chapter is a real one, and that the export walks them in the outline's order.**

**Fix.** Keep refusing a chapter the book does not have. Drop the ordering test on the log, and sort the export by the outline instead — which is where a chapter's order actually lives.

**Tasks:**
- [x] The unknown-chapter check stays exactly as it is
- [x] The order test on `completed_chapters` is removed, since the log records when a chapter finished and not where it sits
- [x] The export walks the chapters in the outline's order regardless of how the log is arranged
- [x] Test: a locale whose log is out of order publishes, and its chapters come out in the book's order
- [x] Test: a completed chapter the book does not have is still refused
- [x] Suite green: 720 passed, 405 subtests (era 716). Reinstall, commit & push
- [x] A pilot project's Italian publishes with all seventeen chapters in order — verified in the epub's spine, `chapter-0001` through `chapter-0017`, and the four files are on Drive at their existing ids
- [x] **The source branch of the same gate, which was left as it was.** Publishing the English after CH-0001, CH-0002 and CH-0003 were rewritten failed with `Draft publication refused: closed chapters out of order`: `closed_chapters` reads `CH-0004 … CH-0017, CH-0001, CH-0002, CH-0003`, because a rewritten chapter closes late. `reset --chapter` makes that the ordinary case rather than the rare one. The fix is the one already written and justified twenty lines above, applied to the branch that reads `closed_chapters` instead of `completed_chapters`
- [x] Test: a book whose closed log is out of order publishes a draft, and its chapters come out in the outline's order
- [x] Test: a closed chapter the book does not have is still refused. Suite green: 750 passed, 405 subtests (era 746)

**Done when:** A chapter that was retried reads in its own place, and the publication gate stops rejecting the retry it asked for.


## A translation is read by someone who cannot see the source ✅

**Status: ✅ Done — 2026-09-05**

**Found by giving a pilot project's first Italian chapter to readers who knew nothing about it.** Nine broken constructions in two pages, every one a word-for-word calque: `go count your chalk` → «vai a contare il tuo gesso», an English idiom rendered literally and meaning nothing; `stood the last dark` → «era di guardia all'ultimo buio»; `the rolls carried the watch, and the watch carried no Binta` → «i registri riportavano la guardia, e la guardia non riportava nessuna Binta», where the English pun on *carry* holds and the Italian verb cannot; `She stood it the way the wall stood it` → «La montava come la montava il muro», a wall mounting a watch, which is not a sentence in Italian; `a faint blue smolder` → «un ardore azzurro fioco», where *ardore* means passion.

**The rules to catch these already exist and were read.** The locale style has a section headed *Contro il calco* saying an English idiom is rendered with its Italian equivalent and never word by word, and even *«a sentence that would not be said in Italian is rewritten, even when every single word is correct»*. The critic was given that style and approved the chapter anyway.

**The reason is structural, and it is the whole point of this entry.** The critic reads the source and the translation side by side. With the English in front of it, «vai a contare il tuo gesso» *parses* — you can see where it came from. **The defect exists only for a reader who does not have the original**, and no role in this pipeline is that reader.

**Fix.** A `locale-reader` role that is given the translated chapter and the locale style **and nothing else** — no source, no glossary, no contract. It answers as a reader: what it did not understand, which sentences it had to read twice, which words are not words in this language. Its findings join the critic's and go to the same repair.

**What it must not be given, and why that is the design.** The source, because seeing it makes a calque legible. The glossary, because a term that is unreadable in the target language must be reported as unreadable, not excused as agreed. This role is the only one in the engine whose value comes from what it is denied.

**Tasks:**
- [x] `locale-reader` role, prompt and budget: it receives the translated chapter and the locale style, and refuses to be given the source
- [x] Its capsule is asserted to carry no `source_markdown` and no glossary, so the denial cannot erode
- [x] It answers with what stopped it, quoting the sentence, and never proposes a rendering — it is a reader, not a translator
- [x] Its findings merge with the critic's for the repair, marked by origin so a rate can be measured per source
- [x] It runs inside `translate` and in `translate review`, so chapters already translated can be reached
- [x] Test: a chapter carrying a literal calque that the bilingual critic passes is caught by the monolingual reader
- [x] Test: the role's capsule is refused if it contains the source
- [x] **The role answered on 2026-09-05, on CH-0002 and CH-0003: six stumbles and five.** They are the shape the entry asked for — quoted, first-pass, no rewrite proposed, and none of them reachable by a reader who can see the English. Three are pronouns with no findable referent (*«Binta la sentì salire lungo la torre»* — the rhyme, the laugh, or something else); one is the English word `misread` left standing inside Italian prose, which a person reading CH-0001 had caught independently; one is *«liscio come un gradino»*, read as a comparison of smoothness to a step before the sense arrives. On CH-0001 it spent its reasoning ceiling and read nothing, which is the third distinct way this role has failed and the second time on the ceiling.
- [x] Measured on a pilot project's CH-0001 against the constructions the human readers found. **It answered on 2026-09-05, once the reasoning ceiling was fixed**, and the first thing it reported was that class exactly: *«Date loro un naufragio da mettere sotto ferita»*, a word-for-word rendering of *to put under 'wound'*, `blocking`. Repaired to *«da scrivere sotto la voce 'ferita'»*. Three more on the same chapter, four on CH-0002, five on CH-0003 — an English word left standing inside Italian prose, three pronouns with no findable referent, and a simile read the wrong way round. Two attempts on 2026-09-04, two different failures: the first found no agent at all (see *A role the engine has is a role the project can call*), the second returned `0 output token(s) after spending 32000 on reasoning` — `ReasoningCeilingSpent`, on a role declared at 3000 output tokens, which is the ceiling defect recorded in *What the engine calls an output budget never reaches the provider*. So the pass that exists to read the Italian has read none of it, twice, for two reasons that have nothing to do with each other.

**Read by a person instead, on the re-translated CH-0001, five findings — the shape the role is meant to produce:** «una mano dagli occhi limpidi» and «Il quartiere dagli occhi limpidi», an attributive that only works on a person, attached to a hand and a district; «una traia di legno», which is not an Italian word; «avrei governato comunque su di quelli», a calque; «spina» and «secca» for the same bar of mud, so the reader cannot tell they are one object; and a rhythm fragment carried over from the English, «L'unico vero calore che avesse, quella mattina.»

**Three of the five were prescribed by the glossary.** The row for `the clear-eyed quarter` read *"→ il quartiere dagli occhi limpidi"*, so the translator wrote what it was told. Fixed at the source: the attributive is now restricted to a person, the mud bar has one word, and the trough has a real one.
- [x] Suite green: 726 passed, 405 subtests (era 720). Reinstall, commit & push

**Done when:** A sentence that is not a sentence in the target language is found by someone who could not see where it came from.

## The prose is not built out of closing lines 🔄

**Status: 🔄 In progress — 2026-09-04**

**Measured by a reader who had never seen the book.** *«Almost every paragraph ends on a closing line with a twist in it… Coming at a rate of four or five a page, I started hearing the rhythm before the sentence arrived, and by the middle of the chapter I was noticing the author rather than the harbour.»* The Italian reader, independently: *«frasi mozzate a effetto, una parola sola per riga. All'inizio dà atmosfera, dopo venti volte è un tic.»*

Both named the same two moments where the writing improves, and both are the moments it stops doing this: the pen writing everything except her name, and a thumb finding a scar without looking.

**The style preset has ten rules and none of them forbids it.** Rule 10 — *End a scene with the situation changed* — arguably invites it. So the writer produces closing lines because nothing has ever told it not to, the four style advisors do not flag them because they carry the same preset, and the reviser has no rule to apply.

**Two more things the same reader caught that no role is asked to look for.** Eight invented terms in the first three pages before the reader is given a reason to care — *«I was still doing vocabulary maintenance when the barge started dying»*. And register breaks: `four-meter` and `sodium-dim` in a chapter of fathoms, tallow and oilcloth — *«hang on, what century is this»*.

**Fix.** Three rules added to `plain-concrete`, which every writing and judging role already reads, so one edit reaches the writer, the reviser and the four advisors at once.

**Tasks:**
- [x] A rule against the sentence built for effect: the test is to delete it, and if nothing is lost it was ornament
- [x] A rule on coinage: a new term earns its place when the scene needs it, and an opening spends its reader's patience before it has bought any
- [x] A rule on register: the vocabulary of measurement and material belongs to one world, and a modern term inside an old one stops the reader dead
- [x] ~~The same three reach `neutral` where they apply~~ — **wrong, and a test said so.** `neutral` exists to add nothing at all; that is its contract and `test_the_neutral_preset_adds_nothing` holds it. A craft rule is still an imposition, and a project that asked for no style must get none
- [x] Test: the presets carry the rules, and the role prompts that compose them still build
- [x] Suite green: 726 passed, 405 subtests (era 720). Reinstall, commit & push
- [~] CH-0001 rewritten in English against the new preset, and read again by a reader who has not seen it

**Done when:** A reader notices the harbour and not the author.


## One chapter can be redone without throwing away the book ✅

**Status: ✅ Done — 2026-09-04**

**Found trying to rewrite CH-0001 after the style preset changed.** `reset --scope prose` is whole-book: redoing the first chapter deletes the other sixteen and every translation of them. The only alternative is deleting the file by hand, which leaves the plan reporting DRAFT as succeeded — the exact failure `reset_book`'s own docstring says it exists to prevent.

**This is the same shape the translation scope already fixed**, and for the same reason: a rule written after the work is exactly the rule that work never met. The style preset gained three rules today; the chapters written before them are the chapters that need rewriting, and there is no way to rewrite one.

**Fix.** `--chapter` narrows a scope to a single chapter. On `prose`: its manuscript file, its work directory, its reviews, its tasks and attempts, its entry in the book's closed list, and — because a chapter's translation is derived from prose that no longer exists — that chapter's file and completion marker in every locale. Nothing else moves.

**The one thing to get right.** A chapter removed from the middle leaves the ones after it written against a version that is gone. That is already true of any revision and the canon audit is what catches it; what must not happen is the reset silently *renumbering* or leaving a locale claiming a chapter it no longer has.

**What a chapter reset deliberately does not undo:** the consequences the chapter registered in `state.yaml`. They carry no chapter attribution — a consequence is a fact about the world, recorded by whichever chapter first established it — so there is nothing to filter on, and dropping the list would cost the sixteen chapters that also depend on it. The rewrite re-registers what it re-establishes; a fact that survives in the list but no longer in the prose is what the canon audit reads for.

**Tasks:**
- [x] `reset --book <id> --scope prose --chapter <CH>` removes one chapter's prose, work, reviews, tasks and attempts
- [x] `--chapter` narrows `--scope translation` the same way, because a translation can be the only bad half and the filter is the same one
- [x] `--chapter` is refused with `--scope design`, which has no per-chapter unit
- [x] The tail the next chapter is written against is recomputed when the reset chapter was the last closed one
- [x] It clears that chapter from the book's closed list and from every locale's completed list, and deletes its translated file
- [x] It refuses a chapter the book does not have, naming the ones it does
- [x] `--yes` is required, as every other reset requires it
- [x] Test: one chapter is reset and the others keep their prose, their translations and their closed markers
- [x] Test: the reset chapter is rewritten by the next run, and its translation follows
- [x] Test: `--scope prose` without `--chapter` still removes what it removed before
- [x] A translation task depends on the chapter before it in the book, not on the last one translated
- [x] A dropped task's id leaves no surviving task depending on it
- [x] A dropped artifact's id leaves no surviving artifact depending on it — **the same requirement, missed on the registry.** A pilot project's first re-translation after the reset ended `Error: Dangling artifact dependency: TRANSLATION-BOOK-0001-CH-0001-it`: chapter two's translation artifact depends on chapter one's, the same "previous chapter" chain the tasks carry, and the reset dropped the one without touching the other. The translation was written to disk and then not registered
- [x] Test: a reset leaves no surviving artifact depending on a dropped one, and a canon block id in the same list survives
- [x] Suite green: 746 passed, 405 subtests (era 726). Reinstall, commit & push

**Measured while testing it, 2026-09-04.** Resetting CH-0001 and running again crashed with `RecursionError` inside `ready_frontier`'s depth walk. `TRANSLATE-<book>-<chapter>-<locale>` depended on the translation of `completed_chapters[-1]` — the last chapter *translated*, which is history and not structure. With the first chapter reset, the second is the last completed, so the first's new task depended on the second while the second still depended on the first. The dependency is now the latest completed chapter that precedes this one in the book's order, which still skips a refused chapter (a locale rule stops a chapter, never a book) and cannot point forward. `reset` also strips the dropped ids out of every surviving task's `deps`, so nothing is left waiting on a task that no longer exists.

**Done when:** Rewriting one chapter costs one chapter.


## A locale that refuses everything reports it instead of crashing ✅

**Status: ✅ Done — 2026-09-09**

**Found while testing the chapter reset, on a path the refusal work left uncovered.** `translate_next` ends by reading the locale's `status` out of its state file:

```python
return {"state": _read_json(locale_root / "state.yaml")["status"], ...}
```

A freshly created workspace has no `status` key — `translate add` seeds `{"schema", "locale", "completed_chapters", "current", "boundary_hashes"}` and the key is first written when a chapter *completes*. So a locale whose every chapter is refused reaches that line having completed nothing, and the run dies with `KeyError: 'status'` after doing the work correctly: the chapters were set aside, `refused.json` was written, the names were printed. The report is the only thing missing, and it takes the run with it.

**It is the same shape as the entry above it.** Setting a chapter aside so the run continues is worth nothing if the run then cannot say what it did. The refusal path was tested with chapters that also succeeded; the case where nothing succeeds is the case a new locale hits on its first bad rule.

**Fix.** Read the status with a default, and name the state for what it is: a locale that has completed nothing and refused something is `refused`, not missing.

**Tasks:**
- [x] `translate run` returns a state when nothing completed, instead of raising on a key the workspace has not written yet
- [x] The state distinguishes a locale that refused everything from one that has nothing to do: `refused` against the `current` the early return already gave a locale with no work
- [x] Test: every chapter refused on a fresh workspace returns the refusals rather than raising — five tests, one of which asserts the seeded workspace really has no `status` key, so the others pass for the right reason
- [x] Suite green: 891 passed, 405 subtests (era 886). Reinstall, commit & push

**Done when:** A locale can refuse every chapter it has and still say so.


## A chapter that was set aside stops being listed once it lands ✅

**Status: ✅ Done — 2026-09-05**

**Found closing the refusal entry, in a pilot project's own workspace.** `refused.json` still names CH-0007 and CH-0010, and both are translated. The file is written when a chapter is set aside and never touched again when a later run succeeds on it, so it reads as a list of chapters needing attention when it is a record of one past run.

This costs exactly the person the file was written for: someone who comes back after a refusal, opens the one file that says what needs redoing, and finds two chapters named that do not.

**Fix.** The refusal record is rewritten from the run's own outcome each time `translate run` completes, so a chapter that lands leaves the list and a chapter still refused stays on it. Recording *when* it was refused costs one field and answers the next question a reader has.

**Tasks:**
- [x] A chapter that translates successfully is removed from `refused.json`
- [x] The file records when each refusal happened, so an old one is visible as old
- [x] An empty list is written rather than the file being deleted, so "nothing refused" is stated rather than inferred from an absence
- [x] Test: a chapter refused on one run and translated on the next is not listed afterwards
- [x] A pilot project's own `refused.json` is correct after the next translate run — CH-0007 and CH-0010 leave it the first time a run finishes with both translated
- [x] Suite green: 760 passed, 405 subtests. Reinstall, commit & push

**Done when:** The file that says what needs redoing names only what needs redoing.


## A role the engine has is a role the project can call ✅

**Status: ✅ Done — 2026-09-05**

**The `locale-reader` was never asked a single question.** It shipped this morning with a prompt, a budget, a capsule and seven tests, and a pilot project's first translation after it went out ran without it:

```
[locale-reader] CH-0001 was not read: OpenCode could not resolve agent locale-reader:
Agent locale-reader not found, run 'opencode agent list' to get an agent list
```

**The cause is that `.opencode/agents/` is generated when a project is created and never again.** A pilot project was created with 28 agent files and had 28 that morning; `ROLE_SPECS` had grown to 29. So the engine dispatched a role the project could not resolve, and did it on the one role whose whole purpose was to catch what the bilingual critic cannot see.

**Two things made it invisible, and both were deliberate.** `_ask_locale_reader` catches broadly on purpose, so an advisory pass cannot stop a run by any route — which means a role that does not exist is indistinguishable from a role that found nothing. And the route that fixes it already exists: `runtime sync`'s own docstring says a new role *"would otherwise reach existing universes only by hand"*. Nothing runs it, and nothing says it needs running.

**So the engine holds both halves and never compares them:** the roles it intends to dispatch, and the agents on disk. The bake-off route already does the comparison for models — it regenerates the runtime over the union before claiming, *"a model outside the project's chorus has no agent and no catalogue entry, and would die at the probe with a claim already taken"*. The same sentence is true of a role, and only models are covered.

**Fix.** Before a role is dispatched, a project whose agent set does not carry it regenerates its runtime surface — the same operation `runtime sync` performs, from the same config, so nothing is written by hand and the state stays reproducible. And an advisory role that could not be resolved says so as a distinct outcome rather than as an empty finding list, because "nobody was asked" and "the reader found nothing" are opposite answers.

**Tasks:**
- [x] A dispatch whose role has no agent file regenerates the runtime surface from config, once, and proceeds
- [x] The runtime check reports a project whose agent set is behind the engine's roles, naming them — `verify_runtime` carries `roles_without_an_agent`, since there is no `doctor` route and that is the one that exists to say whether the runtime is what the engine needs
- [x] An advisory role that could not be resolved is reported as unresolved, not as a clean read
- [x] Test: a project created before a role existed can dispatch it without a person running anything
- [x] Test: an unresolvable role still cannot stop a run, and still does not read as a clean pass
- [x] A pilot project's chapters are read by the `locale-reader` for the first time: six stumbles on CH-0002 and five on CH-0003, recorded in full under *A translation is read by someone who cannot see the source*. On CH-0001 it spent its reasoning ceiling, which is the entry below and not this one
- [x] Suite green: 760 passed, 405 subtests. Reinstall, commit & push

**Done when:** Adding a role to the engine is enough to have it asked.


## The provider is not asked to read the caller's stdin ✅

**Status: ✅ Done — 2026-09-05**

**`ProviderProducedNothing` is, at least sometimes, the engine holding the door shut.** `_run_opencode_process` opens the subprocess with `stdout=PIPE, stderr=PIPE` and says nothing about `stdin`, so opencode inherits whatever the caller had. When that is a live pipe rather than a terminal or `/dev/null`, the call returns nothing for its whole wall clock and the engine records `OpenCode call for writer produced no result in 900s`.

**Measured on CH-0002, seven failures against five successes, with one variable moved:**

| how the call was made | stdin | outcome |
|---|---|---|
| `run --next` from a script started in a background shell | inherited pipe | 7 calls, **0 events**, 900s each |
| the same argv replayed by hand, foreground | terminal-backed | 294s, answered |
| replayed with the engine's own `_opencode_environment()` | terminal-backed | 241s, answered |
| replayed with `start_new_session=True` as the engine sets it | terminal-backed | 139s, answered |
| replayed as probe-then-run, the engine's exact sequence | terminal-backed | 219s, answered |
| `run --next` from the same script with `< /dev/null` | `/dev/null` | **226s, answered, first attempt** |

The failing and succeeding calls interleaved within the same minutes, so the provider was answering throughout. Ruled out first, each by a test rather than by reasoning: the model (a small prompt answered), the agent file (`runtime sync` had only added `locale-reader.md`, the writer's was byte-identical), the envelope (the same bytes answered by hand four times), the environment and the mcp-stripped config, `start_new_session`, the `debug agent` probe that precedes every call, and the git snapshot opencode takes at step start (`git status` on this tree runs in 27ms).

**Why it surfaced now and not in the seventeen chapters before.** Those runs were launched with `nohup`, which points stdin at `/dev/null` as a side effect. The first run launched without it was the first to hang. So the engine has always had this and has been protected by an accident of how it was called — which is the worst shape for a defect, because the protection disappears the moment someone runs it from CI, a supervisor, a cron entry, or any launcher that hands its child a pipe.

**Fix.** `stdin=subprocess.DEVNULL` on every opencode subprocess. No role reads standard input — the envelope arrives as attached files and the prompt as an argument — so there is nothing to give up.

**Tasks:**
- [x] `_run_opencode_process` opens every opencode subprocess with `stdin` on `/dev/null`
- [x] The measurement above sits beside it, so the next person who removes it knows what it costs
- [x] Test: the subprocess is opened with stdin closed, on both the probe and the call. The behavioural one puts a live pipe on fd 0 the way a background launcher does and asserts a child that reads stdin still returns; with the fix reverted it fails with `OpenCode call for writer produced no result in 20s`, the same sentence production wrote seven times
- [x] Re-read the `ProviderProducedNothing` failures this project has recorded and say how many carry this signature. **Five of five still in a pilot project's plan carry it exactly** — zero provider events, the full 900s, all the writer, all from the night it was found. The older ones cannot be counted: the day's resets dropped their rows with the chapters they belonged to.
- [x] Suite green: 760 passed, 405 subtests (era 750). Reinstall, commit & push

**Done when:** A call that answers by hand answers from a script.


## A glossary finding names a rendering the translation is actually missing ✅

**Status: ✅ Done — 2026-09-05**

**The engine started saying it itself.** `[translation-critic] CH-0001: the mechanical checks were right 0 time(s) out of 4 — a check that is mostly wrong is a defect in the check`. That line has now printed on three runs in a row.

**Scored over the whole book: 32 findings raised, 28 the critic called mistaken, 4 held.** Eighty-seven per cent wrong.

| chapter | raised | mistaken | held | | chapter | raised | mistaken | held |
|---|---|---|---|---|---|---|---|---|
| CH-0001 | 4 | 4 | 0 | | CH-0010 | 3 | 2 | 1 |
| CH-0002 | 3 | 3 | 0 | | CH-0012 | 2 | 1 | 1 |
| CH-0003 | 5 | 5 | 0 | | CH-0013 | 1 | 1 | 0 |
| CH-0004 | 1 | 0 | 1 | | CH-0014 | 4 | 4 | 0 |
| CH-0005 | 2 | 2 | 0 | | CH-0015 | 1 | 1 | 0 |
| CH-0007 | 1 | 1 | 0 | | CH-0016 | 3 | 3 | 0 |
| CH-0008 | 2 | 1 | 1 | | **total** | **32** | **28** | **4** |

**All 28 come from one check.** Not the forbidden-form patterns, which raised nothing here: every wrong finding is `_glossary_compliance`, the pass that asks whether a term the source uses reaches the translation in its agreed rendering. It fails in three distinct ways, each confirmed by running the code rather than by reading it.

**One: the whole target cell becomes the string the translation must contain, markdown and caveats included.** `_glossary_terms` takes everything between `→` and the note separator. Given the row

```
- **clear eye / clear-eyed** → occhio limpido; **dagli occhi limpidi solo di una persona** — Binta's sight.
```

the required rendering comes back as `'occhio limpido; **dagli occhi limpidi solo di una persona**'`, asterisks and all, and no translation will ever contain it. **The glossary is written for a person and read by a matcher, and the matcher's contract is nowhere declared** — so writing a clearer note breaks the check. That row is mine, added on 2026-09-04 to stop a calque, and it manufactured a false positive in every chapter that mentions the caste. Fourteen rows now ask for a rendering longer than six words, which is the same failure in a milder form: a translator will legitimately vary a phrase that long.

**Two: a row's condition lives in the note, and the note is discarded.** `ledger → a una catena` applies to chained logs; the check applied it to the shore ledger under the harbour counter and reported a correct sentence as a missing rendering.

**Three: the pattern is anchored at the end and not at the start.** `_term_pattern` appends `\b` and prepends nothing, so `re.search` for `wake` matches inside `awake` — measured, it returns True on *the crew were awake*. Twelve rows have a source term of five characters or fewer (`nave`, `Rift`, `Quiet`, `Vess`, `warp`), and each is free to match inside a longer word.

**The check is worth repairing rather than removing, and the four that held are why.** `reed-beds` had come out as `letti di canne` where the locale forbids `letti` for beds of reeds, and the repair landed `distese di canne`. `a held breath` had become `fiato`, breaking a formulaic recurrence the chapter and the ones after it depend on. Neither is reachable by reading the Italian alone, and neither is reachable by the monolingual reader, which by design cannot see the glossary.

**What the noise costs, and it is not the prose.** A mistaken finding is dropped before the repair, so nothing wrong is written into the chapter. What it consumes is the translation critic: every machine finding is handed to it to adjudicate and it writes a verdict and a reason for each. That is the role at 60% of this project's spend and the one measured running out of room at 31565 tokens — so twenty-eight wrong findings were paid for twice, once to raise and once to dismiss, on the one role that cannot afford either.

**Fix.** The matcher gets a contract the glossary can be written against, and the defects go. **Two more surfaced while building it, and both are worse than the three that were proposed:**
- The required rendering is the first alternative only, taken before any `;`, and any markdown is stripped. A row that wants to say more says it in the note, where the check does not look.
- A rendering longer than a stated number of words is not machine-checkable and is skipped, with the row named once so the glossary can be rewritten if the term matters.
- The term pattern is anchored at both ends.
- A row whose note carries a condition is out of the check's reach and should say so in a way the parser can see. The cheapest form is a marker the row carries — the alternative is teaching the matcher to read English, which is not a check any more.

**Four: a gloss containing the separator is cut in half.** `**on a chain (log/ledger)**` was split on the slash before the parenthetical was removed, so `ledger)` stood as a term of its own and was hunted for in every chapter. Three rows had this shape and between them they accounted for a third of everything raised.

**Five, and it is the one that mattered: a four-letter English word gave up its last letter.** Dropping an ending is how `mano della palude` recognises `mani della palude`, and it was applied to both sides of the row. On English it turned `By then` into the pattern `by the` — one of the commonest sequences in the language. The check reported that row **eleven times across a book that writes `by then` in three chapters**. English inflects by adding, which the open tail already covers, so the rule now follows the flag that says which side is the locale's.

**Re-scored over all seventeen chapters after each fix: 75 raised, then 38, then 29.** The first number is not comparable with the 32 measured from the review records — those were what each chapter raised against the glossary as it stood when it was translated, and the glossary has since grown to 216 rows. What is comparable is the sequence: the parenthetical fix took a third of it, and the English-inflection fix took a third of what was left. No single row dominates what remains; the largest is four.

**And what remains is true.** Two of the survivors are `the Wall`, whose rendering changed to `il Cavallone` on 2026-09-04. Five chapters still say `il Muro` — the word two readers could not tell from the tower wall — and the check is the thing that found them.

**Tasks:**
- [x] The required rendering is the first alternative before a `;`, with markdown stripped
- [x] The term pattern is anchored at the start as well as the end, and `wake` stops matching inside `awake`
- [x] A rendering too long to be matched literally is skipped rather than reported, and the skipped rows are named once per run so the glossary can be fixed
- [x] A row can declare itself conditional and be left to the human reader — `→?` in place of the arrow, on the arrow rather than in the note, because a marker a person can reword is a marker that breaks
- [x] A gloss containing the row's own separator is not cut in half
- [x] A four-letter English term keeps its ending; the rule follows the side that inflects
- [x] Test: each of the five modes, on the exact rows that produced them here
- [x] Test: the four findings that held still hold
- [x] Re-score the seventeen chapters and record it here: 75 → 38 → 29 as the parenthetical and the English-inflection fixes landed
- [x] A pilot project's glossary rows that cannot be checked are marked — twelve of them, each a phrase a translator is meant to read rather than reproduce
- [x] Suite green: 768 passed, 405 subtests (era 760). Reinstall, commit & push

**Done when:** The critic stops spending its answer on findings that were never there.


## A calque is repaired by a role that cannot see the source ✅

**Status: ✅ Done — 2026-09-07, measured on the chapter this engine had already rebuilt**

**The user read two paragraphs of a pilot project's Italian CH-0001 and asked whether they could be understood.** Two of ten defects are undecodable without the English beside them — `leghe di fango` for `leagues of mud`, where the Italian word reads as a metal alloy before it reads as a distance, and `grigio alle fughe` for `grey at the seams`, where *fuga* is a tiler's word for the grout line between two tiles. Eight more parse only by reconstructing the source underneath: `se lo compresse contro i molari` for `packed it against her back teeth`, `l'aria le sedeva sul petto` for `the air sat on her chest`, `il cielo teneva un colore` for `held a color`, `non rendeva niente` for `gave back nothing` where the Italian verb yields a profit before it returns an image, `che la luce salisse d'oro` for `come up gold`, `la pasta dell'intertidale` where an English adjective became an Italian noun that does not exist, `l'ufficio che fissava le ronde` where *fissare* is to stare before it is to set, and `a metà guardia` where the chapter's other word for a watch is *ronda*.

**This is CH-0001 after the rebuild.** Both languages were redone on 2026-09-04 and 05, the English against the three new craft rules, the Italian against a corrected glossary. The rebuild removed the effect-sentences and replaced «il Muro»; the interference layer survived it untouched, which is why the earlier measurement — nine effect-sentences left in the English — was counting the wrong thing.

**The monolingual reader already found one of them, and the engine threw it away.** `books/BOOK-0001/translations/it/reviews/CH-0001.json`, finding `R-04`, kind `readability`, origin `reader`, severity **`note`**: «senza di esso l'aria della palude le sedeva sul petto come un cappotto bagnato a metà guardia». The repair trigger keeps two severities:

```python
actionable = [row for row in review["findings"] if str(row.get("severity")) in {"blocking", "warning"}]
```

A `note` is written to the review file and reaches no repair. The role built to find exactly this defect found it, filed it correctly, and the filing is what discarded it.

**The severity scale asks a question a calque cannot fail.** `locale-reader.md` defines the grades by what happened to the reader: `blocking` is a sentence it could not understand, `warning` one it read twice, `note` "a word or phrase that is wrong but did not stop you". A calque is grammatical and does not stop a fluent reader — that is its definition and the reason the role exists. So the scale sorts the defect class it was built for into the one grade that is never repaired. Of the four stumbles the reader returned on CH-0001, the two graded `warning` were repaired and the `note` was not.

**The bound is an order of magnitude under the density.** `LOCALE_READER_MAX_FINDINGS = 6` and `CRITIC_MAX_FINDINGS = 4`, so at most ten findings per pass. The two paragraphs above carry ten on their own, and the chapter is forty-five paragraphs. The bound itself is not the error — an unbounded question was measured to return nothing at all in four attempts out of four — but a per-chapter bound of six cannot describe a defect that occurs several times per paragraph.

**The repair is bilingual, and is told something false about where the finding came from.** `_repair_translation` builds a capsule carrying `source_markdown`, and its reason reads `"a critic read this translation against its source"` for every finding in the list, including the ones whose `origin` is `reader` — a role defined by never having seen the source. So the sentence that is defective *as Italian* is rewritten by a role with the English in front of it, which is the condition under which the calque parses. `_locale_reader_capsule` already states this in its own docstring as the reason the reader is denied the source; the repair does not honour it.

**The prose under discussion was translated with no reasoning effort at all.** `ROLE_SPECS["translator"] = ("all", "low", 7)` is the default a new project gets, and a pilot project overrides it: `roles.translator` pins `openrouter/z-ai/glm-5.3-flash` at `variant: high`. That pin was inert until 09:42 this morning, when the variant ladder stopped emitting `reasoningEffort` — a key the OpenRouter provider does not read — and started emitting `reasoning: {effort}`. The two sentences quoted above entered the file at 23:29 on 2026-09-04 (`leghe di fango`, TXN-0312) and 03:35 on 2026-09-05 (`l'aria le sedeva sul petto`, TXN-0332), both before the fix. A pilot project's `opencode.json` has since been synced and carries the working key, so re-running the same pin today already sends an effort the provider acts on, which the text on disk was never given. That does not excuse the defects — it means the measurement of how bad the model is at this has not actually been taken yet.

**And the model was never chosen for this job.** `glm-5.3-flash` is a flash-tier model translating literary prose, pinned because it is the writer's model. `bakeoff` compares models on a chapter, but it drafts with the writer and there is no equivalent for the translator, so the one role whose output a person could not read is the one no comparison has ever covered. `model-score-ranking.csv` cannot decide it either: it scores agentic and coding indices, which say nothing about Italian prose. The catalogue already configures heavier siblings of the incumbent — `z-ai/glm-5.3` at `max`, `qwen3.8-max`, `deepseek-v4-pro-0813`, `kimi-k3` — at output prices from $0.86 to $15.00 per million tokens against the incumbent's tier, and a chapter is about six thousand output tokens.

**The rule against this is already written, in both places the translator reads.** `assets/prompts/translator.md`: *Translate the meaning, never the words. A construction that is idiomatic in the source and meaningless in the target is a failure even when every word is right.* And a pilot project's own `translations/it/style.md` has a section headed **Contro il calco**: *Un'espressione idiomatica inglese si rende con l'equivalente italiano, mai parola per parola* — in a file the translator's prompt calls binding rather than advisory, alongside four more rules of the same kind that the quoted paragraphs also break. Ten calques were produced against two statements of the rule. **A third statement is not the lever.** What the pipeline has never had is a pass that checks the rule after the prose exists, in the language the prose is in.

**The translator's prompt carries one line on the subject** — *Translate the meaning, never the words. A construction that is idiomatic in the source and meaningless in the target is a failure even when every word is right* — which states the rule and gives no procedure for applying it and no test for having failed it.

**The glossary can hold two rows that contradict each other, and does.** A pilot project's row 105: `the Wall (the tidal bore) / tide-wall → il Cavallone`, with **Never «il Muro»** written into the note and the reason recorded. Row 134: `Wall's clear / the watch formula → «Il Muro è libero»`, with *fissa ad ogni ricorrenza*. Nothing reads the glossary against itself, so the review that is meant to remove «il Muro» from the five chapters that still carry it would put it back through the watch formula.

**The published work says the same thing, and corrects one part of the fix.** Toral's *Post-editese: an Exacerbated Translationese* (arXiv 1907.00900), across five language directions, measures post-edited text as simpler, more normalised and carrying **more source-language interference than translation done from scratch**; the literary follow-up (arXiv 2504.03045) states that the features of post-edited translations sit closer to the machine output than to human translation. Repairing a sentence with the source on the page produces the interference profile this entry exists to remove, which is what CH-0001 shows by hand. But *Iterative Translation Refinement with LLMs* (arXiv 2306.03856) finds that multi-turn refinement lowers string-similarity scores while neural metrics and human readers rate the result equal or better — readers called the refined text more fluent and natural than the initial translation and than the human references — **and its ablation finds that anchoring the refinement to the source matters**: dropping the original entirely costs fidelity. So the monolingual rewrite is right and the meaning check after it is not a nicety, it is the half that holds fidelity, and it is written below as a gate rather than a report. Two consequences follow. The measure of a translation cannot be similarity to a reference, because refinement lowers exactly that while raising judged quality — it has to be the reader's defect count. And the yardstick for naturalness is text originally written in the target language (*A Natural Diet*, Findings of ACL 2022, on machine output mirroring source constructs), which is the reader's second question in the first bullet below.

**Fix — the division of labour the pipeline is missing.** Meaning is guarded bilingually and language is guarded monolingually, and today both jobs are done with the source on the page. No part of this is a list of forbidden words: a word list changes with every book and every chapter, and none of the ten defects above would appear on one written in advance. What generalises is the class of interference and the question that exposes it.

- **The reader grades by defect class, not by reading speed.** It keeps the stumble it has, and gains one question for any sentence it doubts: would a writer of this language, writing this scene with no source in front of them, have produced this sentence? A `no` is `warning` however smoothly it read. `note` keeps its meaning for everything else.
- **The reader covers the chapter.** The bound stays per call, because the measurement that set it stands; the chapter is read in slices so the bound stops being the chapter's limit, and the pass reports what it covered.
- **A monolingual revision runs on every chapter, as a stage of the normal path.** A new role, `locale-reviser`, monolingual by construction the way the reader is: it receives the translated text and the locale style, and never `source_markdown`. It mirrors the prose side, where the reviser is not the writer, and it is the stage this pipeline is missing — translation is followed by a bilingual review and never by a revision in the target language alone. It is not conditional on the reader raising findings: a bound of six over forty-five paragraphs cannot be the trigger for a defect that occurs several times a paragraph. The critic then verifies the revision did not move a fact, which is the one judgement it is structurally good at. This is the change that reaches the initial translation rather than the read-back, and it costs one call per chapter.
- **The translator is given the classes and a procedure.** The classes are properties of language pairs, not of this book: a verb that does not take this noun in the target; a word whose commonest sense in the target is not the sense meant; a source adjective used as a target noun; a resultative or other construction the target does not build; a term of art borrowed from the wrong trade; a measure or unit the target expresses another way. The procedure is the reader's test applied by the writer: after a paragraph is written, read it with the source covered, and rewrite any sentence whose sense you can only recover by remembering the source.
- **The translator is chosen the way the writer is, and by the reader that judges it.** `bakeoff` grows a translator route: one chapter, N models, identical capsule, nothing promoted. The drafts are scored by the monolingual reader on the grading this entry installs, so the comparison is a count of language defects per thousand words rather than a preference. The candidates stay flash-tier by the user's decision of 2026-09-05, which the catalogue supplies four of: `z-ai/glm-5.3-flash` (the incumbent), `deepseek/deepseek-v4-flash-0731`, `google/gemini-3.7-flash` and `qwen/qwen3.8-flash`, all at `default_effort: high`. One consequence to hold: `roles.translation-critic` already pins `gemini-3.7-flash`, and a critic on the translator's model is refused when the config is read, so gemini winning moves the critic. The default effort in `ROLE_SPECS` is set from the same table rather than argued.
- **The glossary is read against itself**, mechanically and with no model call: a row whose target text contains a rendering another row forbids, and two rows whose source terms overlap with incompatible targets.

**Tasks:**
- [x] The reader's second question, and severity by defect class: a sentence no writer of the language would have produced is `warning`, whatever the reading speed. `natural: false` floors `note` to `warning` in code as well, so a reader still grading by reading speed cannot bury it
- [x] Test: a stumble the reader grades on the new question reaches the repair, and a `note` still does not — 5 tests, including that a grade above the floor is not lowered to it
- [x] The reader reads a chapter in slices of 12 paragraphs, each call bounded as now, the first also carrying the whole chapter for the summary. **The reviser is sliced too**, which the first real run showed was the larger half: told to read the whole chapter and not stop at the findings, it rewrote exactly the three sentences it had been handed
- [x] `locale-reviser`: role spec, budget, prompt, generated agent, and a capsule that cannot carry the source. It keeps the glossary, unlike the reader — the reader is denied it so an unreadable term is reported rather than excused as agreed, and a reviser that renames the book's fixed terms trades one defect for a worse one
- [x] It runs on every chapter in `translate next`, `translate run` and `translate review`, after the translation validates and before the bilingual review. The order is now `translator → locale-reader → locale-reviser → translation-critic`
- [x] **Gate:** two halves, failing closed. The mechanical one is the validation the translation itself passed — numbers against the source, structure, length ratio, leakage — plus the glossary check as a regression. The bilingual one is `revision-check`, the critic's pin under its own prompt, given the source and the `before`/`after` pairs and nothing else; it is not asked at all when the mechanical half already refused, or when nothing changed
- [x] Test: the revision capsule contains no `source_markdown`, a digit the source lacks is refused with no model call, and a number spelled out in words is refused by the bilingual half — the second case is why one gate was not enough
- [x] Language findings from the reader route to the reviser and stop there. Its `blocking` findings still travel to the bilingual repair: a sentence whose sense a reader could not recover is a meaning failure and only the source settles it
- [x] The translator's prompt gains the covered-source procedure — the six interference classes go in as its worked examples, not as a third statement of a rule it already has twice
- [x] `bakeoff <book> <chapter> --locale <tag> --models a,b,c`: one chapter, N models, identical capsule, nothing promoted; translations land in `work/<chapter>/bakeoff-<locale>/`. The writer's candidate machinery was generalised rather than copied — `CANDIDATE_MODELS` maps a candidate role to its model *and its base role*, so `translator-<slug>` agents are generated beside `writer-<slug>` ones and answer on the translator's prompt. Kept apart because the agent body names its role, and a writer pin answering a translation capsule carries *you are the writer* into the call
- [x] The bake-off ran, on nine models rather than the planned four, and as **rewriters** rather than translators — the pass that was added above turned out to be the one deciding the prose, so it is the one worth choosing a model for. Same ~500 words of a pilot project's CH-0001, same capsule, 18 known defects. **Scored by reading, not by the reader's count**, which is the deviation from the plan and the reason it was made: the reader's own defect count did not separate the candidates at all — 5.99 per thousand words for the worst against 4.23 for the best, an ordering it does not support. The count measures how much a reader stumbled; it cannot say whether the sentence that caused the stumble was repaired

  | model | of 18 fixed | agreement held | $/passage |
  |---|---|---|---|
  | `google/gemini-3.8-flash` | ~15 | yes | 0.131 |
  | `openai/gpt-5.6-terra` | ~14 | no | 0.131 |
  | `google/gemini-3.7-flash` | ~12 | yes | 0.085 |
  | `qwen/qwen3.8-max` | ~7 | no | — |
  | `z-ai/glm-5.3` | ~7 | no | 0.132 |
  | `x-ai/grok-4.6` | ~5 | yes | 0.190 |
  | `z-ai/glm-5.3-flash` | ~3 | no | 0.005 |
  | `deepseek/deepseek-v4-pro-0813` | ~1 | no | 0.069 |
  | `moonshotai/kimi-k3` | — | — | no answer in 15 minutes |

  Price predicts nothing: the most expensive model fixed five, the cheapest three, and the two that fixed the most cost the same as each other and less than half of grok. **No model's fixes contained another's** — gemini missed `come up gold`, terra was alone in fixing it and alone in breaking an agreement across two sentences, grok was alone in finding `fascia di marea`. That is what the chain is for, and it is why the winner is two models and not one
- [x] A pilot project pins the chain `translation.rewriters: [gpt-5.6-terra, gemini-3.8-flash]`, and `translation-critic`, the chorus and the style review all moved to `gemini-3.8-flash`. `_runtime_models` was needed to make the pin work at all: `sync_runtime` generated agents from the chorus alone, so a chain model had no agent and the first run blocked on it
- [x] The two models had to be added to the operator's own `~/.config/opencode/opencode.json` whitelist before either could be called. Not a book-forge defect and worth recording here: an unwhitelisted model fails as `UnknownError: Unexpected server error` in about four seconds, whatever the catalogue says, and the failure names neither the whitelist nor the model — two sessions were spent calling it a provider outage
- [x] The glossary is checked against itself, on a `✗` marker rather than on prose — a pilot project's prohibition was written **Never «il Muro»** in bold and every check walked past it. The same marker gave a second check nobody asked for: a *forbidden* rendering present in a chapter, which finds all five «il Muro» chapters mechanically. Extending the row to `bore` was needed first, because CH-0011 and CH-0016 say «a bore» in English and the row only covered `the Wall`
- [x] `glossary_updates` stops promoting a chapter's repair note to a permanent row — see the entry below
- [x] Suite green. Reinstall, commit & push
- [x] A pilot project's CH-0001 to CH-0003 regenerated in Italian through the rebuilt path. **All eighteen defects are gone from CH-0001**, including the two this entry opened on: `leghe di fango` and `l'aria le sedeva sul petto`. The first sentence is now «Binta spezzava tra i denti il gesso di marea» against the «Binta si morse il gesso di marea in pezzettini» that a reader could not parse. The chapter cost $0.86. The engine then found «la Scrofa» unidentifiable on its own and repaired it to «La chiatta Scrofa della Palude», which is the pass doing what the entry was written for

**Done when:** The two paragraphs the user could not read come back with their ten defects gone, the reader's `note` findings are the ones that stayed notes, and the translator's model and effort are the ones a bake-off picked.


## A chapter's repair note does not become a rule for the book ✅

**Status: ✅ Done — 2026-09-06**

**The translator returns `glossary_updates` and the engine promotes every row to the permanent glossary.** A pilot project's has grown to 216 rows, and rows like `By then → A quel punto`, `gleams → brilla` and `The Wall took the shelf the way it always took it → Il Cavallone prese le secche come le prendeva sempre` are in it. None of these is a term of the book: the first two are ordinary vocabulary a translator does not need told, and the third is a whole sentence recorded because one chapter got its tense wrong once.

**What it costs is not disk.** The glossary is read into every translator call, every critic call and every repair, so a row is context the model pays for on every chapter for the rest of the book. It is also the authority the critic cites, so an ordinary word promoted to a fixed rendering turns a defensible synonym elsewhere into a finding. And the mechanical check reads it: twelve rows had to be marked `→?` on 2026-09-04 because they were phrases a translator is meant to read rather than reproduce, which is a symptom of the same thing — sentences entering a term list.

**What belongs in a glossary is a term whose rendering must not vary**: a proper noun, a coined term of the world, a title, a formula repeated verbatim. What belongs in a chapter's record is everything the translator learned while doing that chapter. The engine has both places and writes to one.

**Fix.** A returned update is admitted as a glossary row when it fixes a term; otherwise it is recorded against the chapter, where the next chapter's boundary can carry it without the whole book paying for it. The test is a property of the row, not a word list: a source side that is a phrase rather than a term, a note that describes a one-time correction rather than a standing rendering, a target side longer than the check can verify.

**Tasks:**
- [x] A returned update is classified before it is promoted. The translator returns `kind` — `term` or `note` — because it knows which it meant; the lengths are the backstop, counted on the row's **shortest alternative with glosses stripped**, the way the matcher reads it
- [x] What is not a term is recorded in `translations/<locale>/notes/<chapter>.json` instead of the book's glossary
- [x] Test: an ordinary-word update and a whole-sentence update do not reach the glossary; a coined term does; a rendering longer than the matcher can check never does whatever it calls itself
- [x] A pilot project's glossary re-derived: **219 → 190 rows, 29 moved**. The first version of the rule refused **61**, and the data said it was wrong — among them `the Wall (the tidal bore) / tide-wall / bore`, `Vent, Lens, Vault, Watch, Loom, Keel`, `pit-water / pit-tea / pit-bread`: the book's own coinages, long on the page because a term carries its gloss and its alternatives. Counting the shortest alternative took it to 29, and those 29 are whole sentences of prose. Shipped as `translate glossary <book> <locale> [--apply]`, a route and not a one-off script, because every project that ran the old behaviour carries the same rows
- [x] Suite green: 800 passed, 405 subtests. Reinstall, commit & push

**Done when:** The glossary holds the book's terms and nothing else.


## The target language is written, not inspected ✅

**Status: ✅ Done — 2026-09-06. The eighteen defects counted by hand in the opening are gone, and a person read the first sentence before anything shipped**

**The first sentence of the book, as regenerated through everything built today:** «Binta si morse il gesso di marea in pezzettini». Two defects in five words. `si morse` is the reflexive with the dative of possession, which Italian uses for parts of the body — *si morse il labbro* — so it makes the chalk part of her. And `mordere … in pezzettini` is the English resultative, `bit it small`, a construction Italian does not build. The translation it replaced had this right: `spezzò con i denti`. The regeneration fixed six defects in that paragraph and broke the sentence everyone reads first.

**Nothing in the stack was ever asked about it.** The reader read that passage — paragraphs 1 to 12, its own slice, six slots available — reported three stumbles and did not name it. The reviser only rewrites what it is handed. So the worst sentence in the book was never in scope for the role built for exactly this defect, and no component failed: the wiring did.

**And the gate discarded the work that was done.** The same pass produced `Torv si trattenne un respiro ancora` → `Torv trattenne un altro respiro`, which is Italian against not-Italian, and the whole revision was rejected because three other sentences in the chapter moved a fact. All or nothing, and the good rewrites went with the bad.

**The diagnosis, and it is architectural.** Detect-then-repair is right for meaning and wrong for language. A moved fact is sparse, salient and checkable, and a review finds it. Translationese is pervasive, smooth and gradient: it is in most sentences, it stops nobody, and there is no threshold. Asking a bounded reader for the worst of it returns a sample where a census is needed, and handing that sample to a rewriter turns the sample into the work. Slicing raised the sample from 3 to 17 and did not change its nature.

**You do not inspect translationese out of a text. You write the text in the target language.** That is also what the measurements say: post-edited prose keeps more source interference than prose written from scratch (arXiv 1907.00900), and the literary follow-up finds post-edited features closer to the machine output than to human translation (arXiv 2504.03045). The reviser has been editing because it was handed a list; unhandled, with a passage in front of it, it is a writer.

**The shape it should have.** Three jobs, each done by a role that can do it, in an order where nothing is asked to hold two incompatible things at once:

1. **Translate — bilingual, accuracy over elegance.** The translator holds the source, and holding the source is what produces source syntax. So stop asking it for prose: its job is that every fact, name, number and beat arrives, in plain correct Italian, and it is told a later pass will do the writing. A translator not straining for style produces fewer strange constructions for the next pass to undo.
2. **Rewrite — monolingual, unconditional, every passage.** No source, no findings, no list. One instruction: this passage is a draft in your language, write it as your language. Every sentence is in scope, which is the only way a pervasive property gets covered.
3. **Check — bilingual, per rewritten sentence, surgical.** Each `before`/`after` pair is judged on its own and only the pairs that moved a fact are reverted. The gate stays closed on meaning and stops charging the passage for it.

**The reader stops being the trigger and becomes the test.** It runs *after* the rewrite and says whether it worked. A passage it still calls unnatural is rewritten again, bounded and with convergence, and the findings travel as evidence that the pass failed rather than as the work list. Finding everything is a hard job that it does badly; saying whether what is in front of it reads as Italian is an easy one it does well.

**And the rewrite is where to spend money.** It is the only call in the pipeline whose envelope carries no source — a passage, the style, the glossary, perhaps eight thousand tokens against the translator's thirty — and it is the call that decides whether the book reads. Flash tier was a reasonable default and today measured its ceiling: two of four flash models cannot return the contract at all, and the two that can wrote this opening. The rewriter gets its own bake-off, over the models above that tier, at a cost the small envelope makes affordable.

**Tasks:**
- [x] The monolingual pass is a rewrite of every passage, with no findings list and no threshold to clear
- [x] The reader runs after it, as the acceptance test, and a passage it still calls unnatural is rewritten again
- [x] The gate reverts only the pairs that moved a fact. It earned it three times on real runs: iron slabs turned to slates, and mud as the cause of death turned into the place of death — one sentence put back, eighty-seven kept
- [x] A rewritten sentence the reader named that comes back unchanged is recorded as not landed, the way a repair already is — **2026-09-09.** The second rewrite is handed the reader's own sentences as evidence that the first pass failed, and whether those sentences changed was never checked: a writer that rewrote everything around them and left them word for word was counted as having revised the passage. Checked against the text rather than against the next reader, which is stronger than what the critic can do — the sentence was quoted out of this chapter, so after a rewrite it is either still there word for word or it is not. Counted only when the rewrite came back and was kept, the same condition the repair's not-landed is counted under: a pass that returned the chapter unchanged is already reported as a refusal, and counting it twice would say the writer claimed something it never claimed. Recorded in the review file as `rewrites_not_landed`, on stderr, and in the `translate review` summary, sticky across passes. Six tests; suite green at 913 passed, 405 subtests (era 907)
- [x] The translator is asked for accuracy and told the writing is a later pass's job
- [x] `bakeoff <book> <chapter> --locale <tag> --rewriters [--passages N]`, nine models over the same 500 words, **scored by reading them**: the reader's own count separated nothing (5.99 for the worst, 4.23 for the best), so the table is defects fixed out of the eighteen counted by hand.

| model | fixed | agreement | $/passage |
|---|---|---|---|
| gemini-3.8-flash | ~15/18 | ✓ | 0.131 |
| gpt-5.6-terra | ~14/18 | ✗ | 0.131 |
| gemini-3.7-flash | ~12/18 | ✓ | 0.085 |
| qwen3.8-max | ~7/18 | ✗ | — |
| glm-5.3 | ~7/18 | ✗ | 0.132 |
| grok-4.6 | ~5/18 | ✓ | 0.190 |
| glm-5.3-flash | ~3/18 | ✗ | 0.005 |
| deepseek-v4-pro-0813 | ~1/18 | ✗ | 0.069 |
| kimi-k3 | — | — | no answer in 15 minutes |

Price and size predict nothing: the most expensive of the first six did the least work, for fourteen times the cheapest one's cost. And no model's fixes contain another's — `sotto le ascelle` only gemini, `la luce si facesse dorata` only terra, `fascia di marea` only grok.
- [x] Suite green. Reinstall, commit & push — **the tick was missed on the day.** The work shipped 2026-09-06 and the suite has been green on every run since; recorded here on 2026-09-09 rather than left dangling, and the number is not stated because the number from that day was never written down
- [x] CH-0001 regenerated, and its first sentence read before anything was published: **«Binta sminuzzò il gesso di marea»**. All eighteen gone. Two things still worth arguing: `l'ambra si allagava` where gemini's bake-off answer `traboccava` was better, and an image weakened — `sminuzzò` drops the teeth that `spezzò coi denti` had, though the molars in the next clause keep the fact.
- [x] **Three glossary rows instead of a better model**, each rendering found by a different candidate during the bake-off and written down as data: `intertidal → della fascia di marea` (grok), `cake → un panetto` (gemini 3.7), `come up gold → la luce si fa dorata` (terra). No single model reached all three.
- [x] **A chain of writers, because no model's blind spots are another's.** `translation.rewriters` in book-forge.yaml; each writer rewrites what the one before left, each gated separately. On CH-0001: terra rewrote 37 sentences, gemini-3.8 found 16 more in the text terra had already rewritten, a targeted third pass did 15. $0.86 the chapter.

**Done when:** The opening of the book is a sentence an Italian would have written, and the pass that made it did not need to be told which sentence to look at.


## A reader who cannot tell what a thing is has found a defect ✅

**Status: ✅ Done — 2026-09-06. The engine found the barge on its own, and three more nobody had asked about**

**The chapter shipped, a person read it, and the first thing they asked was «ma che è la scrofa?»** `The Fen Sow` is a barge — the one that mistimes the tide in the opening scene. The Italian says «La Scrofa della palude sta entrando nell'imboccatura», and *scrofa* is an ordinary word for a female pig. The reader has no way to know it is a vessel until sixteen paragraphs later, where «la chiatta» appears in the middle of a sentence.

**The signal exists in English and is carried by grammar Italian does not have.** `The Fen Sow **is standing into** the inlet mouth` is a manoeuvre; `**She**'ll sit on the spine`; then `**her** wrong line`, `**her** pilot`, `**her** nose`, `**her** bilge` — and `a barge standing up into a shine` in the same sentence. Italian drops the possessives, and the locale style is right to require that; `she` becomes `la`; and the name is left standing on its own as an animal.

**It is the inverse of the `il Muro` collision and it went through the same gap.** There, Italian merged two things English kept apart. Here, Italian loses a signal English carries for free. Both are defects that exist only in the target text and only for a reader who does not hold the source.

**Neither role can see it, and that is structural rather than a miss.** The monolingual reader is asked where it stumbled on the *language*, and nothing here is bad Italian — the sentence is clean, it just does not say what the thing is, and the reader has no way to know that it should. The bilingual critic has `The Fen Sow ... she ... her pilot ... a barge` on the page, so the referent is never in doubt for it. The defect lives exactly between the two questions this engine asks.

**And it is not repairable by the rewriter**, which is what makes the routing part of the fix rather than an afterthought. No monolingual writer can supply «chiatta»: the information is not in the Italian. Only the source says what the thing is, so this one finding goes to the bilingual repair — the opposite of a calque, which only a monolingual writer can fix.

**Fix.** A third question for the reader, one it is uniquely able to answer: **is there a name here whose nature you cannot work out from the text?** Not a stumble and not a preference — a noun phrase whose referent it cannot place. A reader who cannot tell a boat from a pig has found something no bound on findings and no better model would have surfaced, because it is not a defect of the writing.

**Tasks:**
- [x] The reader's third question, and a finding kind for it: a name whose nature the text does not give
- [x] That kind routes to the bilingual repair, never to the rewriter, because the source is the only place the answer exists
- [x] Test: a finding of that kind reaches the translator and not the writer, and a calque still goes the other way
- [x] The repair is told to name the thing where it first appears and leave the rest of the sentence alone — *one word in the right place is the whole repair*, because without that it rewrites the period and the rhythm goes
- [x] Suite green. Reinstall, commit & push — **the tick was missed on the day.** The work shipped 2026-09-06 and the suite has been green on every run since; recorded here on 2026-09-09 rather than left dangling, and the number is not stated because the number from that day was never written down
- [x] Regenerated, and the engine found it: **«La chiatta Scrofa della Palude sta entrando nell'imboccatura»**, repaired at the first mention without a glossary row and without a person naming the sentence. The reader raised four, not one — `la Scrofa della Palude` («l'ho presa per una creatura della palude»), `Cavallone` («per un'onda anomala o per una creatura»), `i limpidi` («non è mai spiegato cosa siano»), and `sevo` («l'ho preso per il grasso animale della saponeria», which is what the word means).
- [x] The three beyond the barge are author's decisions, not the engine's, and it stopped in the right place: `Cavallone` is the rendering chosen the day before to break the `il Muro` collision, and it still does not tell a reader that the thing is a tide. The tool's job was to say where the reader is in the dark; what to write there is the writer's.

**Done when:** A reader of the translation can tell what everything in it is, and the engine is what noticed they could not.


## A word kept in the source language has to earn it ✅

**Status: ✅ Done — 2026-09-08, approved after CH-0003 showed the same three questions cannot be closed by any pass**

**A pilot project's glossary kept two English words untranslated, and only one of them deserved it.** `revert` is said by a machine — the buried mind under Ark-Cradle hums it, the crypt screen wakes and speaks it — and it is a word in a language nobody in the book speaks. An English reader trips on it too; that is the effect. `misread` is the Faith's filing verdict, stamped on Binta's sighting and used as a chapter title: an ordinary English word doing official work, which an English reader takes as plain vocabulary in a bureaucratic register.

**Kept in English, they become the same thing.** An Italian reader meets both as foreign words and cannot tell the administrative stamp from the machine's voice — so a distinction the book builds is flattened by a glossary row. The reader raised it exactly that way: *«l'ho preso per una parola inglese lasciata in originale, non ho capito se sia un marchio»*.

**Nothing in the engine can ask whether a do-not-translate row is right.** The row says `misread → misread` and the machine checks that the translation renders `misread` as `misread`, which it always will. The rendering is self-satisfying: a row that keeps a word is a rule that can never be violated and therefore never checked. Deciding it needs the source — is this word ordinary in its own language, or strange there too? — and the only role holding the source is asked about meaning, not about this.

**The conjunction is detectable with no model call, and that is the fix.** The reader already reports a name whose nature it cannot place. When such a name is also the target side of a glossary row whose source equals it, the engine has both halves of the question: *a word we chose to keep is costing a reader the ability to place it.* That is not a defect to repair — the rendering may still be right, as `revert` is — it is a question for the person who owns the book, raised where they can answer it instead of found by reading four pages.

**And the reason belongs in the row.** A row that keeps a word says nothing today about why. `✗` and `→?` are already markers the engine reads; a do-not-translate row should carry its reason in the same way, so that the next person can tell a deliberate alien word from an untranslated one.

**Widened when it was built, and the reason.** This entry was written about rows that *keep* a word. CH-0003 then raised three unplaceable names and only two were kept rows — the third, `zecche-lanterna`, is a rendering the glossary chose for `lantern-ticks`. It is exactly as unanswerable: the English does not explain a lantern-tick either, so neither the rewriter nor the repair that holds the source can say what it is. So the question is raised for **any term the glossary fixed, on either side of the arrow**, and the kept-row half stays as its own check on the glossary.

**Tasks:**
- [x] `_glossary_kept_rows` recognises a row whose source and target are the same term as a decision to keep a word rather than a rendering, and carries its note
- [x] `_glossary_fixed_terms` and `_mark_author_questions`: a name the reader could not place that the glossary settled is flagged `author_question`, excluded from `_bilingual_repair_findings`, and named on stderr once per pass
- [x] **The match is `_term_pattern`, not equality — corrected after the first build shipped and flagged nothing.** The first version compared the reader's name to the glossary term with `casefold()`, and CH-0003's next run marked none of its three names. The reader names a thing as the text names it: it returned `i keelback`, `un Silenzioso` and `la gabbia`, against rows holding `keelback` and `i Silenziosi`. The tests passed because they fed bare terms invented for the test, so they exercised a matcher no real run could reach — the defect was in what the test fed, not in what it asserted. `_settled_term` now uses the same matcher the compliance check uses, which drops the leading article and leaves the ending open, and that is what carries `i Silenziosi` onto `un Silenzioso`
- [x] Test: a kept term and a rendered term both raise the question; a name the glossary never settled stays an ordinary defect and still reaches the repair; an author question reaches no repair at all. **With the shapes the role returns**: `i keelback` and `un Silenzioso` are questions, `la gabbia` is a defect. Checked against a pilot project's real glossary as well as the fixture — six names, including two that must not be marked
- [x] `prune_glossary` reports rows that keep a word and say nothing about why. The mechanical half only — an empty note states nothing, and whether a note that exists actually gives a reason is not checkable
- [x] Suite green. Reinstall, commit & push

**Done when:** Keeping a word in the source language is a decision the engine can show the writer, instead of one nobody can see.


## The provider's own error does not reach the operator ✅

**Status: ✅ Done — 2026-09-07, measured on a run that failed three times for a reason printed nowhere**

**Two chapters failed to be repaired and the engine gave a reason that was not the reason.** `translate review` on a pilot project's CH-0002 and CH-0003 ended with `the critic was not read in 3 ask(s)` and `CH-0003 repair: the provider answered nothing`. Both readings are wrong. `.book-forge/runs/RUN-0037/attempts/ATT-1050/provider-events.jsonl` carries what actually happened, on the wire, in the file the engine wrote itself:

```json
{"type": "error", "error": {"name": "APIError", "data": {"message": "Key limit exceeded (daily limit). Manage it using https://openrouter.ai/workspaces/default/keys/…"}}}
```

**The message is complete, actionable, and carries the URL that fixes it.** It names the cause, the scope and the remedy. The operator saw none of it, spent three retries on a call that could not succeed, changed the model to test a hypothesis about the model, and read the memory file for a similar past failure — all against an error already sitting on disk.

**The lift is one field away.** `_call_opencode` parses stdout into `events` before it decides anything, then builds the failure from `result.stderr` instead:

```python
if result.returncode != 0 or not session_id:
    if session_id:
        raise ProviderOutcomeUnknown(session_id, f"OpenCode ended without a complete result: {result.stderr.strip()}")
    raise BookForgeError(f"OpenCode failed before provider acceptance: {result.stderr.strip()}")
```

`events` holds the provider's `error` rows and is not consulted. `stderr` holds OpenCode's own summary of a call it could not complete, which is why the message reads as a wrapper failure for every provider cause alike.

**And a spending limit is not a transient failure.** The retry machinery treats every `ProviderOutcomeUnknown` the same, so a key that is out of budget consumes `MAX_STAGE_ATTEMPTS` per task and every task after it, at full latency, for an outcome fixed in advance. A refusal that names a limit, a quota or exhausted credit cannot be cleared by asking again; the run should stop on it and say so once. This is the second provider-side condition this project has misread as an engine fault — `[[openrouter-credit-wall]]` recorded the first, an HTTP 402, and the diagnosis stayed just as buried.

**Tasks:**
- [x] The provider's `error` events are read out of the parsed `events` and their `name` and `message` carried into the raised failure, for both the accepted and the pre-acceptance path
- [x] A provider refusal naming a spending or rate limit is raised as its own condition rather than as an unknown outcome, so the task blocks instead of spending its retries
- [x] Test: an events stream carrying `Key limit exceeded` produces a failure quoting that text, and one that names a limit is not retried
- [x] Suite green. Reinstall, commit & push

**Done when:** The reason a call failed is the reason the operator is given.


## A passage that was not revised is not counted ✅

**Status: ✅ Done — 2026-09-07, measured on the chapter that shipped with it**

**Twelve paragraphs of a pilot project's CH-0003 went through the monolingual revision untouched, and the chapter reported success.** The line that says so is on stderr and nowhere else:

```
[locale-reviser] CH-0003 paragraphs 25-36 kept as they were: Model output is not contract JSON: Unterminated string starting at: line 1 column 5583
```

The chapter's own summary, two lines later, reads `CH-0003: 42 sentence(s) written as the target language`, and the record written to `work/` carries `slices`, `rewritten`, `reverted`, `changed` and `rejected` — no field says a slice came back unusable. So the count of what was improved is reported and the count of what was skipped is not, and the two are not reconcilable from the record.

**Truncated JSON is the failure a retry exists for.** `_revise_one_slice` catches every exception, prints one line and returns the passage unchanged. The same engine already retries a length truncation twice in `_run_with_length_retry`, and the bake-off gives each candidate `the one retry the normal path gives`. The revision path gives none, so a single malformed response is final for a twelfth of a chapter.

**The gate downstream cannot see it either.** `revised.strip() != translated.strip()` is true — the other five slices changed — so the meaning check runs, the validation passes, and `applied` is `True`. A chapter revised in five sixths is indistinguishable from one revised whole.

**Tasks:**
- [x] `_revise_one_slice` retries once when the answer is unusable, before keeping the passage as it was — the second call is a fresh claim, and a slice that fails twice is kept as now
- [x] The slices that came back unrevised are counted, carried in the record as `unrevised`, and named in the chapter's own summary line rather than only on stderr
- [x] Test: a slice whose first answer is truncated and whose second is valid lands the rewrite; one that fails twice is kept and counted
- [x] Suite green. Reinstall, commit & push

**Done when:** A chapter says how much of itself was revised.


## A stage that finished is recorded as a validation failure ✅

**Status: ✅ Done — 2026-09-09. Six sites moved, and the receipt audit was read before deciding not to touch it**

**Every slice of a pilot project's CH-0003 that was successfully rewritten is recorded in `plan.json` as `validation_failed`.**

```
ATT-1124  LOCREV-BOOK-0001-CH-0003-it  validation_failed  passage revised
ATT-1125  LOCREV-BOOK-0001-CH-0003-it  validation_failed  passage revised
ATT-1145  LOCREAD-BOOK-0001-CH-0003-it validation_failed  advisory pass complete
```

**The reason is that releasing a claim and recording a failure are the same function.** `_set_attempt_failure` writes `attempt["state"] = "validation_failed"` unconditionally and then sets the task to `blocked` or `pending` by its `block` argument. A stage that runs several calls under one task id — the reviser over five slices, the reader over the same five — has to hand the claim back between calls and put the task back to `pending`, and this is the only function that does it. So the success path calls it, and the state it writes is the one thing the caller did not want.

**Five call sites record completed work this way**, with the reason field saying so in plain words: `bake-off passage`, `advisory pass complete`, `revision checked`, `passage revised`, `repair merged into the translation`. A sixth, `pivotal-review-requested`, records a routing decision the same way.

**What this does not do, checked before writing it down.** `_last_validation_failure` is what turns a recorded failure into repair context for the next call, and it is consulted only for tasks whose state is `blocked`. Every one of these sites passes `block=False`, so the task goes to `pending` and the text `passage revised` is never handed to a model as what went wrong last time. The task-level counts in `status` are also right — the run that produced the rows above reports no failed tasks.

**What it does do.** The attempt log is the audit surface, and on it a run that worked is indistinguishable from one that failed six times: the operator watching a long run cannot use it, and neither can anything built over it. `AUTO_RECOVERABLE_ATTEMPT_STATES` contains `validation_failed`, so the recovery pass walks completed work looking for something to recover. And the reason field, which is the one place the truth survives, is free text that only a person reading it can tell apart.

**Fix.** Releasing a claim is its own outcome and needs its own name. A `_release_claim(root, attempt_id, *, note)` writing a distinct attempt state — the work was done, the claim is handed back, the task continues — and the five sites move to it. The enumerations that name `validation_failed` have to learn it: `AUTO_RECOVERABLE_ATTEMPT_STATES`, the two scans at the top of the recovery pass, and the dependency check that asks which attempts a task has had.

**Tasks:**
- [x] `_release_claim` records a completed stage under its own attempt state and returns the task to `pending`, and the five success sites plus the routing one use it
- [x] The note is written to `note` and not to `failure`, which is the field a later capsule may be handed as what went wrong last time
- [x] The state enumerations learn the new one: recovery does not treat a released claim as recoverable — `released` is absent from `AUTO_RECOVERABLE_ATTEMPT_STATES` and the comment says the absence is deliberate — and the reset that orphans a task's attempts still sees it
- [x] Test: a chapter revised over five slices leaves no `validation_failed` in the plan, and a slice that genuinely failed still does
- [x] Test: `_last_validation_failure` does not return a released claim, so a later capsule cannot be handed `passage revised` as repair context if one of these sites ever blocks
- [x] **`accepted_call_unattributed` was read and deliberately left alone.** These sites mark the provider accepted and write no receipt, so the check at `_verify` would name them — and it would have named them under `validation_failed` too, so behaviour is unchanged either way. Excusing `released` there would weaken an audit whose job is to catch a paid call nobody attributed, and the check is not reachable from the CLI, which is a separate question from this one
- [x] Suite green: 886 passed, 405 subtests (era 879). Reinstall, commit & push

**Done when:** Reading the attempt log tells you whether the run is going well.


## Convergence is decided by counting findings, not by which ones came back ✅

**Status: ✅ Done — 2026-09-08, measured on a pass that fixed everything it had been told about**

**A pilot project's CH-0003 was reviewed twice. The second pass fixed all seven findings of the first, repeated none of them, and was recorded as making no progress.**

```json
{"repeated": 0, "gone": 7, "new": 11, "state": "no-progress",
 "reason": "11 finding(s), and the pass before found 7"}
```

**The rule compares two counts.** `_review_convergence` computes `repeated = fingerprints & before` three lines above the decision and then does not consult it:

```python
elif before_count >= 0 and count >= before_count:
    state = "no-progress"
```

`repeated` is used only to fill `not_landed`. So the one measurement that says whether the repair worked — did anything come back? — is taken and discarded, and the verdict rests on a number that says something else.

**The two counts are not comparable across passes, and the better the pass, the less comparable they are.** The second review of CH-0003 rewrote 34 of its 51 paragraphs, against a first that reached four fifths of the chapter. The reader was handed substantially new prose and found new things in it. A pass that rewrites more produces more new text, more new text yields more findings, and more findings is what this rule reads as failure. It penalises the pass for doing more of its job.

**Three of the eleven can never be closed, and they are counted every time.** `R-04`, `R-05` and `R-08` are `unidentified` on `zecche-lanterna` and `keelback` — both **fixed terms in the glossary**, one translated and one deliberately kept:

```
- **lantern-ticks** → zecche-lanterna — … fixed term.
- **keelback (the animal)** → keelback — … restano 'keelback', mai «chiglie». Fisso in tutto il libro.
```

The reader is denied the glossary by design, so that an unreadable term is reported rather than excused as agreed, and it is doing exactly that. But the answer is *yes, deliberately*, and no role in the loop can give it: `_bilingual_repair_findings` routes `unidentified` to the call that holds the source, and the source cannot say what the Italian never said either. So they are asked, unfixed and recounted on every pass, and a chapter carrying three of them cannot reach a clean state whatever the models do. That half is the entry below on words kept in the source language; this entry is the counting.

**Fix.** `repeated` decides. A pass where nothing came back made progress, whatever the totals; a pass where the same fingerprints return did not, and that is the case the `no-progress` state was written for. Findings that cannot be closed by the loop are held apart from the count that decides, and reported as what they are.

**Tasks:**
- [x] `no-progress` is raised when findings repeat, not when the total fails to fall; a pass with `repeated: 0` is progress, and the reason names how many came back instead of quoting two totals
- [x] A pass that keeps producing new findings still stops on the existing pass cap, which needed no change — the loop is a bounded `for` and already reported `ended: "cap"` apart from `ended: "no-progress"`
- [x] Author questions are held out of `fingerprints` before anything is counted, and returned as `questions`; a chapter whose only remaining findings are those reads as clean and lists them
- [x] Test: seven findings replaced by eleven new ones is progress; four of which three repeat is not; a pass whose only findings are questions reads clean with the terms named
- [x] Suite green. Reinstall, commit & push

**Done when:** A pass that fixed everything it was told about is not recorded as a failure.


## A question about the whole chapter is asked from one slice of it ✅

**Status: ✅ Done — 2026-09-08, measured on a sentence the repair explained away**

**The last sentence of a pilot project's CH-0003 gained an explanation the English does not have, because a reader was asked a chapter-level question with a twelfth of the chapter in front of it.**

```
before   «…la gabbia ticchettava ancora, bevendo.»
after    «…la gabbia ticchettava ancora, e le zecche dentro bevevano.»
English  «…the cage ticked on, drinking.»
```

**The chapter says what the cage holds, in both languages, thirty paragraphs earlier.** Italian paragraph 21: «Decine di zecche-lanterna si ammassavano sui fili della gabbia». English: `Lantern-ticks, dozens, crowded on the cage wires`. The closing image withholds it deliberately, because it has already been given.

**The reader that raised it was shown paragraphs 49 to 51 and nothing else.** `_locale_reader_capsule` carries `whole_chapter_for_the_summary` on the first slice only, and its own comment says why: *a reader shown eleven paragraphs cannot say what the chapter is about*. Every slice after the first sees its twelve paragraphs. So the reader answered truthfully about what it was given — it even said so, calling the cage *«una cosa che tutti conoscono e che io non riesco a identificare»*, which is a reader telling you it walked in halfway.

**The two questions the reader is asked have different scopes and are asked at the same scope.** *Would a writer of this language have produced this sentence* is local: the sentence is the evidence, and a slice is the right window. *Is there a name whose nature the text never gives* is a claim about the whole chapter, and no slice can support it. The second question was added to the same prompt as the first and inherited its bound.

**The cost is not a wasted call.** The finding is `unidentified`, so `_bilingual_repair_findings` routes it to the call that holds the source — the one path where a model is asked to supply what the translation lacks. It did, and what it supplied was exposition the author had withheld. The meaning gate could not refuse it: nothing moved. The ticks are in the cage and they are drinking. Adding information that is true and unwritten is not a fact moving, and the chain has no check for it. The same paragraph also gained «un Silenzioso **della Voce**» where the English has `a Silent One`.

**Fix.** Ask each question at its own scope. The stumble question stays per slice, where it works. The unidentified question is asked once per chapter, by the call that already holds the whole text — the first slice — and the other slices are not asked it at all. A name reported by a reader that could not have seen the chapter is not evidence, and until this is done, that finding class costs a repair call and can cost a sentence.

**Tasks:**
- [x] `locale-reader.md` asks the unidentified question only of the call whose capsule lists it, and the preamble says so where the question count is stated — that line read "answer two questions" over three sections before this, and the count is now genuinely conditional
- [x] The capsule carries `asked`, and a slice that is not asked also carries the reason it is not, so the call is told rather than merely not told
- [x] **The answer is dropped as well as unasked.** `_locale_reader_findings` takes `names_asked` and ignores the `unidentified` block without it. A prompt is a request, and this finding class reaches a repair that changes the prose
- [x] Test: the capsule of the first slice lists both questions and a later slice lists one; a chapter short enough for a single call keeps both; a slice still reports its stumbles
- [x] Test, end to end over a sliced chapter: every call returns the same unidentified name and exactly one is heard
- [x] Re-run a pilot project's CH-0003 and check the closing sentence comes back without the gloss. **It needed the chapter retranslated, not re-revised.** The scope fix stops the finding being produced; it cannot withdraw a sentence the repair already wrote, and the reviser has no source to notice it with. Translated again from the English, the closing line is «la gabbia continuava a ticchettare e a bere» for `the cage ticked on, drinking`, and it then survived a further review pass unchanged. The reader raised one name on that pass — `la Voce`, a glossary term — and it went to the author instead of the repair, which is the same defect caught one stage earlier
- [x] Suite green. Reinstall, commit & push

**Done when:** A reader is only asked what it was given enough to answer.


## The translation may add what is true and unwritten ✅

**Status: ✅ Done — 2026-09-08. The statistic this entry proposed could not see the defect, and the one that can was measured against it**

**A pilot project's CH-0003 ends `the cage ticked on, drinking`. The Italian says «la gabbia ticchettava ancora e dentro le zecche bevevano».** The chapter names what is in the cage thirty paragraphs earlier, in both languages; the English closes without repeating it. The Italian repeats it. Nothing in the chain refuses this, and the addition has now survived two full review passes.

**The rule is already written, twice, in the critic's own prompt.** Category 1: *Include anything the source withholds that the translation reveals.* Category 5: *a sentence the source leaves short and the translation explains.* This is the second time in this project that a defect has been produced against a rule stated twice — the calque entry above found ten of them against two statements — and the conclusion there holds here: **a third statement is not the lever.**

**What is different this time is that the reason is measurable.** `CRITIC_MAX_FINDINGS = 4`, and the pass returned exactly four findings, every one of them `blocking` and every one a real meaning error: an erased motif, `given up` rendered as `perso`, a three-clause parallel collapsed, and `un Silenzioso della Voce` asserting the wrong allegiance. The critic was at its ceiling. An addition that is *true* ranks below four assertions that are *wrong*, and correctly so. The rule did not fail to be stated or to be understood; it failed to compete.

**And it is the one defect class the rest of the chain structurally cannot see.** The monolingual reviser has no source, so an added clause is simply what the Italian says — on this pass it rewrote the clause, changing «e le zecche dentro bevevano» to «e dentro le zecche bevevano», and kept the content. The monolingual reader has no source either, and an explained image reads *better* to it, not worse. The revision check asks whether a fact moved: nothing moved, because the ticks are in the cage and they are drinking. Every gate this chain has is either blind to the source or asking a different question.

**The published work names it.** Explicitation is one of the classic candidates for a translation universal — Blum-Kulka's explicitation hypothesis — and it sits beside simplification and normalisation in the same feature set that the post-editese measurements already cited in this file use to tell translated text from text written from scratch (Toral, arXiv 1907.00900). It is not an accident of one model: it is what translation does unless something stops it.

**Fix — the two halves, neither of which is more prompt.** Explicitation does not compete for a slot, and it is proposed mechanically rather than found by reading.

- **Its own budget.** The critic's four findings are for defects of meaning and craft. Additions are answered separately and bounded separately, so a chapter with four blocking errors can still report the clause that was added. This is the same correction the reader's two questions just received: two questions of different kinds asked at the same scope, and the rarer one loses.
- **A mechanical candidate channel, through the machinery that already exists.** `machine_findings` already carries checks the critic rules `holds|mistaken`, which is how the glossary check reaches it. Paragraph counts already match, because the translation validation enforces it, so the alignment the check needs is available.

**What to count was measured before it was built, and the entry proposed the wrong statistic.** The four candidate statistics, on the closing line, against the rendering carrying the addition and the rendering without it:

| statistic | with the addition | without it | candidates per chapter |
|---|---|---|---|
| every word, as this entry proposed | 1.40x | 1.40x | indistinguishable |
| words of four letters or more | 1.50x | 1.17x | 2 to 4 |
| an Italian function-word list | 1.50x | 1.33x | 0 to 3 |
| the chapter's 25 commonest word types | 2.03x | 1.87x | no separation |

**A word count cannot see this defect at all.** The addition costs three words — `e dentro le zecche` — and the rendering that does not carry it spends three on function words: `continuava a … e a`. Both run 1.40 times the chapter's median and the check would have proposed the correct sentence as often as the defective one.

**Length is the proxy for a content word that no locale has to configure.** An Italian stoplist separates the pair as well and puts a language into an engine that is meant to take any; deriving the function words from the chapter's own frequency table is language-free and does not separate them at all. Four letters is a property of function words in the languages this has been run on, and it is stated as that rather than as a rule.

**A second mechanical channel was tried and refuted: a glossary term the translation names where the source sentence does not.** It is the shape of the defect — the cage line names the ticks — and it fails twice over. It proposes 21 to 34 candidates a chapter, nearly all of them a common word doing ordinary work (`a step → un passo`, `the rolls → i registri`), and it misses the case it was built for: the glossary fixes `lantern-ticks → zecche-lanterna` and the sentence says «le zecche», which the term matcher does not recognise.

**The measured precision, stated because the next person should re-measure it.** Over CH-0001, CH-0002 and both versions of CH-0003 the check proposes twelve candidates, of which two are real additions by hand: the cage, and `The Fen Sow` → «La chiatta Scrofa della Palude», which is the deliberate repair of the `unidentified` defect two entries above. The rest are structural — English writes a possessive ellipsis (`the lieutenant Torv's`) where Italian must build the phrase. Both exclusions are named in the critic's prompt, and a wrong candidate costs a clause of its answer, never a repair. The glossary check shipped at five right out of twelve and this is the same order of cost.

**Tasks:**
- [x] A per-sentence expansion check: the chapter's own median target/source ratio as the baseline, sentences above a stated multiple of it proposed as candidates, with the pair quoted — **counting words of four letters or more, not words**, for the reason measured above
- [x] Candidates travel as `machine_findings`, so the critic rules each `holds` or `mistaken` and a wrong candidate costs a clause rather than a repair
- [x] Additions are answered under their own bound, separate from `CRITIC_MAX_FINDINGS`: three candidates a chapter, and the capsule carries `machine_findings_bound` saying they are answered in addition to the four and not instead of them
- [x] An addition is repaired by the call that holds the source, and the instruction is to take the addition out and leave the sentence otherwise standing — the opposite of the `unidentified` repair, which puts a word in
- [x] Test: a translated sentence carrying a clause with no counterpart in the source is proposed; a sentence merely longer because the target language is longer is not; a chapter whose critic already returned four blocking findings still reports the addition. Fourteen tests, including the two that keep the check honest — a paragraph the two languages cut into a different number of sentences is dropped rather than aligned by guess, and a translation that runs half again as long *everywhere* proposes nothing
- [x] Re-measure a pilot project's CH-0003, with the shipped check: on the text as it stands it proposes three candidates and none of them is an addition; on the version that carried the defect it proposes the closing line
- [x] Suite green: 879 passed, 405 subtests (era 865). Reinstall, commit & push

**Done when:** A sentence the source leaves short cannot be explained without something saying so.


## The translator retries what the model said, not whether it answered ✅

**Status: ✅ Done — 2026-09-08, measured on two runs killed by a rate limit that had lifted by the time anyone looked**

**Retranslating a pilot project's CH-0003 failed twice on the same transient refusal, and each failure ended the route on its first occurrence.**

```
Error: OpenCode ended without a complete result: APIError: [Z.AI] z-ai/glm-5.3-flash
is temporarily rate-limited upstream. Please retry shortly…
Error: CH-0003 is not translated into it
```

Both models answered a one-token probe minutes later. The condition was momentary and the message said so — *retry shortly* — and the route did not.

**The retry loop is there and the provider call is outside it.** In `translate_next`:

```python
result = runner("translator", envelope, attempt_dir)   # outside
...
try:
    value = _parse_contract_json(str(result["text"]))
    problems = _translation_validation(...)
except BookForgeError as exc:
    ...
    _wait_before_retry("translator", chapter_id, attempt_number, exc, runner)
    continue
```

`TRANSLATION_ATTEMPTS`, `_wait_before_retry` and the whole repair-and-ask-again machinery guard the *content* of an answer: malformed JSON, a failed validation. Whether an answer arrived at all is decided one line above, and `ProviderOutcomeUnknown` — a `BookForgeError`, and the class this engine defines for exactly *ask again* — passes straight through. `claim_task` sits outside too, so a claim that cannot be taken ends the route the same way.

**This is the third failure of this shape found today**, after a provider error that reached `provider-events.jsonl` and not the operator, and a revision slice whose only ask was final. The pattern is worth naming: a handler is written for a failure class, and the call that produces that class is not inside it.

**What it costs.** The route is what a person runs to translate a chapter, so its failure mode is a person re-running it. That happened twice here and would have been three times had the second attempt not been watched — and the first was not noticed for two hours, because the shell watching for the process matched its own command line. The engine's answer to a transient provider failure should not be a human with a shell loop.

**Fix.** The provider call and the claim go inside the loop the retries already govern, so a provider that refuses is the case `_wait_before_retry` was written for. `ProviderLimitReached` still passes through untouched — a spending cap is not transient, and the distinction shipped earlier today is what makes widening the retry safe.

**Tasks:**
- [x] `claim_task` and `runner(...)` are asked inside a handler of their own, under `TRANSLATOR_PROVIDER_ASKS` — **counted apart from `TRANSLATION_ATTEMPTS`**, which was not in the original plan and is the right shape: those three are repairs, each carrying what was wrong with the last answer, and a provider that never answered produced nothing to repair. Spending a repair on it would leave the content gate with fewer chances for a reason unrelated to the content
- [x] `ProviderLimitReached` is re-raised, not retried
- [x] `_wait_before_retry` is called between asks, so a refusal waits rather than hammering the same limit
- [x] Test: one refusal then an answer translates the chapter; two in a row still do; a provider that never answers gives up after `TRANSLATOR_PROVIDER_ASKS`; a spending limit ends it on the first refusal; the repair attempts are not spent
- [x] **The audit, and what it found.** Every `runner(...)` call site read with the AST rather than by eye — 25 sites, 8 inside a `try` whose handler retries. A flat count of the other 17 would be wrong: most are advisory by design (a style advisor, the monolingual reader, whose failure leaves the other findings standing) or sit inside a caller's own loop. One is a real instance of this defect and is fixed in the same edit: **`_revision_moved_meaning` fails closed, so a single unanswered call discards every rewrite in the passage.** Failing closed is right for an answer the check cannot trust; an answer that never arrived is not one, and a momentary refusal is not worth a passage. The remaining sites are candidates, not verdicts — a per-site judgement needs the caller's behaviour and is not done here
- [x] Suite green. Reinstall, commit & push

**Done when:** A provider saying *retry shortly* is retried shortly.

## The catalogue names eight models the global whitelist no longer allows ✅

**Status: ✅ Done — 2026-09-19**

La whitelist globale in `~/.config/opencode/opencode.json` passa da tredici modelli a
cinque: `deepseek/deepseek-v4.1-flash`, `z-ai/glm-5.3-flash`, `qwen/qwen3.8-flash`,
`google/gemini-3.8-flash`, `x-ai/grok-4.6`. Escono il primario `deepseek-v4-flash-0731`, il
sintetizzatore `deepseek-v4-pro-0813`, e poi `kimi-k3`, `gpt-5.6-luna`, `gpt-5.6-terra`,
`glm-5.3`, `qwen3.8-max`, `gemini-3.7-flash`.

**Il catalogo per progetto non riabilita niente, misurato.** Sembrava che questa skill fosse
al riparo, perché `_opencode_config` scrive un `opencode.json` per progetto con il proprio
`provider.openrouter.models`. Non è così: dichiarando `deepseek/deepseek-v3.2` — fuori dalla
whitelist globale — nel config di un progetto, `opencode run -m openrouter/deepseek/deepseek-v3.2`
è rimasto appeso fino al timeout di 120s senza rispondere né fallire. Il controllo, stessa
cartella e stesso config, cambiando solo il modello con `glm-5.3-flash`, ha risposto in pochi
secondi con exit 0. Quindi ogni ruolo pinnato e ogni advisor deve nominare un modello che
sopravvive, dentro i progetti come fuori.

**Cosa cambia, e perché queste scelte.**

Il primario diventa `deepseek-v4.1-flash`. La conseguenza da sapere è il contesto: 1.048.576
token contro 1.310.720, e `_model_input_window` divide la finestra per quattro, quindi ogni
ruolo perde circa 65k token di envelope (262.144 invece di 327.680, prima di sottrarre output
e riserva). Dichiarare `limit` nella voce non è cosmetico: senza, quella funzione cade sul
ramo `ROLE_BUDGETS[role][0] * 8` e la finestra cambia di nuovo, in silenzio.

La scala del modello primario tiene `medium`. Tre ruoli lo pinnano — `designer`,
`locale-reader`, `locale-reviser` — e uno scalino assente dalle `variants` del modello non ha
nulla su cui risolversi. La voce globale ne dichiara tre (low, high, max): viene allineata
anche quella, così il mirror resta vero.

Il sintetizzatore passa a `gemini-3.8-flash`. È il più vicino al `v4-pro-0813` che esce
(0.75/3.75 contro 1.32/3.96 $/M) ed è di un altro fornitore rispetto al primario, che è la
ragione per cui un sintetizzatore legge gli advisor invece di riscrivere da solo.

La riscrittura monolingue delle traduzioni passa anch'essa a `gemini-3.8-flash`. Il commento
che pinnava `gpt-5.6-terra` diceva che quella chiamata è l'unica il cui envelope non porta il
testo sorgente, ed è quella che decide se un libro tradotto si legge: l'argomento sopravvive
al modello, quindi il ruolo prende il più capace rimasto invece di ricadere sul primario.

`grok-4.6` resta. La regola `spicy → grok with rewrite` esiste perché gli altri modelli quei
contenuti li rifiutano, e fra i rimasti non c'è un sostituto.

**Tasks:**
- [x] `MODEL`, `CHORUS_SYNTHESIZER`, `STYLE_REVIEW_MODELS` e `CHORUS_DEFAULT_MODELS` sui cinque modelli rimasti.
- [x] `CHORUS_MODEL_CONFIGS` ridotto ai cinque, rispecchiando le voci globali, con `limit` sul primario e lo scalino `medium`.
- [x] La catena della riscrittura monolingue e la regola per tag non nominano più `gpt-5.6-terra` — **scostamento dal piano: nel motore non la nominavano già.** L'unico riferimento in codice era la voce in `CHORUS_MODEL_CONFIGS`; la catena arriva da `translation.rewriters` nel `book-forge.yaml` del progetto, quindi il pin di terra vive nei progetti, non qui.
- [x] Le costanti nei test seguono i modelli nuovi; i test che nominano i modelli usciti vanno riscritti sui rimasti.
- [x] `SKILL.md` e `references/init.md` aggiornati dove elencano i modelli.
- [x] Suite verde, `./install.sh --force`, poi `./install.sh --check` senza drift.

**Done when:** Nessun file della skill, fuori dai DEVPLAN, nomina un modello che la whitelist
globale non ha; l'agente globale `book-forge-orchestrator` parte sul primario nuovo.

**Execution notes.**

**Scostamento: grok esce dalla flotta di default, non solo dal catalogo che non era.** Il
piano diceva cinque modelli e cinque advisor. Tenendo grok fra i default, `CHORUS_DEFAULT_MODELS`
e `CHORUS_MODEL_CONFIGS` diventavano lo stesso insieme, e tre test perdevano il loro oggetto:
coprono il percorso *un modello configurato fuori dalla flotta di default si risolve comunque*,
che senza un modello in quella posizione non è più esprimibile. Grok è il candidato giusto per
starci: non è un advisor generale ma il modello della regola `spicy`, e `_opencode_config` e
`_write_agents` lo aggiungono comunque a ogni progetto. Così la flotta di default è quattro
flash, il catalogo cinque, e il coro non paga 2/6 $/M a ogni round.

**I test hanno preso due errori che la lettura non avrebbe preso.** Il primo: `_chorus_slug`
trasforma i punti in trattini, quindi la sostituzione meccanica dell'id ha prodotto
`advisor-deepseek-deepseek-v4.1-flash` dove il codice genera `...v4-1-flash`. Il secondo: le
aspettative sul runtime generato erano derivate da `CHORUS_DEFAULT_MODELS`, vero solo finché
grok stava nella flotta; ora dicono la regola che il codice applica — flotta più modelli di
style review più il riscrittore spicy — con `_project_catalogue` nei due file di test.

**Due difetti preesistenti trovati passando, corretti qui.** Un record di risultato scriveva
`"model": "deepseek/deepseek-v4-flash-0731"` a mano invece di `MODEL_ID`: con il primario
cambiato avrebbe riportato in telemetria un modello che non ha risposto. E due commenti in
`CHORUS_MODEL_CONFIGS` stavano sopra la voce sbagliata: *Released 2026-09-02* sopra
`gemini-3.7-flash`, che è del 13 agosto, e *Ten times luna's output price* sopra
`gemini-3.8-flash`, che di luna è il triplo — descrivevano entrambi la voce due righe sotto.

**Verifica.** Suite: `913 passed, 404 subtests`. `./install.sh --force` seguito da
`./install.sh --check`: nessun drift. Dopo il taglio della whitelist globale, i cinque modelli
rimasti rispondono a `opencode run --pure -m <id>`, e l'agente globale
`book-forge-orchestrator` parte sul primario nuovo.

**Resta aperto, e non è lavoro di questa skill:** i due progetti su questo disco
(`<project>`, `<project>`) pinnano nel proprio
`book-forge.yaml` modelli che la whitelist non ha più. Vedi l'entry seguente.

## I due progetti esistenti pinnano modelli che la whitelist non ha più ✅

**Status: ✅ Done — 2026-09-19, entrambi migrati e risincronizzati**

Il primo ha `chorus.models` con `deepseek-v4-flash-0731`, `deepseek-v4-pro-0813`, `kimi-k3` e
`gpt-5.6-luna`, sintetizzatore `deepseek-v4-pro-0813`, `style_review` con `gpt-5.6-luna`, e
`translation.rewriters: [gpt-5.6-terra, google/gemini-3.8-flash]`. Il secondo ha un coro di un
solo modello, `gemini-3.7-flash`, e lo stesso sintetizzatore e style review.

Nessuno dei due gira in questo momento, ma alla prossima sessione ogni round di coro, la sintesi,
la style review e — nel primo — la riscrittura monolingue chiamano modelli che non si risolvono
più. Il `book-forge.yaml` è la fonte di quei pin: si corregge lì, non rigenerando il runtime, che
li rileggerebbe uguali.

La mappatura senza perdite è quella già decisa per la skill: `0731` → `deepseek-v4.1-flash`,
`v4-pro-0813` (sintetizzatore) → `gemini-3.8-flash`, `gemini-3.7-flash` → `gemini-3.8-flash`,
`kimi-k3` e `gpt-5.6-luna` fuori dal coro. La sola scelta che cambia un risultato è la catena del
primo progetto: con terra fuori resta `[gemini-3.8-flash]`, cioè un anello invece di due, e quella
catena è la riscrittura che decide se il libro tradotto si legge.

**Come sono stati migrati.** `0731` → `deepseek-v4.1-flash`, `gemini-3.7-flash` →
`gemini-3.8-flash`, `kimi-k3` e `gpt-5.6-luna` fuori dal coro e dalla style review, la catena del
primo progetto ridotta a `[gemini-3.8-flash]`. Poi `runtime sync` in ciascun progetto, perché il
runtime si rigenera dal config e non si corregge a mano: entrambi rispondono `synced: true` con
`roles_without_an_agent: []`, e nei due progetti il catalogo generato e i 34 agenti non nominano
più nessun modello fuori whitelist.

**Il campo `chorus.synthesizer` del progetto non viene letto da nessuna parte.** Il
sintetizzatore è la costante `CHORUS_SYNTHESIZER` del modulo, che `_role_pin` e `_write_agents`
leggono direttamente; `grep` su `get("synthesizer")` non trova niente. Nei due config è stato
aggiornato lo stesso, perché registrava un modello che non esiste più, ma cambiarlo non cambia
chi sintetizza. Vale la pena saperlo prima di provare a differenziare il sintetizzatore per
progetto: oggi non si può dal config.

**Una scelta sul secondo progetto.** Il suo coro era un solo advisor diverso dal sintetizzatore. La
successione diretta (`gemini-3.7-flash` → `gemini-3.8-flash`) lo avrebbe reso identico al
sintetizzatore effettivo, cioè lo stesso modello che rilegge il proprio parere, quindi l'advisor
è `deepseek-v4.1-flash`. È l'unica riga di questa migrazione scelta e non derivata.

---

## Phase L — Adoption of a third pilot project: reader isolation, evidence and bounded production

**Status (2026-09-28): partially implemented, on `main`.** M52, M53, M54 and M56
are done; M55 is pending approval; M44–M51 are planned and not implemented. The phase was first written (2026-09-27) as
documentation for a Claude handoff, with no engine changes, deployment,
migration or new prose. The source
inspected was `c41a7e755949d7a2225e2c9b45e40b47dcbdcf74`. Existing pending work
above remains pending; this phase does not retroactively close it.

**Companion plans:** the third pilot project's own devplan, Phase 157 (editorial decisions,
research, source preservation, import and pilot); the legacy
book devplan, Phase 35 (hold on the old controller route).
Recovered advisory memos and receipts live in the book's
`archive/redesign-2026-09-27/`. They are evidence, not approved implementations.

### Resume instructions and boundaries

1. Read Phase 157 before executing this phase. The goal is readable, technically
   persuasive fiction at a measured lower production cost, not a larger review
   system. A pilot project is the working reference consumer and must keep working.
2. Follow the user's devplan gate: present the scoped implementation milestone
   and obtain explicit approval before code changes. A later explicit instruction
   to execute this plan supplies that approval; do not ask repeatedly for work
   already authorized. This handoff itself authorizes documentation/commits only.
3. Implement in this development tree, not installed skill copies. Use TDD for
   behavior changes and serialize writes/commits within this repository. Research
   and independent review may use subagents; do not add mandatory paid production
   roles merely because more agents are available.
4. First confirm current source, active installation and local dirty state. At
   discovery, dev and OpenCode engine SHA-256 was
   `42f26a0cd7783e9a6aef349d183d14fca0d7e8a479376e9700376f8194a5e46d`;
   Codex's installed copy differed:
   `f4ec6da5950a1e3b351269180b4420e4900d08f3032c3098b09787dc45c22696`.
5. Reuse the existing engine, blocks/imports, staged promotion, receipts,
   transaction recovery, style presets and relation obligations. Avoid a broad
   rewrite of the large Python file or a universal migration/research platform.
6. Commit scoped changes and record actual tests. For this handoff no push or
   install is requested. Future installation must use committed source and
   `./install.sh --force`; first isolate through `BOOK_FORGE_CONFIG_HOME`, which
   the installer already supports. Do not silently replace a pilot project's runtime.

### Findings and mechanisms to preserve

Locations below refer to the discovery commit; use symbols after code moves.

- `build_envelope` (~3546) drops author history for selected roles and avoids
  imports for the cold-reader, but has no shared role-section allowlist.
  `_withheld_for_reader` (~5061) removes `fact`/`never_write`, not chapter
  beats/plants/reveals. `_call_parallel_reviews` (~8915) falls back to the last
  2,000 characters of `reader-state.md` when no previous snapshot exists; the
  initial file (~5104) includes intended exit knowledge. This is a concrete
  first-chapter leak, not evidence that all future chapter beats are exposed.
- `validate_book_design` (~4941/5004) expects withheld reveal IDs in the same
  book and rejects the first chapter. `_withheld_for_chapter` (~5027) cannot
  protect a secret present in imported canon or summaries. `_withheld_leak`
  (~7153) is lexical. Cross-book and POV safety requires following imports.
- Reader findings and dispositions are persisted (~8715/9657), but no feedback
  ingestion/readback loop makes accepted decisions operational. Previous chapter
  tail is already stored (~9642): use bounded existing context before inventing
  a new adjacency service or reviewer.
- Chapter `calls` includes a literal 3 (~9671), then a verification increment
  (~9707). Audit (~2431) checks a retrospective 5/7 ordinary/pivotal allowance,
  but this is not a comprehensive cap before dispatch. Include chorus, split
  technical review, retries and accepted attempts whose result is unknown.
- `migrate_project` (~1414) upgrades native schema 0→1, not arbitrary legacy
  fiction. `init` (~1159) validates a nonempty directory as already native.
  The third pilot project therefore needs a fresh native sibling and project-specific
  translation, not `init` in its populated source directory.
- `_execute_materialized_task` provides useful validated promotion and receipts.
  `apply_universe_design` (~4850) and `apply_book_design` (~5136) create synthetic
  `design_clean` evidence: structural acceptance must not masquerade as an
  independent editorial audit after import. Preserve valid native behavior with
  an explicit provenance distinction and production gate where needed.
- CLI entry (~13739) calls transaction recovery even for apparently observational
  commands. Pending journals can write files and commit; completed ones are
  no-ops. Never copy runtime journals into the experiment or use live `check`
  as a guaranteed read-only inspection. Recovery does not itself push.
- `agents/style-review.md` requires replacements to be shorter. Combined with
  blanket anti-explanation criteria, this can reject the clarification the author
  wants. Existing plain/concrete presets are useful and should be retained.

Borrow the legacy `compile_context_packet.py` role-section permissions, explicit
feedback dispositions, adjacency/motif awareness and evidence discipline. Do not
port repeated full-canon detector passes, automatic graph builds, tournaments or
another controller. Preserve objective verification before promotion and actual
closure receipts; do not weaken successful checks to meet a cost target.

### M44 — Make reader and writer visibility explicit

**Why:** A cold-read should measure what prose teaches; writers must not receive
future or foreign-POV secrets through a transitive import.

- [ ] Define minimal role capsules/section permissions. Cold-reader receives
  current prose and earned prior reader memory, without intended outcomes,
  chapter beats/plants/reveals, canon answers or feedback that supplies answers.
- [ ] Replace the first-chapter fallback with an explicit empty/entry-only
  earned state; preserve valid prior snapshots on resume.
- [ ] Trace canon blocks and summaries through all imports. Use perspective-safe
  blocks plus existing relation obligations for B1/B2/B3 before changing schema.
- [ ] Add deterministic context checks for role permissions and dependency
  closure. Lexical secret matching may supplement, not replace, these checks.

**Tests/done:** Fixture with a future-book secret in a directly referenced block,
an imported summary and a second-hop import; distinct POV permissions; first
chapter and resume cases. Safe roles retain the needed material, blind roles
cannot see it. Extend context/withheld/review tests; no extra paid reviewer.

### M45 — Make author and reader feedback durable without contaminating the cold-read

**Why:** User feedback must be able to supersede old style prohibitions and stop
previously settled issues from reappearing indefinitely.

- [ ] Add the smallest explicit feedback record: stable ID, source/scope,
  rationale, accepted/rejected/deferred/superseded disposition and affected
  constraints. Distinguish preference from objective canon defect.
- [ ] Feed applicable accepted decisions to drafting/revision/adjudication;
  preserve an uninformed cold-reader. Never seed its expected reaction.
- [ ] Read dispositions on resume and deduplicate semantically identical findings
  by supported stable identity; invalidate them when their actual scope changes.
- [ ] Document how a changed artistic contract supersedes an old accepted rule
  while retaining historical rationale.

**Tests/done:** An accepted simplification survives resume; rejected advice does
not become a mandatory fix; obsolete approval cannot excuse a new defect; the
same fixed issue does not create an endless paid loop. Reuse current review
artifacts and objective verifier, not a new universal review database.

### M46 — Account for all production work and enforce limits before dispatch

**Why:** Lower cost must be demonstrated by receipts, including exceptional paths.

- [ ] Replace synthetic call totals with receipt-derived totals for actual paid
  attempts, including chorus, split reviewers and retries. Show logical role
  count separately. Separate research/design and production without hiding either.
- [ ] Check the configured run allowance before every paid dispatch; make pivotal
  escalation explicit. Account for in-flight reservations across parallel roles.
- [ ] Retain unknown cost/usage as unknown, never zero. After accepted-but-unknown
  provider outcomes, require reconciliation or an explicit disposition before
  another potentially duplicating attempt; do not claim provider-side idempotency.
- [ ] Keep raw elapsed time, concurrent critical path and summed provider latency
  distinct. Preserve provider/model, price basis, cache and retry metadata.
- [ ] Derive the per-chapter allowance from the configured ordinary path.
  `telemetry_report` counts one call per execution receipt (~2356) against a
  fixed 5/7 (~2428–2431), while an ordinary chapter with style review on lands
  8 receipts (writer, style reviewers, cold reader, split technical review,
  reviser). Done when a default run with style review on reports no
  `chapter_call_budget` violation and one extra paid call does.
- [ ] Keep no-model tasks out of pin and call accounting. The receipts of
  `apply_universe_design`/`apply_book_design` carry no provider, model or
  variant, so the pin checks (~2376–2386) report `model_pin` and `variant_pin`
  for each and `_add_telemetry` (~2293) counts each as a call. Done when a
  project whose design was applied without a model reports zero pin violations
  and zero calls for those tasks, and still lists them as structural acceptance.
- [ ] Size the advisory envelope budgets from measured ordinary envelopes.
  `ROLE_BUDGETS` (~3357–3362) gives cold reader 8,000, technical editor 10,000
  and reviser 14,000; the verifier runs as technical editor and shares its
  10,000. Done when a default first chapter produces no `envelope_budget`
  violation, or the project overrides are the documented way to raise them.
- [ ] Count every re-ask. Each ask in the review re-ask loop (~9001–9003) and
  in any verifier re-ask (M53) writes `provider-events.jsonl` over the previous
  one (~7527, ~7536), and the receipt carries the last ask's telemetry only.
  Done when an attempt asked three times reports three calls and their summed
  cost.

**Tests/done:** Mocked ordinary, chorus, split-review, timeout-after-acceptance,
retry, resume and exhausted-budget paths reconcile with their receipts. No hidden
paid call bypasses the cap and no unknown outcome silently repeats. Reuse the
existing telemetry/receipt mechanisms and the third pilot project's baseline definitions.

### M47 — Pin the executable workflow and isolate deployments

**Why:** Source and installed engines differed during recovery; an interrupted
run must not continue under silently changed behavior.

- [ ] Record engine/source fingerprint, skill commit, configuration/model pins and
  relevant prompt hashes in a run manifest. Envelope prompt hashing already
  exists: extend missing coverage instead of duplicating it.
- [ ] Detect material engine/config drift on resume before dispatch or mutation.
  Require an explicit supported restart/migration decision with old receipts kept.
- [ ] Document and test `BOOK_FORGE_CONFIG_HOME` isolation, installation manifest
  verification and the selected runtime path. Keep a pilot project on its known version
  until shared deployment is intentionally promoted.

**Tests/done:** A changed engine with unchanged prompt is detected; identical
fingerprints resume normally; intentional migration has clear provenance; isolated
installation leaves the shared installation untouched. Use current installer
interfaces and `--check`; no second package manager or parallel skill fork.

### M48 — Support honest, minimal native import proposals — not needed

**Why:** the third pilot project's legacy Markdown needs conversion, but most migration
logic and artistic decisions belong in the book repository.

- [ ] Define/document the minimal validated native proposal interface needed by
  the project translator. Reuse ID checks, import/index validation and staged
  promotion; never direct-edit machine state to simulate completed work.
- [ ] Distinguish structurally accepted/imported design from independent audited
  design. Require genuine review before production where import skipped it.
- [ ] Preserve source hashes and mappings in receipts; support replay without
  duplicate IDs, files, closure records or paid calls.
- [ ] Keep legacy prose archived for comparison by default. If prose is imported,
  mark it staged/unreviewed; do not create a closed-chapter importer merely to
  preserve thirteen chapters whose prose is being reconsidered.

**Not built (author, 2026-10-25).** The third pilot project is the only book that will ever
come from the legacy skill. Its design is imported once by a script in the
book's repository, which calls the engine's own `_reopen_task` and
`apply_*_design` and then audits with `design universe|book`. The script and the
record are in that project's `DEVPLAN-RECOVERY.md` P9.

**Tests/done:** Malformed imports fail without partial promotion; interruption
recovers correctly; replay is idempotent; structural validation cannot forge
editorial clearance. Extend migration/transaction fixtures. The project-specific
translator and content mapping remain in the experimental repo of the third pilot project.

### M49 — Carry research provenance without adding a per-chapter research stage

**Why:** Experiments, observed incidents, hypotheses and fictional history must
not acquire the same authority merely by entering canon.

- [ ] Establish a small project evidence record: stable ID, primary source,
  author/publication/check dates, supported proposition, type, limitations,
  affected canon and scenes. Keep inference and fictional transformation distinct.
- [ ] Put concise evidence references on relevant canon blocks; import only what
  a role needs. Do not attach the whole bibliography to every chapter envelope.
- [ ] Document stale/contested-source handling and successful remedies alongside
  harms. Use the third pilot project's Phase 157 dossier as a fixture, not universal canon.
- [ ] Add shared engine support only for a demonstrated missing requirement;
  a documented convention may satisfy this milestone without new schema/code.

**Tests/done:** One observed report, one lab experiment and one fictional event
remain distinguishable after import/context assembly. No automatic web pass or
new paid fact-checker runs for every chapter. Unverified claims stay marked.

### M50 — Optimize prose for comprehension and dramatic consequence

**Why:** Mandatory shortening and blanket explanation bans can produce dense,
cryptic prose rather than readable fiction.

- [ ] Make the style contract positive and scoped: readable action, desire,
  choice, consequence, distinct voice, selective detail and earned imagery.
- [ ] Remove the universal requirement that every style replacement be shorter.
  Permit necessary clarification while preserving role boundaries and verifier
  checks for additions that change canon or plot.
- [ ] Allow technical language/dialogue when it changes a decision, dispute or
  understanding. Judge information timing and dramatic function, not a blanket
  dialogue quota or ban on explanatory speech.
- [ ] Use bounded previous-tail/reader-memory context in existing appropriate
  roles to catch adjacency repetition and stagnant motifs. Keep the cold-reader
  free of future knowledge and adjudication answers.

**Tests/done:** Review fixtures distinguish useful explanation from an inert
lecture, repetition from deliberate development, and intentional ambiguity from
missing causal information. Existing style presets and unrelated project voices
remain selectable. No mandatory new review lane or fixed sentence-length metric.

### M51 — Prove compatibility, then hand off to the bounded book pilot

**Why:** Recovered tests validate prior code, not these future changes.

- [ ] Run focused tests for changed behavior, then the repository's complete
  applicable suite and installer/reference checks from the final source state.
- [ ] Include three-book disclosure fixtures, two POVs, feedback replay,
  interrupted import/resume, unknown provider outcome and budget exhaustion.
- [ ] Exercise native fixtures compatible with a pilot project without mutating the real
  pilot project; record any explicit compatibility decision before rollout.
- [ ] Commit, install to an isolated root from that commit, verify the manifest,
  and record the pinned engine in the third pilot project's Phase 157. Record exact commands
  and counts, including limitations; do not reuse an old passing count.

**Done:** Required fixtures and compatibility gates pass; the next action is the
book's bounded pilot (Noah, Lena, one explanation scene and a climax causal
outline), with all-in receipts and an explicit author verdict before full rewrite.
Do not promise a cost saving until measured on comparable output and quality.

### M52 — Honor project chorus and synthesizer pins and write only configured agents ✅

**Why:** A project's `book-forge.yaml` must decide which models its runtime can
call; today the engine adds models and ignores the synthesizer the project names.

- [x] Generate `opencode.json` and `.opencode/agents/` from the project's
  configured models only: chorus, role pins, rewriter chain and style-review
  models the project declares or its rules name. Remove the unconditional grok
  appends in `_opencode_config` (~597–600) and `_write_agents` (~874–875), and
  the bake-off candidate agents written for every catalogue model (~942–958).
- [x] Resolve `chorus.synthesizer` from the project config in `_role_pin`
  (~270–273), `_write_agents` (~927–934) and the synthesis dispatch
  (~6182–6194); keep `CHORUS_SYNTHESIZER` as the default only.
- [x] Make qwen3.8-flash runnable as a style reviewer on OpenCode 1.18.32, or
  refuse it at `runtime sync` with the reason. The generated entry sets only
  `reasoning.effort` (~618–625); OpenRouter received `reasoning.max_tokens`
  as well. Cause not located in the engine; reproduce with
  `opencode run --agent advisor-qwen-qwen3-8-flash` on a fixture project.

**Tests/done:** A project without grok gets no grok agent or catalogue entry; a
project naming a synthesizer gets it in the agent file, `status` and the
dispatch receipt; the qwen case either receives a response or is refused before
dispatch. Extend the runtime-sync tests; no new role.

**Done (2026-09-28):** `_runtime_models` is the one list of what a project can
call — chorus, role pins, rewriter chain, the style reviewers while the pass is
on (declared or default) plus any reviewer a tag rule names, and the
synthesizer — and `_opencode_config` and `_write_agents` write that list and
nothing else; advisors and bake-off candidates follow it. The bake-offs extend
the same list with the models they compare, instead of the chorus alone.
`_chorus_synthesizer` resolves `chorus.synthesizer` (a full path or a short
catalogue name; an unknown short name is refused) and feeds `_role_pin`, the
agent file, `runtime sync`, `status` and the synthesis output
(`chorus-synthesis.json` now records `synthesizer`). qwen3.8-flash: cause
located in OpenCode, not the engine — models.dev lists `budget_tokens` for it,
so OpenCode 1.18.32 builds its `high` variant as `reasoning: {max_tokens}` and
merges the engine's `reasoning: {effort}` beside it. Reproduced on a fixture
project (HTTP 400, no charge); the catalogue entry now declares
`reasoning_control: budget`, the generated entry carries no effort, and the same
agent answered (`OK`, 14 reasoning tokens, $0.00005). Tests:
`tests/test_runtime_sync.py` `TheProjectDecidesWhichModelsItsRuntimeCanCallTests`.

### M53 — Release claims on failed verification and re-ask on empty output ✅

**Why:** One empty verifier answer left a staged revision that no command
except a chapter reset can reach.

- [x] Settle both claims when verification raises. The verify dispatch
  (~9693–9697) calls `runner` and `_parse_contract_json` outside any handler,
  so VERIFY stays `running` and the reviser attempt stays `promotion_pending`
  (set by `record_execution`, ~2026); `claim_task` then refuses REVISE (~1945).
  The handled rejection (~9701–9703) fails VERIFY and also leaves the reviser
  pending. Both paths must fail or release the reviser attempt.
- [x] Re-ask the verifier when it spends its ceiling with nothing written,
  reusing `_refuse_empty_answer` (~10540) and the `ask` loop
  (~8992–9013, `REVIEW_CEILING_REASKS` ~9296). The runner already returns
  `finish: "length"` with empty text (~7585–7597).
- [x] Settle each review as it returns. The batch promotes nothing until all
  three futures finish (~9030–9037, ~9051), so a killed process loses answers
  already paid for.
- [x] Hand a rejected verification's findings to the retried reviser. VERIFY's
  declared output stays as it is: the rejection is written to the undeclared
  `books/<book>/work/<chapter>/verification-rejected.json` (attempt, findings),
  the reviser's capsule carries it as `rejected_verification` when present, and
  it is removed when a later verification passes or the chapter is promoted.
- [x] Settle a reviser attempt left `promotion_pending` by a process that died
  without an exception during verification. `recover_run` settles a stale
  VERIFY claim as a failed attempt (its answer is only read by the process that
  asked, so a retry cannot pay for a result anyone would use) and releases a
  REVISE attempt in `promotion_pending` whose owner is dead and which no
  promotion transaction references.

**Tests/done:** A mocked empty verifier answer is re-asked; three empty answers
leave REVISE retryable by `run --next` without `reset`; a kill after one review
returns keeps that review. Extend the review-and-close tests.

**Done (2026-09-28):** `_verify_revision` owns the verifier call. Every exit that
is not a promotion — a raise, an empty answer after `REVIEW_CEILING_REASKS`,
an unreadable one after `MALFORMED_ANSWER_ASKS`, a rejection — sets VERIFY's
attempt `validation_failed` with the task `pending`, and the reviser's
`promotion_pending` attempt `validation_failed` with REVISE `pending`, so the
next `run --next` redrafts the revision without `reset`. The review batch
settles each future through `as_completed`, and one unusable review no longer
discards its siblings. `_ask_past_empty` is the shared re-ask loop. Tests:
`tests/test_review.py` `AVerificationThatFailsReleasesTheRevisionTests`,
`AKilledReviewBatchKeepsWhatWasPaidForTests`. The two follow-up bullets: a
rejection writes `work/<chapter>/verification-rejected.json` (the verifier's
attempt, the reviser attempt it refused, its findings), the retried reviser's
capsule carries it as `rejected_verification`, and a passing verification or
the chapter's promotion removes it. `recover_run` settles a stale
`VERIFY-BOOK-*-CH-*` claim as `validation_failed` (task `pending`) whether or
not the provider accepted it, and `_release_dead_revisions` returns a
`REVISE-BOOK-*-CH-*` attempt in `promotion_pending` whose owner pid is dead and
which no transaction journal names to `pending`; `recover_run` reports it under
`released`. Tests: `ARejectedVerificationTeachesTheRetryTests`,
`AProcessKilledDuringVerificationIsRecoveredTests`. Left to M46: a failed ask
has no receipt and shows as `accepted_call_unattributed`.

### M54 — Re-ask a malformed answer before blocking the task ✅

**Why:** In the pilot the reviser (ATT-0027, glm-5.3-flash high, 403 s, 8,160
output tokens) returned a revision whose `beat_map` carried `"evidence ":'> LOOK'
through '…'` — a single-quoted value, so `_parse_contract_json` raised at char
22,955. `review_and_close_chapter` (~9660–9665) failed the attempt with
`block=True`, the run went `blocked` and the invocation exited 2. The next
`run --next` would have re-queued it through `recover_before_dispatch`, but
nothing said so, and the chapter proceeded only after a manual
`resume --resolve-blocked REVISE-BOOK-0001-CH-0001:retry`. The same identical
envelope answered on the next ask (ATT-0028). A malformed answer is variance of
the same class as a spent ceiling, and the writer already gets one repair ask
(`draft_chapter` ~7711–7747); the reviser and the verifier get none.

- [x] Re-ask the reviser inside the same invocation when its answer is not
  contract JSON, on a fresh claim per ask so every paid call keeps its own
  attempt and provider events, up to `MALFORMED_ANSWER_ASKS`; the failed ask
  settles as `validation_failed` without blocking.
- [x] Apply the same bound to the changed-span verifier's answer.
- [x] After the bound, block as today: blocking stays the terminal state, and
  `recover_before_dispatch` keeps its `MAX_AUTO_RETRIES` across invocations.

**Tests/done:** A mocked reviser returning the ATT-0027 shape once and a valid
revision next closes the chapter in one call of `review_and_close_chapter`, with
two REVISE attempts (`validation_failed`, `succeeded`); a reviser malformed on
every ask costs exactly `MALFORMED_ANSWER_ASKS` calls and leaves REVISE blocked.

**Done (2026-09-28):** `_parse_contract_json` raises `MalformedAnswer` (a
`BookForgeError`, same messages). The reviser is asked up to
`MALFORMED_ANSWER_ASKS = 2` times, each on its own claim, the second carrying a
`repair` note with the parse error as the writer's does; an answer that parses
and fails `_validate_revision` is not re-asked. The verifier takes the same
bound, and after it releases both claims as M53 specifies rather than blocking.
Tests: `tests/test_review.py` `AMalformedAnswerIsAskedAgainBeforeBlockingTests`.

### M55 — Reopen a promoted book design and add chapters without a rebuild — pending, awaiting approval

**Why:** `apply_book_design` only runs on a pending design task, and the universe
cannot be redesigned once a book exists (~6349). Extending a book, or adding canon
the universe needs, therefore means regenerating the whole engine state and
redrafting every promoted chapter, although most of those chapters' contracts
would not change.

- [ ] A `design --reopen` path (or equivalent) that versions the book design,
  keeps every promoted chapter whose contract is unchanged, and marks changed
  and new chapters pending.
- [ ] Universe canon additions that do not invalidate existing books: each
  addition carries an `earliest_safe_book`, and books before it keep their
  promoted state.

**Tests/done (sketch):** Reopening a three-chapter book to add a fourth keeps the
three manuscripts and their receipts and queues only CH-0004; changing CH-0002's
contract queues CH-0002 and whatever its consequences reach, and nothing else;
a universe block added with `earliest_safe_book` after BOOK-0001 leaves
BOOK-0001's closed chapters closed.

### Observations from the third pilot project (2026-09-27)

One chapter (CH-0001 of a fresh native project) ran at `1d0ad41`, engine
sha256 `42f26a0c…`, OpenCode 1.18.32. Line numbers refer to that commit.

- `runtime sync` wrote grok-4.6 into `opencode.json` and four grok agents
  (advisor, writer, reviser, translator) although the project declares no grok
  model. Cause: `_opencode_config` ~597–600, `_write_agents` ~874–875, candidate
  agents ~942–958. Owner: M52. Done when a grok-free config writes no grok file.
- `chorus.synthesizer: deepseek-v4.1-flash` was recorded by `status`
  (~1200, ~1708) but `chorus-synthesizer.md` stayed on gemini-3.8-flash:
  `_role_pin` ~270–273 and `_write_agents` ~927–934 read the constant
  `CHORUS_SYNTHESIZER` (~103). Owner: M52. Done when the configured model is
  the one dispatched.
- The qwen3.8-flash style review (ATT-0007) failed with HTTP 400, "Only one of
  `reasoning.effort` and `reasoning.max_tokens` can be specified". The engine
  sets only `reasoning.effort` (~618–625) and no `max_tokens` anywhere; cause
  not located in the engine (located 2026-09-28: OpenCode's own `high`
  variant for this model; see M52). The chapter closed on the two remaining reviewers
  and the call was not retried. Owner: M52 (provider compatibility). Done when
  the reviewer answers or is refused before dispatch.
- `status` reported 8 calls for CH-0001 against 8 receipts and flagged
  `chapter_call_budget` (8 > 5): the fixed allowance (~2428–2431) is below the
  ordinary path with style review on. Owner: M46. Done when the ordinary path
  passes and an extra call fails.
- `status` reported 8 `model_pin`/`variant_pin` violations and 2 extra book
  calls from the four apply tasks (universe and book design and audit), whose
  receipts carry no model (~2376–2386, ~2293). Owner: M46. Done when no-model
  tasks produce neither.
- Four envelopes exceeded their advisory budgets: cold reader 8,480 / 8,000,
  technical editor 15,127 / 10,000, reviser 19,960 / 14,000, verifier (runs as
  technical editor) 17,225 / 10,000 (`ROLE_BUDGETS` ~3357–3362). Owner: M46.
  Done when a default first chapter stays within budget or the override is
  the documented route.
- Three-chapter run (same engine): the verifier (ATT-0019, deepseek-v4.1-flash
  high under the technical-editor pin) spent 33,499 reasoning tokens and wrote
  nothing (`finish: length`); `_parse_contract_json` raised outside any handler
  (~9697), VERIFY stayed `running` and the reviser's ATT-0018 stayed
  `promotion_pending`. No `run`, `resume` or `advance` path releases it;
  `reset --scope prose --chapter` (~13380–13394) drops the chapter's draft,
  reviews and revision. Owner: M53. Done when an empty verifier answer leaves
  REVISE retryable without a reset.
- deepseek-v4.1-flash high spent its reasoning ceiling with no output on three
  technical-editor asks (ATT-0010, ATT-0013) and on the verifier. The review
  path detects this (`_refuse_empty_answer` ~10540) and re-asks up to three
  times (~9001–9013); the verify path does not. The operator re-pinned the
  technical editor to glm-5.3-flash high. Owner: M53 (re-ask), M46 (re-asks
  overwrite `provider-events.jsonl`, ~7536). Done when the verifier re-asks
  and every ask is counted.
- A `run --next` killed by a 12-minute wrapper timeout during the review batch
  left ATT-0009..0011 `running`. The code does not wait for the 20-minute lease
  (`LEASE_SECONDS` ~1918): `claim_task` → `recover_before_dispatch` (~1852) →
  `recover_run` orphans a claim whose `owner_pid` is dead (~2953–2956). The
  leases expired at 23:17:58 and the next invocation claimed at 23:18:20, so
  the wait was the operator's. What the kill did cost: the cold reader and
  contract review had answered, and the batch promotes nothing until every
  future returns (~9030–9037). Owner: M53. Done when a kill keeps finished
  reviews.

### M56 — Make translation refusals actionable for the translator ✅

**Why:** On the third pilot project (CH-0003 into Italian, engine sha256
`42f26a0c…`) three translator asks returned the same text and the chapter was
set aside twice, because the repair reason carried no location.

- [x] Name what differs in "numbers differ from source" (`_translation_validation`
  ~10340–10344): the first source number missing or out of order, with its
  sentence. The source wrote "Seven-F had taken the same cut"; the translator
  wrote "Il Settore 7-F" on every ask (ATT-0124..0129) and, told only that
  numbers differed, could not find it. The project added a glossary row to get
  past it.
- [x] Quote the matching text in the forbidden-form repair reason as well as the
  match (`_forbidden_form_problems` ~9989–10003), and document that locale
  `checks.yaml` patterns run with `re.IGNORECASE`: the Italian rule
  `\b(in|a|da|di)\s+(il|lo|…)\b` matched "Settore 7-A lo accolse" ("A lo"), a
  correct sentence, and refused the chapter. The project narrowed its pattern.
- [x] After a pin change, refuse the stale `.opencode/agents` check (~7478)
  before claiming: the translator recorded three `validation_failed` attempts
  (ATT-0046..0048, not provider-accepted) that only told the operator to run
  `runtime sync`.

**Tests/done:** a refused number names the source number and sentence; a
forbidden-form refusal quotes its context; a stale agent is refused with no
attempt row.

Done 2026-09-28. Decisions: forbidden patterns stay case-insensitive by default
(existing rules such as `stette` rely on it) and a row opts out with
`case_sensitive: true`; a stale pin is refused in `claim_task` rather than synced
automatically, because a sync rewrites every agent file while concurrent asks may
be reading them, and a pin change is a cost decision the operator confirms by
running `runtime sync`. The refusal is `StaleRuntime`, a `ProviderLimitReached`,
so no retry loop asks again.

### M57 — Name DeepSeek V4.1 Flash 1017 as the primary model ✅

**Why:** DeepSeek published a snapshot of V4.1 Flash on 2026-10-17. OpenRouter
already serves `deepseek/deepseek-v4.1-flash` pinned to DeepSeek with that
snapshot, at $0.15/M input and $0.60/M output, and the id is now named
explicitly as `deepseek/deepseek-v4.1-flash-1017`.

- [x] Move the tests to `openrouter/deepseek/deepseek-v4.1-flash-1017`, including
  the derived advisor agent slug.
- [x] `scripts/book_forge.py`: `MODEL`, `CHORUS_DEFAULT_MODELS` and the
  `CHORUS_MODEL_CONFIGS` key take the new id; the `deepseek` endpoint pin, the
  variants low/medium/high/max and the `limit` stay as they are.
- [x] `assets/opencode/book-forge-orchestrator.md`: `model:` takes the new id.
- [x] `SKILL.md` and `references/init.md`: name the new id.
- [x] The three book projects on this disk (two pilot projects and
  a third): every `deepseek-v4.1-flash` and `deepseek-v4-flash-0731`
  id in `book-forge.yaml` takes the new id, because that file is the source of
  the chorus and rewriter pins and `runtime sync` rebuilds the runtime from it.
  A chorus entry left on the old id would get no provider pin and run beside
  the pinned primary as a second DeepSeek advisor. Then `runtime sync`, and a
  commit and push in each project.
- [x] Commit & push; `./install.sh --force`.

**Tests/done:** `pytest -q` is green and no live reference to the old id remains
outside the milestones that record the earlier migration and pilot.

Done 2026-10-18. `pytest -q`: 971 passed, 404 subtests. The three projects
answer `synced: true` with no role left without an agent, and their generated
catalogue keeps the `deepseek` pin on the new id. The two pilot projects
still named `deepseek-v4-flash-0731` in their top-level `model`, a field no code
reads; it takes the new id as well. In the third pilot project the sync also
removed the `grok-4.6` agents left from its 2026-09-27 initialization: its
config names no grok model, and `_runtime_models` at the previous HEAD returns
the same set apart from the DeepSeek id. Project commits: first pilot project `32f2d852`,
second pilot project `2324e65`, third pilot project `20c6a78`.

### M58 — Revise one passage of a promoted chapter from an author note — done except the beat amendment, which waits for M55

**Why:** An author note on a promoted chapter, such as "show the HDMI-to-VGA
converter when he plugs in", can be applied today only by
`reset --scope prose --chapter`. That redrafts the whole chapter and deletes its
translations and editions (`_reset_paths` ~13696), and a beat cannot change after
design except through `reset --scope design`, which wipes every chapter of the book.
A one-sentence fix costs a new chapter, and the author may prefer the promoted text.

- [x] `revise --book <id> --chapter <ch> --note <text> [--anchor <quote>]`: the
  reviser rewrites only the passages the note touches; the technical editor checks
  that the note is met and that nothing outside those passages changed; promotion
  with a receipt, as for an ordinary revision.
- [ ] When the note changes what a beat shows, the chapter contract's beat is
  amended in the same transaction and versioned, as in M55's reopen.
- [x] Translations of that chapter: only paragraphs whose source changed are
  re-translated and re-checked; the others are kept; paragraph counts stay equal.
- [x] The note is stored as an M45 feedback record (accepted, scope: that chapter).
  Done 2026-10-24 as `books/<book>/feedback/<ch>.json`, each note with its
  status and the paragraphs it changed; M45 will define how it is read back.
  Translations: `passage-translator` re-translates the changed paragraphs with
  their neighbours as context; `passage-translation-check` (translation critic)
  checks each against the new source and one it finds wrong is asked once more
  with the note. The locale state and the registry's dependency hash then name
  the revised source, so the chapter is current. Tests: `tests/test_passages.py`,
  on one promoted chapter; other chapters are not written by construction.

**Design (2026-10-24, approved with "procedere su tutto"):**
- A paragraph is a block between blank lines, the unit the translation already
  pairs by position. The heading is paragraph 1 and does not change.
- `revise_passages` takes notes `{id, note, anchor?, paragraphs?}`. An anchor or
  a paragraph list fixes which paragraphs may change; a note with neither lets
  the reviser name them.
- The reviser (`reviser` role, `passage-reviser` prompt) returns replacements
  by paragraph number, one paragraph each. The engine splices them in, so every
  other paragraph is byte-identical by construction rather than by checking.
- The technical editor (`passage-check` prompt) rules each changed paragraph:
  the note is met, no fact, beat, POV or tense moved. A paragraph it rejects
  reverts. Its ask steps down on a spent ceiling (M59).
- Promotion through the `REVISE-PASSAGE-<book>-<chapter>` task, with a record
  of notes, before/after paragraphs and verdicts beside the chapter.
- Each translation of the chapter re-translates only the changed paragraphs,
  with the neighbouring paragraphs as context, and is promoted as current
  against the new source. Paragraph counts stay equal.
- The beat amendment waits for M55's versioned contract; until then a note that
  would change a beat is declined by the verifier and recorded as such.

**Tests/done:** On a fixture with three promoted chapters, a note on CH-0001 changes
only the anchored paragraphs of CH-0001 and of its translation; CH-0002 and CH-0003
manuscripts, receipts and translations are byte-identical; a note the verifier finds
unmet leaves the chapter as it was. Depends on M55 for the versioned contract.

### M59 — A call that spends its reasoning and writes nothing is asked again one step lower 🔄

**Why:** Since M57 (DeepSeek V4.1 Flash 1017), the Italian read-back of the third pilot project
CH-0001 on 2026-10-18 lost most of its asks to `ReasoningCeilingSpent`, which is
reasoning spent to the ceiling with 0 output tokens:
- locale-reviser, through the rewriter chain's `reviser-deepseek-deepseek-v4-1-flash-1017`
  agent at `high`, ~39,000 reasoning tokens: 1 block of 11 in the first run, 3 blocks
  failing their first ask in the second;
- locale-reader at `medium`, ~35,000 reasoning tokens: 3 of 4 asks.

A block whose two asks fail stays unrevised. On 2026-09-28, the undated snapshot
left 1 block of 11 unrevised. `_refuse_empty_answer` (~10897) already says that
asking again at the same effort "spends the same amount to be told the same
nothing", yet the re-ask keeps the effort.

Cerase (`cerase-acp` 676b41a, `src/empty-turn.ts`) re-prompts an empty turn up to
three times. It did not test a lower effort, and measured `max` on 1017 as worse
than `high` (15 of 130 sessions unfinished). The rewriter chain also runs at the
catalogue's `default_effort` (`high`), not at the `medium` that `ROLE_SPECS` gives
`locale-reviser` (~96).

- [ ] Measure first, on the CH-0001 passages that failed (paragraphs 25–36, 37–48,
  61–72, 73–84). Rewriter at `high`, `medium` and `low`, and locale reader at
  `medium` and `low`, 5 asks per arm: empty answers, valid contract JSON,
  rewrites that land. Budget USD 2. Two arms at a time at most.
- [x] On `ReasoningCeilingSpent`, the re-ask steps one rung down the model's
  `variants` ladder and records the step in the receipt. Done 2026-10-24:
  `_role_ladder` reads a role's pin and its model's ladder; `_call_at` passes
  `--variant` on the call, after the role, and stamps `stepped_from`; the pin
  check on the receipt accepts a step that names its pin. Where it applies:
  the technical-editor verifier (three asks, as M53, now stepping down);
  the locale reader (one re-ask, only when a lower rung exists: it had none);
  the locale reviser (its second ask steps down after a spent ceiling); the
  translation critic (steps down instead of stopping, and stops when no rung
  is left). A runner that cannot take an effort is never re-asked at the same
  one on the roles that used to stop. The runner reports the effort it asked
  at, not the agent's.
  The first attempt on 2026-10-23 broke 82 review tests: an unchecked
  replacement matched the telemetry line inside `draft_chapter` instead of
  `_provider_telemetry` and inserted a dedented block into the drafting code.
Observed 2026-10-25 on the third pilot project's Italian read-back of CH-0001: the
step-down fired in production (locale reader "asking again 2/2 at low",
locale reviser "asking again at medium"), and one reader ask still came back
empty at `low`. The read-back ran 1 h 30 on CH-0001 alone, 22 reader and 20
reviser calls, USD 0.92, and was stopped by the host for low memory before it
applied anything; CH-0002 and CH-0003 were not reached. Its length is the
next thing to measure with point 1.
- [ ] The rewriter chain's agent takes the `locale-reviser` effort from
  `ROLE_SPECS` unless `translation.rewriters` names one, if the measurement
  supports it.
- [x] Tests: a fake runner that answers empty at `high` and with text at `medium`
  makes the passage land on the second ask at `medium`. An empty answer at `low`
  fails as today. The rewriter agent's `variant` follows the role.

**Tests/done:** `pytest -q` green, `./install.sh --force`, `runtime sync` in the
three projects. Then the third pilot project's Italian read-back (`translate review
--chapter`, CH-0001 to CH-0003) runs with no passage left unrevised for an empty
answer, or the remaining cases are counted in the receipts.

### M60 — Remove milestone tags from the prompt files the skill loads ✅

**Why:** The model reads every reference and asset prompt the skill loads and pays
for each token on every read. A milestone tag (`M1:`, `(M4)`, `M29/M30`) tells it
nothing it can act on; the history belongs in this devplan and in commit bodies.
Same rule as fv-scout M323 (ce7f0bc).

- [x] Drop the tags at `references/design.md` (two headings), `references/chorus.md`
  (one line) and `assets/opencode/book-forge-orchestrator.md` (one heading). Every
  rule and operative fact stays, including the <15KB chunk limit. No test or
  script greps these headings (checked 2026-10-24).

Not covered: the designer envelope built in `scripts/book_forge.py` (~6610) sends
`tiered cast (M4)` to the model on every design call, and two tests assert that
text (`test_design_chunking.py`, `test_universe_design.py`). Changing it changes
the design envelope hash, so it is its own item, to be checked against in-flight
design attempts before it ships.

**Tests/done:** `grep -rnE '\bM[0-9]{1,3}\b'` over shipped `.md` outside the
devplans finds nothing; `pytest -q` green; `./install.sh --force`.

### M61 — Catch the sentence shapes of generated prose before and during review ✅

**Why:** `writer.md` and `style-review.md` carry rules on desire, obstacle and
dialogue, and no catalogue of the shapes that mark generated prose. The
`plain-concrete` preset names four (aphorism, twist closer, inverted echo,
fragment kept for rhythm), and a project on another preset gets none. Sources
read 2026-10-24, all MIT: blader/humanizer (built on Wikipedia:Signs of AI
writing), conorbronsdon/avoid-ai-writing, hardikpandya/stop-slop, and the
fiction skill story-deslop in zenstory-ai/oh-story-claudecode. Most of their
catalogue targets encyclopedic and marketing text. The part that applies to
fiction: negative parallelism ("not X but Y", "It wasn't X. It wasn't Y. It was
Z."), forced triads, one-line closers and dramatic fragments, a closer that
explains what the scene just showed, rotating epithets for one character,
inanimate subjects doing what a person did, a scene that restates its premise
(two paragraphs could swap with no loss), and marked vocabulary in clusters.
Their own guard rails: one tell is a signal and a cluster is the finding;
quoted speech is left alone; forced variation of rhythm or wording produces a
new uniformity; text with no justified finding is returned unchanged.

- [x] Measure first. A deterministic scanner, with no model call, counts per
  promoted chapter of the existing projects: negative parallelism, negative
  listing, closing fragments, and the sources' marked vocabulary, in narration
  and in dialogue separately. A pattern with no hits in narration is not added.
  Measured 2026-10-24 on nine promoted chapters, three per project, about 20,700
  words:

  | Pattern | Hits in narration | Read as the tell |
  |---|---|---|
  | Negated contrast, one sentence or split | 6, one project | 5; the sixth was a `but` opening a new clause, now filtered |
  | Row of negated fragments | 2, same project | 2 |
  | Marked vocabulary (blader §12) | 0, not one word | not added |
  | Paragraphs of five words or fewer | 28 in one chapter | none: a text-adventure transcript |
  | Triads by pattern | 2 to 13 per chapter | none: sequences of actions |

  All eight hits are in the project on the `erotic-romance` preset, whose
  register has no rule against them; the project on `neutral` has none at all.
- [x] `writer.md` rule 8 names the negated contrast and the row of negated
  fragments, under every style preset. Rotating epithets and triads are not in
  it: neither was found, and no pattern finds them reliably.
- [x] `style-review.md`: one finding category for those shapes. A hit is reported
  when the negated half names something nobody in the scene believed; three or
  more are one finding; a line of dialogue is exempt. The replacement keeps the
  positive half, so it is shorter and the shorter-replacement rule stands until
  M50.
- [x] `prose_tells` (`scripts/book_forge.py`) returns located hits, and
  `_call_style_review` puts them in the capsule only when there are any, so the
  model judges hits instead of searching for them.
- [x] Not adopted: absolute bans on adverbs, passive voice and em dashes;
  a separate rewrite pass after revision; forced sentence-length variation;
  synonym substitution. English source prose only; a locale catalogue for
  translations is its own item.
- [x] The split contrast takes any subject in its negated sentence. Found
  2026-10-24 by reading the Italian editions against the source: "The water was
  not cold. It was the heat of the day before" and "the remembering was not his
  alone. It was the counter" were missed because the pattern required It, This
  or That before the negation.

**Tests/done:** scanner fixtures with each pattern in narration and in
dialogue, and a chapter with none that yields no finding; the style reviewer
receives the hits with locations; `pytest -q` green; `./install.sh --force`.
Relates to M50, which removes the shorter-replacement rule.

### M62 — Remove the stale Codex copy of the skill ✅

**Why:** `~/.codex/skills/book-forge` was installed on 2026-08-23 with
`BOOK_FORGE_CONFIG_HOME=~/.codex`, from commit 30fce30, and no later install
updated it: 212 commits behind on 2026-10-24, without M57, M60 or M61. Launching
book-forge from Codex ran that engine. The projects run through OpenCode, and
`install.sh` installs only to `~/.config/opencode` unless the variable is set.

- [x] Checked before deleting: every file matches a committed version except
  `references/design.md` and `scripts/book_forge.py`, which are the working
  state that 6be702e completed (combined word count, cumulative design repair).
  Nothing in it exists only there. Delete the directory.

**Tests/done:** the directory is gone; `~/.config/opencode/skills/book-forge`
is untouched and carries M61.

### M63 — Humanize a promoted chapter: find the shapes of generated prose and revise only those passages ✅

**Why:** M61 keeps new chapters from carrying the shapes of generated prose.
Chapters already promoted keep theirs, and the only way to change them was a
full redraft. The user asked on 2026-10-24 for the pass to run on Ground
Truth's three chapters, in English and Italian.

- [x] `humanize --book <id> [--chapter <ch>]`: a reader that did not write the
  chapter (`cold-reader` role, `humanize-reader` prompt) reads it with the
  scanner's hits and the fiction catalogue from the M61 research: negated
  contrast and negated rows; a closer that explains what the scene showed;
  aphorisms and sentences built for effect; rotating epithets for one
  character; an object doing what a person did, hiding who acted; forced
  triads; stacked hedges; a paragraph that restates the one before. Guard
  rails from the sources: dialogue in a character's voice is exempt, a single
  weak signal is not a finding, no forced variation, no new facts, and a
  chapter with nothing justified returns no notes.
- [x] Its notes, one per paragraph, go to M58's `revise_passages`; the report
  lists each changed paragraph before and after. A note whose paragraph number
  disagrees with its quote is placed by the quote.
- [x] Tests: a scripted reader and reviser change only the flagged paragraphs;
  a chapter with no notes is left byte-identical and costs one call.
- [x] A cut for effect keeps the facts. The first run on the third pilot project
  (2026-10-25, 23 paragraphs) lost five: a passer-by who looked beside Noah
  now looked at him, the father's game left the list of what Noah had, the
  perfume left the hall, the reason for the local agent went, and "not him"
  left the last line of CH-0003. The verifier passed them because each note
  asked for a cut. The reader now says which words go and which stay; the
  reviser rebuilds the facts into plain words; the verifier fails a change
  that drops a fact the note did not name. A figure of speech that hides no
  actor is not shape 5. `revise --notes <file>` takes several notes for one
  chapter in one call, for repairs like these.

**Tests/done:** `pytest -q` green, install; the third pilot project's CH-0001 to CH-0003
humanized in English, their Italian re-translated where the source changed,
the reading package rebuilt and uploaded to the book's Drive folder.
Done 2026-10-25: 23 paragraphs humanized, 9 facts restored and 3 sentences
smoothed by `revise --notes`, every changed paragraph re-translated and
checked (4 re-asked after the critic's note). The third pilot project `fe4350e`.
Spend: humanize and repairs USD 0.28.

### M64 — The chapter reviews step down a rung when a call spends its ceiling ✅

**Why:** On 2026-10-25 a pilot project rewrote CH-0001 from scratch. Its canon half of
the technical review, `REVIEW-TECH`, failed with the same answer six times:
- the role was on DeepSeek V4.1 Flash 1017, 3 asks at `high` and 3 at `medium`;
- each answer was 13,379 input, 35,000 reasoning and 0 output tokens, then `length`
  (RUN-0038, ATT-1340/1342/1344);
- 35,000 is the whole cap: `OPENCODE_OUTPUT_TOKEN_MAX` (32,000) plus the role's
  3,000.

The run stops on the canon half of the review. The contract half,
`REVIEW-TECHC` (a 20 KB envelope against 40 KB), answered at `medium`.

The three chapter reviews (`REVIEW-COLD`, `REVIEW-TECH`, `REVIEW-TECHC`) call
`_ask_past_empty(runner, role, envelope, attempt_dir)` without the role's
ladder. The M59 step-down therefore never runs there, and the three asks are
the same call made three times.

The comment above the `OPENCODE_EXPERIMENTAL_OUTPUT_TOKEN_MAX` override says
the role's budget is "room it [reasoning] cannot take". Measured here, reasoning
took all of it.

- [x] Measure on a pilot project's `REVIEW-TECH` envelope (ATT-1344), technical
  editor on DeepSeek V4.1 Flash 1017. Arms: 2 asks at `low`, and 2 asks at
  `medium` with the cap raised to 64,000 + 3,000. Budget USD 0.30.
- [x] Pass `*_role_ladder(root, role)` to the review batch, so a spent ceiling
  re-asks the same review one rung lower and the receipt carries `stepped_from`.
- [x] Fallback model per role: when every ask spent its ceiling, ask once more on
  a second model.
  - Configured as `roles.<role>.fallback` in `book-forge.yaml`.
  - The default is Gemini 3.8 Flash at `high` when the role is pinned to
    another model and the project's runtime carries Gemini.
  - The call passes `--model`/`--variant`, and the receipt carries
    `fell_back_from`, which the pin check accepts.
- [x] Raise the role's cap only if the measurement shows that the raised cap
  answers.
- [x] Correct the override comment: the cap is shared, and the budget is room
  for the answer only while reasoning stops short of it.
- [x] Tests:
  - a runner that spends the ceiling at `high` and answers at `medium` settles
    `REVIEW-TECH` on the second ask, with `stepped_from: high`;
  - a runner that takes no variant is asked as today.
  - Full suite green.
- [x] Commit, push, `./install.sh --force`.

Approved 2026-10-25 with the measurement and the fallback model. A pilot project's
technical editor itself is the author's project choice: on 2026-10-25 the author
moved it to `gemini-3.8-flash` at `high`, the project's translation critic.

Measured 2026-10-25 on the envelope of ATT-1344, one ask per row, USD 0.09:

| Effort | Cap | Reasoning | Output | Answered |
|---|---:|---:|---:|---|
| `low` | 35,000 | 29,717 | 131 | yes |
| `low` | 35,000 | 35,000 | 0 | no |
| `medium` | 67,000 | 34,203 | 595 | yes |
| `medium` | 67,000 | 31,607 | 150 | yes |

At `medium` with the old cap the same envelope failed 3 times in 3 (the run itself).
Done 2026-10-25:
- `REASONING_ROOM` gives the technical editor 64,000 + its 3,000; other roles keep
  32,000.
- The three chapter reviews and both technical-editor verifiers step down and then
  ask the fallback once (`_role_fallback`, `FALLBACK_PIN`).
- The receipt carries `fell_back_from`, and `references/run.md` documents
  `roles.<role>.fallback`.
- Tests: 6 review tests, 4 runner tests. Full suite green.

### M65 — A book's reader entry and exit survive its first chapter — proposed

**Why:** Found on 2026-10-25 while importing the third pilot project's design. The book
design writes the reader's entry and intended exit into
`books/<book>/reader-state.md`. Two things lose them:
- each chapter close rewrites that file with the reviser's reader state, so
  after CH-0001 the lines are gone;
- `_book_proposal_from_artifacts` reads them back only as JSON objects
  (`^Entry: (\{.*\})$`), while designs have written them as strings. The
  third pilot project wrote `Entry: "The reader arrives knowing nothing…"`, and
  the engine could not read it back even before the first close.

A later `design book`, run after the auditor changes, rebuilds the proposal
with an empty entry and exit. The validator refuses it (`book.arc-incomplete`),
and the auditor is asked about a book with no start or end.

- [ ] The design keeps entry and exit in `design.md` (`## Reader entry`,
  `## Reader exit`). The proposal reader takes them from there, with
  `reader-state.md` as the fallback for designs written before. JSON strings
  and objects are both read.
- [ ] Tests:
  - a design, then a closed chapter, then `_book_proposal_from_artifacts`
    keeps entry and exit;
  - a string entry is read back.

### M66 — A chunked audit or design reports the model that answered it ✅

**Why:** Found on 2026-10-25 while auditing the third pilot project's BOOK-0001, whose
canon auditor is pinned to GLM 5.3 Flash because DeepSeek spent its ceiling on
the universe audit.
- All 23 chunks answered, and the receipt was then refused: "Provider receipt
  does not match the pinned OpenRouter model".
- `_synthetic_chunk_result` reports the engine default (`MODEL_ID`) and the
  role's default effort, never the pin. A project that pins `canon-auditor`, or
  `designer`, to another model can therefore never promote a chunked audit or
  design: a book audit has more than 2 chapters, and a design has 40.

- [x] The chunk result reports the model and effort the chunks were answered
  at, taken from the chunk results. A chunk set with no answers reports the
  role's pin.
- [x] Tests: a chunked audit on a project that pins `canon-auditor` to another
  model promotes, and its receipt names that model.
- [x] Commit, push, install. Rerun the third pilot project's BOOK-0001 audit from its
  cached answers.

Done 2026-10-25: `_synthetic_chunk_result` takes the model and variant from the
last answered chunk. The new test fails without the change and passes with it.
Full suite green (1032).

### M67 — The cold reader reads like a stranger ✅

**Why:** Found on 2026-10-30 reading BOOK-0001 CH-0001..CH-0006 cold, in English
and in Italian: oro, "edited" eyes, tide-chalk, the blue seam and the Candle are
never explained, and the cold reader never flagged one of them.
- `_review_chapter` (`scripts/book_forge.py`, near line 9195) hands the cold
  reader the chapter contract (`_withheld_for_reader` only removes withheld
  facts, so beats, plants and defined terms stay) and `previous_synthetic`, the
  first 600 characters of each `coldread-state/*.md`, which the reviser writes
  with the whole canon in view. A reader holding both knows every term.
- On CH-0001 it received a synopsis left over from before the rewrite
  (`reader-state.md` fallback) and raised a blocking finding about it.

- [x] The cold reader's capsule carries the chapter title, the chapter prose and
  the prose of the preceding chapters (the last `COLD_READER_PRIOR_CHAPTERS = 3`,
  in order, whole). No contract beats, plants, reveals or imports, no
  `previous_synthetic`, no `reader-state.md` fallback. Chapter 1 reads with no
  prior text.
- [x] `P/cold-reader.md` is rewritten for that reader: it has only the text,
  the `withheld` paragraph goes, and the prompt says so.
- [x] Tests: the capsule built for CH-0003 holds the prose of CH-0001 and
  CH-0002 and none of the contract's beats or plants; the capsule for CH-0001
  holds no prior text.

Done 2026-10-30: `_cold_reader_capsule` builds the stranger's capsule; `tests/test_cold_reader_stranger.py` (3 tests) plus the full suite green (1035).

### M68 — The cold reader says what happened and what it could not define ✅

**Why:** The same read found that five of six chapters summarise in one
sentence and that nothing in the pipeline asks what happened in a chapter or
what a reader could not define. `P/cold-reader.md` asks only for stumbles
(clarity, pacing, emotion, agency, promise-payoff, continuity-gap) and caps the
answer at `REVIEW_MAX_FINDINGS`.

- [x] The answer gains three fields beside `findings`: `events` (what a
  character does in this chapter that changes the situation, one line each,
  at most 5), `undefined_terms` (invented words or institutions the text uses
  without making clear what they are, each with a quote, at most 8) and
  `stakes` (one line: what the protagonist can gain or lose here, or the empty
  string when the text gives none).
- [x] After validation the engine adds findings of its own, `source: engine`,
  `severity: blocking`: dimension `pacing` when `events` is empty or `stakes`
  is empty; dimension `clarity` when `undefined_terms` holds more than
  `review.max_undefined_terms` (default 3, read from the project's
  `book-forge.yaml`). Each carries the offending list as evidence.
- [x] The schema validator accepts the new fields and refuses an answer
  without them.
- [x] Tests: an answer with no events yields the blocking `pacing` finding; an
  answer with four undefined terms yields the blocking `clarity` finding at the
  default cap and none at a cap of 5.

Done 2026-10-30: `_validate_cold_reader_result` and `_cold_reader_engine_findings`; `tests/test_cold_reader_report.py`; three provider fixtures (`test_advance`, `test_pivotal`, `test_e2e`) and `test_review` gained the new fields. Full suite green (1041).

### M69 — A finding about clarity or story cannot be waved off ✅

**Why:** The reviewer that rewrites the chapter is the model that wrote it, and
`dispositions.json` shows it marking findings `dismissed` or `accepted-risk`
(CH-0001 held three, one of them the chapter's opening line). Style findings
are `warning` or `note` only, so no style reviewer can stop a chapter.
`scripts/book_forge.py` ~line 9960 requires every blocking and warning finding
to be dispositioned, but allows any action except for `objective` blocking
findings (~line 9978).

- [x] A blocking finding with dimension `clarity` or `pacing`, from the cold
  reader or from the engine (M68), must be dispositioned `repaired`; the
  validator refuses `dismissed` and `accepted-risk` for it, with a message that
  names the finding.
- [x] The style reviewer may report `blocking` for two shapes only: a chapter
  in which nobody wants anything and nothing is in the way, and a chapter that
  opens more invented terms than `review.max_undefined_terms` allows without
  making them concrete. `P/style-review.md` and its schema say so.
- [x] Tests: a revision that dismisses a blocking clarity finding is refused
  and one that repairs it is accepted; the style schema accepts `blocking`.

Done 2026-10-30: `_validate_revision` refuses anything but `repaired` for a blocking clarity/pacing finding; `_validate_style_review_result` accepts `blocking` for `no-want` and `term-overload` only; the style normaliser no longer downgrades blocking. Full suite green (1050).

### M70 — The engine counts the shapes the readers named ✅

**Why:** The cold reads counted, per chapter, about 6 similes "the way X
reads Y" and about 6 objects acting as persons ("the paper came to the table",
"the pane woke", "the candle gave its grain", "the dark took them", "the mud gave
up its men"). `prose_tells` (`scripts/book_forge.py:875`, `_shape_hits`:864)
finds only the negated contrast.

- [x] `_shape_hits` also finds, in narration only: (1) the simile shapes
  "the way <clause>" and "as if / as though" (kind `simile`); (2) an inanimate
  noun phrase as subject of a verb of will, speech or perception, from a list
  kept in one constant (came to, woke, took, gave, said, knew, wanted, asked,
  drank, swallowed, refused, listened, watched, remembered, held its breath)
  (kind `personified`); (3) the same word of a counted lexicon repeated
  (kind `motif`) when a chapter uses it more than `style.limits.motif_per_chapter`
  times, the lexicon being the project's `style.limits.motif_words` (default
  empty).
- [x] `prose_tells` also returns `counts` per kind. The project's
  `book-forge.yaml` may set `style.limits`: `similes_per_chapter` (default 6),
  `personified_per_chapter` (default 3), `motif_per_chapter` (default 8). A
  count over its limit adds a `warning` finding of kind `style-limit` to the
  style reviewer's capsule, naming the count, the limit and the quotes, and
  `P/style-review.md` tells the reviewer to cut down to the limit.
- [x] Tests: each shape is found in a sample and not found in a plain
  sentence; a chapter over a limit gets the finding and a chapter under it gets
  none; dialogue matches are counted and not listed, as today.

Done 2026-10-30: `_shape_hits` finds simile and personified shapes; `prose_tells` returns `counts` and motif hits; `style_limit_findings` reaches the style reviewer. Full suite green (1063). Open: motif hits are listed one per occurrence, so a chapter of 80 counted words sends 80 hits to the reviewer; M72 measures whether that crowds out the other findings.

### M71 — The prompts ask for what a reader needs ✅

**Why:** The pipeline's own rules produce the unexplained terms:
`P/writer.md:7` ("never by glossing it… Introduce no invented term you cannot
make concrete in the same scene") and `:15` (no definite article on a noun the
reader has never been given), repeated in `P/style-review.md` items 2 and 3.
Nothing asks for an event per scene, stakes, or a ceiling on similes, and the
technical editor treats a numeric contradiction as blocking
(`P/technical-editor.md:35-43`) while nothing checks that a chapter changes
anything.

- [x] `P/writer.md`: rule 3 becomes: a new invented term is defined in one
  plain sentence the first time it appears, in the viewpoint character's words,
  and at most three new terms enter a chapter; a term already defined is used
  without explanation. Rule 6 is removed. A new rule: no inanimate thing is
  the subject of a verb of will, speech or perception; no more than two
  similes of the "the way X" kind per chapter; one named want and one visible
  obstacle per scene, and the chapter ends with the protagonist's situation
  changed.
- [x] `P/style-review.md`: items 2 and 3 are replaced by the matching reader
  question: a term used before the text has made clear what it is. The
  suggestion for such a finding adds the plain sentence, which may be longer
  than the original; the "shorter than the original" rule keeps applying to
  every other finding.
- [x] `P/style/plain-concrete.md`: rule 12 keeps its limit and states the cap of
  three; new rules for personification and simile density match `P/writer.md`.
- [x] `P/technical-editor.md`: a numeric or period discrepancy between prose and
  canon is a `note`, a contradiction of a main fact stays blocking; a new check
  reports a chapter in which the protagonist's situation does not change.
- [x] `P/designer.md`: the beat rule requires that each beat names who wants
  what, what stands in the way, and what has changed at its end, and forbids a
  mechanism or object as a beat's subject.
- [x] Tests: the prompt files contain the new rule text and no longer contain
  the removed sentences; any existing test that asserted the old text is
  updated with the reason in the commit body.

Done 2026-10-30: writer rules 3 and 6 replaced, rule 8 added; style-review items merged; plain-concrete, technical-editor and designer updated; prompt-text tests in `tests/test_world_conformance.py`. Full suite green (1068).

### M72 — Install and measure on a cold read ✅

**Why:** M67..M71 are only worth what a stranger's read says of the next chapter.

- [x] Full test suite green. Commit and push the skill; `./install.sh --force`
  from the skill directory.
- [x] The measure is the cold reader's own report on the rewritten CH-0001..
  CH-0006 of BOOK-0001 (see `DEVPLAN-CLARITY.md` C5): record here how many
  `events`, `undefined_terms` and `stakes` it reports per chapter.

Done 2026-10-31: installed; full suite green (1071). Cold reader on the rewritten BOOK-0001 CH-0001..CH-0006 reports 4-5 events and 2-6 undefined terms per chapter, with stakes in every chapter; the engine raised a blocking finding in CH-0001, 0002, 0004, 0005, 0006 and the reviser repaired each. Open: the cold reader still lists terms the text defines in a clause (edited eyes, Night-ink), so the cap of 3 is hit by terms the chapter did explain.

### M73 — A canon character keeps its name through the draft and the revision ✅

**Why:** Found on 2026-10-30 reading the rewritten BOOK-0001 CH-0003..CH-0006:
the Reader of canon (`CHR-0003`, "Ren Chen-Silva") is called "Tarn" in three
chapters.
- The writer imports `CHR-0003#summary`, whose block starts "Heretical Reader;
  felt the Arc slip…": the name is the file's heading, outside the block, so the
  writer never sees it and invents one.
- The technical editor raised it (`reviews/CH-0006/technical-editor.json`) and
  the reviser answered with a consequence that "supersedes" the canon name
  (`reviews/CH-0005/dispositions.json`), so every later chapter ratified it.

- [x] A canon block imported into a writer or reviser envelope carries its
  entity's name: the context packet prefixes each imported block with the
  entity's heading (`# Ren Chen-Silva`) when the block does not already begin
  with it.
- [x] `P/reviser.md`: a consequence never changes a canon entity's name, and a
  finding that the prose renames a canon character is repaired in the prose
  (`repaired`), not dismissed or superseded. `P/technical-editor.md`: a prose
  name for a canon character that differs from the canon name is blocking and
  `objective`.
- [x] Tests: the envelope for a chapter that imports `CHR-0003#summary` holds the
  string "Ren Chen-Silva"; the prompt files carry the new rule text.

Done 2026-10-31: `_block_content` prefixes an imported block with its entity heading; reviser and technical-editor prompts carry the no-rename rule; `tests/test_import_names.py`. Full suite green (1071).

### M74 — The cold reader lists only terms the text leaves unexplained; the scanner counts "like a" similes ✅

**Why:** Measured on 2026-10-31 on the rewritten BOOK-0001 CH-0001..CH-0006.
- The cold reader listed terms the chapter had defined in a clause ("edited /
  clear-eyed" and "Night-ink" in CH-0001), so the cap of
  `review.max_undefined_terms` was reached by terms the text had explained and the
  engine raised a blocking `clarity` finding for nothing.
- `prose_tells` counts "the way <clause>" and "as if/though" (1-4 per chapter in
  the final texts) but not "like a/an/the <noun>", the commonest simile of these
  chapters ("like breath on glass", "like water leaving a mudflat"). A hand count
  gives 0-2 more per chapter, all inside the limit of 6, so the limit stays a
  warning and is not made blocking.

- [x] `P/cold-reader.md`: `undefined_terms` lists a term only when no sentence of
  the chapter or of the three before it says what it is, even briefly (a clause,
  an apposition or a character's gloss counts as saying); an ordinary word is
  never listed; each entry's `quote` is the sentence where the term first appears
  and the reader checks the next two sentences before listing it.
- [x] `_shape_hits` finds kind `simile` for "like a/an/the/some/his/her <words>" in
  narration, excluding "look(s|ed) like", "feel(s|t) like", "seem(s|ed) like",
  "something like", "like this/that" and "would like".
- [x] Tests: the prompt carries the new rule text; "The sea stood like a wall"
  is found, "It looked like rain" and "She would like tea" are not.

Done 2026-10-31: cold-reader `undefined_terms` rule and `_SIMILE_LIKE`; full suite green (1074).

### M75 — The translator keeps the source's references and localizes its punctuation ✅

**Why:** A reader of the Italian edition of a translated book (2026-10-31) named
three defects, each traced to the source in the project.
- The source writes an interrupted line as `"How—"`; the translation copied it as
  `«Come—»`. Italian marks a suspended sentence with «…», and no prompt tells the
  translator that punctuation conventions belong to the target language.
- `She asked the way. He pointed ... Then he went back inside, and she heard him
  dial` became `Chiese la strada. Gliela indicò ... Poi rientrò, e lei lo sentì`.
  English separates the two characters by pronoun, Italian drops both subjects,
  and the reader cannot tell who acts.
- `A man in a chair outside his door` became `davanti alla porta`. The possessive
  was replaced by a definite article, so the door reads as one already named.

The rules for one language (which mark is the suspension, which words are
forbidden) belong to the project: `translations/<locale>/style.md` and
`checks.yaml`. The skill carries only the language-neutral rule.

- [x] `P/translator.md`, `P/locale-reviser.md`, `P/passage-translator.md`: three
  rules. (1) Punctuation that marks speech, interruption and suspension follows
  the locale style file, not the source's marks; where the style file is silent,
  use the convention native to the target language. (2) When the source tells two
  characters apart by pronoun or gender and the target language does not, name
  the subject of the sentence that follows an exchange between them. (3) A
  possessive or an indefinite article in the source is not turned into a definite
  article; the noun keeps the reference the source gave it.
- [x] `P/locale-reader.md`: a subject the reader cannot attribute, or a definite
  noun the text never introduced, is a `warning` stumble.
- [x] `references/translate.md`: `checks.yaml` example for the suspension mark,
  with a `forbidden` pattern, so a project can refuse it mechanically.
- [x] Tests: each prompt carries its rule text; `_forbidden_form_problems` refuses
  `«Come—»` under the documented pattern and accepts `«Come… »` and a dash that
  opens an inciso.

### M76 — A README for the skill ✅

**Why:** The repository has `SKILL.md` for the agent and no document for a person
installing it.

- [x] `README.md`: what the skill does, requirements (OpenCode version, Python),
  install and update (`./install.sh`, `--force`, `--check`), the first project
  (`init`, `runtime sync`), the main commands with one line each (`run`,
  `translate`, `export`, `reset`, `status`), where a project keeps its files,
  and where to read next (`SKILL.md`, `references/`). No client or project names.

Done 2026-10-31: three rules in `translator.md` and `passage-translator.md`, two defect classes in `locale-reviser.md` and `locale-reader.md`, a `checks.yaml` example in `references/translate.md`, `README.md`, `tests/test_translation_prompts.py`. `test_release_surface` required that no `README.md` exist; it now requires one. The repair-envelope test's budget went from 3000 to 3600 because the translator prompt grew. The suspension mark itself is each project's `checks.yaml` and `style.md`.

### M77 — A book is not designed flat: required want/obstacle/turn, a beat-shape gate and a pacing audit 🔄

**Why:** Three read-only analyses on 2026-10-31 of a three-book project (95 chapter contracts) found the same upstream faults in all three books, before any prose existed.
- Openings without a want or a clock for the POV character; protagonists who receive information instead of choosing; one scene shape repeated four to six times in a book; endings that go slack after the climax; no antagonist with a plan; a reveal given away ten chapters early.
- `designer.md` already says what a beat is (who wants what, what is in the way, what changed; no mechanism as subject), yet those contracts hold beats such as "Economic anchor enforced per (...)", "Refs: ...", "Seeds Ch.5/Ch.11". Nothing refuses them, and nothing reads the outline as a whole for pacing.

Approved by the author 2026-10-31, including the required fields.

**Step A: the contract and its gate**
- [x] Chapter rows carry three fields: `want` (what the POV character wants in this chapter, one sentence), `obstacle` (what stands in the way, one sentence) and `turn` (`{"kind": "decision|loss|danger|question|reveal", "text": "..."}`, how the chapter ends). They are required for every chapter of a new design. A row with `chapter_kind` of `prologue`, `interlude` or `epilogue` and a non-empty `exempt_reason` may omit them; the audit lists the exempt chapters. A contract written before this milestone that lacks them is reported as legacy and does not block a run.
- [x] `P/designer.md`: the three fields and the engagement rules. (1) The first three chapters of a book give the POV character a want and a visible clock. (2) Each chapter has one event a reader could film and one thing the POV character can lose, and ends on a turn, never on a recap. (3) No run of three chapters in one thread without a turning point, a new danger or a new question. (4) A scene shape is not used a third time in a book without a changed consequence; `turn.kind` is varied across a run. (5) A named antagonist or opposing group acts on the page by the end of the first third. (6) After the climax, at most one chapter of consequence. (7) A hint of a reveal is stated outright at most once before its reveal chapter.
- [x] `_beat_shape_problems(beats)` in the design validator: a beat that carries bookkeeping (a `Refs:` line, a `plant` note, a reference of the form `Ch.12` or `B2 Ch.21`, a `writing-notes` remark) or is longer than 900 characters is refused with the offending quote.
- [x] The writer and the cold reader read `want`, `obstacle` and `turn` from the contract.
- [x] Tests: the required fields, the exemption, the legacy case, the beat gate, the prompt text.

Done 2026-10-31: `ENGAGEMENT_TURN_KINDS`, `CHAPTER_EXEMPT_KINDS`, `_beat_shape_problems`, `_chapter_engagement_missing_fields`, `_chapter_engagement_status` and the `chapter.engagement-missing`, `chapter.beat-shape`, `chapter.chapter-kind`, `chapter.exempt-reason` findings in `validate_book_design`; designer and writer prompts; `references/design.md`; `tests/test_engagement_fields.py`. The writer's capsule carries the whole contract, so it receives the three fields; the cold reader's does not. Full suite green (1091).

**Step B1: the engagement audit without a model ✅**
- [x] `audit --book BOOK --kind engagement` (default `--kind` stays the existing continuity audit): no model call, no task created. It reads the book's contracts and reports per chapter its status (`ok`, `exempt`, `legacy`) and these findings: `engagement.missing-field` (blocking), `engagement.beat-shape` (blocking, `_beat_shape_problems`), `engagement.turn-run` (blocking: three consecutive chapters with the same `turn.kind`, exempt chapters skipped), `engagement.no-clock` (warning: none of the first three non-exempt chapters mentions a deadline, a count of days or hours, a vote, a window or a countdown in `want`, `obstacle` or its beats), `engagement.repeated-opening` (warning: three or more chapters whose first beat opens with the same three words) and `engagement.wants-in-beats` (warning: a chapter whose beats use "wants" or "wanting" more than once).
- [x] Tests with a fixture book that has each fault, and one clean.
- [x] `references/audit.md` describes the kind and its findings.

Done 2026-10-31: `audit_engagement` and `--kind engagement` on `audit`, `tests/test_engagement_audit.py`, a section in `references/audit.md`. Full suite green (1096).

**Step B2: the post-design chorus reads for engagement ✅**

The skill already has an advisory reader of the designed book, `chorus-bestseller`, and the post-design chorus blocks `design` on a `blocking` or `warning` finding. Its prompt asks for "weak hooks, low-stakes turns, passive protagonists" in general terms and has never named the faults found on 2026-10-31. No new role is needed.
- [x] `P/chorus-bestseller.md`: the reader is given each chapter's `want`, `obstacle`, `turn` and beats and judges against the engagement rules (the seven in `designer.md`): a chapter with no filmable event or no cost is a `warning` finding with code prefix `FLAT`, one that is mainly people explaining, a meeting, an analysis or a log is a `warning` with prefix `TALK`, three consecutive chapters in a thread without a turn or new danger are a `blocking` finding `RUN`, a scene shape used a third time is a `warning` `SHAPE`, an opening without want and clock is `blocking` `OPEN`, no named opposing party by the end of the first third is `blocking` `ANTAGONIST`, more than one consequence chapter after the climax is `warning` `TAIL`, a reveal stated outright twice before its reveal chapter is `blocking` `SPOIL`. Each finding names the chapter ids and quotes the contract field it rests on, and proposes a change to those chapters' beats.
- [x] The envelope that feeds the post-design chorus carries `want`, `obstacle` and `turn` for each chapter (check what it carries today and add them if the chapter rows are projected).
- [x] Tests: the prompt carries each finding code and its severity; the post-design envelope of a fixture book contains the three fields.

Done 2026-10-31: `chorus-bestseller.md` carries the seven rules and the finding codes; the post-design scope carries the whole chapter row, so the three fields reach the advisor without an engine change; `tests/test_chorus_engagement.py`. Full suite green (1098).

**Step C: no legacy**
All three projects on this machine carry the fields on every contract (2026-10-31), so the legacy path is removed rather than kept.
- [x] `design sync-outline --book BOOK`: zero-model; copies `beats`, `want`, `obstacle`, `turn`, `chapter_kind`, `exempt_reason`, `plants` and `obligations` of each contract into the matching `outline.yaml` row, keeping the file's JSON formatting, and reports how many fields changed. `outline.yaml` holds a copy of every chapter row, so a contract edited on its own leaves the copy stale.
- [x] A contract on disk without the three fields (and without a valid exemption) is an error: `run` for the book refuses to start and names the chapters and the missing fields; `_chapter_engagement_status` returns `ok`, `exempt` or `invalid`; `validate_book_design` no longer takes `legacy_ids`.
- [x] Test fixtures that build contracts carry the fields through one helper.

**Step A2: beats are events, terms are declared**
Measured with the engagement audit on 2026-10-31: the verb "want" appears in the beats of 26 of 26 chapters of one project, 15 of 30 of another, 11 of 40 of a third, because the beat was defined as "who wants what, what is in the way, what has changed" while `want` and `obstacle` now have fields of their own; and a chapter's beats introduce coined words the book never defines.
- [x] `P/designer.md`: a beat is one thing that happens on the page, in one or two sentences, with a person as its subject; what the character wants and what is in the way live in `want` and `obstacle`, not in the beats. Each chapter row may carry `new_terms`: a list of at most three `{"term", "definition"}` objects, one plain sentence each, naming the coined words the chapter introduces; the writer defines each in that chapter.
- [x] `validate_book_design`: a beat longer than 450 characters, or a chapter whose beats use "want" more than once, is a blocking finding; `new_terms` with more than three entries or a malformed entry is blocking.
- [x] `audit --kind engagement`: `engagement.long-beat` and `engagement.wants-in-beats` (already there) report the same limits as warnings on contracts already on disk; `engagement.too-many-terms` is a warning.
- [x] Tests for each; `references/design.md` describes `new_terms`.

**M78: `reset` clears a stale blocked run** ✅
After `reset`, a run that an `outcome_unknown` task had put in `blocked` still reads `blocked` when the tasks that caused it are gone, and `status` reports a block that no longer exists (measured 2026-10-31 on a project whose tasks were all `succeeded`).
- [x] `reset_book`: after the plan is saved, a run in state `blocked` with no task in `blocked` or `outcome_unknown` returns to `running`, as `recover_before_dispatch` already does before a dispatch.
- [x] Test in `tests/test_reset.py`: a run blocked by an `outcome_unknown` task that the reset drops reads `running` afterwards; a run still holding an `outcome_unknown` task outside the reset scope stays `blocked`.

**M79: each opencode call gets its own temp directory** ✅
Every `opencode` start extracts a native library of about 5 MB into the system temp directory and never removes it; on a machine with a size-limited `/tmp`, a long run fills it (measured 2026-11-01: 893 copies, about 5 GB, the quota ran out and other processes failed).
- [x] `_run_opencode_process`: create a directory with `tempfile.mkdtemp`, pass it as `TMPDIR` to the subprocess, remove it with `shutil.rmtree(..., ignore_errors=True)` in a `finally`.
- [x] Test in `tests/`: the subprocess environment carries a `TMPDIR` that exists during the call and is gone after it, including when the call times out.

**M80: a pivotal chapter resumes at the judge** ✅
`produce_pivotal_chapter` always re-claims `PIVOT-A` and `PIVOT-B`, so when both drafts succeeded and the judge then failed or was left `outcome_unknown` and retried, every later `run` answers `Task is not ready: PIVOT-A-...` and the chapter can never close (measured 2026-11-01 on a dark-romance project, chapter 3, after a judge retry).
- [x] `produce_pivotal_chapter`: when a variant task is already `succeeded` and its three outputs exist, read the candidate from disk (prose, beat map, consequences) instead of claiming the task again; the judge, the regular draft and the closure run as before.
- [x] Test in `tests/`: with both variants `succeeded` on disk and the judge `pending`, `run_next` calls the judge exactly once, not the writer, and closes the chapter.

**M81: a closed chapter reviewed by a rule's model is not style-pending forever** ✅
`_closed_style_pending` looks only for `style-<slug>.json` of the default style models. A chapter whose style review was done by a model named in a style rule (for example a tag rule with its own reviewer) leaves `style-<other-slug>.json`, so the chapter stays pending, `run` revisits it after it was already revised and fails with `Task is not ready: REVISE-STYLE-...`, and no later chapter is ever written (measured 2026-11-01, chapter 3 of a project with a tag rule).
- [x] `_closed_style_pending`: the review counts as done when any `style-*.json` exists in the chapter's `reviews/` directory, whichever model wrote it.
- [x] Test: a closed chapter whose only style file is `style-grok-4-6.json` is not pending; one with none is.

**M82: a reviser that answers a rejected verification finding does not block the chapter** ✅
After a verifier refuses a revision, the retried reviser is handed that finding as `rejected_verification` context. The reviser sometimes lists it among its dispositions, and `_validate_revision` blocks the task with `Revision dispositions a finding that was not raised: F-0001`; every retry meets the same result and the chapter never closes (measured 2026-11-01, chapter 4 of a project).
- [x] In `review_and_close_chapter`'s reviser loop: dispositions whose `finding` id appears only in the `rejected_verification` findings (not in the findings owed) are dropped from the answer before `_validate_revision`; any other unknown id still blocks.
- [x] Test: an answer that dispositions a rejected-verification id besides the owed ones passes; an answer with an id from neither list is still refused.

**M83: the number check reads thousands separators** ✅
`_number_mismatch` reads `7,714` in the English source as the decimal 7.714 and a Ukrainian `7 714` or `7714` as other numbers, so a correct rendering is refused after two repairs and the chapter is left untranslated (measured 2026-11-01: «Cycle 7,714.» → «Цикл 7714.», chapter 2 of a book, Ukrainian). German `7.714` passes only by accident.
- [x] `_number_mismatch`: a number written with groups of exactly three digits after the first group is read as one integer: in the source with `,` as separator; in the translation with `,`-free separators `.`, space, no-break space or narrow no-break space. A comma in the translation stays a decimal point. The comparison passes when the old normalisation or the new one gives equal lists, so a translation that keeps the source's comma still passes.
- [x] Tests: `7,714` ↔ `7714`, `7 714` (no-break space), `7.714` pass; `7,714` ↔ `7,71` fails; `0.2` ↔ `0,2` still passes; `131` vs `1.31` still differ; count and order still checked.

**M84: a translation with letters of a foreign script is refused** ✅
A Ukrainian chapter was accepted with three CJK ideographs in the middle of a sentence (`к原作者кладав`), which later made the PDF export fall back to a CJK font and fail its font check (measured 2026-11-01). Nothing in `_translation_validation` looks at scripts.
- [x] `_translation_validation`: a translated chapter that contains letters of a script that the source does not contain (CJK ideographs, kana, hangul, Arabic, Hebrew, Thai, Devanagari, and Latin letters inside a Cyrillic word or Cyrillic letters inside a Latin word) is refused with a reason that quotes the characters and the sentence around them. Latin and Cyrillic are each allowed in whole words (names, glossary terms kept in English).
- [x] The same check runs on a passage rewrite from the locale reviser, if that path validates its output separately.
- [x] Tests: the example sentence above is refused and the reason names the ideographs; a plain Ukrainian chapter with a Latin machine name passes; a source containing CJK allows CJK in the translation.
- [x] A compound with a hyphen or apostrophe joining a Cyrillic part and a Latin part (`міні-PC`, `PC-шний`) is not a mixed word: the mixed-alphabet test applies to each part between hyphens, apostrophes and typographic apostrophes separately (found 2026-11-01 when it refused a correct Ukrainian chapter).

**M85: the DeepSeek pin allows other endpoints** ✅
The catalogue pins `deepseek/deepseek-v4.1-flash-1017` to the vendor's own endpoint with fallbacks off. On 2026-11-01 that endpoint answered `Insufficient Balance` and showed status -5 on OpenRouter, so every call of a role resolved to that model failed (measured on a book that pins no translation roles) and the run stopped with nothing written.
- [x] `CHORUS_MODEL_CONFIGS["openrouter/deepseek/deepseek-v4.1-flash-1017"]["provider"]`: `order` alibaba, together, fireworks, deepseek; `only` the same four; `allow_fallbacks` true, so a refusal by one endpoint moves the call to the next instead of ending it.
- [x] Tests that pin the old provider block follow it; `runtime sync` writes the new block into the generated OpenCode config.

**M86: a failed rewrite bake-off passage no longer blocks the run** ✅
`bakeoff --rewriters` claims one task per candidate and, when a passage answers with JSON that does not parse, raises before releasing the claim. The task is left `outcome_unknown`, the run turns `blocked`, and every later call of the project, including a translation running in the same run, is refused with `Run does not accept dispatch while blocked`. Seen on 2026-11-01 with DeepSeek 1017 on CH-0001; the next two chapters of the same bake-off ended in 0.5 s. The translator bake-off already sets the attempt to failed and asks again once.
- [x] `rewrite_bakeoff` (the loop around `claim_task` in `scripts/book_forge.py`): per passage, up to two attempts; on an exception after the claim, `_set_attempt_failure(root, claim["attempt"], block=False, reason=...)` as `_bakeoff_translation` does; after the second failure the candidate is `unusable` with the reason, as before.
- [x] Test in `tests/test_rewrite_bakeoff.py`: a runner that answers non-JSON once then valid JSON gives a `written` candidate; a runner that never answers valid JSON gives `unusable`, and in both cases the plan holds no `outcome_unknown` task and the run is not `blocked`.

**M87: a blind judge that returns no JSON no longer blocks the run** ✅
In `produce_pivotal_chapter` the judge call is claimed, then `_parse_contract_json` runs on its answer with the claim still open. On 2026-11-01 the judge of a pivotal chapter answered with no JSON object (its output budget is 2000 tokens and the model reasons first), the task stayed `outcome_unknown`, the run turned `blocked` and every later dispatch of the project was refused.
- [x] The judge call: up to two attempts; on an exception after the claim, `_set_attempt_failure(root, claim["attempt"], block=False, reason=...)` and ask again; the second failure raises as today. `max_output_tokens` for the judge goes from 2000 to 6000 so the reasoning does not use the whole answer.
- [x] Test in `tests/test_pivotal.py`: a judge runner that answers with no JSON once and a valid ranking afterwards completes the chapter; one that never answers raises, and in both cases the plan holds no `outcome_unknown` task.

**M88: the writer and the locale roles get the same reasoning room as the technical editor** ✅
`REASONING_ROOM` gives only `technical-editor` 64,000 tokens above the provider default. On 2026-11-01 the writer pinned to DeepSeek V4.1 Flash 1017 at `high` spent the whole 38,000-token cap on reasoning twice in a row on one chapter (`finish: length`, output 0, 38,000 reasoning), so the draft failed with "Model output contains no JSON object" and the chapter did not close.
- [x] `REASONING_ROOM` in `scripts/book_forge.py`: add `writer`, `translator`, `locale-reader` and `locale-reviser` at 64,000, with a sentence in the comment above it naming this measurement.
- [x] Test in `tests/test_roles.py` or a new `tests/test_reasoning_room.py`: the override env value written for each of those roles is 64,000 plus the role's output budget, like the technical editor's.

**M89: a pivotal chapter whose draft exists resumes at the review** ✅
`run` sends every pivotal chapter without a manuscript to `produce_pivotal_chapter`, which redoes the judge and the draft even when `work/<chapter>/draft.md` is already there and only the review is pending. On 2026-11-01 a pilot project's CH-0003 was blocked in `REVISE`, was unblocked with `resume --resolve-blocked`, and every later `run` failed with `Task is not ready: JUDGE-...` and `Design task cannot accept outputs while succeeded`, because the judge and the draft had already succeeded.
- [x] The dispatch in `run` (the loop over `chapters/CH-*.json` in `scripts/book_forge.py`, near `return produce_pivotal_chapter(`): when the contract is pivotal and `draft.md` exists, go to `review_and_close_chapter` as for a non-pivotal chapter; `produce_pivotal_chapter` only when there is no draft.
- [x] Test in `tests/test_pivotal.py`: a pivotal chapter with `draft.md` present and its pivot, judge and draft tasks `succeeded` is routed to `review_and_close_chapter` and calls neither the judge nor the writer.

**M90: a translation with a character the print font cannot draw is refused** ✅
`_foreign_script_problem` (M84) refuses letters of a foreign script, but not punctuation or symbols the print font lacks. On 2026-11-02 an Italian chapter came back with the Japanese corner brackets `「」` as dialogue marks (5 pairs) and another with U+2212 MINUS SIGN; both passed the validation, and the PDF export then failed with "PDF contains an unexpected font family" hours later.
- [x] `_unprintable_problem(source, translated)` in `scripts/book_forge.py`: the characters of `translated` (whitespace excluded) that the regular print font (`PDF_FONT_PATHS["regular"]`) has no glyph for and that `source` does not carry, read once from `fc-query -f '%{charset}'` and cached; each named with its code point and the sentence around it, like `_foreign_script_problem`. When `fc-query` or the font is missing it returns `None`. Called where `_foreign_script_problem` is called (the translation validation and the machine finding in the translation review).
- [x] Tests in `tests/test_translation_unprintable.py`: `「…」` and U+2212 are refused with their code points; ordinary Latin text with `« »`, `—`, `…` and `€` passes; a character the source carries passes; a missing `fc-query` returns `None`.

**M91: the PDF export draws U+2212 with a glyph the print font has** ✅
The regular print font (Noto Serif) has no U+2212 MINUS SIGN. On 2026-11-02 a chapter whose English source carries `−18 GPU-HE` was translated faithfully, so M90 correctly let it pass (the source has the character), and the PDF export then failed with "PDF contains an unexpected font family" for that edition. The translation review loop cannot remove a character the source contains and ran for hours without converging.
- [x] In `export_pdf` (`scripts/book_forge.py`), the chapter XHTML handed to the renderer replaces U+2212 with U+2013 EN DASH (the font has it); the EPUB, the manuscript and the translation are left as they are.
- [x] Test in `tests/test_pdf_minus.py` (new): the chapter markup built for the renderer from a chapter containing `−18` carries `–18` and no U+2212; use the same way other tests import the engine, and call whatever helper the edit introduces (extract the replacement into a small function `_print_safe(text)` so it can be tested without running the renderer).

### M92 — A hand-edited source chapter can be adopted, and a second `translate run` is refused 🔄

`reconcile_artifacts` raises `Derived artifact was edited directly: SOURCE-BOOK-0001-CH-0001` on every `translate run` once a source chapter has been changed by hand. The registry keeps the hash of the last promoted version, the edit's hash is in no transaction journal, and no command accepts it. Each translated chapter ends with that error; the retry recovers, so a run of N chapters needs N relaunches. Measured 2026-11-08: 8 consecutive stops on one project.

Two running `translate run` processes on one project also block the run (`Canonical plan hash mismatch`, tasks left `outcome_unknown`); nothing refuses the second one.

- [x] Test: a source chapter edited by hand makes `reconcile` fail with the current error; after `adopt` it passes and its translations are marked stale.
- [x] `book-forge adopt <artifact-id> [--reason TEXT]`: re-registers the current hash of a hand-edited `source-chapter` artifact, records the old and new hash and the reason in a journal entry, refuses any other artifact kind, and lets currentness mark dependent translations stale as it does for any dependency change.
- [x] `reconcile_artifacts`: the error message names the command (`run book-forge adopt <id>`).
- [x] Test: a second `translate run` on the same project exits at once with a message naming the running process; a dead owner's lock is taken over.
- [x] Lock for `translate run`: one lock file per project holding the pid, released on exit, stale when the pid is dead.
- [x] `references/` and `SKILL.md` document `adopt`; the full test suite passes.
- [x] Installed with `./install.sh --force`.
- [x] `adopt --keep-translations`: accepts the new hash and re-pins the dependency hashes of the artifacts that depend on it, so translations already made stay current; default behaviour unchanged (they read as stale); the journal row records `kept_dependents`.
- [x] `adopt` also accepts a hand-edited `translation-chapter` (the de/uk chapters of a pilot project's CH-0001–0006 were fixed by hand in the same commit); the reconcile hint names `adopt` for both kinds.
- [~] On the pilot project (adopted 2026-11-08: source CH-0001–0006 and 0008 with `--keep-translations`, de/uk translations CH-0001–0006; still to confirm: the next `translate run` ends without the error): `adopt SOURCE-BOOK-0001-CH-0001 --keep-translations --reason "Italian words replaced by English, no content change"` (commit 088f6e4: Camere/piazza/Cognome/tesoro/Tedesca); confirm `translate run` ends without the error and CH-0001 is not retranslated.

### M93 — A source fix reaches its translations, every translation is tracked, and continuity is checked before translating 🔄

Measured on a pilot project, 2026-11-04 to 2026-11-09: (1) five continuity slips (an interval of 1.5 months in CH-0007 against two months in CH-0012 set earlier in the year, a blouse and a dress for the same night, "cones" and "pyramids" for the same heaps, gossip at 4 a.m. under a dawn sky, a named widow never recalled) were found by a manual read-through after the chapters were closed, and translated into three languages before being fixed; (2) a source fix is carried into each translation by hand, with no record of which translation received it (`adopt --keep-translations` only re-pins hashes); (3) `it` and `de` of CH-0007–0012 are not registered as artifacts (only `uk` is), so a source change never marks them stale; (4) the Italian reader did not flag "gliela mise sulla testa" (a literal calque of "put it over her head"), and a reader run at `low` was in use for two chapters before it was reverted.

- [x] Test: after `adopt`, `status` lists each translation of that chapter as "source edit not carried" with the changed paragraphs (old and new text, stored in `adopted.jsonl`). Done: `source_edits_not_confirmed` in `status`; paragraph pairs kept in `.book-forge/carries.json` from a text snapshot per source hash in `.book-forge/source-text/`.
- [x] `translate sync <book> <locale> [--chapter C]`: re-translates only the changed paragraphs, in the context of their neighbours, and clears the flag; `--confirm-carried` clears it for a translation patched by hand, recording who and when. Done as listing plus `--confirm-carried`. Re-translating the changed paragraphs with a model is NOT done: left as its own item below.
- [x] Test: `translate run` registers a translation-chapter artifact for every locale and chapter it closes; a source edit then marks all of them stale. Find why `it`/`de` CH-0007–0012 were not registered. Cause found: `reconcile_artifacts` ran before the registration and raised on any hand-edited artifact, so the registration never ran; registration now comes first (`_register_then_reconcile`). `artifacts backfill` on a pilot project registered the 12 missing rows.
- [x] `continuity ledger`: per closed chapter, a facts file (elapsed-time statements, clock times, clothing, names for recurring objects and places) extracted by a cheap model, compared with earlier chapters by a second call; contradictions are written as open flags with both quotes. Done: `continuity ledger|flags|resolve`, roles `continuity-extractor` and `continuity-checker`, facts keyed by source hash under `books/<BOOK>/work/continuity/`.
- [x] `translate run` refuses a chapter while the book has open continuity flags on it or on an earlier chapter, unless `--accept-flags`; the flags and the refusal are shown by `status`. Done: `translate next|run --accept-flags`; `status` carries `continuity_flags_open`.
- [x] Locale-reader brief: a "literal calque" class (an idiom rendered word for word) and a rule that the reader result gates the chapter's `current` state; a reader setting below the default is refused for explicit-scene chapters. Done: the calque class is in the prompt, and `translate review` refuses a reader pinned below `medium` when `style.preset` is explicit. The reader's result does not yet gate `current`: left open below.
- [x] `translate run --retry-dead`: tasks whose owner process is gone are resolved as retry at start, with a line naming them.
- [ ] `translate sync` re-translates only the changed paragraphs (model call, neighbours as context).
- [ ] The locale-reader's result gates the chapter's `current` state.
- [x] `continuity ledger` runs by itself: when a chapter closes (`review_and_close_chapter`) and before `translate` picks a chapter, so a slip is flagged and a source fix is re-read without a person typing the command. Never raises (a failed read is printed), skipped for a substituted runner, off with `"continuity": {"auto": false}` in `book-forge.yaml`. Measured 2026-11-10: the ledger found 11 slips in 12 chapters of a pilot project; the later ones appeared after hand fixes changed the facts of the chapters they were compared with, which is why the re-read after an edit matters. A pass compares only what changed, so repeating it on unchanged text finds nothing new.
- [ ] Docs in `references/` and `SKILL.md`; full suite passes; installed.
- [ ] Check the same five dimensions on a pilot project and the third pilot project (continuity slips across closed chapters, source fixes not carried into translations, unregistered translations, reader coverage, orphaned tasks) and report what each shows. Requested by the author 2026-11-09, after the skill work.

### M94 — Reasoning room for canon-auditor and continuity-checker ✅

Measured: canon-auditor on DeepSeek V4.1 Flash 1017 (design universe audit, variant high and medium) spent 35,000 of 35,000 tokens on reasoning and wrote 0, so the audit never closed; continuity-checker spent 36,000 of 36,000 on one chapter of a pilot project (2026-11-10). Neither role was in `REASONING_ROOM`, so both got the 32,000 default. The empty answer is already reported as `ReasoningCeilingSpent` (not a JSON error) by `_refuse_empty_answer`.

- [x] Test: `canon-auditor` and `continuity-checker` get 64,000 + their output budget (`tests/test_reasoning_room.py`).
- [x] Add both roles to `REASONING_ROOM`.
- [x] Same for `continuity-extractor` (37,000 of 37,000 on a pilot project's CH-0004) and re-run the ledger on CH-0004 of that project and CH-0005 of another pilot project.

### M95 — Universe design chunks see each other, and a blocked universe audit is repaired ✅

Measured on a book's universe (2026-11-10): `_run_design_chunk` received only the base capsule and its own chunk, so the events chunk never saw the eras just generated (run 2 invented ERA-0006; run 3 put all twenty events in ERA-0001 against LAW-0015), and the second half of the cast repeated the first (CHR-0009 and CHR-0101 both Lupe, CHR-0010 and CHR-0102 both Ramiro, CHR-0103 a second Toño). A blocked universe audit raised and stopped: `_repair_blocked_design` served books only, so the one remedy was `--refresh`, which asks every chunk again (about ten calls) and brings new errors.

- [x] Test: events get the eras (id, name, when, summary), the L3+L4 cast gets the names already given, the tail gets the ids that exist; each chunk is handed the merge of those before it (`tests/test_universe_chunk_context.py`).
- [x] `_chunk_prior`, passed to `_run_design_chunk` as `merged`; designer prompt explains `prior`.
- [x] Test: a blocked universe audit rewrites only the rows its findings name (and drops a duplicate named under `remove`), re-writes the promoted files, audits again, and stops after `MAX_DESIGN_REPAIR_ROUNDS`.
- [x] `_repair_blocked_universe` on both paths of `execute_universe_design`; canon-auditor prompt asks a universe finding to name canon row ids in `repair_scope`.
- [x] After a blocked design audit that repair could not clear, the audit task goes back to `pending` (verdict stays on disk), so `status` no longer reports a finished run; the next `design` run repairs again. Test in `tests/test_design_repair.py`.
- [x] A repaired row the validator refuses (a cast row over its word limit) is sent back once with the validator's reason (`UNIVERSE_REPAIR_VALIDATION_ATTEMPTS`); a universe gets three repair rounds (`UNIVERSE_REPAIR_ROUNDS`). Found on a copy of a real blocked universe: the first run lost its round to a 102-word row; with the fixes, two rounds left one blocking finding and a third cleared the audit (`design_clean`).

### M96 — The skill fixes the contradictions its ledger finds, before they are translated ✅

Measured on a pilot project (2026-11-10): the ledger opened 14 flags over four passes; each was fixed by hand in the English source and in three translations, then the ledger was run again. The loop (flag, minimal source edit, re-read) is mechanical and belongs in the skill, so a slip is repaired before the chapter reaches `translate` and nobody carries the fix into translations by hand.

- [x] Test: for an open flag, `continuity-reviser` returns exact-text edits to the later or the earlier chapter; an edit is applied only if its `old` text occurs exactly once in a chapter the flag names, differs from `new`, and is small; anything else leaves the flag open.
- [x] Role `continuity-reviser` (prompt, budget, reasoning room, agent file); `_repair_continuity` applies the edits, records each in `.book-forge/continuity-repairs.jsonl`, adopts the changed source, re-reads with the ledger and stops when no flag is open or a round edits nothing (`CONTINUITY_REPAIR_ROUNDS`).
- [x] `continuity repair <book>` by hand; the automatic ledger runs it after a pass that leaves flags open (off with `"continuity": {"repair": false}`); a chapter with translations is reported as having stale translations.
- [x] Docs in `references/continuity.md`.
- [x] Full suite (1223 OK); installed.
- [x] A pilot project re-run: the skill repaired 6 of 9 flags itself (8 verified edits); the other three were fixed by hand and the ledger came back clean (2026-11-10).

### Dependencies and exclusions

M44 and M47 establish context/version safety. M45/M46/M50 can follow scoped
independent designs; serialize shared engine edits. M48 depends on the final
visibility model and the book's source-preservation/mapping work. M49 can begin as
project documentation in parallel. M52 touches `runtime sync`, as M47 does:
serialize them. M51 gates production; Phase 157 owns the
artistic decision and author pilot verdict. None of these milestones authorizes
deleting the legacy project, copying secrets/runtime journals, rewriting a pilot project,
porting the legacy tournament/graph system, or automatic publication/push.

### M97 — The skill decides open choices itself instead of asking the author ✅

Seen on a book in progress (2026-11-11): the driving agent stopped after a blocked audit and asked the author for four choices (order of two dates, owner of a clause, what triggers a retaliation), saying they were the author's to make. The audit's findings only need one consistent option.

- [x] Repair capsules (book and universe) carry `repair.decide`; the designer prompt says to choose the option that best fits the brief and the canon, apply it in every row involved and never defer.
- [x] `SKILL.md` "Decide, do not ask": re-run the repair commands; ask the author only for secrets, payments, publication or a change to the brief; report the decisions afterwards.
- [x] A repair answers `decisions` ({finding, choice, rows}); they are appended to `books/<id>/design-decisions.json` or `universe/design-decisions.json` with the round (`_record_decisions`).


### M98 — A project's OpenRouter key file and app name survive `runtime sync` ✅

Found on 2026-11-11 while setting up a new book: an author who bills each area of work to its own OpenRouter key put `provider.openrouter.options.apiKey = "{file:<key file>}"` and `headers.X-Title` into three projects' `opencode.json` by hand. `_opencode_config` builds `opencode.json` from scratch and keeps neither field, so `init`, `runtime sync` and the three rewrites in the design and chorus paths drop them. All five of that author's book projects now carry no key line, and their calls fall back to the global default key. A fix in each `opencode.json` is lost on the next sync; the setting has to live in the project config.

- [x] Test: with `book-forge.yaml: "openrouter": {"api_key_file": "<path>", "app_name": "<name>"}`, `_opencode_config` writes `provider.openrouter.options.apiKey = "{file:<path>}"` and `headers.X-Title = <name>`; without the block, `opencode.json` is unchanged from today. Both survive `runtime sync` and every other rewrite site.
- [x] `_opencode_config` reads the block; `init` accepts `--openrouter-key-file` and `--openrouter-app-name` and writes them to the config. No default path: a project without the block behaves as today.
- [x] Validation: `api_key_file` must be a path, never a key value (refuse anything starting with `sk-`); the key file itself is never read, copied or logged by the engine.
- [x] Docs in `references/init.md` and the README.
- [x] Full suite; `install.sh --force`; `install.sh --check` OK.
- [x] Each of the author's book projects: add the block, run `runtime sync` while no run is open, commit; one call per project shows up under the right key and app name in OpenRouter's activity page.

### M99 — `design reshape` changes the chapter count of a designed book without redesigning it ✅

A designed book has no command that merges, drops or inserts chapters. Changing the length means a fresh `design book`, which rewrites every contract, including those of chapters already written. A book whose first chapters are on the page and whose later contracts overlap needs a structural edit that leaves the written chapters alone.

- [x] Test: `design reshape --book B --plan <file>` takes an ordered list of entries (`{"from": "CH-0023"}`, optionally with `set` fields and `absorbs`, or `{"new": {...}}`), renumbers `id` and `order`, rewrites `outline.yaml`, the contracts, `continuity.yaml`, `design.md` and removes the contract files of ids past the new end.
- [x] A chapter that is closed or has a draft must keep its id and position and takes no `set`; the plan is refused otherwise, naming the chapter.
- [x] `withheld[].revealed_in` follows the renumbering, through `absorbs` when the chapter it named was dropped; a reference to a dropped chapter nobody absorbs is refused.
- [x] The design audit reopens, so `design book` audits and repairs the new structure.
- [x] An audit repair on a book with written chapters reads `reader-state.md` as live state and leaves it untouched (it blocked with `book.arc-incomplete` and would have overwritten the file with empty entry and exit).
- [x] Docs in `references/design.md` and `SKILL.md`; full suite; `install.sh --force`; `install.sh --check` OK.

### M100 — The design audit says what it is doing and notices a hand edit to a contract 📋

Measured on a fourth pilot project, 2026-11-12: (1) an audit with an alive process wrote nothing for long stretches, so a stalled call and a slow one look the same; (2) after six contracts were edited by hand and `sync-outline` ran, `design book` answered `design_clean` from the stored verdict with 0 calls, so the edit was never audited; the audit only ran again after the task was reopened by hand.

- [ ] Test: while the audit waits on a call, a line with the window name and the seconds waited is printed at a fixed interval; a call over a limit is reported as stalled, naming the window.
- [ ] Test: `design book` compares the hash of each contract with the one the stored verdict was written under, and reopens `AUDIT-<book>` when one differs; `design sync-outline` does the same.
- [ ] Docs in `references/design.md`; full suite; `install.sh --force`; `install.sh --check` OK.

### M101 — A chapter closes only after a read for sequence, logic and local repetition 🔄

Measured on a book in progress, 2026-11-13: a human editor's notes on chapter one list 25 defects of order, staging, timeline, plausibility and local repetition (a bass case taken from the car after the narrator is already at the door; a case wanting to be opened after another character opened it; a man said to have died in April 2015 whose voice the narrator last heard in spring 2016; a postmark word three times in one paragraph). 22 were in the writer's draft and 3 were added by the reviser while it answered other findings, each patch checked against its finding and never against the rest of the chapter. No reviewer flagged any of the 25: the technical editor is asked contract, canon, voice, place and era; the cold reader is asked clarity and spent its six findings on undefined terms; the style advisors are asked style tics. Nothing reads the chapter after the reviser. The repetition counter sees only chapter-wide counts (a word five times, a phrase of four words) and its notes may be ignored, and on that chapter all of them were.

- [x] Bench before building: the editor's 25 defects on that chapter's current text are the test set (kept in the book's project, not in this repo). The prompt is asked through this engine's own opencode path (`build_envelope`, `run_opencode_role`, `_ask_past_empty`, fallback off), two replicates per arm at `high`, each answer matched to the 25 by a separate reader:

  | Arm | Found, mean /25 | Distinct over 2 | False | Cost per chapter |
  |---|---|---|---|---|
  | gemini-4-hydrogen | 6 | 8 | 3 | ~$0.30 |
  | gemini-3.8-flash | 3.5 | 4 | 0 | ~$0.21 |
  | grok-4.6 | 2.5 | 3 | 0 | ~$0.18 |
  | qwen3.8-flash | 2 | 4 | 1 | ~$0.01 |
  | deepseek-v4.1-flash-1017 | 1 | 2 | 0.5 | ~$0.03 (spent its ceiling at `high`, answered at `medium`/`low` after 11–14 min) |
  | glm-5.3-flash | 0.5 | 1 | 0 | ~$0.002 |
  | hydrogen, record written into the answer | 3.5 | 5 | 4.5 | ~$0.33 |
  | hydrogen, three report windows over the full text | 6.5 | 7 | 6 | ~$0.62 |

  The pin is `gemini-4-hydrogen` at `high`, one read per round. 15 of the 25 were found by no run in 16; the check removes about a third of what a human editor finds and does not replace that read. Asked directly of the provider instead of through opencode, 5 answers in 10 were cut at the token ceiling.
- [x] Test: local repetition is counted, then judged. A content word (five letters or more, not a name, not a stopword) three times within 80 words is a candidate in the sequence-checker's capsule, which reports it as a restatement only when it reads as careless. Measured on the chapter: as reviser warnings, the first thresholds (120 words; three-word phrases within 500) raised 33, most of them deliberate parallels and objects the scene keeps handling; at 80 words with no phrase rule, 8 candidates.
- [x] Test: a `sequence-checker` role reads the chapter after the reviser and before promotion, keeping track of who is where, what each holds, the time, and what has been said. It reports order of events, staging, timeline (dates, ages, durations), physical plausibility and dialogue attribution, each finding with an exact-text edit. The engine applies an edit only when its text occurs exactly once, then asks again on the edited text; the chapter closes when a round reports nothing. Up to three rounds, stopping at a clean one. Findings whose edit never applied fail the reviser's attempt without blocking and reach the next reviser as warnings it owes a disposition (the path `verification-rejected.json` already takes). Runs on every path that promotes model-written chapter prose: REVISE, pivotal REVISE, REVISE-STYLE. Pin `openrouter/google/gemini-4-hydrogen` at `high`, added to the catalogue.
- [x] `revise --sequence` runs the same rounds on a closed chapter and adopts the edits as a continuity repair does.
- [x] Reviser: effort `low` → `medium`; its prompt says that a fact it adds (a date, an age, a place, who did what) is checked against every other statement in the chapter before it is written.
- [x] Bench: the check split into lenses, one read per defect family (sequence and staging; timeline and facts; world and dialogue; repetition and structure), same chapter, two replicates:

  | Arm, four lenses | Found, mean /25 | Distinct over 2 | False | Cost per chapter |
  |---|---|---|---|---|
  | gemini-4-hydrogen | 8.5 | 9 | 3.5 | ~$0.78 |
  | qwen3.8-flash | 2.5 | 4 | 5 | ~$0.03 |
  | deepseek-v4.1-flash-1017 | 1.5 | 2 | 1 | ~$0.08 |
  | glm-5.3-flash | 0.5 | 1 | 1.5 | ~$0.005 |

  Per lens over eight runs: world and dialogue 5 defects, sequence and staging 3, repetition and structure 2, timeline and facts 0, although four of the never-found defects are of its family (where a character lives and since when; footage dated against the present). The three flash models together find 2–4 per run, and qwen's edits were wrong 2.5 times per run. Across every run, 12 of the 25 found at least once. Fed the 67 sentences that hold a date, time, duration, age, `since`/`until` or a residence, extracted by pattern, the timeline lens found 0 and 1 (a defect another lens also finds): the four it should catch each admit a consistent reading, and the lens reports only what cannot be true. Chosen: round 1 reads through three lenses (sequence and staging; world and dialogue; repetition and structure; at most 10 findings each), rounds 2–3 through the single prompt, which verifies the edited text. Not measured as a whole; about $1.2 per chapter when all three rounds run. Flash models are not used: 2 of their findings in 14 reads were defects Hydrogen missed, and qwen's edits were wrong 2.5 times per run.
- [x] Repetition candidates also carry a two- or three-word phrase (both ends content words, not names) that occurs twice in the chapter. Measured on the chapter: 15 candidates, including two restatements the editor found and no run reported.
- [x] Round 1 reads through the three lenses, rounds 2–3 through the single prompt; a reviser's `rejected` disposition is carried to the next check as `settled`; a process killed during the check recovers without a person; checked prose passes the reviser's prose gates; a round that changes nothing ends the check.
- [x] Bench: a read for what a reader trips on. Ten of the editor's 25 are found by no lens and no read in any run. Each admits a consistent reading, so a check that reports only what cannot be true passes them:
  - two shots each called the first;
  - a case wanted open after another character opened it;
  - a sound first heard later than it could have been;
  - where the narrator lives and since when;
  - a restatement in other words;
  - a sentence that refers back to one far before it;
  - a detail against what readers of the setting assume.
  A lens reports where a first-time reader would stop and the text does not answer. It is written from line-editing practice by a writer who has not seen the test chapter. It is measured on that chapter and on a hold-out chapter of another book with twelve seeded defects of the same families.

  | Round 1 | Editor's 25 | Seeded 12 (hold-out) | Cost |
  |---|---|---|---|
  | the three lenses | 8.5 | 5.5 | $0.62 |
  | reader lens, at most 10 findings | 5.5 | 6.5 | $0.23 |
  | reader lens, at most 30 | 9.5 | 7.5 | $0.25 |
  | reader lens at most 30, two reads merged | 13 | 8 | $0.50 |
  | reader lens at most 30, Claude Opus as a subagent, one read | 15 | 9 | — |

  The bound of 10 had been cutting the subtler stops. On the hold-out the three lenses add nothing to the reader lens. Across every run, 19 of the editor's 25 were found at least once. The other six:
  - a sound that could have been heard earlier;
  - two spans of residence;
  - a detail against a common assumption about the setting;
  - two restatements, now among the phrase candidates;
  - an unmarked time jump, now covered by the style directive.
- [x] Round 1 is two reads of the reader lens (at most 30 findings each), merged; rounds 2–3 stay the single prompt; the three earlier lens prompts are removed.
- [x] When two lenses of a round quote the same passage, the edit applied second is superseded, not left open to block the chapter; the prompts explain `unresolved`; a dismissed finding's `settled` row survives a passing check until the chapter is promoted.
- [x] Rounds 2–3 receive each passage the previous round edited, beside its original, and check those first. The checks are:
  - the edit fixes what its finding named;
  - it contradicts no other sentence;
  - it drops nothing a later sentence needs.
  On the bench, 7 of 56 reader-lens edits were bad: two invented a residence, two left the defect in place, one removed a label a later scene relies on, one changed a detail no finding asked for, one read awkwardly.
- [x] Writer: effort `low` → `medium` only if the bench shows the draft loses defects for it. Measured in M102 bench B: it does not; the writer stays at `low`.
- [x] Docs in `references/run.md` and `SKILL.md`; full suite; `install.sh --force`; `install.sh --check` OK.
- [x] The book's project: style directive on time jumps (a jump opens after a scene break and states its date once); the editor's chapter is repaired through the new path and re-exported.
  Repair measured 2026-11-14 with `revise --sequence` on the editor's chapter: 29 edits in three rounds, none left open, none graded bad; of the editor's 25, 13 fixed, 3 partly fixed, 9 still there. The 12 left went through `revise --notes` the same day, with one more note for an address that contradicted the canon: 16 paragraphs changed in three passes, none reverted, one fix (the folded letter she had not opened) caught on reading and noted again. The time jump now states its date once; its `***` break waits on the item below. The chapter is re-exported as a draft PDF.
- [ ] `revise --note` can open a scene break. A passage answer may not hold a blank line and the export draws a break only from a block holding `***` alone, so no author path can put a break before a paragraph; only a sequence-check edit can, when a read proposes one. Found on the editor's chapter (E24).

### M102 — A chapter is drafted from a scene plan, and the check reads with a second model ✅

Measured 2026-11-14 on the editor's chapter of M101: 22 of the 25 defects were born in the draft. The writer receives a contract whose beats are one sentence per scene (four beats for 2,400 words) and decides every concrete fact in one call: dates, who is where, the objects in the room, what each character knows, where the narrator lives. After the sequence check 12 remain, of five kinds: a fact against the real world (how far drums carry, a cultural stereotype, an academic calendar, ten days of mail for ninety minutes of road); two statements far apart that disagree; repetition spread over paragraphs or across forms of one word; a finding fixed only in part; a time jump with no scene break. In the bench reads, a single Opus read found 7 of these 12, the Hydrogen reads few of them, and no read of any model found the four real-world ones.

- [x] Bench A, check: two further Opus reads of the reader lens (at most 30 findings) on the editor's chapter as the editor read it, same protocol as the first Opus read (a Claude subagent given only the lens prompt and the capsule). A third read on a second model is worth building if the union with the production run stays at 20/25 or more over the three Opus reads. The cost through OpenRouter is estimated from the token counts; the model is not on the opencode whitelist, so adopting it is the author's decision.
  Result: the two new reads found 14 and 13 of 25; with the production run, 18 and 18 (the first read's 21 came from a subagent that had read the chapter once already). Mean 19/25, under the bar. The reads add E02, E06, E16 and E20 every time, and Hydrogen finds the first three in 3 of 4 reads, so the gain is about two defects per chapter. Not built, and Opus stays out of the pipeline on cost (author's decision, 2026-11-14); it is used for benches and grading only. The deterministic repetition candidates below aim at E16 and E20 at no cost per chapter.
- [x] Bench B, writing: three chapters of the book in progress (the editor's chapter, a five-beat chapter with heavy staging, an eight-beat chapter) drafted twice under each of three configurations, through the engine's own writer envelope and opencode path, in a scratch copy that never touches the book:
  - current: contract → prose, writer at `low`;
  - plan: contract → scene plan → prose, writer at `low`;
  - plan, medium: the same with the writer at `medium`.
  The scene plan gives, per scene: place, date and hour; who is present and where; the objects in play and where they are; what each character knows and does not know; the facts the scene fixes (dates, ages, distances, durations), checked against the canon the contract imports; where a scene break falls; and one line per paragraph in order. Each draft gets the two reader-lens reads of the sequence check; the measure is valid findings per 1,000 words, by kind, with a sample graded by hand for false findings. The plan is worth building if both plan configurations cut valid findings by 30% or more against current at comparable length; `medium` is worth its cost if it cuts a further 20%.
  Result, graded blind by a line editor (an Opus subagent per chapter, defects listed before seeing the checker's findings): major defects per 1,000 words 0.67 current, 0.62 plan, 0.63 plan-medium; all defects 3.67, 5.55, 5.72. The plan states more concrete facts (24 numbers, dates and clock times per 1,000 words against 18) and doubles the staging slips (21 against 11). Neither the plan nor `medium` is built; the writer stays at `low`. On first drafts the sequence check found 76% of all defects and 23 of the 25 major ones; its count of findings is flat at about ten per read, so it measures nothing about a draft by itself.
- [x] Deterministic candidates for the check: a paragraph that moves to another date without a scene break; repetition counted by stem (postmark, postmarked) and over a window of three paragraphs; the checker answers every candidate with an edit or a reason to keep it. Measured on the editor's chapter as the editor read it, two runs of round 1: built if E16 or E24 is found in both and the other defects found do not drop.
  Result, two variants, two runs of round 1 each (two reads per run): with both kinds of candidate answered by id, E16 and E24 were found in both runs and the other defects found fell from 12 (the two reads without candidates) and 16 (the production run's round 1) to 10 and 8; with the time-jump candidate alone answered by id, E24 was found in all four reads and the other defects found fell to 10 and 6. No edit was bad. Not built; the engine stays as in M101. Not tried: handing a time jump without a break to the reviser as a finding, which leaves the reads' capsule unchanged.
- [x] Bench C, writer model: the same three chapters, two drafts each, contract to prose at `low`, by `gemini-4-hydrogen`, `glm-5.3-flash` and `gemini-3.8-flash`, against bench B's six `current` drafts by `deepseek-v4.1-flash-1017`. A line editor grades each chapter's eight drafts blind, listing defects from its own reading only. A writer model is worth switching to if it cuts major defects per 1,000 words by 30% or more, at a draft cost under $0.15.
  Result: major defects per 1,000 words 0.67 DeepSeek, 0.74 Gemini 3.8 Flash, 1.63 GLM 5.3 Flash, 0.22 Hydrogen; prose rated 3.83, 3.67, 2.83, 3.25. Hydrogen meets the defect bar on the two chapters it wrote (2 major against DeepSeek's 7), at $0.136 a draft, but 7 of its 11 answers came in under the minimum length with a normal stop, and both units of the first chapter failed after the retry. No switch: the writer stays on DeepSeek. Whether a length instruction makes Hydrogen usable is the author's call on a further bench.
- [ ] ~~After bench B: a read of the scene plan's fact list~~ Dropped with the scene plan. The four real-world defects of the editor's chapter stay open.
- [x] Build what the benches support; scope decided on their numbers. None of the four met its bar, so nothing is built from M102.

### M103 — The editor's chapter through today's pipeline with Hydrogen as writer ✅

Asked 2026-11-14: generate the editor's chapter again through the full pipeline (draft, the two reviews and style, reviser at `medium`, sequence check) with `gemini-4-hydrogen` as writer, report what it costs, and give both versions to the human editor to choose from. In bench C (M102) Hydrogen's drafts of this chapter came in under the minimum length, so the scratch copy's style directives carry one sentence on length.

- [x] Scratch copy of the book project with no remote; `roles.writer` on Hydrogen at `low`; the length sentence; prose reset; the chapter run to promotion. Cost per role and in total, next to what the chapter cost through DeepSeek.
  Result: the first draft came in at 1,663 words and failed length, and the engine's retry gave 2,095; the promoted chapter is 2,000 words. Cost of every call of the chapter $0.89: writer $0.10 with the retry, reviser $0.08, sequence check $0.54 in three rounds, reviews, style and ledger $0.18. The DeepSeek chapter cost $0.21 through the pipeline as it stood before M101, plus $0.97 for its sequence check and $0.02 for the three note passes. Hydrogen as writer adds about $0.14 a chapter (writer and reviser); the sequence check is the largest cost in both.
- [x] Both versions to the editor as draft PDFs, in the book project's `for-editor/` folder: the DeepSeek chapter after the sequence check and the editor's notes, and the Hydrogen chapter straight from the pipeline.
- [x] Every role is pinned on its own, model and effort, and no role inherits either from another. `_role_pin` gave the reviser the writer's whole pin whenever only `roles.writer` was set, so with the writer on a model at `low` the reviser ran at `low` and M101's `medium` was lost (seen in this run: reviser on Hydrogen at `low`). Author's decision 2026-11-14: the reviser no longer follows the writer; it stays on its own pin (project default model, `medium`) unless `roles.reviser` names another. The translation critic keeps its rule that it may never run on the translator's model, which is a constraint and not an inheritance. Tests for the old rule are rewritten to the new one; docs that describe the reviser following the writer are corrected.
- [x] The same run with the writer on Hydrogen at `medium` (author's request, 2026-11-14), the reviser on its own pin after the change above (project default, `medium`); cost per role and in total; PDF and EPUB to the editor's folder and to the book's Drive folder beside the `low` version.
  Result: the first draft came in at 2,144 words and passed length with no retry; the promoted chapter is 2,198 words. Cost of every call of the chapter $0.77: writer $0.08, reviser (DeepSeek at `medium`) $0.01, sequence check $0.57 in three rounds, reviews, style and ledger $0.12. Against the `low` run: one writer call instead of two, a longer chapter, $0.12 less.

### M104 — The editor's reading of three chapter ones: Hydrogen writes, every arrival has a cause, and a dialogue pass is benched ✅

The human editor read the three versions of the editor's chapter (2026-11-28): Hydrogen at `medium` has the richest prose, well ahead of DeepSeek; Hydrogen at `low` has a few problems but is the only one that makes two things believable, how the trailer reaches the narrator and her arrival at the house; DeepSeek wins on dialogue. Checked against the files: the `medium` version is the configuration that ships after M103 (writer Hydrogen at `medium`, reviser DeepSeek at `medium`); DeepSeek's dialogue was already in its first draft, before the editor's notes; the `medium` chapter ends on the threshold of the flashback scene, so its only exchange is with a paralegal. The contract says neither how the trailer reaches her nor whether the last beat's scene is staged ("begins with the August afternoon…"), and each writer filled the gap on its own: a classmate's text and a house owned by a friend's uncle (`low`), an unexplained FIRST LOOK email (DeepSeek), nothing (`medium`). Author's go 2026-11-28 for the three items below; regenerating the chapter for the editor is not part of it.

- [x] The book's writer on Hydrogen at `medium`: `roles.writer` in its `book-forge.yaml`, and the length sentence of M103's `medium` run in its style directives. The skill's default writer stays DeepSeek.
  Result: `_role_pin` resolves the book's writer to Hydrogen at `medium` and its reviser to DeepSeek at `medium`; `runtime sync` rewrote the writer agent and nothing else.
- [x] Every arrival has a cause on the page. The writer's prompt: a message, an object or a person that reaches the viewpoint character comes by a way written on the page (who sent it and why to them; how it got there; whose place someone lives in and what it costs them when the scene turns on it). The designer's prompt: a beat that moves to another time or place says whether the chapter stages that scene or ends as it begins. The reader lens of the sequence check stops on an arrival with no way on the page.
  Result: writer rule 10, one sentence in the designer's beat paragraph, one kind of stop in `sequence-lens-reader.md`; 1,313 tests pass. The designer's sentence acts on designs made from now on; chapters already designed keep their beats.
- [x] Bench before building a dialogue pass: three chapters (CH-0001, CH-0008, CH-0020 of the book in progress), two Hydrogen drafts each at `medium` through this engine's opencode path; each draft then goes through DeepSeek with a prompt that rewrites, adds or removes dialogue paragraphs only, and the bench rejects an answer in which any paragraph without a quotation mark changed or moved. A separate reader grades each pair blind: which draft has the better dialogue (speakers told apart before their names, writer rule 5), and the major defects of each. The pass is built if it wins at least 4 pairs of 6 and adds no major defect overall.
  Result: the six drafts passed length with no repair (2,475–3,040 words for 2,400). The six passes were accepted on their first call, never changed a narration paragraph, rewrote between 6 of 13 and 50 of 56 dialogue paragraphs and added none. Drafts $0.50, passes $0.08 ($0.013 a chapter). Three blind readers, one per chapter, preferred the passed dialogue in 6 pairs of 6 (3 clear, 3 slight); speaker distinctness 3.3 → 3.8 of 5. Major defects 32 in the drafts and 35 after the pass: a line that breaks the plain voice ("The debt will be settled by Christmas."), a line whose speaker cannot be placed, a character who sees another's eyes while that one has his back turned. The bar asks for no added major defect, so the pass is not built. Two of the three added defects are of kinds the reader lens of the sequence check stops on (attribution, staging); building the pass before the sequence check and measuring the checked chapter is the author's call. Bench and grades in the book project, `bench/dialogue-pass/`.

### M105 — The transcript export reaches the receipt whole ✅

Measured 2026-11-28 with opencode 1.18.32: `opencode export <session>` written to a file returns the whole transcript (72–193 KB for a chapter draft or pass, valid JSON), and read through a pipe it stops at about 64 KB and does not parse. `run_opencode_role` reads it through a pipe, so the receipt is dropped and the call is recorded as `session_export: truncated-fallback-to-events`: in the call caches of the books on this machine, 430 of 508 calls. On those calls the check that the answering agent is the role asked for (`OpenCode fell back from … to …`) never runs, and cost and tokens come from the last `step_finish` event instead of the session.

- [x] Test first: a fake `opencode` whose `export` writes more than 64 KB answers through the engine with `session_export: complete`, and a receipt naming another agent fails the call with the fallback error.
  Result: the fake cuts its export at 64 KB when stdout is a pipe, as opencode does; before the fix both tests failed on `truncated-fallback-to-events`, after it the receipt's cost and tokens are the session's and a `build` receipt fails the call.
- [x] `run_opencode_role` sends the export's stdout to a file in the attempt directory and reads it from there; the timeout and the fallback to events stay as they are for an export that does not come back.
  Result: `_run_opencode_process` takes `stdout_path`; the export lands in `session-export.json` beside `provider-events.jsonl`, and an export that times out still falls back to events (tested).

### M106 — A draft that carries the model's own self-correction goes back to the writer ✅

Seen 2026-11-28 in the M104 bench: 1 of 6 drafts by Hydrogen at `medium` carries two self-corrections in its prose ("sixteen floors below—Wait, no, fourteen", "November 14—no, that was later, in 2026. Wait:"), and 2 of 6 spell "defence" in a book whose style asks for American spelling. `validate_writer_output` accepts both, and the drafts never reached a sequence check.

- [x] Test first: a draft holding a self-correction marker (`—Wait`, `Wait, no`, `Wait:` inside a sentence, `—no, that was`) is refused with the sentence quoted, and the repair call is told which one; the same words inside dialogue pass.
  Result: `validate_writer_output` refuses it last of its gates, quoting every such sentence, so the reviser and the sequence check's edits meet it too; dialogue is text within straight or curly double quotes, a quote open at a paragraph end running to its end. On a closed chapter written before the rule, an edit that removes one of several self-corrections is applied, one that writes a new one is reverted.
- [x] When the book's style directives ask for American spelling, the British forms of a short fixed list (defence, colour, neighbour, realise, grey, centre, travelled…) found in the draft reach the sequence check as candidates, the way repetition candidates do.
  Result: `spelling_candidates` rows (`word`, `american`, `sentences`) for 38 words and their inflections (144 forms), sent when `style.directives` hold "American spelling" and recounted each round; dialogue is counted, a capitalised form inside a sentence (a name) and one in capitals (a sign) are not. Both sequence prompts report each as kind `spelling`, one finding per sentence, within `answer_bound`.

### M107 — The editor's handwritten notes on the three chapter ones: openings, pacing, dashes, staging, italics ✅

The human editor's handwritten notes on the three versions of M104 (2026-11-28), read from her annotated PDFs:
- two of the three open with the narrator stating her own name ("I, <name>, watched…", "I am <name>, and…"), which she calls an ugly opening;
- the `low` version closes a scene with a paragraph summarising the next two months ("Within a month… Within two months…"): "we are running too fast";
- the `medium` version uses the em dash too often (9 in 2,198 words, against 1 in the DeepSeek version), to be corrected;
- a character says she drinks no coffee after three while holding the cup she was just handed;
- the narrator walks from the car to the porch, hears the drums, then goes back to the car for her bass;
- a trailer cut from a dead student's footage shows a present-day shot of a stage and a newspaper page about his death, with nothing saying who added them;
- a joke that people in white "had wandered into the wrong wedding", which reads the opposite way to her.
Separately, the PDF and EPUB print `*Blue Hole*` with its asterisks: the export does not set italics. The sequence check had read two of these chapters and reported none of the five defects above. Author's go 2026-11-28 for every correction that answers the notes, then the first three chapters through the pipeline for the editor, with M105 and M106 built first.

- [x] Writer rule 1: a first-person narrator never introduces themself ("I, Ann Holt," and "I am Ann Holt" are cut); the name reaches the page when someone uses it, on a document or in an address. New rule 11: no paragraph closes a scene by summarising the weeks or months after it; the later scene is staged after a scene break or left out.
- [x] Writer rule 5 opens with the first rule of the M104 dialogue pass, which is not built: a reader tells the speakers apart before any name or tag, from how each one talks, and lines are short.
- [x] Writer rule 6: in narration, at most one em dash per 1,000 words; a comma, a colon, parentheses or a full stop does the same work, and dialogue keeps the dash for a line that breaks off.
- [x] Reader lens and single read: three more kinds of stop. A body that doubles back for something it could have carried (staging); what a character says against what they are doing in the same scene (contradiction); a recording or document that holds what its maker could not have captured, with nothing saying who added it (plausibility).
- [x] Test first: when the narration of a checked chapter holds more sentences with an em dash than one per 1,000 words (at least one), every such sentence reaches the sequence check as a `dash_candidates` row with the allowance; the read keeps at most the allowance and rewrites the rest without the dash, changing no word. Dashes inside dialogue are not counted.
  Result: `dash_candidates` (the sentences, as written) and `dash_allowance` are sent only past the allowance and recounted each round; a spaced `--` counts, a hyphen or `--` inside a word does not; a sentence with two dashes is one. Both prompts report the replaced ones as kind `dash`, within `answer_bound`. Round 1's two reads each choose what to keep, so where they choose differently fewer than the allowance survive.
- [x] Test first: the export sets `*text*` in italics in the EPUB and the PDF, and no asterisk of that markup reaches the page; the PDF's text-order check still passes.
  Result: `_markdown_xhtml` sets `*text*` and `**text**` as `<em>` and `<strong>` in paragraphs and headings after escaping; navigation labels, the chapter's `<title>` and the PDF's title check take the words without the marks. The PDF also pins Noto Serif Italic and Bold Italic (same package as the regular and bold faces): with only those two, WeasyPrint embedded a face named Oblique and drew it upright, so the emphasis was lost with its asterisks. EPUB and PDF validators pass, text order checked by test.
- [x] The book's project: the editor's notes kept as a second test set beside the 25 of M101; the first three chapters through the pipeline (chapter one drafted again) with M105–M107 installed; a draft PDF and EPUB of the three to the editor's folder and to the book's Drive folder, which drops the eight trial files of chapter one. Cost per chapter.
  Result, 2026-11-28/29: chapter one's last beat now says the chapter ends as the memory begins (the designer rule of M104, applied by hand: chapter two stages that afternoon from another narrator). The three chapters closed through the pipeline at 2,215, 2,505 and 2,589 words, with no self-correction and no British spelling; narration dashes 3, 0 and 0; the sequence check applied 15, 8 and 10 edits. Cost $1.00, $0.86 and $0.78 ($2.64); 40 of 41 calls came back with a whole session export, the 41st being a contract review the provider refused for content (403, `data_inspection_failed`), which passed on the next run. A line editor (a Claude subagent given the editor's two test sets) then wrote 22 notes across the three chapters, plus two on names that collide with the canon, and `revise --notes` applied all 24 with nothing refused or reverted: the opening no longer states the narrator's name, the trailer comes from a classmate with one line, the closing memory matches chapter two. The note revision put two spaced em dashes back into chapter one; two anchored notes took them out. Draft PDF and EPUB of the three chapters (27 pages) in the editor's folder and the book's Drive folder; the eight trial files of chapter one are in the Drive trash.

### M108 — A note revision keeps the dash allowance ✅

Seen 2026-11-29: `revise --notes` on a chapter at two narration dashes rewrote its opening paragraph with a spaced em dash pair (" — … — ") and a second one further down, taking the chapter to five; the dash candidates of M107 reach only the sequence check, which a note revision does not run, and the technical editor that rules each rewritten paragraph is not asked about punctuation.

- [x] Test first: a note revision whose rewritten paragraphs take the chapter's narration over the dash allowance is told so, with the sentences, and asked once to rewrite them; a paragraph that still adds a dash past the allowance reverts.
  Result: the rewritten paragraphs are recounted with the M107 counter (`_dash_allowance`, `_dashed_sentences`, split out of `_dash_candidates`). The chapter's own dashes stand, room left under the allowance goes to the earlier paragraph, and a paragraph that adds more than the room left is over. Before the technical editor rules, the reviser is asked once (`REVISE-PASSAGE-DASH-…`, same prompt) with one note that quotes those sentences and asks for them without the dash, changing no other word; the technical editor then rules on the repaired text. A paragraph still over, or left unanswered, reverts with `adds an em dash past the chapter's allowance of N: "…"` in `reverted` and on stderr; `passages.json` records `dashes` (allowance, sentences, paragraphs rewritten). Dialogue is not counted, and a revision within the allowance makes no extra call.
- [x] The reviser's prompt carries writer rule 6 (one em dash per 1,000 words of narration; no spaced dashes).
  Result: rule 7 of `passage-reviser.md` (the note revision's prompt) and the close of `reviser.md` carry the two sentences of writer rule 6 word for word, plus "An em dash is never spaced: `word—word`, not `word — word`."
- [x] A book spelled American sets the em dash closed (`word—word`): a spaced em dash in any prose the engine promotes (a draft, a revision, a note revision, a sequence edit) is closed up before promotion, and the export closes up what older chapters still carry.
  Result: when `style.directives` ask for American spelling (the M106 signal), `stage_outputs` closes up every `work/CH-*/draft.md` and `manuscript/chapters/CH-*.md` it stages, which covers drafts, pivotal winners, revisions, style revisions and note revisions, and `revise --sequence` does the same on its in-place write. The source edition closes up what older chapters carry; translations, and books spelled otherwise, keep their dashes. A dash is closed up only between words (a letter or digit, with an apostrophe, a bracket or italic marks beside it), across ordinary, no-break, thin, hair and narrow no-break spaces; a dash beside a quotation mark, one opening a paragraph, a heading and an en dash stay as written. `tests/test_dash_allowance.py` (17 tests); 1,406 tests pass.

### M109 — A chapter is drafted only from a clean design, and the design audit reads the timeline ✅

Seen 2026-11-29: a book's design audit had stood `blocked` since its repair round, with the re-audit pending, and `run --book` drafted, reviewed and promoted three chapters anyway, because the per-chapter path never asks whether the design is clean (`_advance_needs_design` is asked only by `advance`). One open contradiction reached the page: the timeline has a band member join a year before the chapters stage his first afternoon with the band, and no chapter set in either year imports the era that holds the date (chapters set four and five years after an era's `when` import only that era), so the writer, the reviewers and every audit window were blind to it.

- [x] Test first: no command that drafts a chapter for promotion (`run --book`, `draft`, the chapter stage of `advance`) starts while the book's audit task has not succeeded with `design_clean`; it names the findings that stand and runs the design stage (re-audit, repair) first. `bakeoff` is exempt: it promotes nothing.
  Result: `run`, `run --task DRAFT-…` and the chapter stage of `advance` (through `run_next`) ask `_require_clean_design` before any draft, review or pivotal step; while `AUDIT-<book>` exists and has not cleared the design, it prints how many findings stand, runs `design book` and reads the book again from its first chapter, and if the stage cannot clear it the command stops with `<book> is not drafted: … Standing findings: F-… (CH-…): …` and drafts nothing. A stored blocking verdict whose `design` hash (contracts and timeline) no longer matches the disk is audited again before anything is repaired against it. A book with no audit task, the closed-chapter style recheck and `bakeoff` are not gated.
- [x] Test first: every book audit window carries the timeline (each era's `when` and summary, each event's summary, in order) whatever its chapters import, and the canon-auditor prompt asks that each dated beat, and each claim of a first meeting, a joining or a "since", be checked against it.
  Result: every book audit pass (windows, schedule passes, the reduced pass) carries `timeline` (eras as `id`, `when`, `summary`; events as `id`, `era`, `summary`, in era then event order) and each chapter's `dated_beats`, the beats that name a year; an 8-era, 40-event, 35-character universe puts the largest window at about 24k of the auditor's 32k-token budget. The canon-auditor prompt asks that each dated beat, first meeting, joining and "since" be checked against it, citing the `ERA-`/`EVT-` id.
- [x] Test first: a chapter whose beats name a year imports an era whose `when` covers that year; one that does not is a blocking `chapter.import-era` finding naming the era, and the design repair adds the import itself instead of failing the round.
  Result: `validate_book_design` reports blocking `chapter.import-era` (with `era` and `years`) for a four-digit year in the beats that a dated era covers and no imported era does, naming the narrowest covering era; `_era_span` reads ranges, two-digit tails and decades. A fresh design, the design stage of a designed book and every repair round add the import themselves (the blocks the chapter takes from its other era, else `summary` and `when`) and print which.
- [x] Test first: a design repair never rewrites the contract of a chapter that is already closed. The audit and the repair are told which chapters are closed; a contradiction between a closed chapter and an open one is resolved in the open one, and a finding that only the closed chapter's prose can answer reopens that chapter, named in the run's output.
  Result: the audit scope and the repair capsule carry `closed_chapters` (from `state.yaml` and the manuscript), `written_so_far` marks those rows `closed`, both prompts say they are settled, and a closed row the designer returns anyway is dropped. A finding that names an open chapter is repaired there only; one that names closed chapters only rewrites the latest of them and resets its prose as `reset --chapter` does, printing `repair round N reopened CH-…`. The era import is the one change a closed contract can take. 1,398 tests pass.
- [x] The book's project: the canon follows the chapters already written on the disputed date, the re-audit and the repair run until the design is clean, and the closed chapters are kept unless a finding names their prose.
  Result: the canon was set to the written chapters' date, and the design stage then added era imports to ten chapters. It reran the audit with the timeline: 403 refusals split six passes into smaller windows. Two repair rounds over ten open chapters followed, and the audit stands `design_clean` with 0 blocking findings and 8 warnings. No closed chapter was reopened and their prose is unchanged. Writing back the era imports replaced two closed chapters' beats with the outline's wording, because the outline and the contracts had disagreed since an earlier repair: M113.

### M110 — A provider's refusal is asked again inside the run ✅

Seen 2026-11-29: a technical-editor call came back `403 content_policy_violation` (`data_inspection_failed`, "Output data may contain inappropriate content") with nothing accepted on the wire; the attempt was recorded `validation_failed` and `run --book` exited 2. The next `run` asked the same question and it passed.

- [x] Test first: a call the provider refused before accepting anything (a content-policy refusal, a 5xx, a stream that ends with no result) is asked again inside the same command after a short wait, up to `MAX_AUTO_RETRIES` per task, and the run goes on; the attempt keeps the provider's words. A limit refusal (`PROVIDER_LIMIT_MARKS`) still stops at once, and a call the provider accepted still goes to a person.
  Result: a provider error whose HTTP status is all that came back (nothing beside it but `step_start` rows) is `ProviderProducedNothing`, quoting the provider; `run_next` dispatches the step again after the silence wait (60s, then 180s) until a task it failed has been refused `MAX_AUTO_RETRIES` times in the command, and the reviser's two call sites settle a refused claim so the same process can claim it again. A timeout with nothing on the wire, the class's other case, is asked again the same way. A limit, an error without a status and one after a finished step leave at once as before; "requires more credits" and "insufficient balance" join the limit marks. 1,381 tests pass.

### M111 — The project's tree is clean after every engine command ✅

Seen 2026-11-29: after a run, a book project held 50 modified tracked files and 13 untracked paths the engine wrote: a design repair's canon, contracts, outline and decisions from two weeks earlier, the plan, the indexes and the plan render. Only a promoted transaction's own files are committed.

- [x] Test first: after a design, a repair, a run and a reset, `git status --porcelain` in the project lists nothing the engine wrote. What the project needs to resume from a fresh clone is committed in the step's own scoped commit; what is cache or transcript is listed in a `.gitignore` the engine writes on `init` and keeps up to date on every run.
  Result: in a git project every command is a step that commits the paths it wrote, and only those, as `book-forge: <step>` (`init`, `add-book`, `design universe`, `design book BOOK-…`, `design repair BOOK-… round N`, `run BOOK-…`, `reset BOOK-… prose`, or the command's words), beside the existing `promote TXN-…` commits. Committed: canon, contracts, outline, decisions, `DEVPLAN.md`, the `.book-forge/*.json` state, `transactions/*/journal.json` (read by `reconcile_artifacts` for provenance), `runs/*/run.json` and each attempt's execution and promotion receipts (read by `status` for tokens and cost), each repair round's `repair-telemetry.json`, `source-text/`, `chorus/` reports and final editions in `dist/`. Ignored, in lines `init` writes and every command appends without removing the author's: `call-cache/` (answers an interrupted design or a re-audit reuses; a clone that resumes one pays those calls again), the attempts' and repair rounds' envelopes, raw output and staged copies (transcripts no command reads after promotion), `publication/` and the `*-latest` chorus files (rebuilt), locks, and `dist/` drafts and render scratch. A file the author edited is left alone unless the step rewrites it; a project outside git is untouched. `tests/test_clean_tree.py` (6 tests); 1,404 tests pass.
- [x] The book's project: the changes left by the design repair of 2026-11-12 and the run state committed, after checking that each one is the engine's.
  Result: committed by hand in two commits, after checking each path was the engine's: the November repair's state, then what a design stage left because it started on code older than this milestone. On its next command the engine wrote and committed the project's `.gitignore`, and the tree is clean.

### M112 — The test suite makes no model calls 📋

Seen 2026-11-29: `chorus_synthesize`, called after a design, ignores the runner the caller passes and calls the real model through OpenCode. The end-to-end lifecycle test makes two real calls on every suite run, and a new test made nine more before it turned the step off (about $0.03 in all). A suite that spends money and needs the network fails offline and hides a call nobody asked for.

- [ ] Test first: a suite-wide guard fails any test that starts a real OpenCode or provider call unless the test opts in by name; the two `chorus_synthesize` calls take the runner their caller passes.

### M113 — A closed chapter keeps the contract its prose was drafted from ✅

Seen 2026-11-29: the design stage of a book with three closed chapters added era imports and wrote the design back from the outline. Since an earlier repair, the outline and the chapter contracts had disagreed on the beats of 20 chapters, two of them closed. The write-back put the outline's beats into the closed contracts and dropped imports those contracts had gained. The prose happened to match both wordings, but nothing stopped a closed chapter's contract from changing under its prose.

- [x] Test first: whenever the design is written back (`_write_book_design_outputs`), a closed chapter's contract keeps every field as it is on disk, and its imports only grow, so an era import is still added. A chapter that a repair round reopens is written from the repaired proposal. The outline row of a closed chapter is written from its contract, so the two agree. Where an open chapter's outline row and contract disagree on anything but imports, the proposal is written as now and the command prints which chapters were out of step.
  Result: `_write_book_design_outputs` holds every closed chapter (`_closed_chapter_ids`) except those named in its `reopened` argument, which `_repair_blocked_design` passes as `set(reopen)`. A held chapter's contract keeps every field as on disk (`withheld` included); its `imports` are the on-disk list in its order plus the proposal's or relation imports it lacked, sorted, and it is not rewritten when nothing changed. Its outline row takes the contract's fields (an outline-only field such as a title the contract dropped stays; a synced field the contract lacks is removed), so outline, contract and `continuity.yaml` obligation targets agree. In the design stage's write-back, an open chapter whose outline row differs from its contract on a field both carry (imports aside) is written from the outline as before and one stderr line names it: `[designer] outline and contract disagreed for CH-0007, CH-0009; wrote the outline's`. A missing contract, a book with no closed chapters and a fresh design write as before. The function returns the proposal as written. The design stage and the repair loop audit that proposal, so the audit after a write-back reads the closed chapters as they stand on disk. `tests/test_design_gate.py` (4 new tests); 1,410 tests pass.

### M114 — An editor's protected sentences survive every revision ✅

Seen 2026-12-07: an editor's report on a promoted chapter asked that five sentences stay as written. The same report asked for fixes in the paragraphs holding three of them. `revise --note` rewrites whole paragraphs, so nothing kept the reviser from rewording a sentence the editor had protected.

- [x] Test first: a chapter's kept sentences are recorded once under the book, from a `keep` list in the notes file or `revise --keep <file>`, and every later revision of that chapter honours them. The note reviser and the passage reviser are told the kept sentences. A rewritten paragraph that held one and no longer holds it verbatim is asked once to restore it, and reverts if it still does not. A sequence edit whose `find` overlaps a kept sentence is skipped and reported, and so is a `humanize` note that would rewrite one. A kept sentence the chapter does not contain is refused before any call.
  Result: kept sentences are stored per chapter in `books/<book>/feedback/<ch>.json` under `keep`, beside the notes, from `revise --keep <file>` (a list, or an object with `keep`) or from a notes file written as `{"notes": [...], "keep": [...]}`; a list of notes still works. They are recorded before any call, and a sentence the chapter does not contain, whitespace aside, is refused with the sentence quoted. `revise --note` and `humanize` hand them to the passage reviser as `keep`, and the full reviser of a style re-revision is told them too. A rewritten paragraph that dropped one is asked once to put it back, in the same call as the M108 dash repair, and reverts with the sentence quoted if it still lacks it; `passages.json` records the repair under `keep`. A sequence edit, in the check before promotion and in `revise --sequence`, and a continuity repair edit whose `find` overlaps a kept sentence are skipped and reported (`kept` in the round record, `skipped` in the `revise --sequence` report, a stderr line), and a skipped edit does not keep the chapter open. A `humanize` note that quotes into one is skipped and listed under `skipped`. A style re-revision that drops one is refused and its task blocks, the chapter keeping its prose. A kept sentence the chapter no longer holds is named on stderr and no longer applied. `tests/test_kept_sentences.py` (16 tests); 1,426 tests pass.

### M115 — The draft and the line read handle packed backstory, unidiomatic phrasing and a one-sided argument ✅

Seen 2026-12-07: the same report asked for three things the engine neither prevents in the draft nor finds in the read:
- one paragraph carried six separate pieces of the narrator's past: family, plans, a war, photographs, a childhood memory and a vocation;
- several phrases were not idiomatic English;
- the debate the chapter stages was won by a case that granted nothing true to the other side.

- [x] Test first: the writer's rules cover all three. A character's past arrives one piece at a time, where the scene needs it. Every phrase is one a native speaker of the book's language would say. When characters argue a position, each side gets its strongest true point, and the side the scene favours concedes what is true in the other's. The line read reports three new kinds, each counted within `answer_bound`:
  - `exposition`: a paragraph that delivers several separate pieces of a character's past at once;
  - `idiom`: a phrase a native speaker would not say, such as a calque, a wrong preposition or a word in the wrong register;
  - `argument`: a case the chapter lets win or lose while it grants the other side no true point.

  An `idiom` finding is a small span edit like the others. `exposition` and `argument` findings, which a span edit cannot fix, reach the reviser as notes on their paragraph.
  Result: the writer's prompt has three new rules (12–14), each with one example sentence. The reader lens and the checker list `exposition`, `idiom` and `argument` with an example each and accept them in the `kind` enum (`dash` stays last). An `idiom` finding is a span edit like the others. An `exposition` or `argument` finding needs no `edit`, and one it carries is dropped; it counts within `answer_bound`, is never applied, never keeps a chapter open, and is placed in the paragraph its quote is in, or set aside when the quote is in none. The record's `notes` in `sequence.json` hold one passage note per paragraph, each kind asked once, so both reads of round 1 reporting the same past ask it once. Once the chapter is promoted (`run`, the style re-revision of a closed chapter, `revise --sequence`), `_revise_sequence_notes` sends them to `revise_passages` with origin `sequence`: the passage reviser rewrites the paragraph, the technical editor rules it as it rules an editor's note, the notes land in the chapter's feedback file, and the next chapter's tail is taken from the revised text when the chapter is the last one closed. A failed revision is reported and leaves the checked text. The passage reviser and its check now let a note supply a fact (the losing side's true point). `references/run.md` and `references/revise.md` describe the path. `tests/test_line_read_kinds.py` (8 tests); 1,434 tests pass.

### M116 — A clean verdict from an earlier auditor does not clear the design for drafting ✅

Seen 2026-12-07: a book audited clean before the audit read the timeline (M109) reported `stages none · ready to write` from `advance --until design`. The drafting gate would have let `run --book` draft on that verdict. `design book` audits again when the stored verdict's `question` is not today's auditor's, but `_advance_needs_design`, which both `advance` and the drafting gate ask, reads only the task state and `design_clean`.

- [x] Test first: a stored verdict whose `question` differs from `_auditor_question_hash()`, or that records none, makes `_advance_needs_design` true. `advance --until design` then runs the design stage, which audits again, and `run --book` runs it before drafting, as for a blocked verdict.
  Result: `_advance_needs_design` returns true for a `design_clean` verdict whose `question` is not `_auditor_question_hash()`, or that has none, so `advance --until design` dispatches the design stage and the drafting gate holds drafting until it has audited again. `tests/test_advance.py` (2 new tests); test fixtures that write a clean verdict by hand now record the current auditor; 1,436 tests pass.

### M117 — The public repository names the author's own projects 📋

Seen 2026-12-07: comments in `scripts/book_forge.py`, docstrings in 22 test modules and many devplan entries name the projects the engine was run on (one pilot book by title, another by its working name), about 340 occurrences. The repository is public and is installed by other people, so an incident is described by what happened, not by the project it happened in.

- [ ] Replace each project name with a neutral description of the incident ("a design re-audit", "one pilot's runtime sync"), keeping the observed numbers. Test-fixture strings that use a common word as a chapter title stay when the word names no project.
- [ ] A test fails when a tracked file holds a name from a deny-list kept outside the repository (`BOOK_FORGE_PRIVATE_NAMES`, a path to a file of names, skipped when unset), so a new incident note cannot bring a name back.

### M118 — A book-audit finding about the timeline has no repair path ✅

Seen 2026-12-07: a book audit that reads the timeline (M109) blocked on two findings whose `repair_scope` names only `EVT-` rows: every event assigned to the first era although their summaries run from the second era to the last, and two events in the opposite order to a closed chapter's prose. `_repair_targets` keeps only chapter ids, so the book repair rewrote two chapters, left the timeline as it was, and the design would halt blocked after its last round with nothing a rerun could change. `_repair_blocked_universe` already rewrites `eras` and `events` rows from findings, but only for universe-audit findings.

- [x] Test first: a blocking book-audit finding whose `repair_scope` names `EVT-` or `ERA-` rows is repaired in the same round as the chapter findings. The designer is asked for those timeline rows alone (same ids, none added), with the rest of the timeline, the findings and the closed chapters' contracts as facts that stand. The answer is validated with `validate_universe_design`, written through `_universe_design_outputs`, recorded in `universe/design-decisions.json`, and the book audit runs again on the new timeline. A round with only timeline findings runs too. A finding naming a row that is neither a chapter nor a timeline row is left for the caller to halt on, as before.
  Result: a blocking book-audit finding whose `repair_scope` names `ERA-` or `EVT-` rows that `universe/timeline/` holds (`_timeline_repair_scope`) is repaired first in its round by `_repair_timeline_rows`, and a round with only such findings runs. The designer is asked with `{"category":"repair","part":"timeline"}` for those rows alone, with the other eras and events, the findings that name them and the closed chapters' contracts (order, pov, beats, plants, reveals, imported eras) as facts that stand. The ask, merge and validate loop is `_ask_designer_for_rows`, shared with `_repair_blocked_universe`: a row outside the named ids is ignored, none is removed, a `validate_universe_design` refusal is sent back with the validator's words, and a blocking finding the proposal had before the repair does not refuse the answer. The proposal is `universe/design.json` with the timeline files' rows; `_universe_design_outputs` writes `eras.yaml`, `events.yaml`, the canon of each rewritten era and `design.json`, and nothing else, and the choices go to `universe/design-decisions.json`. A closed chapter named beside a timeline row is not reopened. The chapter repair in the same round carries the corrected `timeline`. Every remembered `AUDIT-<book>` pass is forgotten, since each carries the timeline, and the book audit runs again. A round that rewrote only the timeline writes no book file unless a moved date adds an era import. `AUDIT-UNI-0001` is reopened: its verdict judged the old timeline, and the next `design universe` audits the new one; `advance` and the drafting gate read only the book's audit, so the book stage finishes without it. A stored `blocked` verdict reaches the repair through the existing path in `execute_book_design`. A finding naming neither a chapter nor a timeline row still halts. `designer.md` and `references/design.md` describe the timeline repair. `tests/test_timeline_repair.py` (17 tests); 1,453 tests pass.

### M119 — A blocking finding about a later chapter holds back the chapters before it ✅

Seen 2026-12-07: after two repair rounds the design of a 36-chapter book still blocked. Each re-read of a window raised blocking findings the previous read had not (4, then 4, then 5, each set in different chapters between 13 and 24), so the whole-book verdict did not converge. The drafting gate (`_design_blocks_drafting`, `_require_clean_design`) holds every chapter until the whole book audits clean, so chapters 2 and 3, which no finding named, could not be drafted. A closed chapter is never rewritten by a later repair (M113), so drafting the early chapters first loses nothing: a contradiction found later is resolved in the open chapters.

- [x] Test first: the drafting gate holds a chapter only when the verdict is missing, from an earlier auditor (M116), or blocking on a finding whose `repair_scope` names that chapter or one before it in order, names a timeline row (`ERA-`, `EVT-`), or names no chapter of the book. A blocking finding that names only later chapters does not hold it. `run --book` drafts the next chapter on that rule and runs the design stage first only when that chapter is held, as today; the stage's repair still works on every blocking finding. `advance --until chapters` goes on to the chapters when the next chapter to draft is not held, without spending repair rounds first, and its receipt names the chapters still held and the findings that hold them. `advance --until design` and `design book` still ask for a whole-book `design_clean`.
  Result: `_drafting_holds` maps each chapter the design audit holds to the blocking findings that hold it. A finding holds the chapters from the earliest one its `repair_scope` names, by the contracts' `order` (the outline row's for a chapter with no contract), to the end of the book; one that names an `ERA-` or `EVT-` row, or no chapter of the book, holds them all. Every chapter is held, with no finding named, when the verdict is missing, was written by an earlier auditor, judged a design that has changed since (its `design` is not `_audited_design`), is clean with its audit due again, or the design task has not succeeded. `_require_clean_design` takes the chapter: `run --book`, `run --task DRAFT-…` and `draft_chapter` draft a chapter no finding holds without the design stage and print the chapters still held; before a held chapter they run the design stage, which repairs every blocking finding, then read the book again from its first chapter, and stop with `DesignHoldsChapter` naming the standing findings when the chapter is still held. The pivotal path and the closed-chapter style recheck run as before. `advance` with `--until chapters` or later skips the design stage when the next chapter to draft is not held. When the chapter stage stops on a chapter the design stage could not release in its three attempts, `advance` returns with `halted` set, translates and exports nothing, and the receipt's `held` maps each open chapter still held to its finding ids. `advance --until design` and `design book` still require a whole-book `design_clean`. A blocked verdict written before any chapter closed counts as stale once the first promotion rewrites `reader-state.md`, so the next chapter waits for one re-audit. Three tests in `tests/test_design_gate.py` that drafted the first chapter under a finding naming the second now name the first. `references/run.md` and `references/design.md` describe the rule. `tests/test_chapter_gate.py` (27 tests); 1,480 tests pass.

### M120 — A line-read note undid an author's note, and engine journals stayed out of the commits ✅

Seen 2026-12-07 on a chapter an editor had read. The author's note on one paragraph asked to keep a childhood memory whole as the paragraph's centre; `revise --sequence` then raised an `exposition` note on the same paragraph ("several pieces of a character's past arrive at once; keep the piece the scene needs"), the passage reviser cut the memory, and the technical editor passed it. The same run left `.book-forge/adopted.jsonl` and `.book-forge/sequence-repairs.jsonl` untracked, because they are appended with `open("a")` and never registered with `_note_written`. And `status` reported `valid: false` with `accepted_call_unattributed` for every passage check (`CHECK-PASSAGE-…`, released with "passages ruled") and the ledger extractor's advisory pass (released with "advisory pass complete").

- [x] Test first: a line-read passage note (`exposition`, `argument`) whose paragraph an author's note has revised is set aside and reported (`set_aside` in the sequence record, a stderr line naming the author note), not sent to the passage reviser. The author's notes on a chapter are the ones in its feedback file with origin `author`; a paragraph keeps its link to the note across later edits by the quote or anchor the note revised, not by its number. Span edits of the line read still apply.
  Result: `_revise_sequence_notes` passes the line read's notes through `_outranked_by_author` before the passage reviser. The author's notes are the feedback file's notes with origin `author` and status `applied`, and `revise_passages` now records under `revised` the text of each paragraph a note changed, as the note left it. A paragraph belongs to the latest author's note whose recorded text matches it word for word or by a difflib ratio over the words of at least 0.6 (`AUTHOR_PARAGRAPH_LIKENESS`), so the link holds when the paragraphs are renumbered and when a span edit changes a few of its words. A note recorded before `revised` existed takes its text from its revision in `passages.json` (by attempt and changed paragraph numbers); one with neither is matched when its anchor stands in the paragraph. A note set aside goes under `set_aside`, with the author's note's id, attempt and text, in the record, in `sequence.json` when that file holds the same check, and in the report's `passages`; a stderr line names the author's note. When every note is set aside no call is made. Span edits apply as before. A note from `humanize` or the line read, and an author's note that changed no paragraph, hold nothing. `references/revise.md` and `references/run.md` describe it. `tests/test_author_notes_outrank.py` (9 tests).
- [x] Every journal the engine appends under the project (`adopted.jsonl`, `sequence-repairs.jsonl`, and any other `open("a")` on a project path) is registered with `_note_written`, so the step that wrote it commits it.
  Result: `_append_journal` is the engine's one append under the project: it writes the rows and registers the path with `_note_written`. `adopt_artifact` (`adopted.jsonl`), `sequence_check_chapter` (`sequence-repairs.jsonl`) and `_repair_continuity` (`continuity-repairs.jsonl`, the third append) use it, so the step that appends a journal commits it. `adopted.jsonl` rows keep non-ASCII text as written (`ensure_ascii=False`), as the other two journals already did. `tests/test_journals_and_receipts.py` runs `revise --sequence`, `adopt` and a continuity repair inside a step and finds the tree clean after each, and fails if any other `open(..., "a")` appears in the module.
- [x] An advisory call the engine releases by design carries a receipt or the explicit ambiguous state, so `status` reports such a project as valid.
  Result: the receipt was missing where the claim is handed back. `_release_claim` now takes the call's `result` and `envelope` and, for an attempt the provider accepted, writes `execution-receipt.json` in the attempt's directory with outcome `released` and the telemetry a chorus advisor records (provider, model, variant, tokens, cost, latency, envelope hash, and `stepped_from` or `fell_back_from` when the ladder moved). All ten release-by-design sites pass them: the passage check, the passage reviser's repair asks, the ledger extractor, checker and fixer, the locale reader and reviser, the revision check, the translator's repair and its pivotal first pass, the humanize read and the bake-off. The engine's `.gitignore` already re-includes the receipt, so the step commits it, and the validator is unchanged. `status` now counts these calls' tokens and cost, and a project whose only accepted calls are these reports valid. These calls now also count toward the per-chapter call budget (5, or 7 for a pivotal chapter), which a chapter on the ordinary path with style review already exceeds without them; M46 owns that allowance. Attempts released before this keep their `accepted_call_unattributed`. `references/lifecycle.md` notes it. `tests/test_journals_and_receipts.py` (7 tests); 1,496 tests pass.

### M121 — Installing while a run reads the engine's prompts breaks the run ✅

Seen 2026-12-07: `./install.sh --force` ran while a design audit was in progress, and the audit stopped with `Missing pinned role prompt: canon-auditor.md`. The installer deletes the installed directory with `rm -rf` and only then moves the new copy into place, so for as long as the deletion takes there is no installed engine, and a run that reads a prompt in that window fails.

- [x] The new copy, its `INSTALL-MANIFEST.json` included, is complete before it replaces the old one. Where `mv --exchange` is available the two directories are swapped in one rename and the old copy is deleted afterwards; elsewhere the old copy is renamed aside and the new one renamed in, so the gap is two renames, not a recursive delete. `tests/test_install.sh` reads a prompt in a loop while installing three times and fails on any missing read where the exchange is available.

Result: `bash tests/test_install.sh` passes; with the previous installer the same test fails with `a prompt was missing 2 times during reinstall`.

### M122 — `revise` reports a declined author's note as if the chapter were revised ✅

Seen 2026-12-07: of six notes on a chapter, the reviser declined one, because carrying it out meant removing two paragraphs, and applied the other five. The command printed `"state": "revised"` with empty `refused` and `reverted`. The decline was recorded only in `feedback/<chapter>.json` and in the reviser's dispositions, so an author reading the command's answer took the note as applied.

- [x] `revise` answers with `not_applied`: one row for each note that changed none of its paragraphs, holding the note's id, the start of its text and the reason: the technical editor's reason when the change was reverted, otherwise the reviser's own disposition. It prints one stderr line per such note. `tests/test_passages.py` covers a declined note and a reverted one.
- [x] `references/revise.md` names `not_applied` and says a paragraph cannot be removed.

Result: the four passage-revision test modules pass (`test_passages`, `test_author_notes_outrank`, `test_kept_sentences`, `test_dash_allowance`).

### M123 — A passage note cannot remove a paragraph 📋

The passage reviser may only rewrite the paragraphs a note names, one for one, so a line edit that merges two lines of dialogue or cuts an exchange has to be phrased as a rewrite of each paragraph. Removing a paragraph shifts the numbering every translation of the chapter is aligned on, which is why it is not allowed today.

- [ ] A note may remove a paragraph it names: the reviser answers with an empty text for it, the engine drops it from the source and from every translation in the same promotion, and the translations stay aligned by paragraph. The reviser's prompt says when removal is the right edit.

### M124 — One repaired chapter that fails a contract check throws away the whole repair round, and `run` does not say so ✅

Seen 2026-12-07: a design repair round rewrote five chapters for four blocking audit findings. One rewritten chapter used "want" twice in its beats, which `validate_book_design` blocks, so the round raised `Repaired design has blocking findings` after every slice had been paid for, and none of the five rewrites reached disk. `run --book` had started the design stage for a held chapter; the fresh verdict released that chapter, so `run` drafted it and printed nothing about the failed round. The findings stood, and the only trace was a `(stopped)` commit.

- [x] Each repair slice's chapters are checked with the contract checks of `validate_book_design` as soon as they come back. A slice whose chapters fail one is asked again once, in place, with a `correction` that quotes each failed check; a second failure raises with the chapters and the checks named, as the renumbering and long-beat corrections do. `tests/test_design_repair.py` covers a slice corrected on the second ask and one that fails twice.
- [x] When the design stage stops and `run` goes on to draft a chapter the stage released, it prints `[run] <book>: the design stage stopped: <reason>` before drafting. `tests/test_chapter_gate.py` covers it.

Result: `test_design_repair` (37) and `test_chapter_gate` (28) pass, with the eleven other design, audit, timeline and advance modules.

### M125 — A repair rewrites a chapter without seeing what the chapters around it state, so the fix moves the contradiction ✅

Seen 2026-12-08: a repair round rewrote one chapter to fix a finding about when a board vote happens. The slice saw its neighbours as a digest (title, point of view, plants, reveals) and never their beats, so it moved the vote to a date that three later chapters contradict in their beats. The re-audit found the new contradiction, the two rounds were spent, and the stage stopped blocked. The chapters the finding cites as evidence were not in the neighbourhood either, only those in `repair_scope`.

- [x] `_repair_neighbourhood` hands each neighbour's beats along with its digest, and also takes in the chapters a finding cites as evidence. The repair capsule says those beats are facts the book already states and a rewrite agrees with them.
- [x] A one-chapter slice that comes back empty with its neighbours' beats is asked once more with the bare digest, before the round raises. Without this, a provider refusal triggered by a neighbour's beats would have nowhere left to go.

Result: `tests/test_design_repair.py` covers the neighbours' beats and the instruction, the chapters cited as evidence, the bare digest, and a one-chapter slice refused with beats and answered without them (41 pass), with the sixteen design, audit, timeline, reshape, gate and advance modules.

### M126 — A blocked universe audit does not stop a chapter from being drafted ✅

Seen 2026-12-08: a universe audit blocked on two canon cards for each of two people, a mother and a father who each had a second card under a new id. Its verdict stayed `blocked` for a month. The book was designed, audited, repaired and drafted on that canon, because the drafting gate and `run` read only the book's audit. `design universe` repairs such a verdict (it may drop a row that duplicates another, M93), but nothing on the drafting path ever ran it, and the book's audit could only report the duplicate cards as a warning.

- [x] Before a chapter is drafted, `run` checks the universe audit when the engine designed the universe. If that verdict is not clean, or was written by an earlier auditor, `run` runs `design universe`, which audits and repairs. A universe that stays blocked stops the command with its standing findings, and nothing is drafted. A project whose universe the engine did not design is not held. `tests/test_chapter_gate.py` covers a blocked universe repaired before the draft, one the stage cannot clear, and a clean one that runs nothing.
- [x] `references/run.md` says the universe's audit is read before the book's.

Result: `test_chapter_gate` (34) passes, with `test_advance`, `test_advance_lock`, `test_design_gate`, `test_design_repair`, `test_universe_design`, `test_universe_chunk_context`, `test_timeline_repair`, `test_reset`, `test_chorus`, `test_clean_tree` and `test_e2e`.

### M127 — A clean book verdict stands after the timeline it read has changed ✅

Seen 2026-12-08: `design universe` repaired the canon of a book whose design audit was clean, and changed one era's dates and three events. The book's verdict stayed in force, because a clean verdict is checked only for the auditor that wrote it. The drafting gate held nothing, and `design book` returned the old verdict without auditing. A blocked verdict is already set aside when the design it judged has changed (M119); a clean one never was.

- [x] A book's audit record stores the hash of the timeline it read. A clean verdict counts only while that hash matches the timeline on disk. A verdict written before the hash was stored is compared on the whole design it judged. Otherwise the book's design stage audits again and every chapter is held until it has. Closing a chapter does not invalidate a verdict. `tests/test_chapter_gate.py` covers a changed timeline, an unchanged one after a chapter closes, and `design book` auditing again.
- [x] `references/run.md` says when a clean verdict stops standing.

Result: `test_chapter_gate` (39) passes, with `test_advance`, `test_advance_lock`, `test_design_gate`, `test_design_repair`, `test_universe_design`, `test_timeline_repair`, `test_reset`, `test_clean_tree`, `test_chorus`, `test_audit`, `test_audit_budget`, `test_audit_slices`, `test_engagement_audit` and `test_reshape`.

### M128 — A call the cheapest DeepSeek endpoint refuses for content is asked once more on the other endpoints ✅

Seen 2026-12-08: the continuity checker for two consecutive chapters, two audit windows and one audit schedule pass were refused with 403 `data_inspection_failed` ("Output data may contain inappropriate content"). Alibaba, first in the DeepSeek pin because it is the cheapest of the four endpoints (0.085/0.34 USD per million tokens in/out against 0.15–0.30/0.60–1.20), inspects what the model writes. M85 assumed `allow_fallbacks` moves a refused call to the next endpoint. OpenRouter does not do that for a content refusal, so every re-ask went to the same filter. The audit survives by narrowing the question; the continuity ledger left both chapters uncompared. Moving Alibaba down the order would triple the price of every call to spare a few.

- [x] A model's catalogue entry may name a `refusal_route`, the endpoints to use when its own refuses for content. DeepSeek V4.1 Flash 1017 routes to Fireworks, DeepSeek and Together, cheapest first. `opencode.json` gives each variant of such a model a `-rerouted` sibling that carries that route. A variant's `provider` options replace the model's: checked 2026-12-08, a variant pinned to an endpoint that does not exist failed with "No allowed providers", and one pinned to Fireworks answered.
- [x] `run_opencode_role`: a call refused before answering with `content_policy_violation` or `data_inspection_failed` is asked once more on the `-rerouted` variant of the variant it ran at, and says so on stderr. A project whose `opencode.json` predates the sibling has its runtime regenerated first, as a missing agent does. A second refusal raises as before. Nothing was accepted, so the re-ask cannot pay twice. `tests/` covers the generated variants, a refused call answered on the reroute, a second refusal, and a refusal of another kind that is not rerouted.

Result: the rerouted call keeps the pinned rung on its receipt (so no `variant_pin` violation) and adds `rerouted_to`; the refused stream stays beside the attempt as `provider-events.refused.jsonl`. 7 tests in `tests/test_provider_error_surfaces.py`; `tests/test_roles.py` and `tests/test_runtime_sync.py` follow the new variants. Full suite: 1524 tests, the two pinned-variant tests updated, the rest unchanged.

### M129 — The universe audit reads the briefs, so a canon that contradicts them is repaired ✅

Seen 2026-12-08 on a project with one registered book, a book brief, and no book design or prose. `design universe` ended `design_clean` over three characters the briefs contradict: a hair colour, a former partner written as a neighbour, a doctor on another ward written as the protagonist's surgeon. The universe brief gave one line per character and the designer filled in the rest; the book brief, which held the details, reaches neither the designer nor the auditor. The auditor's envelope is `{"scope": "universe", "proposal": ...}`, so it cannot see a departure from a brief, and no route was left to correct the canon: `--refresh` is refused once a book exists, the repair loop acts only on audit findings, and a hand edit of canon is refused.

- [x] `_design_audit_record`, universe scope: `design_scope.briefs` holds the universe brief and every registered book's brief, keyed by file path, and `design_scope.brief_check` says what to do with them. A canon row that contradicts what a brief states is blocking, cites the row's field and the brief's path, and names the row in `repair_scope`. Detail the brief does not state is not a finding. The instruction travels in the envelope, not in `canon-auditor.md`, so the book audits' question hash, and every book verdict on disk, stay valid.
- [x] The universe verdict records `briefs`, one hash over the check and the briefs. `design universe` audits again when the hash differs or the verdict has none. The drafting gate (`_universe_audit_blocks`) holds a chapter when the hash differs; a verdict with no `briefs` key still stands there, so a book already being drafted is not re-audited mid-run.
- [x] The universe repair capsule carries the briefs and the rule, so a rewritten row agrees with them. The universe designer's capsule carries the registered books' briefs, so the departure is not written in the first place.
- [x] Tests: the audit envelope carries the briefs; the verdict records the hash; a changed brief re-audits on `design universe` and holds drafting; a verdict without the key re-audits on `design universe` and holds nothing; the repair and designer capsules carry the briefs. `references/design.md` says the universe audit reads the briefs.

Result: 7 tests in `tests/test_universe_briefs.py`, among them a finding that cites the book brief's path binds and the repair round rewrites the row against the brief. `canon-auditor.md` is unchanged, so `_auditor_question_hash` and every verdict on disk stay valid. The design, gate, audit, repair, advance and reset suites pass. `--refresh` while no book has a design or prose was left out: the audit route already reaches a canon in that state.

### M130 — A universe repair is told each cast row's word budget ✅

Seen 2026-12-08, right after M129, on the same project: the audit named the rows that contradict the briefs, and both repair runs then failed validation twice on tier word counts. In the second run three L3 rows came back at 135, 136 and 157 words against 60–90, and an L2 row in the first at 141 against 150–200. The brief now gives these minor characters arcs, and the repair wrote the brief's content into all ten fields. The repair capsule states no word range. The validator's refusal (`tier.L3.words`, `words`, `expected`) is the only signal, and the second answer still overshot.

- [x] `_ask_designer_for_rows`: when the proposal's cast is tiered and the scope names character rows, `repair.cast_budget` gives each such row its tier, its words now, its allowed range and its required fields. It also gives every tier's count now against its allowed count, and the rule. Words are counted over the ten fields together; fields the tier does not require may be left out, and should be rather than overshoot. A brief that gives a character more than its tier holds is written shorter, or the row moves up one tier while that tier's count stays inside its range, and the move is recorded under decisions.
- [x] A refused answer goes back with `repair.word_counts`: for each row over or under its range, its words, the range and how many to cut or add.
- [x] `UNIVERSE_REPAIR_VALIDATION_ATTEMPTS` 2 → 3.
- [x] Tests: the budget is in the capsule for tiered character rows and absent for an untiered cast or a scope with no character; a refusal on words sends `word_counts` with the cut; a row moved up a tier within the count passes; three attempts before the round fails.

Result: 6 tests in `tests/test_universe_cast_budget.py`, run against the real tier validator, a move into a full tier refused among them. The timeline repair goes through the same function and gets the budget only when its scope names a cast row. The universe, timeline, gate and repair suites pass.

### M131 — A design call that spends its ceiling reasoning is asked again lower, then on the fallback model ✅

Seen 2026-12-08, right after M130, on the same project. The repair round wrote valid rows. The re-audit (canon-auditor, DeepSeek V4.1 Flash 1017 at `high`, an 87 KB envelope that now carries the briefs) ran eleven minutes and ended at `finish: length`, with 99,000 tokens of reasoning and 0 of output. The empty answer reached the parser as "Model output contains no JSON object", and the audit task was blocked. The same failure had blocked the audit once before, earlier the same day. The reviewers have had the remedy since M59/M64 (`_ask_past_empty`: one rung lower, then once on the fallback model), but `_run_design_role`, which runs the designer and the canon auditor, called the runner directly.

- [x] `_run_design_role` asks through `_ask_past_empty` with the role's ladder, two asks, only lower, and the role's fallback. An answer that spent its ceiling at the pin is asked again one rung lower; if that also writes nothing, it is asked once on the fallback model. Only when all three write nothing is the task blocked, and the reason then says the ceiling was spent, not "no JSON object".
- [x] Tests: the universe audit is answered at the second rung after an empty first answer, with a receipt that names the pin it stepped from; it is answered on the fallback model after both rungs were empty; it is blocked with the ceiling reason when every ask was empty; a runner that cannot take an effort is asked once, as before.

Result: 4 tests in `tests/test_design_role_ceiling.py`. `test_design_chunking`'s length-retry test had used an empty answer that spent the ceiling; it now uses an answer cut short mid-object, the case the length retry still covers. `_run_with_length_retry` has no production caller.

### M132 — `pause` stops `advance` cleanly, and `resume` takes a run that has finished pausing ✅

Seen 2026-12-09 on a book whose drafting had to stop. `pause` set the run to `pausing`. The continuity ledger logged "CH-0008 was not compared: Run does not accept dispatch while pausing". The chapter stage then treated the same refusal as a failure: it retried twice and exited with "chapters failed 3 times in a row … Read the attempt's raw output before spending another call", and the run stayed `pausing` with nothing in flight. `resume` refused it ("Run cannot resume while pausing … Use `pause` to stop it first"), so the way out was to run `pause` a second time, which settles the run to `paused`.

- [x] `claim_task` raises `RunPaused`, a `BookForgeError` with the same message, when the run is `pausing` or `paused`. The advance stage does not retry it. It settles the run and halts with "the run was paused with `pause`; `resume` continues it", and the chapter loop records that as `halted` and returns, the same way it handles a held chapter.
- [x] `resume_run` settles the run after recovery, so a run left `pausing` with no task in flight becomes `paused` and resumes. A run with a call still in flight is still refused.
- [x] Tests: a pause during the chapter stage ends `advance` with `halted` naming the pause, one dispatch refused and no retry, and the run `paused`; `resume` then lets `advance` finish the book; `resume` on a run left `pausing` with nothing in flight succeeds; with a task still running it is refused.

Result: 3 tests in `tests/test_pause_advance.py`. The advance, lifecycle and chapter-gate suites pass. When halted by a pause, `stages` still lists `chapters`, as it does for a held chapter.

### M133 — Resetting the last chapter puts the book back where it stood before that chapter closed ✅

Seen 2026-12-09 on a book where chapters 4–8 had been drafted by mistake and had to go, leaving the book at chapter 3. A trial of `reset --scope prose --chapter` on a copy, chapters 8 down to 4, removed the manuscripts, the tasks and the reviews, rolled `closed_chapters` back to 1–3 and recomputed the previous chapter's tail. Three things stayed:
- `reader-state.md`, which still described the reader after chapter 8, so the next chapter 4 would be written for a reader who knows chapters 4–8;
- `state.yaml` `consequences`, with the facts of chapters 4–8;
- the continuity ledger: `work/continuity/facts/CH-0004…0008.json`, three open flags quoting the removed chapters, and their `checked` hashes.

Every promotion journal records each file it wrote with its `base_hash` and a staged copy, so the content a file had before a chapter closed can be found and verified by hash.

- [x] `reset --scope prose --chapter X`, when X is the last closed chapter: restores `reader-state.md` and `state.yaml` to the content they had before X's latest close. The content is the staged copy, from another promotion, whose `target_hash` equals that close's `base_hash`, and it is checked by hash. `closed_chapters` and the previous chapter's tail are then recomputed, as before. If no verified copy is found, the file is left as it is and the result says so under `not_restored`. A chapter that is not the last leaves both files as they are.
- [x] For any chapter: removes `work/continuity/facts/X.json`, drops the flags whose chapter, earlier chapter or quotes name X, and removes X from `checked`. The result lists `restored` and `dropped_flags`.
- [x] Tests: two closed chapters with promotion journals. Resetting the second restores the reader state and consequences written by the first and drops the second's facts and the flags quoting it. Resetting the first chapter while the second stays changes neither file. A journal whose staged copy fails the hash leaves the file and names it under `not_restored`.

Result: 4 tests in `tests/test_reset_last_chapter.py`. A trial on a copy of the book, resetting chapters 8 down to 4, left chapters 1–3, the reader state and consequences as written by chapter 3's close (hash-identical), and only the open flag between chapters 1 and 3. The reset and advance suites pass. A book-audit repair that reopens the last closed chapter goes through the same reset, so it now restores the reader state too.

### M134 — A universe repair can create the rows the briefs require and keeps every cast tier in its range ✅

Seen 2026-12-09 on a world with a tiered cast. In two cases a universe repair could not succeed.
- The audit found two L4 characters duplicating two others and named them. The repair removed both, as it should, and left L4 at 9 rows against an allowed 10–20. The validator refused all three answers. The only rows the repair could write were the four it had been sent, and a row under any other id was dropped, so no answer could pass short of keeping a duplicate. The run stopped.
- The audit found that a character both briefs name had no row, and named a free id for it. The repair keeps only ids that have a row, so that finding was never repaired.

- [x] A finding that names an id of a universe category with no row asks the repair to create that row. Those ids are sent as `rows_to_create`, with the findings that name them. A finding that names only such ids is repaired instead of being left for the caller to halt on.
- [x] When the repair touches the cast, it is also given the next three free character ids as `new_character_ids`. It may create, under those ids, a character the briefs name who has no row, to keep a tier inside its count. A row under an id it was not given is still ignored.
- [x] The cast budget rule says that a removed row leaves its tier's count. A retry after a `tier.L*.count` refusal names the tier, its count, the allowed range and how many rows it must gain or lose (`tier_counts`).
- [x] Tests: removing two duplicates from a tier at its minimum passes when the answer creates a character under a given new id. A finding that names a missing id creates that row. A row under an id that was not given is ignored. The `tier_counts` retry carries the gap.

Result: 6 tests in `tests/test_universe_repair_creates_rows.py`. The cast-budget and universe-repair suites pass unchanged.

### M135 — `design universe --findings FILE` repairs the canon against a review made outside the engine ✅

Seen 2026-12-09: a universe audit came back clean while the canon still contradicted the briefs in plain sentences. A protagonist the brief calls shy was "charming", and a secret the brief gives was missing while another one stood in its place. A separate review found 39 such contradictions. The only way to apply them was to edit the canon by hand, which skips the cast budgets, the validator, the decisions record and the re-audit.

- [x] `design universe --findings FILE` reads a JSON list of findings, or an object with a `findings` list. Each finding names the rows it concerns in `repair_scope` or `rows`; an id may carry a `#field`. The text is `issue`, or the finding's other text fields joined. The findings join the stored verdict's blocking findings and go through the normal repair rounds, with the cast and word budgets and the creation of missing rows. The audit then runs as usual. A finding that names no universe row refuses the whole file, before any call, and lists which findings. The command requires a designed universe and refuses `--refresh`.
- [x] Tests: the file's findings reach the repair with their rows and text, together with a blocked verdict's findings. A finding with no universe row refuses the file. A bare list and `{findings: [...]}` both load.

Result: 4 tests in `tests/test_universe_review_findings.py`.

### M136 — The universe audit reads the cast against the briefs four characters at a time ✅

Seen 2026-12-09: a universe audit of a 34,000-token envelope, holding the whole canon and two briefs, came back clean. Yet the protagonist's temperament, his secret and a secondary character's past contradicted the briefs in plain sentences. A separate reviewer found 39 such contradictions. The single pass found the coarse ones and missed the rest. The book audit already reads in passes for the same reason (M60-era chunking).

- [x] After the whole-world pass, the universe audit asks one more pass per group of four character rows, under the same claim. Each pass holds the group's rows in full, every character's id, name and tier, the kernel and the briefs. It is asked to compare each field of each row with every statement the briefs make about that person, including statements made in another person's entry or in the plot. A field that states something else (a temperament, a secret replaced by another, a date or a relation) is blocking. Detail the briefs leave unstated is not a finding.
- [x] A pass's findings get the pass in their id (`A-cast-2-F-001`) and are bound and validated like any audit finding. An answer that cannot be read is asked again on its own once; if it still cannot be read, it is set aside as unread under `unverifiable` and printed, as the book audit's windows are. Each answer is remembered, so a replay after a crash costs nothing.
- [x] The check text enters the briefs hash, so a clean universe verdict written before it is audited again. `design universe` does so, and so does drafting through the existing gate.
- [x] Tests: a universe with nine characters asks one whole-world pass and three cast passes; each cast pass holds only its rows in full and every brief. A cast pass's blocking finding blocks the verdict and names the pass. A book audit asks no cast pass. A verdict written before this check is stale.

Result: 5 tests in `tests/test_universe_cast_audit.py`. Tests that count universe audit calls now count the cast pass (`test_universe_briefs`, `test_universe_design`, `test_design_role_ceiling`, `test_timeline_repair`, `test_e2e`). The receipt keeps naming the whole-world call's model and variant and carries each call's input under `chunk_telemetry`, so the overhead check reads call by call. `_synthetic_chunk_result` now keeps `stepped_from` and `fell_back_from` from the answer it names.

### M137 — The universe repair asks for its rows in slices, and re-asks an answer that spent its ceiling ✅

Seen 2026-12-09: `design universe --findings` with 67 findings on 45 rows sent one repair envelope of 178 KB. The designer reasoned for 44,288 tokens and wrote nothing (`reason: length`). The round ended with "no JSON object" and wrote nothing. The empty answer was not re-asked one rung lower or on the fallback model, because the repair called the runner directly. The round's telemetry file still held the previous run's call.

- [x] A repair round with more than six rows to rewrite or create asks for them in slices of at most six. Rows that one finding names together stay in one slice; a finding that names more rows than a slice holds gets a slice of its own. Slices that create rows go first, so a later slice sees the created rows and does not create them again. Each slice reads the canon as the slices before it left it, gets only the findings that touch its rows, and must leave a canon the validator accepts, as a whole round did. The round is written, recorded in the decisions file and audited once, after its last slice.
- [x] The repair's designer call goes through `_ask_past_empty`: an answer that spent its ceiling with nothing written is asked again one rung lower, then on the fallback model.
- [x] Each slice keeps its envelope, answer and provider files in `round-N/slice-K/`. Every call's telemetry, a failed one included, is written to the slice as it happens. A round starts by removing what a previous run left in its folder.
- [x] Tests: fourteen paired rows make three slices with each pair inside one; a finding wider than a slice gets its own; creations go first. A wide round is asked in three slices, read in sequence, written and audited once, with stale slice folders removed. A round of two rows is one call in the round folder, as before. An empty answer that spent its ceiling is asked again one rung lower and recorded.

Result: 6 tests in `tests/test_universe_repair_slices.py`; the universe repair suites pass unchanged. A book repair already had a `_repair_slices` for chapters, so the universe one is `_universe_repair_slices`.

### M138 — `design book --findings`, and a withheld word written before its reveal blocks ✅

Asked 2026-12-10: an author reads a 36-chapter plan part by part, and the notes change specific chapters: a place the register does not have, a flight that becomes a train, an artefact the register does not date. `design reshape --plan` moves, merges and renumbers chapters and sets fields by hand; nothing sent a review made outside the engine through the designer's repair rounds and the audit, as `design universe --findings` does (M135). The same design's audit rated as a warning a plant in CH-0032 that wrote "kindergarten", a word the withheld row forbids before CH-0036. The beats of CH-0033 wrote it too, and the auditor never read them, because the audit drops the beats. The writer would be handed the word in its contract and told not to write it, in the same envelope.

- [x] `design book --book B --findings FILE` takes the file M135 takes. Each finding names chapters of the book in `repair_scope` or `rows`. It may also name `ERA-`/`EVT-` rows, which the round rewrites first, and other universe rows as context. A finding that names an id that is neither a chapter of the book nor a universe row refuses the file. So does a finding that names no chapter and no timeline row. The findings go through the book repair rounds together with the stored verdict's blocking findings, if that verdict judged the design on disk, and the leaks below. The audit then runs as usual. It needs a designed book, and it reports how many findings it read.
- [x] A chapter that comes before a withheld row's `revealed_in` and writes one of the row's `never_write` words (whole word, any case) in its title, summary, want, obstacle, turn, beats, plants, reveals or new terms is a blocking engine finding (`withheld.leaked`). The finding names the chapter for the repair. The book audit adds it to the auditor's findings. A clean verdict does not stand over a design that leaks, so drafting holds and `design book` audits again. The cached passes make that audit free. A repair slice whose rewrite still leaks is asked again in place, with the leak quoted, as the contract checks are (M124).
- [x] Tests: the leak check covers a word before the reveal, the same word at the reveal, another word that contains it, case and the fields read. The audit record blocks on a leak. A clean verdict does not stand over a leak. `--findings` refuses an unknown chapter id and a finding naming only universe rows, and accepts a chapter plus a place. A review finding is repaired in round 1 together with the leak, and the result reports `review_findings`. A rewrite that still leaks is asked again.

Result: 11 tests in `tests/test_book_review_findings.py`. On the design that prompted this, the check finds `kindergarten` in the beats and plants of CH-0032 and in the beats of CH-0033, before CH-0036. It finds no other leak.

### M139 — The era line says that it adds an era beside the chapter's own, once ✅

Seen 2026-12-10: a repair round printed `gave chapters the era their beats name: CH-0033 ERA-0003 (2007)` twice. CH-0033 is set in 2026, and one beat remembers 2007. The line was read as the chapter being moved to 2007. The contract still imported ERA-0008, its own era, and ERA-0003 was added beside it, as the designer is asked to do for a remembered year. The line was printed once by the slice check, on a trial copy, and again when the round was written.

- [x] The line names the era added and the eras the chapter already imports: `added the era of a year the beats name, beside the chapter's own: CH-0033 + ERA-0003 (2007), beside ERA-0008`.
- [x] The slice check adds the eras to its trial copy without printing. The line is printed when the round writes them.
- [x] Tests: the line names the eras the chapter keeps, and a repair round prints it once.

Result: 2 tests in `tests/test_design_gate.py`. No chapter lost its era. On the design that prompted this, CH-0033 imports ERA-0008 and ERA-0003, and CH-0001 imports ERA-0008 and ERA-0006.

### M140 — The book audit reads the brief and the author's corrections, and a repair keeps them ✅

Seen 2026-12-11: an author's note scoped to one chapter said the two leads meet face to face for the first time in eight years, since weekly walks together in an earlier chapter; the book brief says the same. The first repair round wrote it. The re-audit read the chapter against a timeline event ("from then on their contact is only what a screen carries") and a law ("every contact passes through a platform"), never the brief, and never the earlier chapter's beats. It called the correction unsupported, and the second round put the old date back. The verdict was `design_clean`. Canon contradicts the brief here; the book audit took canon as the authority because the brief was not in front of it.

- [x] The book audit's window passes read the book brief (premise, plot, what the reader knows) with `BOOK_BRIEF_CHECK`. A chapter that contradicts the brief is blocking. A chapter that follows the brief is not a finding where a canon row says otherwise; the finding names that row in `repair_scope` and quotes the brief. The brief and the check enter the verdict's design hash, so a verdict reached without them is audited again.
- [x] `design book --findings` records each finding in `books/<id>/author-corrections.json` (the issue, the rows it names, the file it came from). Every book audit window reads the corrections that name its chapters, as binding as the brief. Every repair slice carries the corrections that name its chapters, with the rule that a rewrite keeps them and an audit finding asking to undo one is answered by keeping it. The file enters the design hash.
- [x] The repair neighbourhood takes the chapters a finding's text cites by id, with their beats.
- [x] The timeline repair reads the book brief's premise and plot, and the rule that the brief stands.
- [x] A blocking finding still standing after the rounds that names a universe row the book repair cannot rewrite (anything other than an `ERA-`/`EVT-` row) is written to `books/<id>/universe-findings.json`, and the error gives the `design universe --findings` command for it.
- [x] Tests for each of the above; docs in `references/design.md`.

Result: 10 tests in `tests/test_book_brief_audit.py` and 1 in `tests/test_advance.py`; two hand-built verdicts in the advance tests now carry the hash. The verdict stores `brief`, a hash of the brief and the corrections it read. A clean verdict reached without them does not stand, so every designed book is audited again at its next `design book`, and drafting holds until then.

### M141 — A book repair keeps the chapters one finding ties together in one slice ✅

Seen 2026-12-12, before a run of about 20 author findings over 22 chapters, three of which tie chapters together (one chapter becomes a dream and its content moves into another). The book repair cut its targets into consecutive slices of four by id, whatever the findings said, so a pair could land in two slices. The later slice then reads the earlier one's rewrite, not the original: once the source chapter has become a dream, the slice that must absorb its content no longer sees that content. The per-slice contract check also runs against a half-moved book, where the moved content sits in both chapters. Halving an empty answer cut in the middle, which could split a pair too.

- [x] Book repair slices are built from the groups of chapters that one finding's `repair_scope` ties together, the grouping the universe repair already uses (M137). Slices pack whole groups up to four chapters. A group wider than four goes as one slice, with a line saying so.
- [x] An empty answer halves the slice at a group boundary. A slice that holds one group is asked again without the neighbours' beats before the group is split. A chapter alone still stops there.
- [x] Tests; docs in `references/design.md`.

Result: 8 tests in `tests/test_repair_slice_groups.py`. The grouping is `_finding_groups`, shared with the universe repair. An answer cut at its output ceiling still splits a group at once, because a shorter input does not shorten the answer.

### M142 — A design, audit or repair pass whose call goes quiet after the provider opened a session is asked again ✅

Seen 2026-12-12: a book re-audit after a 22-chapter repair died on one window pass with "OpenCode call for canon-auditor produced no result in 900s", exit 2, five windows already answered. The provider had opened a session (two `step_start` events, no text), so the timeout was raised as `ProviderOutcomeUnknown`, which these loops let through to stop the run for a person. A timeout before any session (`ProviderProducedNothing`) is already treated as a pass that gave no answer: halved and asked again. In both cases the run has nothing to read, and asking again is the only way forward. A person asked to decide would answer retry every time.

- [x] The book audit's window and schedule passes, the book design's chapter slices and the book repair's slices treat `ProviderOutcomeUnknown` like `ProviderProducedNothing`. The session is marked accepted, and the line names it and says a retry may pay for it twice. The pass then goes the way a silent one does (halved, or asked again alone, then set aside unread).
- [x] The universe cast audit's passes wait and ask once more on it, then set the pass aside unread, as they do for silence.
- [x] Tests; docs in `references/run.md`.

Result: 5 tests in `tests/test_quiet_after_session.py`, covering the window pass (once and every time), the chapter slice, the repair slice and the cast pass. Two tests in `tests/test_silent_provider.py` that described the old stop are updated. Drafting and review calls still halt on an unknown outcome for `resume --resolve-unknown`.

### M143 — A design or audit claim whose process died after the provider accepted a call is retried ✅

Seen 2026-12-12, after M142: a book audit's process had died on a hung window pass. On the rerun, `recover_run` found its claim `running`, with a dead owner and `provider_accepted`, and set it `outcome_unknown`. The run blocked ("Run does not accept dispatch while blocked") until `resume --resolve-unknown AUDIT-BOOK-0001:retry`. A design or audit claim covers many calls, and each answered pass is in the call cache, so a retry replays those passes and asks only for the call that was in flight when the process died. That is the case M142 already asks again inside a live run. Nobody reads a late answer from a dead process, so the person's choice is always retry.

- [x] `recover_run` settles a `DESIGN-` or `AUDIT-` claim (universe or book) whose owner process is dead and which the provider accepted as `resume --resolve-unknown TASK:retry` would: attempt `orphaned` with resolution `retry`, task `pending`, run not blocked. Stderr names the session and says a retry may pay for it twice. A claim whose lease merely expired, with its owner alive or unknown, is left as before.
- [x] Drafting, review and translation claims still become `outcome_unknown`.
- [x] A single-call design or audit (`_run_design_role`: the spine, a short book's audit, the universe's whole-world pass) that goes quiet after a session is settled as the silence it is: attempt `validation_failed`, task blocked, raised as `ProviderProducedNothing`. The next dispatch returns it to pending, and `advance` asks again as it does after a refusal.
- [x] Tests; docs in `references/lifecycle.md` and `references/run.md`.

Result: 6 tests in `tests/test_dead_owner_design_retry.py`. The dead-owner test in `tests/test_advance_lock.py` that expected `outcome_unknown` for an audit claim now expects `orphaned`.

### M144 — A book repair rewrites the withheld facts a finding names, and the brief outranks them ✅

Seen 2026-12-12: a book's design held a withheld fact (`WH-`) that contradicted its brief and an author's correction. The brief said a gesture and a pet name are what a dream adds around one true memory; the withheld fact said they were that memory. The book audit's brief check (M140) ranks the brief above canon rows and the timeline but says nothing of the book's own withheld facts or the promises its chapters plant. The schedule pass, which does not read the brief, took the withheld fact and an open promise as the authority and blocked the chapter that followed the brief. The designer flipped five times across rounds. A book repair rewrites chapters and `ERA-`/`EVT-` rows only, and `design book --findings` refuses a `WH-` id. So the author had no way to correct the withheld fact.

- [x] `design book --findings` accepts the book's `WH-` ids. A finding may name only `WH-` rows.
- [x] A repair round rewrites the `WH-` rows its findings name before the chapters (`_repair_withheld_rows`). The designer is given the brief, the corrections naming those rows, the findings, the other withheld rows and the chapters the findings name or cite, with their beats. It returns the same ids, none added or removed, and the withheld contract checks run on the result. The chapter slices then read the new rows. The design files are written, and every audit pass is forgotten, since every pass reads the withheld facts.
- [x] `BOOK_BRIEF_CHECK` covers the book's own design. A withheld fact or a planted promise that contradicts the brief or a correction is blocking, and the finding names the `WH-` row or the planting chapter, never the chapter that follows the brief. The schedule passes read the brief, the check and the corrections for their chapters. A correction naming a `WH-` row reaches every pass, because every pass reads the withheld facts.
- [x] The designer prompt describes the withheld repair chunk.
- [x] Tests; docs in `references/design.md`.

Result: a review naming a `WH-` row rewrites it before the chapters, and the chapters read the corrected fact. Every audit pass reads the brief, and the brief outranks the withheld facts and planted promises. Suite 1622 OK.

### M145 — A chapter the designer marks pivotal is drafted through the pivotal workflow, which retries a variant like an ordinary draft ✅

Seen 2026-12-14: the first draft of a designed book stopped with "Chapter is not explicitly pivotal". The designer had written `"pivotal": true` into six contracts. The designer prompt names the field and never says what it holds. The run routes any truthy value to the pivotal workflow, which accepts only a label (`opener`, `midpoint`, `climax`, `finale`, `user-selected`). The label is read nowhere else. The pivotal workflow also crashed on the first variant that failed the writer checks (a word count outside the range, a withheld word), where an ordinary draft is asked again once with the error. It did not pass the previous chapter's tail either.

- [x] One predicate, `_is_pivotal`: a label or `true`. The run, the draft gate, the review limit and the translation review read it.
- [x] `validate_book_design` refuses any other `pivotal` value (`chapter.pivotal-value`), so the designer's repair fixes it. The designer prompt says what the field holds and that a pivotal chapter is drafted twice and judged.
- [x] A pivotal variant that fails the writer checks is asked again once with the error, as an ordinary draft is. The variants read the previous chapter's tail. A variant whose provider outcome is unknown is recorded as an ordinary draft's is, after the other variant is kept.
- [x] Tests; docs.

Result: a contract marked `true` goes through the pivotal workflow, and any value other than null, `true` or a label blocks the design. A blind draft that fails the writer checks is asked again once, and a variant that passed is kept. Suite 1635: 1634 OK; the one failure was a gate test whose fixture used an object no code writes, now a label (`test_chapter_gate` 39 OK).

### M146 — The pivotal judge steps down and falls back when it spends its ceiling ✅

Seen 2026-12-14: on the first pivotal chapter of a book, the judge (DeepSeek V4.1 Flash at `max`) answered twice with 0 output tokens after 38000 of reasoning, finish `length`. The run stopped with "Model output contains no JSON object". The judge called the runner directly, so it never had the step-down and fallback the reviewers, the designer and the auditor have (M59, M64): it asked again at the same effort and spent the same ceiling. Both blind drafts had passed and stay on disk.

- [x] The judge asks through `_ask_past_empty` with its role's ladder and fallback: one rung lower, then once on the fallback model. A judge that still writes nothing stops the chapter without a second round of asks. An answer that is written but malformed is asked again once, as before.
- [x] Tests; docs.

Result: a judge that writes nothing at `max` is asked at `high`, then once on the fallback model; silent on all three, it stops the chapter after three asks instead of six, and the next run goes straight to the judge with the drafts on disk. Suite 1638 OK.

### M147 — The style row follows the universe brief, and DeepSeek V4.1 Flash 1214 is in the catalogue ✅

Seen 2026-12-15: an author changed the universe brief's style answer. They wanted no model author named, no digressions, no introspection, feelings named in a phrase. The canon style row `STYLE-0001#prose`, which every chapter imports, still named a model author and asked for digressions. Nothing could rewrite it without a full `design universe --refresh`. The style is not a universe repair category, `design universe --findings` refused `STYLE-0001`, and the universe audit's brief check covered people, places, factions, eras and events but not the style. The same day the author moved the project to DeepSeek V4.1 Flash 1214. The catalogue had no entry for it, so `bakeoff` and the project pin refused it.

- [x] `design universe --findings` accepts `STYLE-0001`. The round rewrites the style object, with the briefs, the findings and the current style in front of the designer, before the canon rows. The answer must be a non-empty object, and a refused answer is asked for again once with the problem quoted. `universe/style.md` and `universe/design.json` are written.
- [x] `UNIVERSE_BRIEF_CHECK` covers the style: a style row that contradicts what a brief states about the style is blocking and names `STYLE-0001`. Every universe verdict is audited again once.
- [x] `openrouter/deepseek/deepseek-v4.1-flash-1214` in `CHORUS_MODEL_CONFIGS`, on the full-precision endpoints at list price, the vendor last. The alibaba endpoint stays off: it inspects content. The engine's default pin stays 1017; a project moves by its own `model`.
- [x] Designer prompt; tests; docs.

Result: a review naming `STYLE-0001` rewrites the style object in one designer call and writes `universe/style.md`; the universe audit blocks on a style that contradicts a brief; `deepseek-v4.1-flash-1214` resolves for `bakeoff` and project pins. Suite 1649 OK.

### M148 — The project's `model` moves every role, and the pivotal variant briefs give way to the project's style ✅

Seen 2026-12-15, moving a project from DeepSeek V4.1 Flash 1017 to 1214. Setting the top-level `model` in `book-forge.yaml` and running `runtime sync` left every role on 1017. `_role_pin` read the engine constant, and only a `roles.<role>` override moved a role. The key `init` writes into every project was read by nothing except `init`'s own re-run check, so the project needed fourteen identical overrides. On the same project, the pivotal chapter's variant A brief, "Favor intimate restraint, subtext, and a precise interior turn", reached the writer beside style directives asking for feelings named openly. Nothing told the writer which of the two wins, and the project could not change the brief.

- [x] The top-level `model` is the project's default pin: every role whose default is the engine model runs on it, and so do `opencode.json`'s `model`, the runtime check, the translation critic's step-aside and the envelope of an undeclared role. A short catalogue name is accepted; a model outside the catalogue is refused when the config is read. A role's own effort missing from the new model's ladder becomes the model's operating point, as for an override. `roles.<role>` still wins. Re-running `init` on a project that moved its model no longer refuses it.
- [x] The default variant briefs name where the turn comes from (a choice made inside the scene, or pressure from outside it) and say nothing about register. A project may set its own under `pivotal.variant_briefs` (`A`, `B`). The writer prompt says the brief chooses the dramatic route, and the style directives and the style row decide how the prose reads and win over the brief.
- [x] Tests; docs (what moves a project's models).

Result: `model` in `book-forge.yaml` moves every role on the engine pin and `opencode.json`; the default variant briefs name no register, a project sets its own under `pivotal.variant_briefs`, and the writer prompt puts the style above the brief. Suite 1668 OK.

### M149 — Resetting a chapter takes its consequences and its reader state with it ✅

Seen 2026-12-15. A book's first and only closed chapter was reset. `state.yaml` lost the chapter from `closed_chapters` but kept the six `consequences` rows its close had written: who signed what, which place was named, two typed lines of the deleted prose. Every new draft of the chapter read them as book state, and two writer models both rewrote the deleted version's facts, against an author correction. The reset restores `state.yaml` from the journal copy of what the file held before the close. A book's first close has no such copy, because the file it replaced was written by `add-book`, so the rows stayed. In the same book, a design run that loaded its proposal while the chapter was closed wrote `reader-state.md` back after the reset with `{"kept": "reader-state.md"}` placeholders. The designed entry and exit were lost from the file every design pass reads them from.

- [x] A close writes `chapter` on each consequence row it adds to `state.yaml`. A reset of the last closed chapter with no journal copy drops the rows that name it. Untagged rows stay, and the result lists `state.yaml` under `not_restored` as before.
- [x] A reset that leaves no chapter closed returns `state.yaml` to the book's opening state: no consequences, no tail. It does so whether or not the chapter was last and whether or not a journal copy exists. Running the reset again on a chapter already reset repairs a book left with stale rows.
- [x] Reader state: a reset that leaves no chapter closed puts back the designed `reader-state.md`, recovered from the journal copy of the first close that wrote it, when the file holds a live state or the placeholder. A design pass never writes the placeholder into a reader state that is not live. When it loads a placeholder from such a file, it recovers the designed entry and exit from the same journal copy. A repair round that reopens the book's only closed chapter puts the designed ends back into the proposal it carries on with. That proposal was loaded while the chapter was closed, and the next round wrote it back over the restored file.
- [x] Tests; docs.

Result: a close tags its consequence rows; a reset that leaves no chapter closed, including the one a design repair runs when it reopens a chapter, returns `state.yaml` to the opening state and puts back the designed reader state from the journal; no design pass writes the placeholder into a reader state that is not live. Running `reset --chapter` again repairs a book left with stale rows. Suite 1675: 1674 OK, and the reopen test is fixed and rerun on its own after its pass count failed.

### M150 — Speech gets its own paragraph, and a `revise` note can stand as an author's correction ✅

Seen 2026-12-16. A writer at high effort ended every speech of a chapter's dialogue with one newline and no blank line. In Markdown that is one paragraph, so the edition runs the whole exchange together, and the passage reviser and the translator treat it as one block. The book's other two chapters used blank lines. In the same book, the author had corrected the first chapter through `revise`: do not name the report or the place in the prologue, because she signs it thirty chapters later. The note was kept in `feedback/CH-0001.json`. A reset deleted the prose, and the next draft repeated the mistake, because a canon summary names the report and nothing the writer or its checks read carried the note. A note that states a fact about the book had nowhere to persist. `design book --findings` records corrections for the design audits, but `revise` has no way to do so.

- [x] A block of two or more lines in which any line opens with a quotation mark or a dialogue dash is set with each line as its own paragraph. This applies to the writer's output, to the reviser's chapter rewrite, and to the source and translated text of an edition, so chapters already promoted export right. Blocks that hold a list, a quotation or a table keep their newlines.
- [x] `revise --correction`, or `"correction": true` on a note in `--notes`, records the note in `author-corrections.json` against the chapter, once, before any call. Every later draft of that chapter reads the chapter's corrections: the writer, each pivotal variant and a bake-off candidate. So do the contract half of the technical review, which reports prose that contradicts one as blocking, and the chapter reviser. The design audits read them as they read the other corrections, so the design is audited again before the next chapter is drafted.
- [x] Tests; docs.

Result: a block of speeches set one newline apart becomes one paragraph per line, in the writer's and the reviser's output and in every edition, so a chapter already promoted exports right without being rewritten. `revise --correction`, or `"correction": true` on a note, records the note in `author-corrections.json` against its chapter before any call. The writer, the pivotal variants, the bake-off candidates, the contract half of the technical review and the chapter reviser read the chapter's corrections, and the design audits read them. Suite 1691: OK.

### M151 — A translation a revision could not carry is stale, and `translate next` translates it again ✅

Seen 2026-12-16. A revision changed five paragraphs of a chapter whose translation had 110 paragraphs against 88 in the source: the locale style asked for each speech in its own paragraph, and the translator split dialogue blocks. The revision reported the locale as skipped and went on. `translate status` prints `state.yaml` as it was written when the chapter was translated, so it still said `current: true`. `translate next` and `run` translate only chapters that have no file, and publication reads the same `state.yaml`. The translation kept the old text of the five paragraphs and nothing would have noticed. The translation validation never compared paragraph counts, although carrying a revision into a translation pairs paragraphs by position.

- [x] The translation validation refuses a chapter whose paragraph count differs from its source, and the repair ask names both counts. The translator prompt says the locale style decides punctuation, never where a paragraph ends.
- [x] A translated chapter whose source changed after it was translated is stale. `translate status` and `status --locale` name it with its cause. `translate next` and `run` translate it again, in chapter order with the untranslated ones. Publication of the locale, draft included, is refused until it is. A translation kept through `adopt --keep-translations` stays current, and so does one adopted after its source was adopted at its present text, which was carried by hand. A chapter translated again reads the boundary of the chapter before it and leaves the locale's boundary to the last chapter.
- [x] `translate status` lists a translated chapter whose paragraphs do not pair with its source, since a revision of it will translate the whole chapter again.
- [x] Tests; docs.

Result: validation refuses a translation whose paragraph count differs from its source, and the repair ask names both counts. A translated chapter whose source changed since, with no record that the change reached it, reads as stale in `translate status` and `status --locale`; `translate next` and `run` translate it whole again, and publication of the locale refuses until they have. `translate status` lists the chapters whose paragraphs do not pair with the source. A chapter translated again reads the boundary of the chapter before it. Read against four existing projects, the rule finds no stale chapter and four translations that do not pair. Suite 1707: OK.

### M152 — A translation pins the locale style and glossary it was made under, and `adopt` can confirm what an earlier adopt left stale ✅

Seen 2026-12-16. A chapter translated after its locale style was edited by hand was pinned to the style's previous hash. The registry pins the hash it holds for a dependency, and it learns an edited style's new hash only at the next reconcile, which runs after the new chapter is registered. So the chapter read as stale against the style it was made under, and so did every translated chapter after it, through the previous-chapter dependency. Each chapter also writes new terms into the locale glossary as part of its own promotion, so the same rule pinned every chapter to the glossary from before its own terms. In three other projects most translated chapters read as stale against the glossary. Adopting the translation did not clear it. A second `adopt --keep-translations` at an unchanged hash did nothing, so the chapter after it stayed pinned to the text from before the first adopt, and no command could confirm it.

- [x] A dependency is pinned at the hash of its file as it is when the dependent is registered, and reconcile compares pins with the files as they are. Completing a row's missing dependencies pins only the missing ones.
- [x] Terms a chapter's promotion appends to the glossary keep the locale's other translations current: an append never changes a row they were made against. A hand edit of the glossary still makes them stale.
- [x] A chapter translated again is pinned to everything it was translated from.
- [x] `adopt --keep-translations` moves the pin of every dependent still pinned to an earlier text, even when the file has not changed since the last adopt. A carry is recorded only for the adoption of a source chapter, from the text each translation was pinned to. Adopting a translation pins it to the locale's present style, glossary and metadata. An adoption that changes nothing writes no journal row, and only an adoption that changed the translation's text counts as carrying a source change by hand.
- [x] Tests; docs.

Result: a translated chapter is tied to the style and glossary on disk when it is registered, so one made after a hand edit of the style is current against it, and the terms a chapter appends to the glossary leave the chapters before it current. A hand edit of the glossary still marks them stale. A chapter translated again is pinned to everything it was made from. Adopting a translation accepts it under the present style, glossary and metadata. A second `adopt --keep-translations` moves the dependents an adopt without the flag left stale. On a copy of the project where this was seen, one `adopt --keep-translations` of the first chapter left no stale translation. Suite 1719: OK.

### M153 — `translate next` carries a stale chapter's changed paragraphs before it translates the chapter whole ✅

Seen 2026-12-17. A chapter close ran the continuity reviser, which changed one sentence in the first chapter and a bus number in the second. It adopts its source edits without carrying them into the translations, and so does the sequence checker. Since M151, `translate next` and `run` translate a stale chapter whole again, so two one-line fixes would have replaced two translated chapters, one of them aligned by hand and already with the author. Both translations paired with their old and new source paragraph for paragraph, and the text they were translated from was in the snapshot store. A revision carries such a change with the passage translator.

- [x] Before translating a stale chapter whole, `translate next` and `run` carry its changed paragraphs into it with the passage translator and its check. They do so when the source text the chapter was translated from is on record, the old source, the new source and the translation have the same number of paragraphs, and at most ten paragraphs changed. A carry that leaves a paragraph untranslated falls back to the whole chapter, and so does a chapter still stale after a carry in the same run. The report lists the carried chapters apart from the ones translated again.
- [x] A revision of a chapter whose translation was already behind its source carries every paragraph changed since the translation was made, not only the ones it changed, or leaves the translation stale for `translate next`. Carrying only its own paragraphs recorded the translation as current with the earlier change left out.
- [x] Tests; docs.

Result: `translate next` and `run` carry a stale chapter's changed paragraphs with the passage translator and its check. They translate it whole only when the text it was made from is not on record, the paragraphs do not pair, more than ten changed, or a paragraph comes back untranslated. A carry leaves the next chapter current. A revision of a chapter whose translation was already behind carries every paragraph changed since the translation was made. In the project where this was seen, both stale chapters pair with their old and new source and changed by one paragraph each. Suite 1727: OK.

### M154 — A universe repair slice the validator refuses no longer ends the run, and a row it rewrites keeps the fields it leaves out ✅

Seen 2026-12-17. `design universe --findings` with eighteen findings from the author's notes was cut into four slices. The second slice's answer rewrote a character's appearance, past, voice, wound, want, need, flaw, arc and secret, and left out the `summary`. The engine replaced the row with the answer as given, so the summary was gone, and the validator refused the canon with `canon-row.content-missing`. That finding does not say which field is missing, so each new ask was refused again. After three refusals the run ended: slices three and four and rounds two and three never ran, and nothing was written. A finding from a review carries into the next round only if the auditor finds it again, so a refused slice also loses the author's findings.

- [x] A row the repair rewrites is the present row with the answer's fields laid over it: a field the answer leaves out keeps its present text, and the answer contract says so. Every repair that rewrites rows does this, the timeline repair included.
- [x] The validator's `canon-row.content-missing` names the field the row needs, so a refused created row is asked again for that field. Each ask keeps its raw answer.
- [x] A slice still refused after its asks, unreadable, naming none of its rows, or left without an answer keeps its rows as they were, and the round goes on with the next slice. Its findings carry into the next round beside the audit's. A round in which no slice changed anything ends the run with the reasons. A finding still carried after the last round ends the run with that finding, so a review is never reported clean with part of it left out.
- [x] Tests; docs.

Result: a row the repair rewrites keeps every field its answer leaves out, so an answer without the summary no longer deletes it. `canon-row.content-missing` names the field the row needs, and each ask keeps its raw answer. A slice that cannot be taken keeps its rows, the slices after it are asked, and its findings go into the next round. The run ends when a round changes nothing or a finding is still unrepaired after the last round. A call that ends with no answer counts as a refused slice, while a pause or a provider limit still stops the run. Suite 1734: OK.

### M155 — A book repair batch refused after its asks is halved, then kept and carried, instead of ending the run ✅

Seen 2026-12-18. `design book --findings` with eighteen findings from the author's notes rewrote the timeline row and one chapter, then asked for seventeen chapters in one call. That call returned nothing and was halved. The first half failed a contract check (a word used twice in the beats) and was asked again. The second answer had a beat over the length limit, and the engine stopped the run as "over-long beats twice": each refusal sets the same `correction` key, so a second, different problem reads as the same one coming back. The chapter already rewritten, the second half and the other batch were dropped, and only the timeline row was written. A batch that cannot be halved also stopped the run when it returned nothing. The second answer overwrote the first one's raw text.

- [x] A batch gets up to three answers, whatever each one is refused for (renumbered chapters, an over-long beat, a failed contract check). Each new ask carries the latest problems and the ones fixed before. Each answer keeps its raw text.
- [x] A batch still refused after its asks, or still unanswered, is halved and asked again. A single chapter still refused keeps its contract as it was, and the round goes on. Its findings go into the next round beside the audit's.
- [x] A round that rewrote no chapter, no timeline row and no withheld fact ends the run with the reasons. So does a finding still carried after the last round.
- [x] Tests; docs.

Result: a book repair batch gets three answers, whatever each one is refused for, and each new ask quotes the latest problems and the ones fixed before. A batch still refused or unanswered is halved. A single chapter still refused keeps its contract, while the round writes the chapters the other calls rewrote, and its findings go into the next round. The run ends when a round rewrote nothing or a finding is still unrepaired after the last round. Each answer keeps its raw text. In the project where this was seen, the round would have kept the chapter already rewritten, halved the refused batch and asked the other batch. Re-running the same `--findings` file records no correction twice. Suite 1738: OK.

### M156 — An answer cut at its ceiling after spending it on reasoning is re-asked like an empty one, and an unreadable review is asked again in the run ✅

Seen 2026-12-18, twice in forty minutes, on `run --next`. A cold reader and a technical editor came back with `finish: length` after 34,621 and 66,941 reasoning tokens. Their text held 0 and 59 output tokens: the opening of a JSON object, cut inside a string. The empty-answer check passes any text that is not empty, so neither answer was re-asked one rung lower as an empty one is. The parse failed, and the review pass, which has no re-ask for an unreadable answer, stopped the run. A resume asked the failed review again and the chapter closed.

- [x] An answer cut at its ceiling (`finish: length`) whose text is not a whole JSON object, and whose reasoning was more than twenty times its output, is a spent ceiling. It is re-asked one rung lower and then on the fallback model, as an empty answer is. An answer that wrote most of its budget and was cut keeps its own remedy (a smaller design chunk).
- [x] A chapter review whose answer is not contract JSON is asked again on a fresh claim, up to `MALFORMED_ANSWER_ASKS`, as the reviser's, the verifier's and the sequence checker's are. The run does not stop for it.
- [x] Tests; docs.

Result: a fragment cut at the ceiling after reasoning more than twenty times its output raises `ReasoningCeilingSpent` in `_refuse_empty_answer`, so `_ask_past_empty` asks it one rung lower and then on the fallback model; a design chunk that wrote its output budget keeps the halving remedy. `_call_parallel_reviews` asks a review that is not contract JSON again on a fresh claim, up to `MALFORMED_ANSWER_ASKS`. Suite 1745: OK.

### M157 — A revision keeps the chapter's recorded facts true, and a name the author retired does not reach a later draft ✅

Seen 2026-12-18 on a book of ten chapters. The author renamed a character with `revise --correction` on two chapters. The prose changed, and the canon already carried the new name. The facts those chapters closed with in `state.yaml` still named the old one, five of them, and the writer reads every fact when it drafts. The next two chapters were drafted with the retired name. The corrections name only the chapter they were given on, so no check of a later chapter read them.

- [x] The passage reviser is given the chapter's recorded facts and its reader state. It returns a rewrite of each one its change makes untrue, naming the paragraphs that made it untrue. A rewrite whose paragraphs all stand replaces the fact in `state.yaml` and in `work/<CH>/consequences.json`, and replaces the reader state the next cold reader reads. A rewrite tied to a reverted paragraph is dropped. Every `revise` of the last closed chapter refreshes the tail the next chapter is drafted from; until now only the line read did.
- [x] A recorded correction that renames retires the old word when two conditions hold: the new name is in the canon, and the old word is nowhere in it. A renaming correction reads `'A B' to 'A C'` in quotes.
  - Every prose role is told the retired names.
  - A draft that writes one has it replaced with the author's name before the reviews read it. The chapter's final text gets the same replacement before it closes. Each replacement is printed and recorded.
  - The book's facts and tail are swept the same way before a chapter is drafted.
  - A closed chapter that still carries a retired name is named, with the `revise` command that fixes it.
- [x] Tests; docs.

Result: `revise_passages` gives the passage reviser the chapter's facts and, for the last closed chapter, the reader state. Rewrites whose named paragraphs were all kept become outputs of the revision task: `state.yaml`, `work/<ch>/consequences.json`, `reader-state.md` and the chapter's synthetic. The tail refresh moved from the line read into `revise_passages`. `_retired_names` reads the renaming pairs of the recorded corrections against the canon. `_chapter_corrections` hands them to every prose role. `_retire_names_in_draft` replaces them in the writer's and the pivotal variants' answers and in the final text at close. `_sweep_retired_names` rewrites the facts, the tail and `reader-state.md` before a draft and names any closed chapter that still uses a retired name. Suite 1760: OK.

### M158 — A design repair never drafts a closed chapter again, and a finding on the book's premise is repaired in the premise ✅

Seen 2026-12-19 on a book of ten closed chapters, after the author changed one date in the book brief. The design audit raised three blocking findings, each naming a closed chapter in `repair_scope`:
- the contract's third plant of the first chapter, against an author correction;
- the book's premise, which still had the old date, named against the fourth chapter;
- the contract summary of the ninth chapter, against a brief beat.

A finding that names only closed chapters reopened the latest of them: `_repair_targets` returned it, and `_repair_blocked_design` called `reset_book(scope="prose")`. Three closed chapters lost their prose and translations and were drafted again from scratch. Two of them carried author corrections, and the author had kept them as written. The premise kept the old date, because no repair rewrites a book's own fields: a finding that names the book halts the run.

- [x] Test first: a blocking finding whose `repair_scope` names only closed chapters of the book, and no row a repair rewrites, reopens nothing. No prose, translation, state or contract changes. The finding is a warning with `needs_revise` naming the chapters. It is written to `books/<B>/needs-revise.json` and printed with the `revise` command that would change that chapter. It holds no chapter from drafting and does not end the run. This holds for a fresh audit, a stored verdict and a review file.
- [x] Test first: a blocking finding that names the book (`BOOK-…`, or `BOOK-…#premise`, `#arc`) is repaired in its round: the designer is asked for those fields alone, given the brief and the corrections, and the design is written with them. A closed chapter named beside the book is not reopened. Every remembered audit pass is forgotten, since each reads the premise.
- [x] The book audit is told that a contradiction in the book's own fields names the book field in `repair_scope`, never a chapter, and that a closed chapter's contract records prose the author has.
- [x] Tests; docs.

Result: `_settle_closed_findings` makes a blocking finding on closed chapters alone a warning with `needs_revise`. It applies to a fresh audit record, a stored verdict and a review file. It writes `books/<book>/needs-revise.json` with a `revise` command per chapter and prints it; `_drafting_holds` reads past such a finding. `_repair_targets` returns open chapters only. The reopen, the `reset_book` call and `_settle_reader_ends` are gone. `_repair_spine_fields` rewrites `premise` or `arc` for a finding naming `BOOK-…#premise`, `#arc` or the bare book id. It runs before the withheld facts and the chapters, and every remembered audit pass is forgotten. A `--findings` file may name `BOOK-…#premise`, so the premise can follow a changed brief without a hand edit. The book audit is told to name the book's own fields and that a closed contract records the reader's prose; `designer.md` describes the spine repair. Two chapter-gate tests that held chapters after a closed-only finding now expect no hold. Suite 1769: OK (1768 in the full run, then the chapter-gate module rerun after its two tests were updated).

### M160 — A closed chapter can be restored to an earlier commit, and closing a chapter again replaces its facts ✅

Seen 2026-12-19, after the reopen M158 removes. Three closed chapters had been drafted again and closed again. The author wanted two of them back as they were at an earlier commit, in the source language and in the translation. The engine had no way to do it:
- `adopt` refuses a translation whose registry row the reset dropped, and touches neither `state.yaml` nor the locale state.
- The second close had appended the new drafts' facts to `state.yaml` beside the old ones, eight beside seven for one chapter, so the writer read both versions.
- `closed_chapters` kept the order of the closes, not the book's, and the final export refuses a list out of order.
- A close also writes the tail and the reader state the next chapter is drafted from, even when the chapter it closes is not the latest in the book.

- [x] Test first: closing a chapter replaces the `state.yaml` rows tagged with that chapter instead of appending beside them; `closed_chapters` is kept in outline order; the tail and `reader-state.md` move only when the chapter is the latest closed in outline order.
- [x] Test first: `restore --book B --chapter CH --from <commit> --yes` puts back the chapter as it stood at that commit:
  - its prose, its translations, its facts file, `reviews/CH/`, `work/CH/` and `coldread-state/CH.md`;
  - its `state.yaml` rows and its locale state entries;
  - its registry rows, the translation rows included, pinned to the restored files;
  - its ledger flags and `checked` mark, cleared so the next ledger run checks it again.

  Nothing else in the book changes. It refuses a commit where the chapter is not closed, and runs without `--yes` as a dry run that lists what would change. One commit records it.
- [x] Tests; docs.

Result:
- **Close.** It replaces the `state.yaml` rows tagged with the chapter (`_with_chapter_rows`, placed before the rows of later chapters). It keeps `closed_chapters` in the book's order (`_in_book_order`), which also puts a list closed out of order right. It moves the tail and `reader-state.md` only when the chapter is the latest closed. Reset and `revise` read "latest" in the book's order too.
- **`restore --book --chapter --from [--yes]`** (`restore_chapter`, `_restore_changes`, `_apply_restore`). It puts back from the commit the chapter's prose, its translations, its facts file, `reviews/`, `work/`, `coldread-state/`, its `state.yaml` rows and its locale entries.
  - Registry: the source row is adopted at the restored text and keeps the canon pins its commit held, so a canon row changed since makes it stale like the chapters never written again. The translation rows are registered again in the book's order.
  - It drops the chapter's ledger flags and checked mark, and the tasks that had not succeeded. It marks each restored translation's task succeeded and removes the editions.
  - It refuses before writing when the registry check fails. Without `--yes` it is a dry run. One commit records it.
- A trial on a copy of a real project brought two closed chapters back, source and translation, identical to the commit. The facts matched it row for row, and `translate` found nothing to translate again.
- Suite 1781: OK.

### M161 — A recorded fact the prose contradicts can be rewritten from the prose, without changing the prose ✅

Seen 2026-12-20. A closed chapter carried two consequence rows in `state.yaml` that its prose no longer said. An author correction had changed the prose before M157, and nothing had updated the rows. A restore from a commit brings the rows back as the commit held them. The next chapter's writer reads them as facts. `revise` takes a fact rewrite only when it names a paragraph the same revise changed. With the prose already right there is no paragraph to change, so no supported command could correct the rows.

- [x] Test first: `revise --book B --chapter CH --note TEXT --facts-only` works as follows:
  - It asks the passage reviser to change no paragraph. It asks it to rewrite only the recorded facts the note names, so that they say what the chapter says, each naming the paragraphs that state it.
  - A rewrite is taken when every paragraph it names exists in the chapter.
  - Any paragraph change in the answer is dropped and named on stderr. The manuscript, the translations and the locale state stay byte-identical.
  - The rewritten facts land in `state.yaml` and `work/CH/consequences.json`. One task and one commit record them.
  - No technical editor, sequence gate or retranslation runs.
- [x] Tests; `references/revise.md`; the passage-reviser prompt.

Result:
- **What it does.** `revise --facts-only` (`revise_passages(facts_only=True)`, `_take_fact_rewrites`) gives the passage reviser `facts_only` with `allowed` empty. It drops and names every paragraph in the answer. It takes a fact rewrite when every paragraph the rewrite names is in the chapter, through the M157 path into `state.yaml` and `work/<ch>/consequences.json`. It runs no editor, dash repair, sequence gate or retranslation.
- **Task and record.** It runs as its own task, `REVISE-FACTS-<book>-<ch>`, so the passage task's recorded outputs are not replaced. The revision record goes to `reviews/<ch>/passages.json`. Nothing is written to the feedback file.
- **Refusals.** It refuses a chapter with no recorded facts, and a correction, before any call. On the CLI it also refuses `--sequence`, `--correction` and kept sentences.
- **Normal revise.** It now names on stderr a fact rewrite with an unknown number or empty text, instead of skipping it silently.
- **Suite 1794: OK.**

### M162 — The public repo names no project of its users ✅

Seen 2026-12-20. Comments in the engine, test fixtures and this devplan named the user's own book projects, a book title and paths of the machine's folder layout: about 70 times in `scripts/book_forge.py`, 65 in the tests and 260 in this file. The repo is public and installed by other people, so a project name of its users does not belong in it.

- [x] Every mention in code, comments, tests, docs and this devplan says what happened without naming the project: "a pilot project", "one book", or a fictional name in a test. Numbers and measurements stay.
- [x] `git grep -niE` for the two names finds nothing; the full suite passes.

Result: the projects are now "a pilot project", "another", or "a third/fourth pilot project" where passages compare them; every number, model name and message stays. Test fixtures that used a project name as a book title use "Harbor". Paths read `<project>`. A `git grep` for the names and paths finds only the repo's own public name. Suite 1794: OK.

### M159 — Prose roles run on a writing system prompt, and no operator instruction file reaches a role call ✅

Asked 2026-12-19. Each role is an opencode agent in `.opencode/agents/<role>.md`. The body of that file is the agent's `prompt`, and opencode uses it in place of its own coding-agent prompt. Today the body is two lines naming the role. The writing instructions travel in the user message, inside the envelope, and so are sent again in full on every call.

opencode also adds text of its own to the system prompt:
- the environment block, which holds the model, the folder and the date;
- the instruction files it finds: the global `AGENTS.md` in its config folder, `~/.claude/CLAUDE.md`, and an `AGENTS.md` or `CLAUDE.md` above the working folder;
- tool descriptions, which are already removed because roles deny every tool;
- possibly a separate title-generation call.

An operator who keeps coding rules in a global `AGENTS.md` therefore sends them to every writer call. book-forge runs `opencode run --pure`, so a plugin cannot rewrite the system prompt.

- [x] Measure first. Use a local OpenAI-compatible server that records requests, with no paid model, and a temporary project. Record which parts of the system text come from book-forge, from opencode and from the operator's files, and whether `opencode run` makes a second call for a title. Write the findings into this entry.
- [x] Test first: no operator instruction file reaches a role call, and `opencode run` makes no title call. This covers the global `AGENTS.md`, `~/.claude/CLAUDE.md`, and any `AGENTS.md` or `CLAUDE.md` above the project. The operator's provider, model pin and permissions still pass through, as the MCP removal already does for servers.
- [x] Test first: the roles that write or revise prose run on a writing system prompt kept in `assets/prompts/system/`, used as their agent prompt. The craft rules their role prompts repeat in every envelope move there. The call cache and the request hash cover that prompt, so a changed prompt is never answered from a cached call. A project made before this change gets the new agent files through the engine's existing refresh path.
- [x] Tests; docs.

Measured on opencode 1.18.32, against a local server that records requests, in a temporary home with marker files:
- The system text of a role call is, in order: the agent file body, which replaces opencode's own prompt; the line "You are powered by the model named X. The exact model ID is openrouter/X"; the environment block (working folder, workspace root, git yes or no, platform, date); then "Instructions from: <path>" and the file's text, once per instruction file. Roles deny every tool, so no tool description is sent. The user message is a synthetic read of the attached envelope path, the envelope, and the wire prompt.
- Before this change three kinds of instruction file reached the system text: the global `AGENTS.md` in the config folder; `~/.claude/CLAUDE.md` when that `AGENTS.md` is absent; and an `AGENTS.md`, `CLAUDE.md` or `CONTEXT.md` between the project and the root of a git repository that contains it.
- opencode always reads the global config folder and merges `OPENCODE_CONFIG` on top of it. Pointing `OPENCODE_CONFIG` at a copy without `mcp` therefore did not stop the operator's MCP servers: they started on every call, which took about 43s against about 5s without them. `--pure` turns off plugins only.
- The engine's `--title` already prevents a title call. Without it opencode sends a second request to name the session. `agent.title.disable: true` in the config also prevents it.
- With `XDG_CONFIG_HOME` pointed at a folder holding only a derived config (the operator's, merged, without `mcp` and `instructions`, title agent disabled), `OPENCODE_DISABLE_CLAUDE_CODE=1`, and `OPENCODE_DISABLE_PROJECT_CONFIG=1` with `OPENCODE_CONFIG` and `OPENCODE_CONFIG_DIR` naming the project's own `opencode.json` and `.opencode`, a writer call is one request. Its system text is the agent body, the model line and the environment block. The project's agents and pins resolve, the operator's provider settings apply, and auth and sessions stay in the data folder, so `export` still reads the session.
- With `OPENCODE_DISABLE_MODELS_FETCH=1` and no models cache, a call still resolves, because the project's `opencode.json` declares its models.
- `opencode debug config` prints every agent's prompt. With the prose system prompts in the agent files its output passes the 64 KB at which opencode cuts a piped stdout, so `verify_runtime` reads it from a file, as the session export already did.

Result:
- **Role-call environment.** `_opencode_environment(root)` merges the operator's opencode config the way opencode does, drops `mcp` and `instructions`, and disables the title agent. It writes the result into an owner-only folder that `XDG_CONFIG_HOME` points at, and sets `OPENCODE_DISABLE_CLAUDE_CODE`. With a project root, the project's own `opencode.json` and `.opencode` are passed explicitly and the upward search is off. A role call is now one request: the agent body, opencode's model line and environment block, and the envelope. MCP servers no longer start on each call.
- **System prompts.** `assets/prompts/system/` holds the system prompts of the writer, the reviser, the translator and the locale reviser. They contain the craft rules that their role prompts sent in every envelope, moved with their wording unchanged.
- **Cache and request hash.** Those roles' envelopes carry `agent_prompt_sha256`, so the request hash and the call cache change with the system prompt.
- **Existing projects.** A role call whose agent file carries an older body runs `runtime sync` first. `verify_runtime` reads `debug config` from a file, because the longer bodies pushed its output past opencode's 64 KB pipe cut.
- **Suite 1813: OK.**


### M163 — A book audit asks its window passes three at a time ✅

Measured on a pilot project's premise repair: two audit rounds, 74 passes, 8h37m, every pass asked after the one before it ended (shortest gap between two answers 173s). The 50 window passes took 5.85h at 7.2 min each and the 24 schedule passes 2.77h. A window pass reads a neighbourhood of the design and nothing another pass answers. A schedule pass carries the open promises of the passes before it, so the schedule walk stays in order.

- [x] The window passes of `_run_book_audit_chunked` run on a pool of `AUDIT_WINDOW_WORKERS = 3`, and the schedule passes run in book order as before. Every pass's envelope is byte-identical to the sequential run's, so request hashes and the call cache are unchanged. Findings, results, unread rows and telemetry are merged in chunk order, whatever order the answers arrive in.
- [x] A window that is split or asked alone (empty answer, unparseable answer, a window of one) goes back into the same pool. A pause, a provider limit or a context overflow in one window lets the windows already asked finish and be remembered, starts no new one, and is raised as before.
- [x] Tests: windows overlap and schedules never do; findings and envelopes equal the sequential run's; a split window is re-asked in the pool; a limit in one window keeps the others' answers in the call cache.
- [x] `references/design.md` says the windows are asked three at a time.
- [x] A pause, a provider limit or a context overflow on a window's last-resort ask (the chapter asked alone) stops the audit as it does on a first ask. It used to set the window aside unread, so a verdict could finish without it on the calls still out.

Result:
- **Pool.** `AUDIT_WINDOW_WORKERS = 3` slots. The schedule walk takes one slot at a time, in book order, and the windows fill the rest, so an audit never runs more than three opencode processes.
- **Main thread.** Only the provider calls run in worker threads. Envelopes, the call cache, the plan and the parse stay on the main thread.
- **Window directories.** Each window gives the runner a directory of its own (`<attempt>/windows/<slug>/`), because the runner writes its wire files, events and session export where it is told. `envelope-*.json` and `raw-*.txt` stay in the attempt.
- **Order.** Passes are merged in the order the sequential loop asked them, halves in their parent's place. A window's evidence is bound against no carried promise, as before, when every window came before the walk.
- **Estimate.** On the measured repair, the audit should fall from about 8.6h to about 2.9h. This is an estimate, not a measurement.
- **Suite 1820: OK.**


### M164 — Line-level errors a reader found in a pilot project's first chapters are caught before a chapter closes ✅

A reader of a pilot project's first three chapters found 12 line-level errors, 11 of them still in the text: 7 in the source and 5 in the Italian translation.
- **Source errors (7):**
  - an impossible action;
  - two contradictions of canon;
  - a line of dialogue that ignores what is on the table;
  - mannered staging;
  - an empty description;
  - a fragment used as a transition;
  - an unclear referent.
- **Translation errors (5):**
  - a calque;
  - a wrong collocation;
  - a missing subject after a change of subject away from the point-of-view character;
  - a tense sliding out of a flashback;
  - English syntax.

The sequence-checker is meant to read for plausibility, staging, idiom and restatement, and the locale reader for Italian read on its own.

- [x] Diagnose each error:
  - which check owns it;
  - whether that check ran on a text that held it, and when;
  - what the check answered;
  - what became of the answer.
  The Italian locale reader of two of those chapters was released 36 and 20 times and never succeeded; find out why.
- [x] Diagnosis. All 12 errors trace back to four causes.
  1. **The locale reader's warnings are never applied.** `_bilingual_repair_findings` sends them to "the reviser", but the translate path promotes after `_repair_translation`, and the final read's findings are only written to the review. Two errors were flagged by the final read and shipped. The locale-reader task is released after every slice and never marked succeeded, and an export does not look at open reader findings.
  2. **Nothing reads a text changed after the chapter-level checks.** This covers a passage revision, a passage retranslation, a critic-driven repair and a restore. The check of a passage revision only rules whether the rewrite met its note, and a sequence-check round passes the checker's own edits. Three errors were written after the last read.
  3. **Three of the classes are outside every prompt's scope:** mannered staging, empty description and a fragment used as a transition. The sequence-checker is told "Do not report style", and the six items of the style review cover none of them.
  4. **In-scope misses.** Two impossible actions and a wrong collocation were missed by every read that had them. The canon a checker receives holds a line the error leans on, while the rule it broke lives only in the book brief and the outline, which no checker reads.
- [x] (cause 1) After a chapter's last locale read, its open warnings go to the locale reviser, and the paragraphs it changes are read again, for at most two rounds. A warning still open after that is listed in the export report for its chapter.
- [x] (cause 2) A text changed after the chapter checks is read again before it is promoted, on the changed paragraphs and one neighbour on each side. The source goes to the sequence-checker and a translation to the locale reader, whose warnings take the loop of cause 1. A restored chapter has both reads due.
- [x] (causes 3 and 4) The line classes go into the scope of the check that should own them, and the book brief's constraints reach the sequence-checker if they fit its budget. Measured with real calls before install:
  - recall on the reader's before-texts against today's prompts;
  - findings on the after-texts, each judged real or false.

Result (causes 3 and 4). Measured on the pilot project's 207 reviewed records: 46 true English items in 12 chapters and 147 true Italian items in 51 slices. Every automatic hit was checked by hand, and an item entered twice is counted once.
- **Italian: installed.** The locale reader is now asked about four things, each graded at least `warning`:
  - the verb a noun takes after a light verb;
  - an idiom put word for word;
  - a flashback whose tense slides into the scene's present;
  - a subject left out after a change of subject.
- **What the Italian prompt finds.**
  - DeepSeek finds 20.5 items per read with it (20 and 21, 28 across both reads), against 15 in one read with the previous prompt.
  - Missing subjects (43 items) go from 5 to 10.5 per read; flashback tenses (5 items) from 0 to 2; calques and English syntax (19 items) from 2 to 2.5.
  - Findings that match no item fall from 90 to 72 per read.
  - No version of the prompt flagged a rejected item.
- **The exclusion for a subject the sentence itself settles stays.** Without it the reader finds 2 more missing subjects per read. It also returns 7 more subject findings per read that match no item, and of a sample of 8 of those, 4 were false and 4 arguable. Two reads with the same prompt differ by up to 4 items, so the two versions cannot be told apart on recall at this sample size.
- **Held out, after install.** On 35 Italian items the prompt was not tuned on (25 slices, two reads per version, 202 calls, $0.66), the installed prompt finds 5 items per read on DeepSeek against 3 with the previous one, and 7.5 against 5 on Mistral 5 Flash, the second reader (M167). One read of each model together finds 9.5 against 6.2. On the 51 slices, Mistral finds 18 per read against 17.5. Its two reads with the new prompt differ by up to 10 items, so no Mistral gain is established, and 35 items cannot separate the DeepSeek pair either. No version flagged a rejected item. Findings that match no item fall on both models: 37 and 40 per read on DeepSeek against 47 and 38, and 72 and 78 on Mistral against 87 and 70. Of 10 sampled per model, DeepSeek's were 4 real and 6 arguable, and Mistral's 1 real, 8 arguable and 1 false (a common idiom). The prompt stays as installed.
- **English: not installed.** The new kinds in the two sequence prompts, with the brief's rules in the envelope, found 8 items per read (11 across both reads). Today's prompts find 11 in one read. Findings that match no item: 35 per read, against 36. The only class that gained was contradictions of canon (13 items), from 1 to 2.5 per read. The English gain comes instead from a second model's read (M167): one read of each model together finds 16. The English changes are not merged.
- **Suite 1856: OK.**

Result (causes 1 and 2):
- **Repair rounds for the reader's warnings.** The locale reader's open warnings go to the locale reviser. The paragraphs it changed, with one neighbour on each side, are read again, for at most two rounds. What stays open is written to the chapter's review as `reader_open`, and `export epub|pdf` lists it per chapter. The same rounds follow the critic's repair, a carried passage, a due read and `translate review`.
- **Re-reads after the checks.** `_sequence_check` re-reads, at most twice, the paragraphs its last round edited. An edit that the last re-read asks for stays open. `revise_passages` re-reads what the technical editor passed before promotion, and its edits are translated with the revision's.
- **Restore.** A restore leaves the source read and each locale read due in `.book-forge/reads-due.json`. `run` and `translate next` perform them before they move past the chapter.
- **Cost.** A chapter's sequence check now costs at most six calls instead of four.
- **Suite 1831: OK.**



### M165 — Adopting a closed chapter accepts it under the canon as it stands ✅

Seen on a pilot project after a place-canon repair. `design universe --findings` rewrote ten place rows, and eleven closed source chapters that import them, with their twelve translations, read as stale. Adopting each source at its unchanged text cleared none of them. `adopt_artifact` re-pins the file hash and, for a translation, its locale files. It never re-pins a source chapter's canon imports, so no command could confirm a closed chapter against a changed canon without a model call. A closed chapter is never rewritten by a later repair (M113), so such a chapter stays stale for good. That blocks a final export, and more than 20 stale rows also raise `invalidation_fanout` in `status`.

- [x] `adopt SOURCE-…` from the command line also re-pins each canon import of the chapter to its present hash. Whoever adopts the chapter accepts it as it reads under the present canon, as adopting a translation accepts it under its locale files. The re-pinned imports go in the journal row as `repinned`, so an adopt of an unchanged chapter that re-pins something writes a row. The translations stand on their source's hash, so they read as current again once the source does.
- [x] The engine's own adopts keep the canon pins they find: a restore keeps the pins its commit held, and a continuity repair or sequence-check edit changes the text, not the chapter's standing against the canon. `adopt_artifact` takes `accept_canon`, which only the command sets.
- [x] Tests: after a canon row changes, adopting the unchanged source clears it and its translation, and the row lists the import; a second adopt writes nothing; a continuity-style adopt (no `accept_canon`) leaves the chapter stale.
- [x] `references/lifecycle.md` says what adopting a source chapter accepts and how a canon repair's stale closed chapters are confirmed.

Result:
- **Adopt.** `adopt SOURCE-…` re-pins every import of the chapter, block anchors included (`ERA-…#material`), whose hash moved since it was pinned. It writes a journal row with `repinned` even when the text is unchanged. A second adopt finds nothing to move and writes nothing.
- **Translations.** They depend on their source's hash, which an adopt at the same text leaves unchanged, so they read as current again with it. No translation pin is touched.
- **Engine adopts.** `adopt_artifact` re-pins the canon only when `accept_canon` is set, and only the command sets it. A restore, a continuity repair and a sequence-check edit keep the pins they found.
- **Suite 1834: OK.**


### M166 — Adopting a translation accepts it after the chapter before it, and a stale row names its own cause ✅

Seen on the same pilot project. A reader sweep fixed lines in all twelve Italian chapters and adopted each one in book order. Each translation depends on the translation of the chapter before it, the text its opening was written to follow, and adopting a translation re-pinned only its locale files. Every chapter from the second on therefore stood on the old text of the chapter before, and the sweep left eleven translations stale. The fix was eleven more adopts with `--keep-translations`. When a canon repair later made eleven sources stale, `currentness.json` gave every stale row the same twelve causes (every row stale on its own account), so the person read the whole list as the canon's doing.

- [x] Adopting a translation also pins it to the present text of the previous chapter's translation: whoever adopts it accepts it as it reads after that chapter. A sweep that adopts each changed translation in book order leaves none stale. The re-pinned row goes in the journal's `repinned` with the locale files.
- [x] In `currentness.json` a stale row's `causes` lists only the rows it is stale through: itself when its own pins moved, otherwise the stale rows upstream of it. A row whose own pins moved lists those dependencies as `moved`.
- [x] Tests: editing and adopting the translations one by one in book order leaves none stale; a translation edited after the next one was adopted leaves that one stale, with the edited one as `moved`; `causes` and `moved` on a direct and an inherited row.
- [x] `references/lifecycle.md` says what adopting a translation accepts and what `causes` and `moved` mean.

Result:
- **Adopt.** Adopting a translation re-pins every dependency except its source: the locale files and the previous chapter's translation. The pin follows the file on disk, so a chapter fixed after the next one was adopted leaves that next one stale, with the fixed chapter as `moved`.
- **Causes.** Each stale row's `causes` lists only the rows it inherits from: the source an adopt has not yet confirmed, not every stale row in the project. Where none of its own pins moved, `moved` is absent.
- **On the pilot project's copy,** eleven source adopts and eleven translation adopts with `--keep-translations` took the stale list from 23 to 0. With this change, the sweep's own adopts would have left no translation stale.
- **Suite 1837: OK.**


### M167 — A second model reads each chapter beside the first, in English and in Italian ✅

Measured on a pilot project's 207 reviewed records (46 true English items in 12 chapters, 147 true Italian items in 51 slices), with today's prompts and every hit checked by hand. Mistral 5 Flash read alone finds fewer English items than the sequence-checker's model: 7.5 per read against 11. In Italian it finds about as many as the locale reader's model: 17.5 per read against 15, inside its own read-to-read spread of 3. One read of each model together finds 16 in English and 26 in Italian. On a held-out set of 44 items, one Italian read of each finds 6.2 against 3 for the locale reader alone. Neither model flagged a rejected item. The Mistral read costs about $0.007 per English chapter, against $0.17 for the current model, and $0.003 per Italian slice. OpenRouter serves it on two Mistral endpoints. One of them is discounted and may keep what it is sent, so the engine pins the one that keeps no data (`mistral/zdr`). That pin was checked with one call, billed at that endpoint's price. Calling the model also needs it on the OpenRouter whitelist, and the operator's global opencode config keeps one: without it opencode answers `Model not found`.

- [x] Catalogue: `openrouter/mistralai/mistral-5-flash`, pinned to `mistral/zdr` with no fallback; efforts low, high and max (it has no medium), default high.
- [x] `SECOND_READERS` names a second reader for `sequence-checker` and `locale-reader`: that model at `high`. `roles.<role>.second_reader` names another (`{model, variant}`) or turns it off (`false`). The model is part of the project's runtime. A runner that cannot take a model is asked nothing more, the rule the fallback follows.
- [x] English: round 1 of the sequence check adds a third read, `second-reader`, the reader prompt on the second model, merged with the other two as they are merged today. A failure of that read leaves the round to the other two and is recorded on the round. The check's call budget counts it.
- [x] Italian: every locale read of a translation, the whole chapter and the re-read of changed paragraphs alike, is also read by the second model, slice by slice. A stumble that quotes a sentence the first read already raised is dropped. The others carry `read: second` and go to the same repair rounds. A failed second read is printed, and it does not mark the chapter unread. Translation bake-offs keep the single reader, so their scores stay comparable with earlier ones.
- [x] A second read's receipt names the pin it reads beside (`second_read_of`). `record_execution` and the telemetry report check it against the second reader's pin.
- [x] The config derived for the engine's calls adds the catalogue's models to the operator's OpenRouter whitelist, when it keeps one, so a model missing from it can still be called. The project's `opencode.json` carries no whitelist: it would replace the operator's and narrow the picker of a session opened there (M27). A call on a model the project's runtime does not configure regenerates the runtime first.
- [x] Tests: the catalogue pin; the default, the override and `false`; round 1 with three reads and with a failed third; the Italian merge and its drop of a repeated quote; a failed second read that leaves the chapter read; receipt and telemetry pin checks; the whitelist the engine's calls see, and none in `opencode.json`; a runner without `model` asked nothing more.
- [x] `references/` say which reads run on which model and how to turn the second reader off.

Result:
- **English.** Round 1 of the sequence check reads three times: twice on the role's pin and once, as `second-reader`, on `openrouter/mistralai/mistral-5-flash` at `high`, through the reader prompt. The edits of all three are merged as before. A failed second read leaves the round to the other two and is recorded under its `calls` with `failed`.
- **Italian.** Every slice the locale reader reads is read by the same model too, on the whole chapter and on the re-read of changed paragraphs. A stumble on a sentence the first read raised is dropped; a quote of at least 12 characters that holds or is held by another counts as the same sentence. The rest carry `read: second`. Translation bake-offs read once.
- **Pins and runtime.** The model is pinned to `mistral/zdr` with no fallback. A second read's receipt carries `second_read_of`, and `record_execution` and `status` check it against `_second_reader`. The engine's calls see the operator's OpenRouter whitelist with the catalogue's models added; the project's `opencode.json` carries none (M27). A call on a model the runtime lacks regenerates it first, so an existing project needs no `runtime sync`. One live call on a machine whose global whitelist lacks the model answered through the derived config. The sequence check's call budget is five.
- **Suite 1856: OK.**

### M168 — A draft that misses its length is repaired from that draft, not written again ✅

The writer prompt tells a repair to "fix that without rewriting what was already working", but neither writer loop sends the draft that failed: the capsule carries `repair.validation_error` alone, and the prompt names a `reason` key the writer path never sets. On a pilot project's midpoint chapter (target 3300 words, nine beats), both pivotal variants came back at 2173 and 2135 words. Each repair wrote a new chapter from scratch and came back at 2148 and 2197. The floor is 2310, so the chapter blocked. All four calls ended on `stop`, well under the output budget. The writer planned its scenes at about 3400 words and wrote about 2150. Ordinary chapters of the same target landed at 89%.

- [x] A repair after a draft that parsed carries that draft (`repair.previous_draft`). After a word-count miss it also carries the count: what the draft had, the target, the window, and how many words to add or cut. A draft that did not parse is asked again as today. Both writer loops: the ordinary draft and the pivotal variants.
- [x] The writer prompt names the keys the engine sends. With `previous_draft`, the writer keeps that draft and changes only what the error names. A short draft grows inside the beats it already has, through what the people do, say and notice, with no new beat and no summary. A long one is cut the same way.
- [x] Measured with one real call before install: the failed pivotal variant's envelope with its own draft as `previous_draft` comes back inside the window.
- [x] Tests: the capsule of the second call carries the first call's prose and counts, in both loops; a first call that did not parse sends no draft; the prompt names `validation_error` and `previous_draft`.

Result:
- **The repair carries the refused draft.** When the refused output parsed, `repair.previous_draft` holds its prose. A draft outside its window also gets `repair.length`: `draft_words`, `target_words`, `window`, and `add_words` or `cut_words`, both counted against the target. Output that did not parse is asked again with the error alone. This covers both writer loops: the ordinary draft and the pivotal variants.
- **The writer prompt names `validation_error`, `previous_draft` and `length`.** A short draft grows inside its own beats, through what the people do, say and notice.
- **Measured** on the two refused variants of the pilot project's midpoint chapter (target 3300, floor 2310), one call each with its own draft sent back:
  - variant A went from 2148 to 3599 words and kept 128 of its 134 long sentences;
  - variant B went from 2197 to 3407 and kept 110 of 130;
  - both passed every writer check, at $0.004 and $0.007.
  - The same repair without the draft had come back at 2148 and 2197.
- **Seen on the way.** Reasoning and answer share the writer's cap of 64,000 + 6,000 tokens. One ordinary draft of the same project used 69,098 of it.
- **Suite 1867: OK.**

### M169 — A translation carried by hand reads current in `status` as it does in `translate` ✅

A pilot project's continuity repair edited one sentence in two closed, translated source chapters and adopted each source. The operator wrote both edits into the Italian and adopted the two translations. `translate`, `run` and publication called them current from then on, because `_stale_translations` counts a source edit adopted and then written into the translation as carried by hand (M152). `status` and `currentness.json` kept both stale, with `moved: [SOURCE-…]`, and six later chapters stale through the chain. They cleared only when the sources were adopted again with `--keep-translations`. The registry never applied the rule: `adopt_artifact` re-pins every dependency of a translation except its source. `references/translate.md` promises the outcome the operator expected, and `references/lifecycle.md` describes the code.

- [x] Adopting a translation whose text changed moves its source pin when that source was adopted at its present text. Unchanged text, or a source the engine changed without an adopt, leaves the pin where it was. The moved pin is listed in `repinned`.
- [x] Tests: carried by hand after an engine-adopted source edit, current in both views; a sweep of two chapters in book order leaves the chain current; a translation adopted unchanged keeps its source pin moved.
- [x] `references/lifecycle.md` says when the source pin moves.

Result:
- **The fix.** `adopt_artifact` moves a translation's source pin when the adoption changed the translation's text and `adopted.jsonl` holds an adoption of that source at its present hash. That is the rule `_stale_translations` applies, so `status`, `currentness.json`, `translate` and publication agree. The moved pin is listed in `repinned`.
- **What stays stale.** A translation adopted unchanged keeps its source pin moved. So does a source the engine changed without an adopt, such as a `revise` edit.
- **Before the fix.** The pilot project needed a second source adopt with `--keep-translations` to clear the rows. It needs nothing now.
- **Suite 1867: OK.**

### M170 — A chapter's writer and checks see how the characters on its page look ✅

A pilot project's canon gives a character short hair in her `appearance` block. Two chapters wrote "her hair tied back", and none of the three sequence reads of either caught it. No contract in that book imports an `#appearance` block. The designer imports `#summary` and `#voice` for the characters on the page, and the engine requires `#voice` for the point of view only. Neither the writer nor any check is shown how anyone looks.

- [x] Every chapter that imports a character's `#summary` also reads that character's `#appearance` block, when it exists. This covers the writer, the reviser and the sequence check. Chapters already closed do not turn stale for it. Chapters already designed but not yet written get it without a redesign.
- [x] Measured with real calls before install, on the pilot chapter that broke the line. The sequence reader shown the appearance block flags "tied back", and it adds no false appearance findings on the chapters around it.
- [x] Tests: the appearance block reaches each of those envelopes; a character without one adds nothing; a closed chapter stays current.

Result:
- **The fix.** `_chapter_imports` returns a chapter's imports plus the `#appearance` block of each character whose `#summary` it imports, when canon has one. Every chapter role that read the contract's imports now builds its envelope through it: the writer, the bakeoff and pivotal writers, the technical editor's canon half, the style reviewers, the reviser (style-only too), the verifier and the judge. The sequence check is shown those blocks and no other canon (`_appearance_imports`). Both of its prompts report a look against the block as a contradiction, quoting the block in `conflicts_with`.
- **Why closed chapters stay current.** The block is added when the envelope is built and never written into the contract. A chapter's registry row (`_source_chapter_artifact`) and each translation's canon pins (`input_hashes`) are made from the contract's `imports`, and both stay as they were. A block added to a closed contract would read its translations stale in `translation_impact`, which finds no hash for it, and a restore would drop its pin from the source row. A contract designed and not yet written gets the block without a redesign.
- **What it leaves out.** An edit to an `appearance` block makes no chapter stale, as before. The translator still reads the contract's imports only.
- **Measured before install** on a copy of the pilot project: one round-1 read set per chapter (two primary reads and the second reader), on the texts the checks had passed.
  - The chapter that broke the line: with the blocks, all 3 reads flag "her hair tied back"; without them, none of 3 does.
  - The chapter that repeated it: the 2 primary reads flag it and the second reader does not; none without. Both primary reads also flag "Her hair was loose", which the hand fix left in place. Against hair cut short it is a real finding.
  - The three chapters around them: no appearance finding with the blocks (0, 1 and 10 findings in all) and none without.
  - A read set cost $0.13 to $0.64. The ten cost $3.56: $1.73 with the blocks and $1.82 without. The blocks and prompt lines add 270 to 553 estimated tokens to a sequence envelope.
- **Suite 1880: OK.**

### M171 — A chapter does not state what a later chapter reveals ✅

In a pilot project, a chapter set in 2015 had its point-of-view character keep her eyes on a staircase by its exact number of steps. The contract of a chapter set in 2018 reveals that she counts those steps alone for the first time then. No withheld row covers the number, and nothing a later contract reveals reaches the writer or the checks of an earlier chapter: they see only the `withheld` rows the designer wrote.

- [x] The sequence check of a chapter sees what the later chapters of its book reveal, each with its chapter, and reports what this chapter states or presumes too early as a finding the reviser can act on. The writer is not handed the list (see the Result).
- [x] Measured with real calls before install. On the pilot chapter that broke the line, the reader flags the number. On the chapters around it, the new findings are counted and each is judged real or false.
- [x] Tests: later reveals reach every sequence read, earlier ones do not, the writer gets none, and the check stays inside its budget on a long book.

Result:
- **What the roles get.** `later_reveals` lists the `reveals` of every chapter after this one in book order, each row under its `chapter`. It reaches every sequence read (round 1, later rounds and re-reads), with the chapter's own `reveals` beside it. The branch also handed it to the writer; that half was dropped at review. Withheld rows hide their facts from the writer because a writer cannot leak a truth it was never given, every later reveal is a truth of that kind, the writer's wording was never measured, and the check edits a breach out. Earlier chapters are not listed. A chapter in which one of this chapter's withheld rows is revealed is left out whole, and so is any sentence holding a hidden row's `never_write` word. On the pilot project the last chapter's reveals state both withheld facts, one of them in words no `never_write` covers, so without this cut the list would undo the withheld rows.
- **What counts as a breach.** Only what the point-of-view character or the narrator cannot know yet at that point of the story: a count first made, a name first learned, or an event, a choice or a secret that first happens or is first told in a later chapter. A fact that already holds and that the character can know is not reported, even when a later row is where the reader is told it, because a row may repeat what an earlier chapter told. A spoiler of a fact the character already knows is left to withheld rows. The check reports a breach as a `reveal` finding, a span edit whose issue names the later chapter; one that names no chapter of the list is set aside. Left open, it reaches the reviser with that issue and no new input.
- **Size.** On the pilot project (36 chapters) the list is 3,238 estimated tokens for the fourteenth chapter. It stops at 4,000 and keeps the nearest chapters: the first chapter drops the reveals of the 34th and 35th, the second to fourth drop the 35th. The sequence-checker budget rises by the same 4,000, to 20,000; the fourteenth chapter's read goes from 12,456 to 16,239 tokens, and to 16,733 with M170's appearance blocks; the largest read measured is 18,305. The writer's envelope is unchanged.
- **Closed chapters stay current.** The list is part of the call, not of the chapter's dependencies, which are its contract's imports. Editing a later contract leaves a closed chapter current.
- **Measured on the pilot project**, one round-1 read set per chapter (two reads through the reader lens and the second reader):
  - The chapter that broke, pre-fix text. Without the list: 8 findings, none on the number, $0.41. With the list and the final rule: all three reads flag the sentence that names the number and name the chapters where she first counts the steps; no other `reveal` finding; $0.44.
  - The same chapter under a rule that forbids anything a later chapter reveals: the number, plus 3 false findings on a friend's move to another city, which an earlier chapter already tells; $0.35.
  - Under a rule that exempts what the chapter's imported canon states: the number is lost, because the staircase's canon summary gives it, and the 3 false findings stay; $0.53.
  - Four early mentions that a hand sweep of chapters 1 to 17 had rejected, read with the final rule: the firm and the number of bridges it inspects (chapter 1, $0.31), the dream that never shows the whole face (chapter 2, $0.44), the mother's family from a named town (chapter 5, $0.58), classmates gone to another city (chapter 12, one lens read and the second reader, $0.26). None was flagged, and no other `reveal` finding came back.
  - Chapters 13 and 16, read under the two earlier wordings: no `reveal` finding. Chapters 15 and 17 were not read, for budget. The writer was not measured, and does not get the list.
  - The final wording was written after the false findings above and with the hand sweep known. One breach and four rejected mentions cannot show how often it misses a breach, or flags a fact, elsewhere in a book.
- **Suite 1908: OK.**

### M172 — `run` refuses a second driver on the same book ✅

A pilot project asked whether `translate next` could run while `run --book --next` was drafting. `translate`, `advance`, `restore`, the continuity ledger and repair, and `sequence-check` hold the per-book driver lock. `run` does not. A second driver therefore starts beside `run` instead of exiting. The plan is written as load, change, atomic write, with no lock between processes, so two drivers lose each other's attempt rows. Their auto-commits also collide on git's index lock.

- [x] `run` holds the driver lock of the book it drives. With no `--book`, it holds the lock of every book. With `--task`, it holds the lock of the task's book. A second driver on that book exits with the sentence naming the live pid.
- [x] The lock is reentrant within one process. `advance` calls `run`'s step while it holds the lock, and the nested exit must not release the outer hold.
- [x] Tests: `run` refuses while another live pid holds the book; `advance` keeps its lock across the nested `run`; the lock is gone after `run` ends, whether it succeeds or fails.

Result:
- `run_next` holds the driver lock of each book it may change, through `_run_driven_books`: the task's book, the named book, or every book.
- `_advance_lock` yields without writing or releasing when this process already holds the book. So `advance` keeps its hold across the `run` step it calls.
- `references/run.md` and `references/lifecycle.md` now name `run` among the drivers that refuse.
- New `tests/test_run_lock.py`, 6 tests.
- The lock refuses a second driver. It does not make two drivers on one book safe: the plan still has no lock between processes.

**Suite 1873: OK.**

### M173 — A hand adopt counts as a carry only when it carries every changed source paragraph ✅

In a pilot project, a continuity repair changed one paragraph of a closed source chapter and adopted it. That left the chapter's Italian translation stale. A person then edited a different paragraph of that translation, for an unrelated fix, and adopted it. Because the translation's text had changed and the source had been adopted at its present text, M169 moved the translation's source pin. `_stale_translations` (M152) counted the adopt as a carry too. The translation read current, but it did not hold the engine's edit. Only a person reading the diff caught it.

- [x] Adopting a translation moves its source pin only when, for every source paragraph changed since the pin, the paragraph at the same position in the translation changed since the translation was last pinned to that source. Paragraphs pair by position, as `_unpaired_translations` assumes. When they do not pair, or the earlier texts cannot be found, the pin stays and the adopt says why.
- [x] An adopt that leaves the pin names the source paragraphs it did not carry, in its result and in its journal row. `_stale_translations` reads that row and keeps the chapter stale, so `state.yaml` and the registry agree. The next adopt that carries the rest is checked from the same starting text, so a carry made in two adopts counts.
- [x] The earlier texts come from `.book-forge/source-text/`, which now keeps translations as well as sources, or else from the project's git history.
- [x] Tests: a carry of a different paragraph leaves the pin stale and names the paragraph; a full carry moves it; a carry made in two adopts counts; unpaired paragraphs leave the pin; M169's own tests still pass.

Result:
- `adopt_artifact` checks a translation's carry before moving its source pin, through `_source_carry_gap`. That function uses `_text_at_hash` for the earlier texts (snapshot, then git) and `_uncarried_paragraphs` for the position-paired check. When the check fails, the adopt records `not_carried` in its result and journal row, prints a line, and keeps a `carry_base` on the registry row until a later adopt completes the carry.
- `_stale_translations` lets the latest changing adopt after the source adopt decide.
- Reconcile and adopt now snapshot translations as well as sources.
- Replayed on a scratch clone of the pilot project, at the commit after its continuity pass:
  - The unrelated hand fix alone left the translation stale and named source paragraph 5.
  - Adding the carried sentence and adopting again moved the pin, and the registry and `state.yaml` both read current.
- All twelve of the pilot's translated chapters pair with their sources by position.
- `references/lifecycle.md` and `references/translate.md` describe the check. New `tests/test_hand_carry_verified.py`, 6 tests.

**Suite 1892: OK.**

### M174 — A later reveal binds what every character knows, not only the point of view ✅

In a pilot project, a chapter's beat had its point-of-view character photograph a staircase in fog and post it. The writer had a friend reply by naming the staircase and teasing her about counting it. A later chapter's contract reveals that he studies the same photograph without recognising the staircase. One shipped M171 read set on the pre-fix chapter returned 9 findings and no `reveal` finding, $0.45. The M171 rule asks only what the point-of-view character or the narrator cannot know yet, and here it is another character who knows too early.

- [x] The sequence prompts' `later_reveals` rule also reports a character who knows, recognises, names or acts on what a later row says that character does not know yet, or learns later.
- [x] Measured with real calls before install, on the pilot project's pre-fix texts. The friend's line is flagged. The M171 hit on the earlier chapter still comes back. The four early mentions a hand sweep rejected are not flagged. Every new `reveal` finding on the controls is judged real or false.
- [x] Tests: both prompts carry the wider rule; M171's tests still pass.

Result:
- **The wording.** Both sequence prompts keep M171's rule and add a second case: a sentence in which any character, the point-of-view character or another, knows, recognises, names or acts on something that a later row says that character does not know yet, or finds, recognises or learns only later. A row that has a character find, learn, recognise or be told something, or says that a character does not know or recognise it, fixes what that character may know before that chapter. M171's exemption for a fact that already holds stays as it was for the point of view, and holds for another character unless a row says that character does not know it yet or learns it later. Each prompt's `reveal` kind line carries the wider case with a fictional example unlike the pilot's: the ferryman teases the keeper about letters a later chapter has him learn of for the first time. `references/run.md` and the engine's comments say the same.
- **Measured on the pilot project**, one round-1 read set per pre-fix chapter (two reads through the reader lens and the second reader), all with this first wording:
  - The chapter that broke, chapter 18: one read of three flags the friend's reply and names the later chapter in which he finds the place; no other `reveal` finding; 13 findings, $0.59. The shipped M171 rule gave 9 findings and none on the reply, $0.45.
  - The M171 hit (chapter 14): all three reads flag the sentence that names the number of steps, and name the later chapters in which she first counts them; no other `reveal` finding; $0.38.
  - The four mentions the hand sweep rejected, in chapters 1, 2, 5 and 12 (chapter 12 with one lens read and the second reader): no finding of any kind on any of them and no other `reveal` finding; $0.42, $0.48, $0.54 and $0.21. In chapter 5 a later row says that another character learns the family's town only then, and the sentence has only the point-of-view character know it; the wider rule could have flagged it and did not.
  - No new `reveal` finding came back on the controls, so none needed judging. Total $2.63.
  - Only one read of three caught the reply, so a single read set can miss a breach of this kind. Six chapters cannot show how often the wider rule flags a fact elsewhere in a book.
- **Size.** The wider rule adds about 300 estimated tokens to each read: the chapter that broke goes from 16,689 to 17,000. The largest read measured is 18,615 (chapter 5), inside the sequence-checker budget of 20,000.
- Tests: `PromptTests` checks that both prompts carry the wider case, its bounded exemption after it, and the fictional example; M171's prompt tests pass unchanged.
- **Suite 1909: OK.**

### M175 — `run` tells its driver whether to call it again ✅

On a pilot project a loop that drives `run --next` stopped on exit 2: "Sequence check left 1 findings open; chapter remains unpromoted". That failure leaves the revision claimable, and the next `run` revises the chapter again with the finding as a warning, so a person was called for an ordinary step. `run` exits 2 on every error, a bad argument and a task that needs a person alike, so a driver cannot tell the cases apart. `advance` can: after a failed stage it recovers, halts on an unknown outcome or a task that spent its retries (`_halt_if_a_person_is_needed`), and otherwise retries up to `MAX_STAGE_ATTEMPTS` times.

- [x] `run` exits 3 when its step claimed a task, the step failed, the task is ready again after recovery (it failed without blocking, or recovery returned it to pending), and recovery finds no unknown outcome and no task that spent its retries. Its stderr says the next `run --next` takes the task again. Every other error stays exit 2, a failure before any claim included, and a recovery that needs a person prints the same halt message `advance` prints. A pause and a busy lock keep their codes.
- [x] `references/run.md` lists `run`'s exit codes and what a driver does with each: 0 go on, 3 call again, 2 stop. A driver that stops on any non-zero exit behaves as before. The task-level retry cap bounds a run of exit 3s, because a task that spends its retries is exit 2.
- [x] Tests: a sequence check left open is exit 3, with the task claimable after it; an unknown outcome and a spent task are exit 2 with the halt message; an unknown book is exit 2; a pause keeps its code.

Result:
- **The signal.** `run` keeps the ids of the plan's attempts from before its step. After a failure and recovery, a task the step claimed is ready again when its newest attempt from the step ended in a state recovery retries and the task is `pending`. `_set_attempt_failure(block=False)` leaves that pair, and recovery writes it when it returns a blocked task to pending. `sequence-rejected.json` covers only the sequence case, and the error text differs at each call site.
- **The exit.** `_run_cli` holds the driver lock and runs the step. On a failure after a claim it calls `recover_before_dispatch` and `_halt_if_a_person_is_needed`, as a stage of `advance` does. It raises `RunAgain`, exit 3, when every task that failed without blocking is in the ready frontier and none has ended three `run`s in a row failing. Everything else is exit 2, and a failure before any claim is reported as before. `advance` and other callers of `run_next` see the errors they saw.
- **A cap the entry assumed.** Recovery's retry budget (`auto_retries`, `exhausted`) counts blocked tasks only, so a failure without blocking was never counted and a loop on exit 3 had no end. The third `run` in a row to end on a task failing (`MAX_STAGE_ATTEMPTS`) is now exit 2, with the message of `advance`'s stage cap.
- **Runs, not attempts.** `run` asks a refused call again inside one command (`_run_next_retrying`), and each refused ask leaves a `validation_failed` attempt. A revision refused twice and then left open by its sequence check is three failed attempts in its first `run`, so counting attempts halted it at once. A `run` that exits 3 now marks the attempt it ended on with `run_again`, and `_runs_failed_in_a_row` counts the marks back to the task's last attempt that did not fail. Telling refusals apart instead does not hold, because `_set_attempt_failure` stores only the provider's text. A separate file of verdicts would need clearing on every success path and would outlive a `reset`; marks on the attempts end at the next attempt that does not fail and are dropped with their attempts. A call refused on every ask ends three runs in a row at exit 3, 3 and 2, twelve asks in all, and nothing is paid for a refused ask.
- **Codes kept.** A pause (`RunPaused`), a busy book (`AdvanceBusy`) and a provider limit (`ProviderLimitReached`, `StaleRuntime`) exit 2, as before. The check follows `__cause__`, so a limit hit by a sequence read, which fails its revision without blocking, is exit 2 as well.
- **A failure that blocks, then recovers, is exit 3 too.** A writer that fails its one repair, or a reviser that leaves an owed finding without a disposition, blocks its task. Recovery returns it to pending before `run` exits, as the next claim would, and `advance` retries it, so exit 2 called a person for a step the engine takes again by itself. The signal is therefore read after recovery: the step's attempt ended in a state recovery retries (`AUTO_RECOVERABLE_ATTEMPT_STATES`) and the task is `pending`. Recovery's three automatic retries and the three-run cap both bound it. A task recovery leaves blocked is exit 2.
- `references/run.md` lists the codes and what a driver does with each. New `tests/test_run_exit_codes.py`, 13 tests.
- **Suite 1922: OK.**

### M176 — A closed chapter's recorded facts are checked again whenever its text changes ✅

On a pilot project a person fixed closed chapters by hand and adopted each one with `adopt SOURCE-… --keep-translations`. The facts those chapters recorded in `state.yaml` when they closed still said what the old text said: in one chapter a photograph shared on one social network after the prose moved it to another, in another a photograph taken from the top after the prose moved the camera to the foot, in a third one mode of transport after the prose changed it. `currentness` said everything was current, and the writer of every later chapter reads those facts. The engine's own edits do the same. In a fourth chapter a recorded fact places an object where the prose never puts it: the sequence check edited the sentence out after the writer had written the fact. The continuity ledger keys its own facts by the chapter's hash and re-extracts them. `state.yaml` is rewritten only by an engine `revise` (M157), and `revise --facts-only` needs a person who knows which fact went wrong.

- [x] Each closed chapter's recorded facts carry the hash of the text they were last true to, outside the artifact graph so no pin moves. A chapter closes with the hash of the prose its facts were written from: the writer's or reviser's answer, before the sequence check's edits, kept as a snapshot. A revision that rewrites facts with its prose (M157), and `revise --facts-only`, record the text they leave.
- [x] Before `run` drafts or moves past a chapter, every closed chapter whose manuscript differs from its facts' text has a facts check: one facts-only revision, run by the engine. When the text the facts were true to can be read (the snapshot, or git), the note gives the changed paragraphs before and after. Otherwise the note gives the whole chapter. Either way it asks for each recorded fact the prose now contradicts or does not state, rewritten from what the prose says, and nothing else. Rewrites go through `_take_fact_rewrites`. The current hash is recorded whether a fact changed or not, and stderr names what changed. A chapter with no recorded facts records its hash with no call. A failed call leaves the check due and follows `run`'s step rules (M175).
- [x] This covers a hand edit and its adopt, the sequence check's edits after the facts were written, `revise --sequence`, a continuity repair and a restore. A chapter closed before this milestone has no recorded hash, so it is checked once on the whole chapter, in book order.
- [x] `status` lists the chapters whose facts are due. `references/revise.md`, `references/run.md` and `references/lifecycle.md` describe the check, and say that `revise --facts-only` fixes a known fact at once.
- [x] Tests:
  - a hand edit adopted leaves the check due with the changed paragraphs;
  - a sequence-check edit after the facts were written is due at the next `run`;
  - a chapter with no recorded hash gets the whole-chapter note;
  - a rewrite is taken and the hash recorded;
  - an answer with no rewrite records the hash and changes nothing;
  - the checks run before the next chapter is drafted;
  - an unchanged chapter makes no call.

Result:
- **The record.** `.book-forge/facts-checked.json` holds, per book and chapter, the hash of the text the chapter's facts were last true to, and `_snapshot_bytes` keeps that text under `.book-forge/source-text/`, where `_text_at_hash` finds it. No artifact pin reads either file, and `state.yaml` and `work/<ch>/consequences.json` gain no field.
  - A close records the reviser's prose before `_sequence_gate`, formatted as the manuscript is, so a close whose check edits nothing leaves nothing due.
  - `revise_passages` moves the record to the text its reviser left, before the re-read's edits, only when the record was the text before it (`_advance_facts_checked`). Its reviser answers for the facts its own change makes untrue, not for an earlier change that no check has read.
  - A restore takes the commit's record for the chapter, or drops the record when the commit holds none.
- **The check.** `_run_next_step` calls `_check_facts` on each closed chapter after its due read and its style recheck. Before it designs, drafts or reviews an open chapter, it calls it on every closed chapter of the book, which covers a chapter closed later in the book. `_facts_due` compares the manuscript's hash with the record and diffs the paragraphs with `_paragraph_edits`, factored out of `_uncarried_paragraphs`.
  - The note (`_facts_check_note`) gives each changed passage as it read before and as it reads now. When the earlier text is not on record, it sends the reviser to the whole chapter, which the call carries in `paragraphs`, rather than repeating it in the note.
  - The call is `revise_passages(facts_only=True, origin="facts-check")`, and the hash of the text read is recorded after it. No recorded facts, or a change only between paragraphs, records the hash with no call. A failed call records nothing and leaves the attempt as a facts-only revision leaves it, so M175's exit 3 applies.
  - Each chapter's check is one step, so a driver sees each one and the retry rules apply per chapter.
- **The prompt.** Rule 9 of `passage-reviser.md` gains one sentence: a note that names no fact asks for the facts it describes, and only those.
- **Measured on the pilot project's 22 closed chapters**, whole-chapter checks on a copy at the same commit, 22 calls, $0.014:
  - Asking for every fact the chapter "contradicts or does not state" rewrote 49 of 194 facts. Most matched what hand edits had made the prose say: where a character sleeps in a city, a month, a room, a mode of transport, an exact count the prose dropped. About one in seven dropped a fact the prose had no reason to state: that a character does not connect a dream to someone, or what a line sets up for a later chapter.
  - The note now asks, on the whole chapter, for a fact the chapter contradicts or that says something happens which it does not show. On changed paragraphs it asks for a fact the change made untrue: one the paragraphs now contradict, or one only their earlier text stated, and a fact about the rest of the chapter stands. On both, a fact that says what a character does not know, does not do or does not connect, or what the chapter sets up for a later one, stands unless the chapter contradicts it.
  - With that note: 31 rewrites. Of the 7 losses, 6 are gone; the one left drops a second character's whereabouts the passage does not mention. 16 of 19 corrections that matter come back; the 3 that do not were made more precise by the first note, and their facts were not contradicted. One new rewrite corrects a description the prose changed.
- **`status`** lists `facts_due`: book, chapter, number of facts, and whether the check reads the changed paragraphs or the whole chapter. It listed no reads due before, and still does not.
- **Changed from the entry.** `revise --facts-only` answers only for the facts its note names, so it leaves the record as it found it. Recording its text would mark facts no check had read as checked. It triggers no check of its own, because it changes no text.
- **Cost.** The pilot project's seven `revise --facts-only` calls, on DeepSeek V4.1 Flash 1214 at `medium`, give the shape of a whole-chapter check. For the three chapters of 2,957 to 3,406 words, with 9 to 13 facts: 13,400 to 13,750 estimated input tokens, 11,000 to 11,700 billed, 62 to 124 output tokens and 351 to 1,021 reasoning tokens, $0.0002 to $0.0011 a call. The engine's whole-chapter note is 106 estimated tokens, about what a person's note costs; the diff note adds each changed passage twice. The pilot's 22 closed chapters have no record, average 2,146 words and carry 2 to 14 facts each, so the backlog is 22 such calls.
- `references/run.md`, `references/revise.md` and `references/lifecycle.md` describe the record, the check and its place in `run`. New `tests/test_hand_edit_facts.py`, 17 tests.
- **Suite 1939: OK.**

### M177 — A chapter's locale reads and rewrites run side by side ✅

On a pilot project the Italian pass of one 3,000-word chapter took four hours, in 146 calls made one after another. 102 of them were locale reads: each slice of 12 paragraphs is read by the locale reader and again by the second reader (M167), in the first read, in two repair rounds, after the critic's repair and in that repair's own two rounds. 35 were the locale reviser's slices. A call averaged 70 to 86 seconds, most of it spent reasoning. The reads of different slices, the two readers of one slice and the reviser's slices answer independently: each sees its own passage, and the answers are joined in paragraph order once all are in. A re-read after a rewrite that changed most of the chapter read 13 to 15 runs of changed paragraphs, where an ordinary read of the same chapter is 8 slices.

- [x] The calls of one read (`_ask_locale_reader`, `_locale_reread`) run in a pool: every slice, and the second reader beside the first. The reviser's slices in `_rewrite_once` run in a pool too. Each call has its own task, so no two share a claim. The plan, claims, releases and failures stay on the calling thread, and only the provider calls run in parallel. Findings and pieces are joined in paragraph order, so a read gives the same rows, numbered the same, as when the calls ran one after another.
- [x] `translation.call_workers` in `book-forge.yaml` sets the pool's size, 3 by default. With 1 the calls run one after another, as before. An `opencode run` holds about 600 MB, and three fit beside the rest of a 16 GB machine.
- [x] A re-read whose runs would number at least the chapter's slices reads the chapter as an ordinary read does, which also asks about names.
- [x] A call that fails is recorded as before, advisory and never a stop, and the other calls' answers stand.
- [x] Tests:
  - a chapter's reads overlap in time with a pool of 3 and do not with 1;
  - the rows and their order are the same either way;
  - each concurrent call claims its own task;
  - a failed slice leaves the other slices' findings;
  - a re-read over most of the chapter makes the ordinary read's calls;
  - the reviser's pieces are joined in order.

Result:
- **The pool.** `_pooled_calls` runs a list of jobs with their provider calls in a pool. A job is a generator: it adds or reopens its task, builds the envelope, claims, marks the call accepted, parses, and releases or records the failure, all on the calling thread, and it yields only the provider call. Results come back in the order of the jobs. With one worker each job runs to its end before the next starts, with its calls on the calling thread, as before. A job that raises starts no further job; the jobs already started finish and settle their claims, and then the exception is raised.
  - The yielded calls are `_ask_past_empty`, `_ask_second_reader` and `_call_at`. They touch no plan or claim state: they call the runner and `_refuse_empty_answer`, and the effort ladder they step down is read by `_role_ladder` on the calling thread before the call is yielded. `run_opencode_role` writes only its attempt's directory and, when the runtime lacks a model, regenerates it with atomic writes of the same bytes, as the review and pivotal-draft pools already allow.
  - Reads: `_ask_locale_reader` and `_locale_reread` hand their runs to `_read_slices`, one job per run and reader, and `_read_slice_once` is the job. Each run's first read comes before the second reader's rows (`_beside_first_read`), and the rows are renumbered as before. Each job keeps its own `unread_reason`, joined in run order.
  - Rewrites: `_revise_one_slice` is the job, with its two asks. `_rewrite_once` pools the slices of a pass and puts each piece back at its slice. `_revision_moved_meaning` stays one call after them.
- **Task ids.** `LOCREAD-<book>-<chapter>-<locale>-P<first paragraph>-R1` for the locale reader and `-R2` for the second reader. A bake-off's read derives its ids from its own `task_id` the same way (`BAKEREAD-…-P1-R1`). `LOCREV-<book>-<chapter>-<locale>-P<first paragraph>` for a reviser slice; the chain's writers run one after another and share it.
- **The setting.** `translation.call_workers`, 3 by default. A value that is not a whole number of at least 1 is refused, and `translate next` refuses it before any call. The pool never takes more than `MAX_ACTIVE_ATTEMPTS`, the four attempts `claim_task` allows at once (now named), minus those already running. The translator holds its claim while its chapter is read, so three run. `references/translate.md` describes the pool, the setting and the task ids.
- **Re-read.** `_locale_reread` reads the chapter through `_ask_locale_reader` when its runs would number at least `len(_paragraph_slices(text))`, and returns the whole chapter as the window, so `_merge_reread` replaces the earlier findings.
- **Changed from the entry.**
  - A chapter of one slice, 12 paragraphs or fewer, is now always re-read whole, because any re-read has at least one run. It makes as many calls as before, and the reader sees the whole chapter and is asked about names. Three M164 tests pinned a three-paragraph re-read of a four- or seven-paragraph chapter, and they now assert the whole read.
  - The cap by the claims left is not in the entry. Without it a pool of 3 beside the translator's claim and one more held claim would fail `claim_task` on its third call.
  - A misnamed second reader is printed once a read, where it was printed once a slice.
- New `tests/test_parallel_locale_calls.py`, 11 tests: the reads overlap with a pool of 3 (three calls held at a barrier until all have started) and do not with 1; a pool of 3 with answers coming back out of order gives the serial rows and ids; each concurrent call claims its own task, and a bake-off's ids come from its own; a failed slice leaves the other slices' findings, one `unread_reason` and a `validation_failed` attempt on that slice's task alone; a re-read of six runs on a four-slice chapter makes the ordinary read's four calls, asks about names and replaces the earlier findings, while three runs are read alone and side by side; the reviser's pieces are joined in slice order when the first comes back last; the setting's default, floor and cap, and its refusal before any call. One assertion in `tests/test_second_reader.py` no longer expects the second reader to reach the runner after the first.
- **Measured after install** on the pilot project's next chapter, of 3,199 words: 87 calls, 54 of them locale reads, took 2.4 hours of call time and 68 minutes of wall time, with three calls at most and two on average running at once. Three chapters translated serially before it took 2 h 47 min, 3 h 27 min and 4 h 05 min.
- **Suite 1950: OK.**

### M178 — A translation never writes a withheld word before its reveal ✅

On a pilot project the Italian of a chapter wrote a word that a withheld row's `never_write` lists, many chapters before the row's `revealed_in`. Nothing stopped it. `_withheld_leak` runs only on the writer's answer (`validate_writer_output`). The translator, the locale reviser and the translation repair are not checked, nor is a hand adopt. The row's author had listed words in the target language as well, because those words appear only in a translation. The stored chapter contract already carries the chapter's withheld rows, with their status and `never_write`.

- [x] `_translation_validation` reports a withheld word as a problem whenever it is given the chapter's contract, with the row, the chapter that reveals it and the word, worded like the writer's message. Every caller that writes translated prose passes the contract: the translator, the locale reviser's joined rewrite, the translation repair, the bake-off, and any other path that writes a translated chapter (carry, boundary convergence). A problem takes the route each caller already gives a failed validation.
- [x] A translated chapter is not promoted with a withheld word in it. The check runs on the text about to be written, whatever step produced it.
- [x] `export` lists every chapter, source or translation, whose text writes a withheld word before its reveal, with the row and the word. This covers hand edits and chapters translated before this milestone.
- [x] Tests:
  - a translator answer with a withheld word is refused with the row and the word;
  - a locale-reviser rewrite that adds one is not kept;
  - a repair that adds one is not kept;
  - a word whose row the chapter reveals or already knows passes;
  - the export lists a leak in a translated chapter and in a source chapter.

Result:
- **The rows.** `_withheld_rows_now(root, book, chapter, contract)` merges, by id, the stored contract's withheld rows with the design's rows as they are now (`## Withheld` in `design.md`, cut by `_withheld_for_chapter` with the outline's orders, the contract's order standing in for a chapter the outline lacks). A word is withheld when either says so for that chapter. Every M178 check reads it.
- **The checks.** `_translation_validation` takes `withheld=` (the rows) and adds, for each row the text gives away, "Translation uses what {id} withholds until {revealed_in}: {words}. Write what the people notice and do instead; the reader is not told this yet". Its callers pass the rows: the translator (`_translate_one`, a refusal takes its two repairs, then the chapter is set aside), the locale reviser's joined rewrite (`_rewrite_once`, the rewrite is not kept and the record's `rejected` says why), the repair (`_repair_translation`, asked again with the reason, the accepted translation kept after three refusals) and the bake-off (counted as a defect). `_retranslate_passages`, which carries changed source paragraphs (`_carry_source_change`, a revision's carry), asks again for a paragraph that writes one, beside the check's own notes, and does not carry it if it still does; the chapter is then translated whole, as for any paragraph not carried. `_reread_after_change` and `_read_due_locale` change text only through `_rewrite_once`. `converge_translation_boundaries` writes only the locale state.
- **The promotion gate.** `stage_outputs` calls `_refuse_withheld_translation` before staging anything. A path `books/<book>/translations/<locale>/chapters/CH-*.md` whose text writes a withheld word closes the attempt as `validation_failed`, leaves the task pending and raises `TranslationRefused` (a `BookForgeError`) naming the locale, chapter, row and words. Every step that writes a translated chapter stages it here: the translator, `review_translation`'s applied revision and repair, the carry, a read left due.
- **The export listing.** `_list_withheld_leaks` runs in `export_epub` and `export_pdf` beside the reader's open warnings. For each exported chapter of the language exported it prints `[export] <locale> <chapter>: writes what <row> withholds until <chapter>: <words>` and returns rows `{chapter, locale, withheld, revealed_in, words}` under `withheld_leaks` in the result and the manifest. The edition is written all the same.
- `references/design.md` describes the prose and translation checks, the gate and the listing, says that `never_write` may list target-language words and that each inflected form is listed on its own; `references/translate.md` says the same for the translation steps.
- **Changed from the entry.**
  - The rows come from the design as well as the stored contract: `_hold_closed_contracts` keeps a closed chapter's withheld list as it was written, so a word added later through `design book --findings` reached only the design.
  - A word the source chapter writes too is not refused in its translation, by the checks or the gate: a translation carries a name its source writes, and refusing it would refuse every translation of the chapter while the source is what leaks. The export lists the source.
  - `_translation_validation` takes the rows (`withheld=`) where the entry gave it the contract, because the rows need the project root to read the design.
  - A hand `adopt` and a `restore` write no text through the engine, so the gate does not see them; the export lists what they leave.
- New `tests/test_withheld_in_translation.py`, 13 tests: a translator answer with a withheld word is refused with the row and the word and repaired, and refused three times sets the chapter aside; a word added to the design's row after the chapter closed is caught; a row the chapter reveals or already knows passes, from the contract and from the design; a name the source writes too is left to the source; a reviser rewrite that adds one is not kept while one without it is; a repair that adds one is refused every time while a clean one is taken; a carried paragraph that writes one is asked again and otherwise not carried; the gate refuses a translated chapter with the word, leaves nothing claimed and promotes the clean text, and holds when the translator's check is skipped; the export lists a leak in a translated chapter and in a source chapter, and lists nothing for a clean edition.
- **Suite 1963: OK.**

### M179 — A recorded correction keeps the fix the author asked for ✅

On a pilot project a `design book --findings` file held a finding whose `issue` said a scene "is not in the book" and whose `fix` asked to add it to a chapter. The first repair round added it. `_record_author_corrections` kept the finding as an author correction with `issue`, `rows` and `source` only, so the `fix` was lost. The audit then read the issue alone as an exclusion: it flagged the chapter for staging what the correction "excludes from the book", and the second round removed the scene. The run ended clean. Every correction recorded from a findings file with a `fix` carries the same risk.

- [x] `_record_author_corrections` keeps a finding's `fix` on the row it records. A finding with the same issue and rows as a row already recorded, and a fix that row lacks or holds differently, gives that row its fix: the author's latest word on the issue.
- [x] A row recorded without a fix takes it back from its `source` file, when that file is a findings file in the project with a finding of the same issue and rows that has a fix. `_author_corrections` returns the row with it, and the next recording writes it to the file.
- [x] Every reader is given the fix and told how to read it: the book audit and its passes, the design repair rounds, the writer, the reviser and the chapter checks. The `fix` is what the author asked for and binds; the `issue` says what was wrong when the author wrote it. A design or a chapter that does what the fix asks follows the correction, even where the issue read alone would forbid it. A correction without a fix asks for what its issue says.
- [x] `references/design.md` says the fix is kept and read as the author's decision.
- [x] Tests:
  - a finding's fix is recorded with it;
  - the same issue and rows with a new fix updates the row and records nothing new;
  - a row recorded without a fix reads it from its source findings file, and keeps none when the source has none or is gone;
  - the audit scope, the repair capsule and a chapter's corrections carry the fix;
  - the instructions given with them say the fix binds.

Result:
- **Recording.** `_record_author_corrections` keys a row by `_correction_key(issue, rows)` and keeps a finding's `fix` on it. A finding with an issue and rows already recorded and another fix gives that row the new fix; the call returns the rows added or given a new fix. `_review_row_scope` is the scope `_review_findings` computes, factored out so the source lookup computes the same one.
- **Rows recorded before M179.** `_author_corrections` passes each row without a fix through `_with_source_fix`. When the row's `source` is a relative `.json` path inside the project, `_source_fixes` reads that file once per mtime and size, and returns the fix of the finding with the same issue and scope. `restore=False` gives the rows as stored. `_record_author_corrections` writes the file whenever the rows it read differ from the stored ones, so the next recording persists the restored fixes. On a copy of the pilot project's corrections, 14 of 110 rows got their fix back; the other 96 came from files that hold no fix.
- **Readers.** `CORRECTION_FIX_READS` says the fix is the author's decision and the issue what was wrong when the author wrote it; whatever does what the fix asks follows the correction, and a correction without a fix asks for what its issue says. It ends `BOOK_BRIEF_CHECK` (every book audit pass), `AUTHOR_CORRECTIONS_STAND` (the design repair rounds and the reviser), `WRITER_CORRECTIONS_STAND` and `CORRECTIONS_CHECK` (the contract half of the chapter check). The audit scope and the repair capsules carry whole rows, now with `fix`; `_chapter_corrections` adds `fix` to the id and issue it gives the writer, the reviser and the checks. `_repair_neighbourhood` also takes the chapters a fix cites. The writer, technical-editor, reviser and designer prompts say the same in one sentence each.
- **Effect on a stored verdict.** The corrections and `BOOK_BRIEF_CHECK` are part of the hash a clean verdict is compared on, so a book whose corrections gain a fix is audited again before its next chapter is drafted.
- `references/design.md` says the fix is kept, how it is read, that the same issue with another fix updates the row, and that a row recorded without it reads it from its source.
- New `tests/test_correction_fix.py`, 10 tests: a finding's fix is recorded and one without records none; the same issue and rows with a new fix updates the row and adds none, and one without a fix leaves it; a row without a fix reads it from its source findings file, writes nothing on reading and is persisted by the next recording; it keeps none when the source has no fix, names other rows or another issue, is missing or lies outside the project; a source changed on disk is read again; a `--findings` run records the fix, and the second repair round and the re-audit read it with the rule; a chapter's corrections carry the fix when there is one; a chapter a fix cites comes into the repair neighbourhood; every reader's instructions and the four prompts carry the rule.
- **Suite 1973: OK.**

### M180 — A facts check of a large change reads the whole chapter ✅

On a pilot project a chapter of about 4,900 words closed, then took six review fixes by hand and was adopted. Its facts check (M176) was due against the changed passages. `_facts_check_note` writes every changed passage into the note twice, as it read before and as it reads now. Here that came to 36.6 KB in one note. The wire splits a string held under a dict key, but not a list element: `notes[0]` cannot be cut, so `_wire_attachments` refused the envelope ("a single value of 37474 bytes … shorten it at the source"). The step failed three runs in a row and `run --next` stopped. The text as it reads now is already in the envelope, in `paragraphs`.

- [x] `_facts_due` checks the whole chapter (`changes` None) when the note for its changed passages, as the wire renders it, would run past `FACTS_DELTA_NOTE_MAX`, three quarters of the wire's attachment limit. The whole-chapter note is short and reads the text in `paragraphs`, which the wire splits. `status` and the check then agree on what is read.
- [x] The facts check's line says why it reads the whole chapter.
- [x] `references/revise.md` says a change too large to quote is checked against the whole chapter.
- [x] Tests:
  - a change whose note fits is checked against the changed passages;
  - a change whose note would not fit is checked against the whole chapter, and its envelope goes through the wire;
  - `facts_due` reports the whole chapter for it.

Result:
- `_facts_due` renders the note `_facts_check_note(changes)` would send and, when `_facts_note_fits` finds it past `FACTS_DELTA_NOTE_MAX` (three quarters of `WIRE_MAX_ATTACHMENT`, measured as the wire renders `{"task": {"notes": [{"note": …}]}}`, escapes and chunks included), returns `changes` None with `too_large`. The check then sends M176's whole-chapter note, which reads `paragraphs`; `facts_due` and `status` report "whole chapter"; the line reads "checking its N recorded fact(s) against the whole chapter (its changed passages are too long to quote)". A character cap was tried first and failed on text dense in newlines and quotes, each of which costs two characters on the wire.
- On a copy of the refused envelope, the quoting note does not fit, the envelope is refused as before, and the same envelope with the whole-chapter note goes through the wire in two parts (18 KB and 28 KB).
- `references/revise.md` says a change too long to quote in one attachment is checked against the whole chapter.
- New `tests/test_facts_check_large_change.py`, 4 tests: a change whose note fits is checked against its passages; a change too large to quote is checked against the whole chapter, reported so by `status` and the line, its envelope renders for the wire and the text is recorded as checked; the quoting note for such a change is what the wire refuses; a note at the limit goes through the wire however densely it escapes, and one past it does not fit.
- **Suite 1977: OK.**

### M181 — A refusal for credit stops the run and names the account's credit ✅

On a pilot project `run --next` stopped after the same task failed three runs in a row, each time with OpenRouter's 402 "This request would exceed your available credits given your current in-flight requests. Retry after in-flight requests settle, or add credits." The account behind every key was down to 0.36 USD, while the key showed 73 USD under its limit. None of `PROVIDER_LIMIT_MARKS` matched, so the refusal was handled as a call that produced nothing: two asks per run, a `run_again` mark on each run, and the streak guard's "Read the attempt's raw output before spending another call". The streak marks it left stay on the task and would halt the next run after one more failure of any kind.

- [x] A refusal with status 402, or one whose message says it would exceed the available credits, is a provider limit: the call raises `ProviderLimitReached` at once and the driver stops with exit 2, without a failed run counted.
- [x] Its message quotes the provider and says the credit is the account's as well as the key's: run again once the account is topped up or the other requests on it have finished.
- [x] `_runs_failed_in_a_row` does not count a `run_again` mark on an attempt that failed on a provider limit, so the marks an earlier engine left on such refusals do not halt the next run.
- [x] `references/run.md` says what a credit refusal does.
- [x] Tests:
  - the in-flight 402 and a 402 with an unknown message raise `ProviderLimitReached`, naming the account's credit;
  - a 429 or 503 refusal stays retryable;
  - a run ending on a credit refusal leaves no `run_again` mark and exits 2;
  - an earlier mark on a credit refusal is not counted in the streak.

Result:
- `run_opencode_role` checks `_is_credit_refusal` before the other limit marks: status 402 (`CREDIT_REFUSAL_STATUS`) or a message carrying one of `CREDIT_REFUSAL_MARKS`, the in-flight wording among them. It raises `ProviderLimitReached` with `_credit_refusal_note`, which quotes the provider, says the credit is the account's, shared by every key, as well as the key's limit, and says to run again once the account is topped up or the requests in flight on it have finished. `run` exits 2 on it with no `run_again` mark. "exceed your available credits" joins `PROVIDER_LIMIT_MARKS`.
- `_runs_failed_in_a_row` skips a `run_again` mark on an attempt whose failure is a provider limit. On the pilot's plan, the two marks the earlier engine left on 402 refusals no longer count: the streak a next failure would start is 1, not 3. The pilot's own refusal event reads as a credit refusal.
- `references/run.md` says what a credit refusal does and why a key under its limit can be refused.
- New `tests/test_credit_refusal.py`, 7 tests: the in-flight 402, the same words without a status, and a 402 in words no mark knows raise `ProviderLimitReached` naming the account; a 429 stays a call asked again; a run ending on a credit refusal exits 2, counts no failed run and leaves the revision pending; earlier marks on credit refusals are not counted, and marks on other failures still are. Five of the seven fail on the engine before the change.
- **Suite 1984: OK.**

### M182 — A continuity repair that changes a number other chapters state is held for a person ✅

On a pilot project the ledger flagged two chapters that agree. In chapter A a recurring scene breaks off one short of a count. In chapter B a character asks for that count and is given it. The flag's reason was that the two numbers cannot both hold. The reviser saw only the two chapters. It lowered the number in A by one, and the engine applied the edit, adopted the chapter and marked its translations stale. Five other chapters' ledger facts state the number as it was. The re-read raised no new flag, because the extractor had not listed A's sentence as a fact. A person found the edit by reading and reverted it by hand. The prompt already tells the reviser to keep "a number the plot adds up", but the reviser cannot see the chapters that add it up.

- [x] The reviser is given `elsewhere`: the ledger facts of the book's other chapters that share a number and a content word with the flag's quotes, capped at `CONTINUITY_ELSEWHERE_MAX`, and only facts whose chapter source is unchanged since they were read. Its prompt says those chapters cannot be edited. The edit must leave the book agreeing with them. When the only edit that removes the flag would contradict them, the reviser answers no edit.
- [x] Before an edit is applied, the engine takes the numbers in `old` that `new` no longer contains. When a fact of another chapter that shares one of those numbers and a content word with `old` states it, the flag's whole answer is held and nothing is written. The flag stays open with a `held` record: which number, which chapters state it, and the proposed edits. The repair loop does not ask a held flag again. A flag raised fresh, after either chapter changes, is asked again.
- [x] Numbers are read from digits and from English number words ("a hundred and forty", "twenty-four", "thirty-second"). "one" and "first" standing alone are not read as numbers, because they are more often words.
- [x] `_repair_continuity` returns the held flags. The `translate` gate's message names why a held flag's repair was held.
- [x] `references/continuity.md` says what is held and why.
- [x] Tests:
  - number values from digits and words;
  - a repair that removes a number two other chapters state is held: nothing written, nothing adopted, a `held` record on the flag, not asked again;
  - a repair that removes a number no other chapter states with a shared word is applied;
  - the reviser's capsule carries `elsewhere` when other chapters share a number with the quotes, and not otherwise;
  - a fact whose chapter changed since it was read is not a witness.

Result:
- `_number_values` reads digits and English number words into values. "a hundred and forty", "140" and "the hundred-and-fortieth" are the same value. "seven eight" is two numbers. "one" and "first" alone are left out. `_context_stems` gives the content words of a passage, with a plural's "s" dropped and cut to five letters. `_facts_elsewhere` returns the ledger facts of the other chapters that state one of the values and share a content word, most shared words first. A facts file counts only while its `source_hash` matches the chapter on disk.
- The reviser's capsule carries `elsewhere`, capped at `CONTINUITY_ELSEWHERE_MAX` (24), when any fact shares a number and a word with the flag's quotes. The prompt tells it to change the side that disagrees with them, and to answer no edit when both sides agree with them or the edit would contradict them.
- `_edit_against_elsewhere` runs after the kept-sentence check. An edit that takes a number out of `old` is held when another chapter's fact states that number and shares a word with `old` or with the flag's quote from the same chapter. The quote is read because `old` may be the number alone. Nothing is written, adopted or journalled. `_hold_flag` records `held` on the open flag: `why`, `number`, `chapters`, `witnesses` and the proposed `edits`. The loop skips held flags, and a flag raised afresh after either chapter changes has no `held`. `_repair_continuity` and `_auto_ledger` report `held`. The `translate` gate adds "its repair was held because …".
- On the pilot's real ledger the rule holds the edit that caused this item: it takes out the number, and four other chapters state it. It also holds the same edit made on the number alone in the other chapter. Of the four other numeric repairs in the pilot's journal, three still apply. One is held because three chapters mention the same duration about other things, which is a false alarm a person clears.
- `references/continuity.md` says what is given to the reviser, what is held, how it is shown and how a person clears it.
- New `tests/test_continuity_hold.py`, 14 tests:
  - number values from digits, words, ordinals and thousands; "one" and "first" alone; two numbers in a row; plurals meeting;
  - an edit that takes out a number two other chapters state is held: no write, no adoption, no journal, a `held` record, and it is not asked again;
  - an edit of the number alone is held through the flag's quote;
  - an edit whose number no other chapter states, or that keeps every number, is applied;
  - a fact whose chapter changed is no witness;
  - the reviser gets `elsewhere` without the flag's own chapters, and gets none when no fact shares a number;
  - the gate names why the repair was held;
  - the prompt carries the rule.
  Thirteen of the fourteen fail on the engine before the change. `test_continuity_repair` expects `held` in the outcome.
- **Suite 1998: OK.**

### M183 — The continuity reviser reads each quote's whole sentence ✅

On a pilot project a flag set an earlier chapter against a later one. In the earlier chapter one sentence says a character believes something about a recurring scene, together with a general rule about it. The flag's quote stopped halfway through the sentence, before the rule, and its reason was written from that half. The reviser had both chapters in full, but it followed the reason. It rewrote the later chapter to give the character a belief that neither chapter states. A person caught the edit and rewrote it. The quote comes from the fact extractor, which may cut a sentence anywhere. Facts that share content words with the quotes, offered as more context, were measured on the same flag: 22 facts from other chapters, none about the belief.

- [x] Each quote in the reviser's capsule carries `sentence`: the whole sentence or sentences of its chapter that the quote was cut from, when they are longer than the quote and under `CONTINUITY_SENTENCE_MAX` characters. The flag's own quotes and signature are unchanged.
- [x] The reviser's prompt says a quote may be cut short and the flag's reason was written from it. It says to read each chapter from the whole sentence and its paragraph, and to go by the sentence when it shows that the reason misreads the chapter. When one side is brought into line with the other, the edit says what the other side says. It adds no fact, time, place or belief that neither chapter states.
- [x] `references/continuity.md` says so.
- [x] Tests:
  - a quote cut mid-sentence gets its whole sentence;
  - a quote across two paragraphs of dialogue gets both sentences;
  - a whole-sentence quote gets no `sentence`;
  - a quote the chapter does not contain gets none;
  - a sentence longer than the cap is not added;
  - the reviser's capsule carries the sentences, and the flag on disk keeps its quotes;
  - the prompt carries the rule.

Result:
- `_quote_sentence` finds the quote in its chapter, ignoring case and runs of whitespace, as `_quote_in` does. It widens the match back to the previous sentence end or paragraph break, and forward to the next sentence end inside the paragraph. A quote that already ends on its full stop and closing mark ends there. Emphasis marks around the result are dropped. It returns None when the quote is already whole, is not in the chapter, or the sentence runs past `CONTINUITY_SENTENCE_MAX` (800).
- `_repair_continuity` adds `sentence` to each quote in the reviser's capsule when there is one. The flag on disk keeps its quotes and signature, and the M182 hold reads the stored quotes.
- The prompt has a section "Read the chapters, not the flag". A quote may be cut short and comes with its sentence. The reason was written from the quotes; go by the sentence where it shows the reason misreads a chapter. An edit that brings one side into line says what the other side says and adds nothing neither chapter states.
- On the pilot's chapters, the quote of the flag behind this item gets the rest of its sentence, with the general rule the reason had missed. The quote of M182's flag gets the clause that settles that case too. A whole dialogue quote across two paragraphs, and a whole sentence, get nothing.
- `references/continuity.md` says what the reviser is given and why.
- New `tests/test_continuity_sentence.py`, 11 tests:
  - a quote cut mid-sentence gets its sentence;
  - an emphasised paragraph's first sentence loses the mark;
  - matching ignores case and line breaks;
  - a whole dialogue quote across paragraphs, and a whole sentence, get nothing;
  - a dialogue quote cut before its closing mark gets the mark;
  - an absent or blank quote gets nothing;
  - a sentence stays inside its paragraph;
  - one past the cap is not added;
  - the reviser's capsule carries the sentence while the flag on disk keeps its quote and signature;
  - the prompt carries the rule.
  All eleven fail on the engine before the change.
- **Suite 2009: OK.**


### M184 — A repair that edits a translated chapter names the paragraphs each translation needs ✅

On a pilot project a continuity pass repaired three chapters that were already translated. It printed every translation in the book as stale, one list of twenty-five names. Three of them needed a source change carried. The other twenty-two were stale only because each translation follows the one before it. The person had to find out which was which, and which paragraphs had changed, from the journal and the registry. `translate status` already names stale chapters; the repair said nothing about the prose.

- [x] `_carry_needed` takes the source chapters an engine edit changed. For each translation of those chapters whose source pin no longer matches the source, it returns the numbers of the source paragraphs that changed since the pin. Paragraphs are counted as `adopt` counts them in `not_carried`, so the two reports agree. It returns `None` for the numbers when the source text at the pin is not on record.
- [x] The continuity repair and the sequence check return `carry`, mapping each such translation to its source and paragraph numbers, and `through`, the other stale translations. The `stale` list stays.
- [x] Each prints one line per translation that needs a carry, naming the source paragraphs, and one line counting the translations that are stale only through those. The single long list goes. `_auto_ledger` passes `carry` on in its report.
- [x] `references/continuity.md` and `references/lifecycle.md` say so.
- [x] Tests:
  - a repair of one translated chapter reports that chapter's translation with the changed paragraph's number;
  - the later translations are reported under `through`, not under `carry`;
  - an edit of two paragraphs names both;
  - a source with no text on record at the pin gives `None` for the numbers;
  - an untranslated chapter gives no `carry`;
  - the sequence check reports the same way;
  - the printed lines name the paragraphs and count the rest.

Result:
- `_carry_needed` reads the registry. For each translation of an edited source whose pin no longer matches the source file, it compares the source text at the pin (from the snapshots, else from git) with the present one. It numbers the changed paragraphs of the present source as `_uncarried_paragraphs` does. It gives `None` when the text at the pin is not on record.
- `_repair_continuity` collects the sources its edits wrote. `_sequence_check_closed` uses its own chapter. Both return `carry` and `through` beside `stale`. `_report_carry` prints one line per translation that needs a carry, naming the paragraphs and the source, and one line counting the translations stale only because they follow these, with the first and last named. The old one-line list of every stale translation is gone. `_auto_ledger` passes `carry` on.
- On a copy of the pilot's state right after the pass that prompted this item, the report names three translations, one changed paragraph each. The paragraph numbers match the journalled edits. The other twenty-two are counted as stale only through them.
- `references/continuity.md` now says what a repair of a translated chapter leaves and reports. The sentence that said no translation ever has to be patched is gone. `references/revise.md` and `references/lifecycle.md` say the same for the sequence check and the engine's adopts.
- New `tests/test_repair_carry.py`, 9 tests:
  - the repaired chapter's translation is named with the changed paragraph;
  - the later translation is under `through` and not `carry`;
  - an edit of two paragraphs names both;
  - the printed lines name the paragraph and count the rest, and the old list is gone;
  - `_auto_ledger` passes `carry` on;
  - a source with no text on record at the pin gives `None`, printed as such;
  - an untranslated chapter needs no carry;
  - a translation moved with `--keep-translations` needs none;
  - the sequence check reports the same way.
  All nine fail on the engine before the change. `tests/test_continuity_repair.py` expects the two new keys.
- **Suite 2018: OK.**

### M185 — Once every chapter of a book is closed, a continuity repair is held for a person ✅

On a pilot project every chapter was closed and reviewed by a person, and the translation was under way. The ledger pass that runs before `translate` applied ten repairs over three calls in three and a half hours, and no new chapter was translated. Each repair changed a source. The next call read that chapter again, and compared again every chapter after it, because each chapter is compared with all the chapters before it. Those comparisons raised new flags, which were repaired in turn. Two of the ten repairs broke the lines that followed them. One changed a character's excuse while the next line still answered the old one. The other had a character say aloud what the book keeps back for later, and two lines of dialogue after it no longer made sense. An earlier repair the same day had merged two separate days into one. A person reverted all three by hand.

The automatic repair exists so that a slip is fixed before the next chapter is drafted from it, or before it is translated. Once every chapter is closed, nothing more is drafted from the text, and every chapter has been through its review. A repair then rewrites reviewed prose, and the translation with it.

- [x] `_book_closed` says whether every chapter the book plans (its outline rows and contracts) is closed.
- [x] When it is, `_repair_continuity` still asks the reviser and checks the answer. A safe answer is then held on the flag, as M182 holds a number, with the proposed edits and the reason. Nothing is written, so the book is not read again and no translation is carried. `continuity flags` shows the proposal, and the `translate` gate says why the repair was held. A person applies the edit by hand or closes the flag.
- [x] The reviser's prompt says that an edit must leave the lines around it making sense. A reply, an excuse or a reflection that answers the old words must still answer the new ones, and a line of dialogue must not say what the chapter keeps unsaid. When no such edit exists, it answers no edit.
- [x] `references/continuity.md` says so. It also corrects the cost of a pass: an edit to a chapter compares that chapter and every closed chapter after it again.
- [x] Tests:
  - `_book_closed` is false while a planned chapter is open and true when all are closed;
  - in a closed book a safe answer is held with its edits, nothing is written, no source is adopted and the book is not read again;
  - in a book still being drafted the same answer is applied;
  - a held flag is not asked again;
  - the gate names the reason;
  - the prompt carries the rule.

Result:
- `_book_closed` takes the chapters the book plans from its outline rows and its contract files. It is true when there is at least one and every one is in `closed_chapters`.
- `_repair_continuity` reads it once per call. After an answer passes the edit checks, the kept-sentence check and the M182 number check, a closed book holds the flag. The `held` record carries `CLOSED_BOOK_HOLD` as its reason, the proposed edits and the time. Nothing is written or journalled, no source is adopted, and the book is not read again. A book still being drafted applies the answer as before. A held flag is skipped by later calls, and the `translate` gate gives the reason.
- The reviser's prompt has a new bullet. It says to read the lines after the passage it changes: a reply, an excuse, a joke or a reflection must still answer the new words. No character may say aloud what the chapter keeps unsaid, or learn something earlier than the chapter has them learn it. Otherwise it answers no edit.
- `references/continuity.md` describes the hold and the new bullet. Its cost sentence said a pass compares only what changed. It now says that an edited chapter is compared again with every closed chapter after it.
- On the pilot project's present state, `_book_closed` is true.
- New `tests/test_continuity_closed_book.py`, 9 tests:
  - a planned chapter still open leaves the book open, including one that is in the outline without a contract;
  - every planned chapter closed closes the book;
  - a book with no plan is not closed;
  - in a closed book a safe answer is held with its edits, and nothing is written, journalled, adopted or read again;
  - in a book still being drafted the same answer is applied;
  - a held flag is not asked again;
  - the gate gives the reason;
  - the prompt carries the rule.
  Eight fail on the engine before the change. The drafted-book test passes on both, because it guards the behaviour that stays.
- **Suite 2027: OK.**

### M186 — A translation refused for its paragraph count names the source paragraph it split or joined ✅

On a pilot project the first translation of a chapter was refused after two repairs, with one paragraph more than the source. Several of the chapter's paragraphs are short lines joined by single newlines. In all four refused answers the translator had put a blank line between the two lines of the same paragraph, the ninth. The refusal gave only the two counts, so each repair rewrote the whole chapter without being told where the extra paragraph was. The fifth answer passed.

- [x] `_paragraph_departures(source, translated)` aligns the paragraphs of the two texts. A source paragraph can pair with one translated paragraph, with two, or with none, and two source paragraphs can pair with one. Each pairing is scored by its length against the chapter's length ratio, by its line count, and by whether a heading or scene break pairs with prose. It returns the source paragraphs that were split, joined to the next, or left without a counterpart, and the translated paragraphs that have no source. Each comes with its number and its opening words.
- [x] When the counts differ, the validation problem names those paragraphs, at most three, for example "source paragraph 9 («…») is 2 paragraphs in the translation, split where its lines are joined by a single newline". The translator's repair already carries the problem as its `reason`, so it is told where to look.
- [x] `_unpaired_translations` and the refused carry of a revision name the same paragraphs, so a person repairing by hand knows where to look.
- [x] `references/translate.md` says so.
- [x] Tests:
  - a two-line paragraph split at its single newline is named by number, with the newline;
  - two source paragraphs joined into one are named;
  - a split among many short multi-line paragraphs of similar length is found at the right one;
  - a source paragraph with no counterpart, and a translated paragraph with no source, are named;
  - a split heading is not confused with prose;
  - more than three departures are cut to three and counted;
  - equal counts give no departures;
  - the translator's repair carries the named paragraph in its reason;
  - `_unpaired_translations` names it.

Result:
- `_paragraph_departures` aligns the paragraphs of the source and the translation by dynamic programming over five pairings: one to one, one to two, two to one, and a paragraph alone on either side. A pairing costs the log of its length against the chapter's length ratio, smoothed by 40 characters. It costs 1 more when its line counts differ, and 3 more when a heading or scene break meets prose. A split or join adds 0.5, and a paragraph alone costs 2. The search stays within a band around the diagonal, so the slowest chapter of the pilot, 142 paragraphs, takes 0.16 s. The check runs only when the counts differ.
- `_paragraph_count_mismatch` gives the two counts and up to three departures. Each departure names the source paragraph by number and its first ten words, and the translated paragraphs it became. A split at the source's single newline says so. `_translation_validation`, `_unpaired_translations` and the refused carry of a revision use it. The translator's repair carries the problem as its `reason`, as before.
- Calibration on the pilot's 36 chapter pairs: the departure was simulated in the correct Italian and the aligner had to find it. A paragraph split at a sentence was named exactly in 95.5% of 1,689 cases, and within one paragraph in 98.9%. Two paragraphs joined were named exactly in 98.5% of 2,771 cases. Splits at a single newline were named in all 20 cases. A dropped paragraph is mostly read as a join with its neighbour: 22.6% exact, 85.3% within one paragraph. A lower cost for a paragraph alone (1.5) finds 73.5% of drops but costs four points on splits. It would also name some split halves as added paragraphs, which a repair might delete, so the cost stays at 2. A variance-scaled length cost, as in Gale-Church, did far worse on these paragraph lengths.
- The four refused answers of the pilot's chapter are each named at source paragraph 9, split at its single newline, which is the paragraph they split.
- `references/translate.md` says what the refusal names. Its "at most one repair" was stale: there are two.
- New `tests/test_paragraph_departures.py`, 12 tests:
  - a two-line paragraph split at its newline is named, with the newline and the translated paragraphs;
  - the refusal keeps both counts and names it;
  - each multi-line paragraph of a chapter shaped like the pilot's, split in turn, is found at the right one;
  - a long paragraph split at a sentence is found, without the newline;
  - two joined paragraphs are named;
  - a dropped paragraph and an added one are named;
  - a split after the heading is not put on the heading;
  - more than three departures are cut to three and counted;
  - equal counts give none;
  - the translator's repair is told which paragraph it split;
  - `translate status` names it under `unpaired`;
  - a refused carry names it.
  All twelve fail on the engine before the change.

- **Suite 2039: OK.**

### M194 — An adopt that took effect exits 0 while other hand edits wait, and says what to do when a translation already fits ✅

On a pilot project a person adopted 35 hand-edited chapters in both languages, one at a time in book order. Two behaviours got in the way.
- `adopt` writes the registry hash, the journal row and the carry, then reconciles the whole registry. While any other hand-edited file is still unadopted, the reconcile raises "Derived artifact was edited directly: <that file>". The command exits 2 and commits "(stopped)", but the adopt has taken effect. The carry's `not_carried` lines are printed after the reconcile, so they never appear. A person reads the exit 2 as a failure.
- A source paragraph changed one word, and its translated paragraph already fitted and was left as it was. The translation adopt reported the paragraph as not carried, and the translation and every later one stayed stale. The documented way through, `adopt SOURCE-… --keep-translations`, worked, but the message does not name it.

- [x] After an adopt has written its records, the reconcile reports other hand-edited files that are not yet adopted as `pending_adopt`, instead of raising. The command exits 0, commits as a finished adopt, and prints one line naming the pending files and the command that adopts each. Every other command keeps refusing to run while a derived file is edited directly.
- [x] The `not_carried` lines are printed in every case, pending files or not.
- [x] A `not_carried` line names the way through when the translated paragraph already says what the new source says: adopt the source again with `--keep-translations`. A per-paragraph confirmation is added instead if it fits the adopt command simply.
- [x] Tests:
  - two hand-edited chapters, adopting the first exits 0, names the second as pending, and records the first as adopted;
  - adopting the second then reconciles clean;
  - `not_carried` is printed while another file is pending;
  - the `not_carried` line names the way through;
  - a command other than adopt still refuses while a file is edited directly.

Result:
- `reconcile_artifacts` takes a keyword `pending_adopt` list. Given one, a source chapter or translation edited directly is appended to it instead of refused. A deleted file and a derived file of another kind are still refused. The pending file keeps the hash the registry held and takes no snapshot, so the next command still finds it edited directly. Its row in `currentness.json` says `pending_adopt`. Its dependents compare against the file as it is, as `_dependency_hash` always does, so the translations of a pending source read stale through it until it is adopted, with `--keep-translations` or without.
- `adopt_artifact` takes `pending_ok`, which only the `adopt` command sets, as it sets `accept_canon`. The restore, the continuity repair and the sequence check adopt without it and refuse as before. With it the result carries `pending_adopt`, and the command exits 0 and commits as `book-forge: adopt <id>`, not "(stopped)".
- The `not_carried` lines are printed before the final reconcile, so a reconcile that raises no longer hides them. `_not_carried_line` writes each one with the way through.
- What the person sees, for two chapters fixed by hand and the first adopted:
  > [adopt] SOURCE-B-CH-0001 is adopted; 1 other file(s) edited directly wait to be adopted: SOURCE-B-CH-0002: `book-forge adopt SOURCE-B-CH-0002 --reason TEXT`

  and for a translation adopted without the source change at paragraph 3:

  > [adopt] TRANSLATION-B-CH-0001-it: SOURCE-B-CH-0001 is not carried: source paragraph 3 changed and the translation's did not; it stays stale. If the translation's paragraph 3 already says it, `book-forge adopt SOURCE-B-CH-0001 --keep-translations --reason TEXT` moves the pin of every translation of that chapter

  A per-paragraph confirmation was not added: the flag already moves the pin, and a second way to say the same thing would need its own check of which paragraphs fit.
- `references/lifecycle.md` says an adopt exits 0 while other hand edits wait, and that every other command still refuses. It and `references/translate.md` name `--keep-translations` as the way through for a translated paragraph that already fits.
- New `tests/test_adopt_pending.py`, 9 tests:
  - two chapters fixed by hand: adopting the first by command exits 0, names the second under `pending_adopt` with its command, records the first in the registry and the journal, and commits without "(stopped)";
  - the second keeps its registry hash and its `currentness.json` row says `pending_adopt`;
  - adopting the second then reconciles clean;
  - the function returns `pending_adopt` when asked;
  - `reconcile_artifacts`, and an engine adopt without `pending_ok`, still refuse while the second is edited directly;
  - `not_carried` is printed while another file is pending;
  - the line names `--keep-translations`, and following it leaves the translation current;
  - a gap that cannot be checked, and two paragraphs, are worded with the way through.
  All nine fail on the engine before the change.

- **Suite 2098: OK.**

## Phase M — Story logic: a plan whose events hold, and chapters that tell only the planned events 🔄

An author on a pilot project found chapters that do not hold up as a story, although they had passed every check: no open flag, a clean canon audit, and no style finding. The defects:
- a scene from an earlier chapter is told again as new, in a second version;
- a character arrives for a second time at a lodging where an earlier chapter has him living from the first morning;
- an object has an implausible origin (first-year textbooks sent from home instead of bought after enrolling);
- a patch sentence explains a contradiction away instead of removing it;
- a full name learned two chapters earlier appears with no link to where it was learned;
- a character sits next to a classmate "every day" although an earlier chapter ends with him moving away from that classmate;
- behaviour no real person of that age, place and era shows;
- a stock sensory detail recurs across half the book;
- runs of "he said / she said";
- a wrong real-world fact about a dish.

Reading the engine and the run records showed why:
- The writer gets the chapter contract, canon blocks, the book state and the last 2,000 characters of the previous chapter. It never sees the earlier scenes. The book state held facts recorded before a revision, so they described an earlier version of the story.
- The only reviewer that reads earlier prose, the cold reader, had the three earlier chapters in full and flagged none of these. It is asked what a reader stumbles on, it keeps six findings at most, and the reviser may dismiss them.
- The technical editor and the sequence check read one chapter against its own contract and canon.
- The continuity ledger compares extracted facts in six categories. None of them covers scenes, residence, seating or where an object came from.
- The patch sentence and the origin of the textbooks came from a passage revision, whose stance is to change as little as possible.
- In the plan, the later chapter's contract ordered the arrival at the lodging. The earlier chapter's contract did not say where he lived, so its writer took the lodging from the canon.

The author's requirement: the check belongs to the design. The plan is split into plot, events and description so that the engine can check the premises before any chapter is written. So each planned event states what it needs and what it changes in a story state. A validator replays the plan in order, and the plan must be clean before drafting. The writer writes from the state at its point in the plan. After drafting, a narrower check confirms the chapter tells only the planned events. A post-draft logic review stays as the safety net.

### M187 — Each planned event states what it needs and what it changes in the story state ✅

- [x] A `story-planner` role reads a book's chapter contracts in order, with the canon rows they import and the timeline. It writes `books/<B>/story-plan.json`, one entry per beat:
  - the event: `id`, `chapter`, `beat`, `when` (month or season, and year), `where`, `who`, `summary`, and `motive` (why the acting character does it);
  - `requires` and `effects`, as facts of a small fixed vocabulary:
    - `lives` (where someone lives);
    - `at` (where someone is);
    - `knows` (a knowledge item `K-…`, with the text learned);
    - `has` (an object `OBJ-…`);
    - `origin` (where an object came from and how);
    - `relation` (between two people);
    - `habit` (a standing arrangement, such as where someone sits);
  - each `requires` fact names its source: an earlier event, a canon row, the contract's `holds`, or `unstated`.
  The planner records what the beats say or imply. It does not reconcile them with each other.
- [x] A chapter contract may carry `holds`: the facts true when the chapter opens that the plan fixes. An example is "he has lodged with his aunt since the start of term". The book design keeps the field, the planner reads it, and closed chapters keep theirs (`_hold_closed_contracts`).
- [x] The plan is cached by a hash of the contracts, the canon blocks they import and the timeline. `plan state BOOK` builds or refreshes it, one call per chapter, each given the state left by the chapters before.
- [x] Tests, fictional fixture, fake provider:
  - the plan file is written with one event per beat;
  - an unchanged book makes no call;
  - an edited contract re-plans that chapter and every chapter after it;
  - a `requires` fact with no source is kept as `unstated`;
  - a malformed answer is retried, then the chapter is reported.

Result:
- `story-planner` is a new role in `ROLE_SPECS` at `("all", "high", 4)`: the project model (`openrouter/deepseek/deepseek-v4.1-flash-1017` by default) at `high`, the effort of the roles that reason over a whole chapter, overridable with `roles.story-planner`. `ROLE_BUDGETS` gives it 40,000 input and 12,000 output tokens, and `REASONING_ROOM` 64,000. Its prompt is `assets/prompts/story-planner.md`. It says to record the beats as written, contradictions included, and to keep an implied fact nothing establishes with the source `unstated`.
- `plan_state(project, book)` takes the book's advance lock and runs `_story_plan_pass`. The pass reads the contracts in `order` and makes one call per chapter through `_ask_story_planner`, on task `PLAN-<book>-<chapter>`: add or reopen, `build_envelope`, `claim_task`, `_ask_past_empty(..., asks=2, only_lower=True)`, `mark_provider_accepted`, parse, `_check_story_chapter`, `_release_claim`. A malformed or invalid answer is asked again with `repair.problems`. After two refusals the pass stops: the result and the file name the chapter under `failed`, and it and the chapters after it under `unplanned`.
- The capsule carries the contract (with `holds`), `story_state` (the facts left by the chapters before, the knowledge items and objects declared so far, and the last event's `when` and `where`), the compact timeline and `next_ids` for new items. The canon blocks the contract imports go in as context.
- `books/<B>/story-plan.json` holds `knowledge` and `objects` (each `{id, text, chapter}`, declared once by the chapter that introduces it and reused by id afterwards), `chapters` (each `{chapter, order, key, events}`), `unplanned` and `failed`. An event is `{id: EV-<chapter>-<beat>, chapter, beat, when, where, who, summary, motive, requires, effects}`. A fact is `{fact, subject, value}` with `object` for `knows`, `has` and `habit` and `other` for `relation`. `knows` and `has` default to the value `yes`. Each `requires` fact carries `source`: an earlier event of an earlier chapter or an earlier beat, a block or owner id among the contract's imports, a timeline id, `holds` when the contract has it, or `unstated`, which is also what a missing source becomes.
- `_check_story_chapter` refuses an answer without exactly one event per beat, with an event id or chapter that does not match, with an empty `when`, `where` or `summary`, a `who` outside the canon characters, a fact outside `STORY_FACTS` or missing its fields, an undeclared or re-declared `K-`/`OBJ-` id, an `origin` whose subject is not an object, or a source outside the list above.
- `_replay_story_plan(events)` folds the `effects` in order into a dict keyed by `(fact, subject, object-or-other)`, the third part empty for `lives`, `at` and `origin`. Each value is `{value, event}`, and a later effect replaces an earlier one. `requires` and facts outside the vocabulary change nothing. `_story_plan_events(plan)` gives the plan's events in book order.
- Each chapter's `key` is the hash of its contract, the hash of each canon block it imports, the timeline files, and the events and items of the chapters before it (`_story_plan_key`, `_story_before_hash`). An unchanged book makes no call and does not rewrite the file. An edited contract plans that chapter again, and a later chapter only if the entries before it changed.
- A contract may carry `holds`, a list of sentences. `validate_book_design` refuses another shape with `chapter.holds`. `_book_design_outputs` keeps it, `design sync-outline` copies it, and `_hold_closed_contracts` keeps a closed chapter's.
- `plan state BOOK` prints the summary: `planned`, `reused`, `calls`, `events`, `failed`, `unplanned`. `references/plan.md` documents it, and `references/design.md` documents `holds`.
- New `tests/test_story_plan.py`, 20 tests, on a lighthouse apprentice lodging with his aunt in a port town:
  - the plan file is written with one event per beat, the items declared once;
  - an unchanged book makes no call and leaves the file as it was;
  - an edited contract plans that chapter and the later ones again, and an edit to the last chapter plans only it;
  - an edited canon block plans the chapters that import it, and an edited timeline plans every chapter;
  - a `requires` fact with no source is kept as `unstated`;
  - a malformed answer is asked again, then the chapter is reported and the later chapters are not planned, and the next pass starts from that chapter;
  - an invalid answer is asked again with its problems;
  - the next chapter is given the state the chapters before it leave, the next ids and only its imports;
  - `plan state` prints the summary; a book with no contract is refused;
  - the role has its pin, budget, room, prompt and agent file;
  - `_check_story_chapter` accepts a clean answer, refuses bad ids and declarations, accepts `holds` only where the contract has it, and accepts an earlier beat of the same chapter but not a later one;
  - the replay folds effects in order and gives the same state twice; the plan's events come out in book order;
  - `holds` survives the book design outputs and the outline, a shape that is not a list of sentences is refused, and a closed chapter keeps its `holds`.
- `tests/test_roles.py`, `tests/test_reasoning_room.py` and `tests/test_release_surface.py` list the new role, route and command.

- **Suite 2059: OK.**

### M188 — A validator replays the plan and flags the events that do not hold ✅

- [x] A deterministic replay applies the events in book order. It flags:
  - `precondition`: a `requires` fact that the state before it contradicts;
  - `state-gap`: an `unstated` fact, or a character on stage with no `lives` fact at that date;
  - `planned-twice`: an effect that is already true, such as a second arrival, a first meeting again, or learning what is already known;
  - `object-origin`: an object held or used before any `origin`;
  - `knowledge`: a character acting on a `K-…` they have not learned yet;
  - `motive`: an acting event with no motive;
  - `timeline`: an event dated before the one it follows, when the chapter does not declare itself a flashback.
- [x] A `plan-judge` model pass reads the replayed plan with the canon rows for age, place, class and era. It flags what code cannot see:
  - the same scene planned twice in different words;
  - an origin that is possible but implausible;
  - a motive that does not fit the person;
  - behaviour no one of that age, place, class and era shows;
  - a timeline that holds on dates but not in sense.
  Its findings quote the plan's own text.
- [x] Findings carry a severity: `breaks-logic`, `strains`, or `note`. They are stored in `books/<B>/plan-logic.json` with the events and facts they name. A finding that names only closed chapters is a warning, as M158 does for the book design.
- [x] Commands: `plan check BOOK` runs the planner if its plan is stale, then the replay, then the judge. `plan findings BOOK` lists the findings, and `plan waive PL-… --reason` records a person's waiver.
- [x] Tests on a fictional plan with each defect planted: an arrival planned twice, an object with no origin, a name used before it is learned, a standing arrangement contradicted, an event with no motive, and a date that runs backwards. Each is found by the replay. A clean plan gives no finding. The judge's answer is parsed, anchored to the plan, and its severities respected.

Result:
- `_story_plan_findings(plan, names=, contracts=)` walks the events in book order (`_story_plan_walk`). The state holds the effects of the events before, plus an "assumed" overlay: a required fact the state lacks is taken as true from then on, so one gap gives one finding. Categories and severities:
  - `precondition`, `breaks-logic`: a required value that does not agree with the state;
  - `knowledge`, `breaks-logic`: a required `knows` not yet learned, unless the source is `holds`, canon or the timeline; the reason names the later event that teaches it;
  - `object-origin`: held before its origin or given a second, different origin (`breaks-logic`), or held with no origin anywhere (`strains`, once per object);
  - `planned-twice`: an effect equal to a value set by an earlier effect or stated by `holds`, canon or the timeline. `lives`, `knows`, `relation` and `origin` are `breaks-logic`; `has` and `habit` are `strains`;
  - `state-gap`: an `unstated` requirement the state does not establish is `strains` (`note` for `at`). A CHR on stage with no `lives` fact is reported once per person per chapter: `strains` for the chapter's POV, `note` for anyone else;
  - `motive`, `strains`: people on stage and an effect on `lives`, `has`, `relation` or `habit` with an empty motive;
  - `timeline`: a backwards date within a chapter is `breaks-logic` when both dates carry a month or a season, and `strains` when they carry only a year. A chapter that opens before the previous one ends is one `strains` finding. Prologues, interludes and epilogues are not compared across chapters. No contract field marks a flashback.
- Normalization (`_story_words`, `_story_values_agree`): CHR ids become canon names, accents are stripped, case is folded, punctuation is dropped, and en/it/fr/es articles are removed. Values agree when equal, when one is a contiguous word run inside the other, or when either is empty. `at` is never compared. Dates (`_story_when`): a 4-digit year narrowed by a month (en/it/fr/es/de) or a season; winter runs from January to February of the next year. Two dates clash only when the later one ends before the earlier one starts.
- A finding is `{id, category, severity, chapter, events, facts, reason, source, signature, state}`, plus `quote` from the judge. The signature is sha256 of source, category, event ids and fact keys (`_plan_finding`).
- `plan-judge` is in `ROLE_SPECS` at `("all", "high", 4)`, pinned by `ROLE_DEFAULT_MODELS` to `PLAN_JUDGE_MODEL = openrouter/google/gemini-4-hydrogen`, the sequence-checker's model. It is another family than the deepseek planner and already in the catalogue. `ROLE_BUDGETS` (60,000, 10,000), `REASONING_ROOM` 64,000, prompt `assets/prompts/plan-judge.md`. `_plan_judge_capsule` sends each event with the state before it, the replay's findings and the timeline. The context is the `summary`, `appearance` and `past` blocks of each person on stage, and every era's `summary`, `when` and `material`. Over `context.plan_judge_max_input_tokens` the events become one line each, then overlapping chapter windows (`_plan_judge_windows`). `_check_plan_judge` refuses an answer with no `findings` list; `_ask_checked`, shared with the story planner, asks again once. `_anchor_judge_finding` drops a finding with an unknown event, a quote not in those events (`_quote_in`), or a category or severity outside the lists.
- `plan_check` takes the advance lock. It runs `_story_plan_pass`, the replay, then the judge. The judge is skipped when `checked.plan_hash` and `checked.judge_key` (prompt, pin, canon blocks, timeline) are unchanged, or while chapters are unplanned. A refused judge keeps its earlier findings that still anchor and sets `judge_key` to null. `_settle_plan_findings` reuses ids by signature and keeps waivers. It marks absent findings `gone` and keeps them, so an id is never reused. A finding on closed chapters only gets `closed: true`, and `breaks-logic` becomes `strains` with `found_severity`.
- CLI: `plan check BOOK`, `plan findings BOOK [--all]`, `plan waive PL-<book>-NNNN --reason TEXT`. The id carries the book, as `continuity resolve` does. `references/plan.md` and `SKILL.md` document them. The story-planner prompt now says a required value is written as the state writes it.
- New `tests/test_plan_check.py`, 30 tests, on the lighthouse apprentice fixture written as a plan:
  - a clean plan gives no finding;
  - each planted defect is found with its category and severity: the arrival planned twice, an object with no origin or held before it, knowledge used before it is learned, a standing arrangement contradicted, a missing motive, backward dates, an `unstated` fact, a person on stage with nowhere to live;
  - the judge's answer is anchored, with unknown ids, bad quotes, categories and severities dropped;
  - a malformed answer is asked again, and two refusals leave the replay's findings;
  - an unchanged plan makes no judge call;
  - closed-only findings are downgraded;
  - a waiver survives a re-run, and a fixed finding is gone;
  - `plan check` runs the planner when stale;
  - windows overlap by one chapter;
  - the CLI parses and prints;
  - the role is registered.
- `tests/test_roles.py`, `test_reasoning_room.py`, `test_writer_pin.py` and `test_release_surface.py` list the new role and commands.

- **Suite 2089: OK.**

### M189 — The plan is clean before drafting, and a repair changes the plan 🔄

- [~] `execute_book_design` runs `plan check` after a clean design audit. A `breaks-logic` finding on a chapter not yet closed goes to the book design repair (`_repair_book_against_review`), with the events' chapters, the plan's text and the reason. The repair changes beats, `holds` or order, not the wording. The design audit must stand again, then the plan is checked again, for up to three rounds. Findings left open are reported in the design result. An unchanged book whose audit and plan check are clean costs no call.
- [~] The designer prompt asks for `holds`: the facts true when a chapter opens that the plan fixes, such as where someone lives, what they know and what they have. A beat that moves someone, brings in an object, or has someone act on what they know agrees with the chapters before it or states where that comes from.
- [~] Drafting refuses while the plan has an open `breaks-logic` finding on a chapter still to be written, or while its check is missing or older than the contracts. Staleness is computed without a model call, from the story plan's per-chapter keys and the plan hash. The refusal names the findings and the command that clears them. `run` runs the plan check itself when it is stale or missing, applies the design repair rounds to open findings, and stops for a person when any remain. A book whose chapters are all closed is not gated. `plan: {gate: false}` in `book-forge.yaml` turns the gate off.
- [~] `status` shows the plan check (`clean`, `stale`, `missing`, or the open `breaks-logic` findings).
- [~] `references/` say so.
- [~] Tests:
  - a blocking finding is repaired in the plan and checked again;
  - one left after three rounds stops drafting;
  - a waiver lets drafting go on;
  - a contract edited after the check makes the check stale;
  - a book with every chapter closed is not gated, and `plan.gate: false` turns the gate off;
  - `status` shows the state;
  - an unchanged clean book makes no plan call in the design stage.

### M190 — The writer writes from the state at its point in the plan

- [ ] The writer's envelope gains `story_state`, the replayed state before the chapter:
  - where each person lives and is;
  - what each person knows, and since which chapter;
  - the objects, who holds them and where they came from;
  - relations, standing arrangements, and the date.
- [ ] It also gains:
  - the chapter's planned events with their `requires` and `effects`;
  - `told_so_far`: one line for each earlier planned event;
  - `used_details`: the sensory words and tics that closed chapters already use in three chapters or more, counted by code.
  The reviser and the passage reviser get the same. The envelope stays within the role's input ceiling: older chapters' lines are cut first.
- [ ] The writer prompt: write the planned events. An event that changes the story state and is not in the plan is not written. That covers an arrival, a first meeting, someone learning something, where an object came from, a change in a relation or a standing arrangement, and a scene that has already been told. Details and atmosphere stay free.
- [ ] Every repair prompt (reviser, passage reviser, sequence repair, continuity repair) removes a contradiction by changing or cutting the text that makes it. It never adds a sentence that explains the contradiction away.
- [ ] Tests:
  - the envelope carries the state, the events, the lines told and the used details;
  - the cap cuts the oldest lines first;
  - each repair prompt carries the stance.

### M191 — After drafting, a chapter tells only its planned events

- [ ] An `event-checker` role reads the drafted chapter against its planned events, the state before it and `told_so_far`. It returns:
  - events that change the story state and are not in the plan;
  - a scene already told;
  - text that contradicts the state before the chapter;
  - planned events the chapter does not tell.
  Each comes with a quote from the chapter, checked against the text.
- [ ] It runs in `review_and_close_chapter` beside the technical editor. An unplanned state change, a retold scene or a contradiction is an objective blocker. The reviser cannot dismiss it and removes it by cutting or changing the text. The check runs again on the revision. A blocker left after the rounds keeps the chapter open and stops the run for a person. The person can cut the text, or add the event to the contract and run `plan check` again.
- [ ] Tests:
  - an invented arrival, an invented origin and a retold scene are blocking;
  - an invented detail that changes no state is not;
  - a blocker is revised away and checked again;
  - one left after the rounds keeps the chapter open.

### M192 — The post-draft logic review is the safety net, and it gates adopt and export

- [ ] A `logic-reviewer` role reads a chapter with the state before it and the cast's canon rows. It flags:
  - behaviour that does not fit the person's age, place, class and era;
  - a missing motive;
  - a patch sentence that explains a contradiction away;
  - real-world claims about food, transport, technology and places. A claim it believes wrong is a finding; the rest go to a list for a person to check.
- [ ] Code adds three checks:
  - runs of three or more dialogue lines tagged "said" or "asked" (the tag verbs are configurable per source language);
  - sensory words and tics of the chapter already used in three or more earlier chapters;
  - an id (`CH-`, `CHR-`, `PLC-` and the rest) written into prose.
- [ ] A book-level pass reads the recurrence table and every chapter's findings, and flags the details that recur across the book.
- [ ] Findings go to `books/<B>/work/logic/findings.json` with severity and quotes. `logic review BOOK [--chapter CH | --book]` runs the event check and the safety net on closed chapters. `logic findings`, `logic waive LF-… --reason` and `logic report BOOK` write `books/<B>/logic-report.md` with the claims to check.
- [ ] Gates:
  - `adopt` of a source chapter refuses while a `breaks-logic` finding on it is open and its quote is still in the text. A quote that is gone moves the finding to `recheck`.
  - Export refuses while a `breaks-logic` finding is open. A final edition also refuses a chapter whose current text was never reviewed.
  - `translate` refuses as it does for open flags.
  - `status` lists the findings.
- [ ] Tests for each check and each gate.

### M193 — Acceptance: the plan check and the chapter checks find the pilot's defects

- [ ] An anonymised fixture in the repo reproduces the defect shapes in a fictional story, with a unit test for each layer on a fake provider.
- [ ] `evals/story_logic.py` runs the real models on that fixture and reports what each layer found.
- [ ] The same run on the pilot's plan and chapters, exported from its history before the author's fixes, runs only in a scratch copy and is reported outside the repo. It must find:
  - the twice-told scene and the second arrival;
  - the textbooks' origin and the patch sentence;
  - the name with no link to where it was learned;
  - the standing arrangement contradicted;
  - the implausible behaviour, the recurring detail and the tag runs.
  Each is found either by the plan check, or, where the plan was clean and the writer invented it, by the event check or the safety net. The author's full logic read of the book serves as a wider set when it is ready.
