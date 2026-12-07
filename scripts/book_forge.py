#!/usr/bin/env python3
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import html
import hashlib
import io
import contextlib
import difflib
import functools
import inspect
import copy
import json
import os
import re
import shutil
import signal
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata
import uuid
# M2: brief gate import — robust for both package and direct-file execution
def _load_brief_gate():
    try:
        import importlib.util
        from pathlib import Path as _P
        bf_path = _P(__file__).parent / "brief.py"
        if bf_path.is_file():
            spec = importlib.util.spec_from_file_location("_bf_brief", bf_path)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            return mod.should_gate, mod.BRIEF_QUESTIONS
    except Exception:
        pass
    return (lambda *a, **kw: False), []
_should_brief_gate, BRIEF_QUESTIONS = _load_brief_gate()
# M4: tiered validation
try:
    import importlib.util as _ilu
    import pathlib as _pl
    _vp = _pl.Path(__file__).parent / "validate.py"
    if _vp.is_file():
        _spec = _ilu.spec_from_file_location("_bf_validate", _vp)
        _mod = _ilu.module_from_spec(_spec)
        _spec.loader.exec_module(_mod)
        _validate_tiered_cast = _mod.validate_tiered_cast
        _validate_places = _mod.validate_places_tiered
        _validate_graph = _mod.validate_graph_connectivity
        _split_characters = _mod.split_characters_tiered
    else:
        raise ImportError
except Exception:
    def _validate_tiered_cast(*a, **kw): return []
    def _validate_places(*a, **kw): return []
    def _validate_graph(*a, **kw): return []
    def _split_characters(*a, **kw): return ([],[])

# M3: verbose step logging [1/7]..[7/7] with →/✓/✗ and length → retry
def _log_step(n: int, total: int, msg: str, status: str = "→") -> None:
    import sys
    print(f"[{n}/{total}] {msg} {status}", file=sys.stderr)

def _log_summary(artifacts: list[str]) -> None:
    import sys
    print(f"Summary: artifacts {', '.join(sorted(artifacts))}", file=sys.stderr)

import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path


MODEL = "openrouter/deepseek/deepseek-v4.1-flash-1017"
SCHEMA_VERSION = 1
MODEL_ID = MODEL.split("/", 1)[1]
VARIANT_EFFORTS = {"low": "low", "medium": "medium", "high": "high", "max": "max"}
DEFAULT_EFFORT = "high"
ROLE_SPECS = {
    "book-forge-orchestrator": ("primary", "max", 30),
    "designer": ("all", "medium", 10),
    "writer": ("all", "low", 8),
    "cold-reader": ("all", "low", 5),
    "technical-editor": ("all", "high", 7),
    # `medium` since M101: of 25 defects a human editor found in one closed chapter,
    # three were added by the reviser at `low` while it answered other findings.
    "reviser": ("all", "medium", 8),
    "canon-auditor": ("all", "high", 8),
    "translator": ("all", "low", 7),
    "translation-critic": ("all", "high", 6),
    # A reader, not a reviewer. It is given the translation and the locale style and
    # nothing else — see `_locale_reader_capsule` for why the denial is the design.
    "locale-reader": ("all", "medium", 4),
    # It writes, so it is pinned like the roles that write. Denied the source for the
    # same reason the reader is: post-edited text carries more interference from the
    # source language than text written from scratch (Toral 2019, five language
    # directions), and the sentence has to be rebuilt by someone who cannot see the
    # shape that produced it.
    "locale-reviser": ("all", "medium", 7),
    # The continuity ledger: one cheap read per closed chapter that lists the facts a
    # later chapter can contradict, and one comparison of that list with the earlier
    # ones. Both are advisory and neither writes prose.
    "continuity-extractor": ("all", "low", 4),
    "continuity-checker": ("all", "medium", 4),
    # It rewrites a few words of one chapter to remove a contradiction the checker
    # found, and answers in exact-text edits that the engine verifies before applying.
    "continuity-reviser": ("all", "medium", 4),
    # It reads a chapter after the reviser and before promotion for what cannot
    # happen as written: order of events, staging, timeline, plausibility, who knows
    # what, who said what, and local restatement. It answers in exact-text edits
    # that the engine applies itself (M101). Pinned to SEQUENCE_CHECKER_MODEL.
    "sequence-checker": ("all", "high", 4),
    "judge": ("all", "max", 6),
    "book-forge-smoke": ("primary", "low", 3),
}

# Chorus ensemble — default-on, opt-out via chorus.enabled or --no-chorus.
# Mirrors the user's global opencode.json catalog so every generated project
# exposes the same 5 models without hand-editing provider config.
CHORUS_SYNTHESIZER = "openrouter/google/gemini-3.8-flash"
STYLE_REVIEW_MODELS: list[str] = [
    "openrouter/z-ai/glm-5.3-flash",
    "openrouter/google/gemini-3.8-flash",
    "openrouter/qwen/qwen3.8-flash",
]
# grok-4.6 is in the catalogue and not in this fleet: it is not a general advisor but
# the model the `spicy` rewrite rule names, and `_opencode_config` appends it to every
# project regardless. A project that wants it advising says so in chorus.models.
CHORUS_DEFAULT_MODELS: list[str] = [
    "openrouter/deepseek/deepseek-v4.1-flash-1017",
    "openrouter/z-ai/glm-5.3-flash",
    "openrouter/qwen/qwen3.8-flash",
    "openrouter/google/gemini-3.8-flash",
]
# Prose style presets. A project picks one in book-forge.yaml under `style.preset`;
# the named file is appended to the role prompt of every role that writes or judges
# prose, so the register is part of the envelope hash and a change to it makes
# unwritten work stale rather than silently mixing two registers in one book.
DEFAULT_STYLE_PRESET = "plain-concrete"
STYLE_PROMPT_ROLES = frozenset({"writer", "reviser", "style-review", "passage-reviser"})


# Per-model provider pin and reasoning ladder — taken from the global config.
# Each entry mirrors provider.openrouter.models[<id>] in ~/.config/opencode/opencode.json.
CHORUS_MODEL_CONFIGS: dict[str, dict[str, object]] = {
    # Primary. `limit` is not decoration: `_model_input_window` divides the context by
    # four, and a model missing from this map falls back to `ROLE_BUDGETS[role][0] * 8`
    # instead. The window is 1_048_576 against the 1_310_720 of the v4-flash-0731 this
    # replaced on 2026-09-19, so every role's envelope lost about 65k tokens that day.
    # The ladder keeps `medium` because designer, locale-reader and locale-reviser pin
    # it, and a step absent from `variants` has nothing to resolve against.
    "openrouter/deepseek/deepseek-v4.1-flash-1017": {
        # The vendor's own endpoint went to `Insufficient Balance` on 2026-11-01 and, pinned
        # alone with fallbacks off, took every call of every role on this model with it.
        # Three other endpoints serve the same weights; the vendor stays last.
        "provider": {
            "order": ["alibaba", "together", "fireworks", "deepseek"],
            "only": ["alibaba", "together", "fireworks", "deepseek"],
            "allow_fallbacks": True,
        },
        "default_effort": "high",
        "variants": {"low": "low", "medium": "medium", "high": "high", "max": "max"},
        "limit": {"context": 1048576, "output": 131072},
    },
    "openrouter/z-ai/glm-5.3-flash": {
        "provider": {"order": ["z-ai"], "only": ["z-ai"], "allow_fallbacks": False},
        "default_effort": "high",
        "variants": {"low": "low", "medium": "medium", "high": "high", "max": "max"},
        "limit": {"context": 1048576, "output": 131072},
    },
    # The only model of the catalog whose OpenRouter parameters omit reasoning_effort:
    # it reasons, but the effort is not steerable, so it declares the one operating
    # point it has rather than a ladder whose steps would all behave the same.
    #
    # `reasoning_control: budget` — its reasoning is steered by a token budget, and
    # OpenCode supplies that budget itself: models.dev lists `budget_tokens` for it,
    # so OpenCode 1.18.32 builds its `high` variant as `reasoning: {max_tokens}`. The
    # generated entry used to add `reasoning: {effort}` beside it, OpenRouter
    # received both, and every style review on this model died on HTTP 400, "Only
    # one of reasoning.effort and reasoning.max_tokens can be specified" (Ground
    # Truth pilot, ATT-0007/0022/0032). Reproduced and fixed on a fixture project
    # 2026-09-28: without the effort the same agent answers.
    "openrouter/qwen/qwen3.8-flash": {
        "provider": {"order": ["alibaba"], "only": ["alibaba"], "allow_fallbacks": False},
        "default_effort": "high",
        "variants": {"high": "high"},
        "reasoning_control": "budget",
        "limit": {"context": 1000000, "output": 131072},
    },
    # Kept when the whitelist was cut to five on 2026-09-19, for the `spicy` rewrite
    # rule: it is the model the others refuse that work, and nothing left replaces it.
    "openrouter/x-ai/grok-4.6": {
        "provider": {"order": ["xai"], "only": ["xai"], "allow_fallbacks": False},
        "default_effort": "high",
        "variants": {"low": "low", "medium": "medium", "high": "high", "xhigh": "xhigh"},
    },
    # Released 2026-09-02, and reachable only from OpenCode 1.18.27 or newer: the
    # 1.18.23 binary that shipped before it answered `Model not found` however the model
    # was written into the project's config, because it validates against a list of its
    # own rather than against `~/.cache/opencode/models.json`. That note sat above the
    # gemini-3.7-flash entry until 2026-09-19, describing a model released three weeks
    # earlier than the date it carried.
    #
    # It is also the synthesizer, and the pin of the monolingual translation rewrite.
    # Both were gpt-5.6-terra's until the whitelist dropped it. The argument that put
    # the rewrite on the most capable model available is unchanged: it is the only call
    # whose envelope carries no source text, and it decides whether a translated book
    # reads, so it does not fall back to the primary.
    "openrouter/google/gemini-3.8-flash": {
        "provider": {"order": ["google-vertex", "google-ai-studio"],
                     "only": ["google-vertex", "google-ai-studio"], "allow_fallbacks": False},
        "default_effort": "high",
        "variants": {"low": "low", "medium": "medium", "high": "high"},
    },
    # The sequence-checker's pin (M101), and no chorus list names it by default. On
    # the bench of one chapter against a human editor's 25 defects of order, staging,
    # timeline and repetition, asked through this engine's opencode path at `high`,
    # it found 6 per read where gemini-3.8-flash found 3.5 and grok-4.6 2.5.
    "openrouter/google/gemini-4-hydrogen": {
        "provider": {"order": ["google-vertex", "google-ai-studio"],
                     "only": ["google-vertex", "google-ai-studio"], "allow_fallbacks": False},
        "default_effort": "high",
        "variants": {"low": "low", "medium": "medium", "high": "high"},
    },
}
# The one role whose default pin is not MODEL by its own measurement, not by a
# project's choice: `roles.sequence-checker` in book-forge.yaml still overrides it.
SEQUENCE_CHECKER_MODEL = "openrouter/google/gemini-4-hydrogen"


def _chorus_slug(model: str) -> str:
    """Stable slug for advisor agent file: openrouter/x-ai/grok-4.6 -> grok-4-6."""
    slug = model.split("/", 1)[1].replace("/", "-").replace(".", "-")
    # x-ai/grok-4.6 -> x-ai-grok-4-6 -> grok-4-6 for brevity
    if slug.startswith("x-ai-"):
        slug = slug[len("x-ai-"):]
    if slug.startswith("z-ai-"):
        slug = slug[len("z-ai-"):]
    return slug


def _chorus_advisor_name(model: str) -> str:
    return f"advisor-{_chorus_slug(model)}"


# Every model the catalog configures, not only the default fleet: a project may name
# any of them in chorus.models, and an advisor missing from these maps has no budget
# and no expected pin, so it dies as a non-blocking chorus failure.
CHORUS_ADVISOR_SPECS: dict[str, tuple[str, str, int]] = {
    _chorus_advisor_name(m): ("all", str(CHORUS_MODEL_CONFIGS[m].get("default_effort", DEFAULT_EFFORT)), 6)  # type: ignore[union-attr]
    for m in CHORUS_MODEL_CONFIGS
}
# Dedicated synthesizer agent (pro/max) for chorus synthesis.
CHORUS_SYNTHESIZER_AGENT = "chorus-synthesizer"
# Reverse map advisor agent name -> model id, for resolved-pin verification.
CHORUS_ADVISOR_MODELS: dict[str, str] = {_chorus_advisor_name(m): m for m in CHORUS_MODEL_CONFIGS}
# One writer agent per catalogue model. Drafting a chapter with several models at
# once needs several pins live in the same project, which a single `writer` agent
# cannot hold; these are that agent once per model, sharing its prompt, its budget
# and the project register, one pin apart.
def _writer_candidate_name(model: str) -> str:
    return f"writer-{_chorus_slug(model)}"


def _translator_candidate_name(model: str) -> str:
    return f"translator-{_chorus_slug(model)}"


def _reviser_candidate_name(model: str) -> str:
    return f"reviser-{_chorus_slug(model)}"


# Every model in the catalogue offers `high`, and it is the only step `qwen3.8-flash`
# offers at all. Pinning the candidates to it compares three models rather than
# three efforts, and the winner is kept at the effort its draft was read at.
BAKEOFF_VARIANT = "high"
WRITER_CANDIDATE_MODELS: dict[str, str] = {_writer_candidate_name(m): m for m in CHORUS_MODEL_CONFIGS}
TRANSLATOR_CANDIDATE_MODELS: dict[str, str] = {_translator_candidate_name(m): m for m in CHORUS_MODEL_CONFIGS}
# Both families in one map, role -> (model, the role whose prompt and budget it uses).
# A candidate is a pin and nothing else: the agent file carries the model, the steps
# and the permissions, and the instruction comes from the base role's prompt. They
# are kept apart by base role because an agent whose body says *you are the writer*
# answering a translation capsule is a contamination nobody would find in the output.
REVISER_CANDIDATE_MODELS: dict[str, str] = {_reviser_candidate_name(m): m for m in CHORUS_MODEL_CONFIGS}
CANDIDATE_MODELS: dict[str, tuple[str, str]] = {
    **{role: (model, "writer") for role, model in WRITER_CANDIDATE_MODELS.items()},
    **{role: (model, "translator") for role, model in TRANSLATOR_CANDIDATE_MODELS.items()},
    **{role: (model, "locale-reviser") for role, model in REVISER_CANDIDATE_MODELS.items()},
}


def _project_config(root: Path) -> dict[str, object]:
    """The project's book-forge.yaml, or an empty config where there is none yet."""
    try:
        return _read_json(root / "book-forge.yaml")
    except (OSError, ValueError):
        return {}


def _role_overrides(config: dict[str, object] | None) -> dict[str, dict[str, object]]:
    roles = (config or {}).get("roles")
    if not isinstance(roles, dict):
        return {}
    return {str(name): value for name, value in roles.items() if isinstance(value, dict)}


def _chorus_synthesizer(config: dict[str, object] | None) -> str:
    """The model the project names under `chorus.synthesizer`, or the default.

    `status` reported the configured synthesizer while the agent file and the
    dispatch used the constant, so the pilot's deepseek-v4.1-flash synthesizer ran
    on gemini-3.8-flash. A short catalogue name is accepted as the chorus is.
    """
    chorus = (config or {}).get("chorus")
    named = chorus.get("synthesizer") if isinstance(chorus, dict) else None
    if not isinstance(named, str) or not named.strip():
        return CHORUS_SYNTHESIZER
    named = named.strip()
    if named.startswith("openrouter/") and named.count("/") >= 2:
        return named
    try:
        return _resolve_catalogue_model(named)
    except BookForgeError as exc:
        raise BookForgeError(f"chorus.synthesizer names a model the catalogue does not configure: {named}") from exc


def _role_pin(config: dict[str, object] | None, role: str) -> tuple[str, str]:
    """The (model, variant) a role runs under, as a full `openrouter/...` path.

    One constant used to answer for every role, so the writer was DeepSeek because
    the canon-auditor was, and the only way to change the prose model was to move
    the whole pipeline onto it. A project names its exception under `roles.<role>`
    in book-forge.yaml and nothing else moves.
    """
    if role in CANDIDATE_MODELS:
        return CANDIDATE_MODELS[role][0], BAKEOFF_VARIANT
    if role == CHORUS_SYNTHESIZER_AGENT:
        synthesizer = _chorus_synthesizer(config)
        cfg = CHORUS_MODEL_CONFIGS.get(synthesizer, {})
        variant = str(cfg.get("default_effort", "max")) if isinstance(cfg, dict) else "max"
        return synthesizer, variant
    if role in CHORUS_ADVISOR_MODELS:
        return CHORUS_ADVISOR_MODELS[role], CHORUS_ADVISOR_SPECS[role][1]
    if role.startswith("advisor-"):
        # A project may name a chorus model the catalogue never heard of. It gets an
        # agent, a generic lens and the default ladder, and it must keep them: the
        # pin it runs under is the one its own project declared.
        for model in _chorus_models_from_config(config or {}):
            if _chorus_advisor_name(model) == role:
                cfg = CHORUS_MODEL_CONFIGS.get(model, {})
                return model, str(cfg.get("default_effort", DEFAULT_EFFORT))
    if role not in ROLE_SPECS:
        raise BookForgeError(f"Role cannot run headlessly: {role}")
    if role == "translation-critic":
        return _translation_critic_pin(config, _role_pin(config, "translator")[0])
    model, variant = (SEQUENCE_CHECKER_MODEL if role == "sequence-checker" else MODEL), ROLE_SPECS[role][1]
    override = _role_overrides(config).get(role)
    # Each role is pinned on its own, model and effort; no role inherits either from
    # another. The reviser once followed an overridden writer's whole pin, and with
    # the writer at `low` it lost the `medium` its repairs were measured to need.
    if not override:
        return model, variant
    requested_model = str(override.get("model") or "").strip()
    if requested_model:
        if requested_model not in CHORUS_MODEL_CONFIGS:
            raise BookForgeError(
                f"roles.{role}.model names a model the catalogue does not configure: {requested_model}. "
                f"Known: {', '.join(sorted(CHORUS_MODEL_CONFIGS))}"
            )
        model = requested_model
    ladder = CHORUS_MODEL_CONFIGS[model].get("variants") or {}
    requested_variant = str(override.get("variant") or "").strip()
    if requested_variant:
        if requested_variant not in ladder:
            raise BookForgeError(
                f"roles.{role}.variant {requested_variant} is not a step {model} offers: "
                f"{', '.join(sorted(ladder))}"
            )
        variant = requested_variant
    elif variant not in ladder:
        # The role's own effort is not on the new model's ladder, and a step it does
        # not have cannot be asked for. Its declared operating point stands in.
        variant = str(CHORUS_MODEL_CONFIGS[model].get("default_effort", DEFAULT_EFFORT))
    return model, variant


def _translation_critic_pin(config: dict[str, object] | None, translator_model: str) -> tuple[str, str]:
    """The critic's pin, which may never be the translator's.

    A model rereading its own rendering shares the blind spots that produced it
    and approves them, so the pass costs a call and finds nothing. The default is
    the catalogue's judge-grade model, and it steps aside to the project pin when
    the translator already holds it.
    """
    override = _role_overrides(config).get("translation-critic")
    if override and str(override.get("model") or "").strip():
        model = str(override["model"]).strip()
        if model == translator_model:
            raise BookForgeError(
                f"roles.translation-critic.model is the translator's own model ({model}). "
                "A translation reread by the model that wrote it is approved, not audited: "
                "name a different catalogue model, or leave it unset for the default"
            )
        if model not in CHORUS_MODEL_CONFIGS:
            raise BookForgeError(
                f"roles.translation-critic.model names a model the catalogue does not configure: {model}"
            )
        ladder = CHORUS_MODEL_CONFIGS[model].get("variants") or {}
        variant = str(override.get("variant") or "").strip() or str(CHORUS_MODEL_CONFIGS[model].get("default_effort", DEFAULT_EFFORT))
        if variant not in ladder:
            raise BookForgeError(
                f"roles.translation-critic.variant {variant} is not a step {model} offers: {', '.join(sorted(ladder))}"
            )
        return model, variant
    model = CHORUS_SYNTHESIZER if CHORUS_SYNTHESIZER != translator_model else MODEL
    if model == translator_model:
        # Both defaults are the translator's. Any other catalogue model is a better
        # reader than the one being read, and the order is fixed so the choice is
        # the same on every machine.
        model = next(name for name in sorted(CHORUS_MODEL_CONFIGS) if name != translator_model)
    ladder = CHORUS_MODEL_CONFIGS[model].get("variants") or {}
    variant = ROLE_SPECS["translation-critic"][1]
    if variant not in ladder:
        variant = str(CHORUS_MODEL_CONFIGS[model].get("default_effort", DEFAULT_EFFORT))
    return model, variant


def _expected_pin(role: str, config: dict[str, object] | None = None) -> tuple[str, str]:
    """Expected (model_id, variant) of the resolved agent for a role, mirroring _write_agents."""
    model, variant = _role_pin(config, role)
    return model.split("/", 1)[1], variant


class BookForgeError(RuntimeError):
    pass


class ContextOverflowError(BookForgeError):
    def __init__(self, estimated: int, budget: int, contributors: list[dict[str, object]]):
        self.estimated = estimated
        self.budget = budget
        self.contributors = contributors
        summary = ", ".join(f"{row['name']}={row['estimated_tokens']}" for row in contributors[:5])
        super().__init__(f"Context estimate {estimated} exceeds budget {budget} (estimated_input {estimated} > budget {budget}); contributors: {summary}")


class ProviderOutcomeUnknown(BookForgeError):
    def __init__(self, session_id: str | None, message: str):
        self.session_id = session_id
        super().__init__(message)


class ReasoningCeilingSpent(BookForgeError):
    """The model answered, was charged for it, and left no text to read.

    Measured over every translation-critic call landfall has made: 40 calls, 22 of
    which returned `output: 0` after exactly 32000 tokens of reasoning — $1.91 of
    the $3.36 the role has cost, for no characters. It is a third failure class,
    and the two remedies this engine already has are both wrong for it. Re-asking
    with what was wrong about the last answer is right for a malformed one and
    empty here, because there is no answer to say anything about. Waiting is right
    for a provider that went quiet and wrong here, because the provider replied and
    billed. The remedy is to change the question — which is what the designer, the
    audit and `_audit_proposal` each concluded before this.
    """


class MalformedAnswer(BookForgeError):
    """The model answered with text that is not the JSON object the contract asks for.

    Variance, not a verdict: on the pilot the reviser's answer broke on one
    single-quoted value 22,955 characters in (ATT-0027) and the identical envelope
    answered cleanly on the next ask. Told apart from an answer that parses and is
    wrong, which is a finding about the work and is not re-asked.
    """


class ProviderProducedNothing(BookForgeError):
    """The call passed its clock, or was refused, with nothing accepted on the wire.

    Nothing was accepted, so nothing was paid for and the question can simply be
    asked again — unlike `ProviderOutcomeUnknown`, where a session id means a
    retry may pay twice and a person decides. Landfall's re-audit ended on this,
    six windows in, over a call that cost nothing and could have been re-asked.
    A refusal is the same event when the provider's error status is all that came
    back (`_refused_before_answering`): a content refusal (403,
    `data_inspection_failed`) ended a run that passed on the identical envelope.
    """


class ProviderLimitReached(BookForgeError):
    """The provider refused the call for a limit that asking again cannot clear.

    A spending cap, a quota or exhausted credit is settled before the call is made,
    so every retry spends its latency for an outcome fixed in advance. Landfall spent
    three stage attempts per task on `Key limit exceeded (daily limit)` and reported
    it as `the critic was not read in 3 ask(s)`, which sent the operator to the model
    and the memory file. Raised instead of `ProviderOutcomeUnknown` so the run stops
    on the first one and quotes what the provider said.
    """


class StaleRuntime(ProviderLimitReached):
    """The project's generated agents pin a model the project's config no longer names.

    Not a provider refusal, but handled as one on purpose: every retry handler that
    lets `ProviderLimitReached` through stops on this too, because asking again
    cannot clear it. After the Ground Truth pilot re-pinned its translator, three
    attempts were claimed, recorded as `validation_failed`, and each ended telling
    the operator to run `runtime sync`. `claim_task` now refuses first.
    """


# Substrings that mark a provider refusal a retry cannot clear. Matched against the
# provider's own message, lowercased; deliberately narrow, because a refusal wrongly
# called permanent stops a run that would have recovered by asking again.
PROVIDER_LIMIT_MARKS = (
    "key limit exceeded",
    "quota exceeded",
    "insufficient credit",
    "insufficient_quota",
    "exceeded your current quota",
    "billing hard limit",
    "credit balance is too low",
    "payment required",
    # Both seen as refusals the provider answered with a status, the class that is
    # now asked again (M110); without a mark each would wait out every retry.
    "requires more credits",
    "insufficient balance",
)


def _provider_errors_in(events: list[dict[str, object]]) -> list[str]:
    """What the provider itself said, out of the event stream OpenCode relayed.

    The engine writes this stream to `provider-events.jsonl` and then builds its
    failure from OpenCode's `stderr`, which describes a call that did not complete
    and never the reason. Everything here is already parsed by the caller.
    """
    said: list[str] = []
    for event in events:
        if event.get("type") != "error":
            continue
        error = event.get("error")
        if not isinstance(error, dict):
            continue
        data = error.get("data") if isinstance(error.get("data"), dict) else {}
        message = str((data or {}).get("message") or error.get("message") or "").strip()
        name = str(error.get("name") or "").strip()
        if message:
            said.append(f"{name}: {message}" if name else message)
        elif name:
            said.append(name)
    return said


def _is_provider_limit(said: list[str]) -> bool:
    return any(mark in one.lower() for one in said for mark in PROVIDER_LIMIT_MARKS)


def _provider_statuses_in(events: list[dict[str, object]]) -> list[int]:
    """The HTTP status of each error the provider answered with, where it gave one.

    OpenCode types most of them as `APIError` with a `statusCode`. One it cannot
    type arrives as `UnknownError` whose message is the provider's own body,
    `{"code":403,"message":"Output data may contain inappropriate content.",...}`.
    """
    statuses: list[int] = []
    for event in events:
        error = event.get("error") if event.get("type") == "error" else None
        if not isinstance(error, dict):
            continue
        data = error.get("data") if isinstance(error.get("data"), dict) else {}
        status = data.get("statusCode")
        if not isinstance(status, int):
            try:
                status = json.loads(str(data.get("message") or "")).get("code")
            except (ValueError, AttributeError):
                status = None
        if isinstance(status, int) and 400 <= status < 600:
            statuses.append(status)
    return statuses


def _refused_before_answering(events: list[dict[str, object]]) -> bool:
    """Whether the provider's error status is all that came back.

    A status is the provider answering the request with a refusal, and with no text
    and no finished step beside it nothing was written or counted, so asking again
    cannot pay twice. An error without a status is not enough: OpenCode relays no
    reasoning, so a connection dropped after the provider had spent reads the same.
    """
    return bool(_provider_statuses_in(events)) and all(
        event.get("type") in {"step_start", "error"} for event in events
    )


def _write_json(path: Path, value: object) -> None:
    _write_bytes_atomic(path, (json.dumps(value, indent=2, sort_keys=True) + "\n").encode())


def _write_bytes_atomic(path: Path, value: bytes, *, note: bool = True) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temp_name = tempfile.mkstemp(prefix=f".{path.name}-", dir=path.parent)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(value)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_name, path)
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)
    if note:
        _note_written(path)


def _json_bytes(value: object) -> bytes:
    return (json.dumps(value, indent=2, sort_keys=True) + "\n").encode()


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _read_json(path: Path) -> dict[str, object]:
    text = path.read_text(encoding="utf-8")
    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        # Option A: YAML-tolerant fallback for outline.yaml (converted to real YAML). pyyaml available.
        try:
            import yaml  # type: ignore
            value = yaml.safe_load(text)
        except Exception as exc:
            raise BookForgeError(f"Invalid project file {path}: {exc}") from exc
        if value is None:
            value = {}
    except OSError as exc:
        raise BookForgeError(f"Invalid project file {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise BookForgeError(f"Expected an object in {path}")
    return value


def _project_root_from(attempt_dir: Path) -> Path:
    """Resolve the project root from an attempt dir, walking up to the nearest
    ancestor containing a `.book-forge` directory. Works for the run-attempt
    layout (root/.book-forge/runs/RUN-x/attempts/ATT-x) and for chorus tmp dirs
    created under the project root. Fail closed when no ancestor qualifies."""
    candidate = attempt_dir
    while True:
        if (candidate / ".book-forge").is_dir():
            return candidate
        if candidate.parent == candidate:
            raise BookForgeError(f"Cannot locate project root above {attempt_dir}")
        candidate = candidate.parent


def _project_root(project: Path | str) -> Path:
    root = Path(project).expanduser().resolve()
    if not (root / "book-forge.yaml").is_file():
        raise BookForgeError(f"Not a Book Forge universe: {root}")
    state_path = root / ".book-forge" / "state.json"
    if state_path.is_file():
        machine_state = _read_json(state_path)
        if machine_state.get("source_locked"):
            configured = _canonical_locale(str(_read_json(root / "book-forge.yaml").get("source_language", "")))
            locked = _canonical_locale(str(machine_state.get("source_language", "")))
            if configured != locked:
                raise BookForgeError(
                    f"Source language is locked to {locked} after chapter closure; restore book-forge.yaml"
                )
    return root


def _next_id(existing: list[str], prefix: str) -> str:
    used = {int(value.removeprefix(prefix)) for value in existing if value.startswith(prefix) and value.removeprefix(prefix).isdigit()}
    number = 1
    while number in used:
        number += 1
    return f"{prefix}{number:04d}"


def _next_attempt_id(root: Path, plan: dict[str, object]) -> str:
    """The next attempt id, counting what exists rather than what the plan lists.

    The plan is not the record of what exists: a reset drops the attempts of the
    tasks it drops and a settled run prunes more, while the directories stay
    because they are the audit trail. Allocating from the plan alone walks the
    counter back over occupied ground, and the first claim to land on an occupied
    id dies on the immutability guard that protects that evidence. Landfall hit it
    with 207 directories against 69 planned attempts.
    """
    existing = [str(row["id"]) for row in plan.get("attempts", [])]
    runs = root / ".book-forge" / "runs"
    if runs.is_dir():
        existing.extend(path.name for path in runs.glob("*/attempts/ATT-*") if path.is_dir())
    return _next_id(existing, "ATT-")


def _block_record(block: str) -> dict[str, str]:
    if not re.fullmatch(r"[A-Z][A-Z0-9-]*#[a-z0-9][a-z0-9-]*", block):
        raise BookForgeError(f"Invalid addressable block: {block}")
    return {"block": block, "hash": hashlib.sha256(block.encode()).hexdigest()}


def _openrouter_settings(config: dict[str, object] | None) -> dict[str, object]:
    """The `openrouter` block of the project config, validated.

    `api_key_file` is a path that OpenCode resolves itself (`{file:<path>}`); the
    engine never opens it. A value that looks like a key is refused so a secret cannot
    land in a file that gets committed.
    """
    block = (config or {}).get("openrouter")
    if block is None:
        return {}
    if not isinstance(block, dict):
        raise BookForgeError("book-forge.yaml `openrouter` must be an object")
    out: dict[str, object] = {}
    key_file = block.get("api_key_file")
    if key_file is not None:
        text = str(key_file).strip()
        if not text or text.startswith("sk-") or text.startswith("{file:"):
            raise BookForgeError("openrouter.api_key_file must be the path of a file that holds the key, not the key itself")
        out["api_key_file"] = text
    app_name = block.get("app_name")
    if app_name is not None:
        text = str(app_name).strip()
        if not text or text.startswith("sk-"):
            raise BookForgeError("openrouter.app_name must be a plain name")
        out["app_name"] = text
    return out


def _opencode_config(chorus_models: list[str] | None = None, config: dict[str, object] | None = None) -> dict[str, object]:
    """Build opencode.json from the models the project's config names, and no others.

    `chorus_models` is that list (`_runtime_models`), or it is derived from `config`.
    The style reviewers and grok used to be appended to every project, so the pilot's
    runtime carried a grok-4.6 entry it had never declared.
    """
    models = list(chorus_models) if chorus_models is not None else _runtime_models(config or {})
    # A role pinned to a model outside the chorus would resolve against a catalogue
    # that never heard of it, and the agent would die on its first call.
    for role_name in ROLE_SPECS:
        pinned = _role_pin(config, role_name)[0]
        if pinned not in models:
            models.append(pinned)
    # Ensure primary MODEL is included even if caller filters.
    if MODEL not in models:
        models = [MODEL] + [m for m in models if m != MODEL]
    models_dict: dict[str, object] = {}
    for mid in models:
        cfg = CHORUS_MODEL_CONFIGS.get(mid)
        if cfg is None:
            # Unknown model: primary ladder, but no provider pin. Borrowing another
            # vendor's pin with allow_fallbacks disabled routes the model to providers
            # that cannot serve it, and the call dies as a non-blocking advisor error.
            cfg = {"default_effort": DEFAULT_EFFORT, "variants": VARIANT_EFFORTS}
        model_id = mid.split("/", 1)[1]
        variants = cfg["variants"]  # type: ignore[index]
        # `reasoning: {effort}`, not `reasoningEffort`. The OpenRouter provider
        # spreads a model's options verbatim into the request body and reads
        # `reasoning`; `reasoningEffort` is not a key it knows, so it travelled as
        # an unknown field and was dropped, and every variant on this ladder set no
        # effort at all. That is why lowering the effort never helped on any role
        # that spent its ceiling — the lever was not connected to anything. Recorded
        # in the plan as a mystery for two days before the key was read out of the
        # provider bundled in the binary.
        options: dict[str, object] = {"reasoning": {"effort": cfg["default_effort"]}}
        variant_options = {name: {"reasoning": {"effort": effort}} for name, effort in variants.items()}  # type: ignore[union-attr]
        if cfg.get("reasoning_control") == "budget":
            # OpenCode's own variant carries `reasoning.max_tokens` for this model;
            # the effort beside it is refused by OpenRouter with HTTP 400. The
            # variant names stay, so agents and receipts keep their pin.
            options = {}
            variant_options = {name: {} for name in variants}  # type: ignore[union-attr]
        if "provider" in cfg:
            options["provider"] = cfg["provider"]
        entry: dict[str, object] = {
            "options": options,
            "variants": variant_options,
        }
        if "limit" in cfg:
            entry["limit"] = cfg["limit"]  # type: ignore[index]
        models_dict[model_id] = entry
    openrouter: dict[str, object] = {"models": models_dict}
    settings = _openrouter_settings(config)
    provider_options: dict[str, object] = {}
    if "api_key_file" in settings:
        provider_options["apiKey"] = "{file:" + str(settings["api_key_file"]) + "}"
    if "app_name" in settings:
        provider_options["headers"] = {"X-Title": settings["app_name"]}
    if provider_options:
        openrouter["options"] = provider_options
    return {
        "$schema": "https://opencode.ai/config.json",
        "model": MODEL,
        "small_model": MODEL,
        "provider": {"openrouter": openrouter},
    }


def _runtime_models(config: dict[str, object]) -> list[str]:
    """Every model the project's runtime has to be able to call.

    The chorus, plus anything a role pin or the rewriter chain names. Without the last
    of these, a chain naming a model outside the chorus has no generated agent for it:
    landfall's second writer died on `Agent reviser-openai-gpt-5-6-terra not found`, the
    recovery regenerated the runtime from the chorus — which is where the model was
    not — and the repeated failure blocked the run.
    """
    models = list(_chorus_models_from_config(config))
    declared = config.get("translation")
    chain = (declared or {}).get("rewriters") if isinstance(declared, dict) else None
    named = list(chain) if isinstance(chain, list) else []
    # The style reviewers the project runs — declared, or the default set while the
    # pass is on — and any reviewer a tag rule names (the `spicy` rule's grok).
    # Nothing is added that the config does not name: M52.
    if _style_review_enabled(config):
        named.extend(_style_review_models(config))
        named.extend(str(rule["reviewer"]) for rule in _style_review_rules(config) if rule.get("reviewer"))
    named.append(_chorus_synthesizer(config))
    for role_name in ROLE_SPECS:
        try:
            named.append(_role_pin(config, role_name)[0])
        except BookForgeError:
            continue
    for model in named:
        resolved = str(model).strip()
        if resolved and resolved not in models:
            models.append(resolved)
    return models


def _chorus_models_from_config(config: dict[str, object]) -> list[str]:
    """Read chorus.models from book-forge.yaml, fallback to defaults."""
    chorus = config.get("chorus")
    if isinstance(chorus, dict):
        models = chorus.get("models")
        if isinstance(models, list) and all(isinstance(m, str) for m in models):
            # Validate each entry looks like openrouter/...
            filtered = [m for m in models if "/" in m and m.startswith("openrouter/")]
            if filtered:
                return filtered
    return list(CHORUS_DEFAULT_MODELS)


def _chorus_enabled(config: dict[str, object]) -> bool:
    chorus = config.get("chorus")
    if isinstance(chorus, dict) and "enabled" in chorus:
        return bool(chorus["enabled"])
    return True


def _style_review_enabled(config: dict[str, object]) -> bool:
    """Style review via chorus on chapters: on by default, opt-out with chorus.style_review: false or {enabled:false}."""
    chorus = config.get("chorus")
    if isinstance(chorus, dict) and "style_review" in chorus:
        sr = chorus["style_review"]
        if isinstance(sr, dict):
            return bool(sr.get("enabled", True))
        return bool(sr)
    return True

def _style_review_models(config: dict[str, object]) -> list[str]:
    chorus = config.get("chorus")
    if isinstance(chorus, dict):
        sr = chorus.get("style_review")
        if isinstance(sr, dict) and isinstance(sr.get("models"), list):
            return [m for m in sr["models"] if isinstance(m, str) and "/" in m]
        if isinstance(sr, dict) and isinstance(sr.get("default_models"), list):
            return [m for m in sr["default_models"] if isinstance(m, str) and "/" in m]
    return list(STYLE_REVIEW_MODELS)

def _style_preset_dir() -> Path:
    return Path(__file__).resolve().parents[1] / "assets" / "prompts" / "style"


def available_style_presets() -> list[str]:
    directory = _style_preset_dir()
    if not directory.is_dir():
        return []
    return sorted(path.stem for path in directory.glob("*.md"))


def _style_config(config: dict[str, object]) -> dict[str, object]:
    style = config.get("style")
    if style is None:
        return {}
    if not isinstance(style, dict):
        raise BookForgeError("book-forge.yaml: style must be an object")
    return style


def _style_preset_name(config: dict[str, object]) -> str:
    style = _style_config(config)
    preset = style.get("preset", DEFAULT_STYLE_PRESET)
    if not isinstance(preset, str) or not preset.strip():
        raise BookForgeError("book-forge.yaml: style.preset must be a non-empty string")
    return preset.strip()


def _style_directives(config: dict[str, object]) -> list[str]:
    style = _style_config(config)
    directives = style.get("directives", [])
    if not isinstance(directives, list) or any(not isinstance(row, str) for row in directives):
        raise BookForgeError("book-forge.yaml: style.directives must be a list of strings")
    return [row.strip() for row in directives if row.strip()]


def _style_block(config: dict[str, object]) -> str:
    """The project's prose register, as it is appended to a prose role's prompt.

    An unknown preset fails: falling back to the default would write a whole book
    in a register nobody chose, and the mistake would only surface in the prose.
    """
    preset = _style_preset_name(config)
    path = _style_preset_dir() / f"{preset}.md"
    if not path.is_file():
        known = ", ".join(available_style_presets()) or "none installed"
        raise BookForgeError(f"Unknown style preset: {preset} (available: {known})")
    body = path.read_text(encoding="utf-8").strip()
    lines = [body] if body else []
    directives = _style_directives(config)
    if directives and lines:
        lines.append("")
    lines.extend(f"- {directive}" for directive in directives)
    if not lines:
        return ""
    return "## Prose style\n\n" + "\n".join(lines)


# Sentence shapes that mark generated prose, found by pattern so that the style
# reviewer judges located hits instead of searching a chapter for them. Only the
# shapes measured in promoted chapters are here: the negated contrast and the row
# of negated fragments (blader/humanizer, MIT, from Wikipedia:Signs of AI writing).
# Marked vocabulary, short paragraphs and triads were measured too and left out:
# no marked word appeared, and the other two matched ordinary narration.
_NEGATED_CONTRAST = re.compile(
    r"\bnot\s+(?:just\s+|only\s+|merely\s+)?(?P<head>\w+)[^.!?;:,\"]{0,40},?\s+but\s+(?P<turn>\w+)[^.!?\"]{0,40}",
    re.IGNORECASE,
)
# The negated sentence may have any subject ("The water was not cold. It was the
# heat of the day before"); the turn is carried by the "It was" that follows.
_SPLIT_CONTRAST = re.compile(
    r"\b[^.!?\"]{0,60}?(?:\s(?:was|is|were|are)\s+not|\s(?:wasn't|isn't|weren't|aren't)|'s\s+not)\b[^.!?\"]{1,80}[.!?]\s+"
    r"(?:It|This|That)(?:\s+(?:was|is)|'s)\b[^.!?\"]{0,60}"
)
_NEGATED_ROW = re.compile(
    r"(?:(?<=^)|(?<=[.!?]\s))(?:No|Not|Nor)\b[^.!?\"]{1,40}[.!?]\s+(?:No|Not|Nor)\b[^.!?\"]{1,40}[.!?]"
)
# "not X but Y" is the contrast only when Y is built like X. "The coffee was not
# food, but her feet had turned" is a conjunction opening a new clause.
_CONTRAST_TURNS = frozenset(
    "a an the for to in of with by from because at on about as what who how why when where".split()
)
# The reader's named shapes (M70): a simile introduced by "the way" or "as if /
# as though", and an inanimate thing acting as if it had a will.
_SIMILE_WAY = re.compile(
    r"\b(?P<quote>the\s+way\s+(?!(?:of|to|back|home)\b)[a-z][a-z'-]*(?:\s+[^\s.!?;\n]+)+[^.!?;\n]{0,60})",
    re.IGNORECASE,
)
_SIMILE_AS_IF = re.compile(
    r"\b(?P<quote>(?:as\s+if|as\s+though)\b[^.!?;\n]{0,80})",
    re.IGNORECASE,
)
# "like a wall", the commonest simile: a determiner and one to six words after
# "like", up to the next punctuation. The word before "like" tells a simile apart
# from a verb of appearance or a wish, and those are filtered below.
_SIMILE_LIKE = re.compile(
    r"\b(?:(?P<before>[a-z][a-z'-]*)\s+)?"
    r"(?P<quote>like\s+(?:a|an|the|some|his|her|their)\s+"
    r"[a-z][a-z'-]*(?:\s+[a-z][a-z'-]*){0,5})",
    re.IGNORECASE,
)
_SIMILE_LIKE_BEFORE = frozenset(
    "look looks looked looking feel feels felt feeling seem seems seemed "
    "something would".split()
)
# One constant for the subjects the readers saw acting, one for the verbs they
# acted with. A noun outside this tuple is left alone, whatever verb follows it.
_INANIMATE_NOUNS = (
    "paper", "pane", "candle", "lamp", "harbor", "harbour", "dark", "sky",
    "gold", "mud", "wall", "fen", "road", "city", "town", "door", "gate",
    "ledger", "screen", "light", "water", "wind", "tide", "night", "dawn",
    "nave", "wick", "flame",
)
_PERSONIFYING_VERBS = (
    "came to", "woke", "took", "gave", "said", "knew", "wanted", "asked",
    "drank", "swallowed", "refused", "listened", "watched", "remembered",
    "held its breath", "spoke", "answered", "waited",
)
_INANIMATE_SUBJECT = "|".join(
    re.escape(noun) for noun in sorted(_INANIMATE_NOUNS, key=len, reverse=True)
)
_PERSONIFYING_VERB = "|".join(
    r"\s+".join(re.escape(part) for part in verb.split())
    for verb in sorted(_PERSONIFYING_VERBS, key=len, reverse=True)
)
_PERSONIFIED = re.compile(
    r"\b(?P<quote>(?:the|a|an|this|that|these|those|his|her|their|its|my|our|your)"
    rf"\s+(?:(?!of\b)[a-z][a-z'-]*\s+){{0,2}}(?:{_INANIMATE_SUBJECT})\s+(?:{_PERSONIFYING_VERB})\b[^.!?;\n]{{0,80}})",
    re.IGNORECASE,
)
_STYLE_LIMIT_DEFAULTS = (
    ("simile", "similes_per_chapter", 6),
    ("personified", "personified_per_chapter", 3),
    ("motif", "motif_per_chapter", 8),
)


def _narration_spans(paragraph: str) -> list[tuple[str, bool]]:
    """A paragraph cut at its straight double quotes: (text, is_dialogue) pieces.

    A line of dialogue is a character's voice, and the sources leave quoted speech
    alone; the scanner counts it apart rather than as the narrator's habit.
    """
    pieces = paragraph.split('"')
    return [(piece, index % 2 == 1) for index, piece in enumerate(pieces) if piece.strip()]


def _shape_hits(text: str) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    for match in _NEGATED_CONTRAST.finditer(text):
        head, turn = match.group("head").lower(), match.group("turn").lower()
        if turn == head or turn in _CONTRAST_TURNS:
            found.append(("negated-contrast", match.group(0)))
    found.extend(("negated-contrast", match.group(0)) for match in _SPLIT_CONTRAST.finditer(text))
    found.extend(("negated-row", match.group(0)) for match in _NEGATED_ROW.finditer(text))
    way_matches = list(_SIMILE_WAY.finditer(text))
    as_if_matches = list(_SIMILE_AS_IF.finditer(text))
    found.extend(("simile", match.group("quote")) for match in way_matches)
    found.extend(("simile", match.group("quote")) for match in as_if_matches)
    simile_spans = [match.span("quote") for match in way_matches + as_if_matches]
    for match in _SIMILE_LIKE.finditer(text):
        before = (match.group("before") or "").lower()
        start, end = match.span("quote")
        if before in _SIMILE_LIKE_BEFORE:
            continue
        if any(left < end and start < right for left, right in simile_spans):
            continue
        found.append(("simile", match.group("quote")))
    found.extend(("personified", match.group("quote")) for match in _PERSONIFIED.finditer(text))
    return found


def _motif_words(config: dict[str, object] | None) -> list[str]:
    style = config.get("style") if isinstance(config, dict) else None
    limits = style.get("limits") if isinstance(style, dict) else None
    words = limits.get("motif_words", []) if isinstance(limits, dict) else []
    if not isinstance(words, list):
        return []
    found: list[str] = []
    for word in words:
        if isinstance(word, str) and word.strip() and word.strip() not in found:
            found.append(word.strip())
    return found


def _sentence_around(text: str, start: int, end: int) -> str:
    left = max(text.rfind(mark, 0, start) for mark in ".!?\n") + 1
    stops = [text.find(mark, end) for mark in ".!?\n" if text.find(mark, end) != -1]
    right = min(stops) + 1 if stops else len(text)
    return text[left:right].strip()


def prose_tells(markdown: str, config: dict[str, object] | None = None) -> dict[str, object]:
    """Located sentence shapes of generated prose in one chapter's narration.

    Deterministic and free: no model call. Each hit is a candidate for the style
    reviewer, not a verdict. Dialogue matches are counted, not listed. Counts are
    per kind, narration only; motif words come from the project's style limits.
    """
    hits: list[dict[str, object]] = []
    counts: dict[str, int] = {}
    dialogue = 0
    motif_words = _motif_words(config)
    paragraphs = [block.strip() for block in markdown.split("\n\n") if block.strip()]
    for number, paragraph in enumerate(paragraphs, 1):
        if paragraph.startswith("#"):
            continue
        for text, spoken in _narration_spans(paragraph):
            for kind, quote in _shape_hits(text):
                if spoken:
                    dialogue += 1
                else:
                    hits.append({"kind": kind, "paragraph": number, "quote": quote.strip()})
                    counts[kind] = counts.get(kind, 0) + 1
            if not spoken:
                for word in motif_words:
                    for match in re.finditer(rf"\b{re.escape(word)}\b", text, re.IGNORECASE):
                        hits.append({
                            "kind": "motif", "paragraph": number,
                            "quote": _sentence_around(text, match.start(), match.end()),
                        })
                        counts["motif"] = counts.get("motif", 0) + 1
    result: dict[str, object] = {"hits": hits, "dialogue_hits": dialogue}
    if counts:
        result["counts"] = counts
    return result


def style_limit_findings(
    counts: dict[str, int], hits: list[dict[str, object]], config: dict[str, object]
) -> list[dict[str, object]]:
    """Warning entries for each shape or motif the chapter uses past its limit."""
    style = config.get("style") if isinstance(config, dict) else None
    limits = style.get("limits") if isinstance(style, dict) else None
    if not isinstance(limits, dict):
        limits = {}
    findings: list[dict[str, object]] = []
    for kind, key, default in _STYLE_LIMIT_DEFAULTS:
        count = counts.get(kind)
        if not isinstance(count, int):
            count = sum(1 for hit in hits if isinstance(hit, dict) and hit.get("kind") == kind)
        limit = limits.get(key, default)
        if not isinstance(limit, int) or isinstance(limit, bool):
            limit = default
        if count <= limit:
            continue
        quotes = [
            str(hit["quote"]) for hit in hits
            if isinstance(hit, dict) and hit.get("kind") == kind and "quote" in hit
        ][:8]
        findings.append({"kind": "style-limit", "of": kind, "count": count, "limit": limit, "quotes": quotes})
    return findings


def _style_review_rules(config: dict[str, object]) -> list[dict[str, object]]:
    chorus = config.get("chorus")
    if isinstance(chorus, dict):
        sr = chorus.get("style_review")
        if isinstance(sr, dict) and isinstance(sr.get("rules"), list):
            return [r for r in sr["rules"] if isinstance(r, dict)]
    return []

def _chorus_post_enabled(config: dict[str, object]) -> bool:
    chorus = config.get("chorus")
    if isinstance(chorus, dict) and "post_enabled" in chorus:
        return bool(chorus["post_enabled"])
    return _chorus_enabled(config)


def _prompt_chorus_models(default: list[str] | None = None) -> list[str]:
    """Prompt TTY for chorus model selection at setup start (M1). Returns validated list."""
    default = list(default or CHORUS_DEFAULT_MODELS)
    if not __import__("sys").stdin.isatty():
        return default
    import sys as _sys
    print("Select chorus models for this project:", file=_sys.stderr)
    for i, m in enumerate(CHORUS_DEFAULT_MODELS, 1):
        marker = " [default]" if m in default else ""
        print(f"  {i}. {m}{marker}", file=_sys.stderr)
    print("Enter numbers comma-separated (e.g. 1,3,5), 'all' (default), or 'none' to disable.", file=_sys.stderr)
    print("Choice [all]: ", file=_sys.stderr, end="", flush=True)
    try:
        ans = input().strip().lower()
    except EOFError:
        return default
    if not ans or ans == "all":
        return list(CHORUS_DEFAULT_MODELS)
    if ans == "none":
        return []
    selected: list[str] = []
    for part in ans.split(","):
        part = part.strip()
        if part.isdigit() and 1 <= int(part) <= len(CHORUS_DEFAULT_MODELS):
            selected.append(CHORUS_DEFAULT_MODELS[int(part)-1])
        elif part in CHORUS_DEFAULT_MODELS:
            if part not in selected:
                selected.append(part)
        elif part:
            # allow slug without prefix?
            for full in CHORUS_DEFAULT_MODELS:
                if full.endswith(part) and full not in selected:
                    selected.append(full)
                    break
    return selected or default


def _prompt_style_preset(default: str | None = None) -> str:
    """Prompt TTY for the prose register at setup. Returns a preset name."""
    default = default or DEFAULT_STYLE_PRESET
    presets = available_style_presets()
    if not presets or not __import__("sys").stdin.isatty():
        return default
    import sys as _sys
    print("Select the prose style for this project:", file=_sys.stderr)
    for index, name in enumerate(presets, 1):
        marker = " [default]" if name == default else ""
        print(f"  {index}. {name}{marker}", file=_sys.stderr)
    print(f"Enter a number or a name [{default}]: ", file=_sys.stderr, end="", flush=True)
    try:
        answer = input().strip()
    except EOFError:
        return default
    if not answer:
        return default
    if answer.isdigit() and 1 <= int(answer) <= len(presets):
        return presets[int(answer) - 1]
    if answer in presets:
        return answer
    return default


def _parse_chorus_csv(csv: str | None) -> list[str] | None:
    if csv is None:
        return None
    csv = csv.strip()
    low = csv.lower()
    if low == "none":
        return []
    if low == "all":
        return list(CHORUS_DEFAULT_MODELS)
    if not csv:
        return []
    parts = [s.strip() for s in csv.split(",") if s.strip()]
    # Validate openrouter/... shape
    out = []
    for m in parts:
        if m.startswith("openrouter/") and "/" in m:
            out.append(m)
        else:
            # try to match by slug
            for full in CHORUS_DEFAULT_MODELS:
                if m == full or m == full.split("/",1)[1] or m == _chorus_slug(full):
                    out.append(full)
                    break
    return out


def _write_agents(stage: Path, chorus_models: list[str] | None = None, config: dict[str, object] | None = None) -> None:
    """Write one agent per role, and one advisor and one candidate per configured model.

    `chorus_models` is the project's runtime list (`_runtime_models`), or it is
    derived from `config`. The style reviewers and grok used to be appended here too,
    so the pilot got four grok agents it never declared.
    """
    if chorus_models is None:
        chorus_models = _runtime_models(config or {})
    agents = stage / ".opencode" / "agents"
    agents.mkdir(parents=True, exist_ok=True)
    for name, (mode, _variant, steps) in ROLE_SPECS.items():
        model, variant = _role_pin(config, name)
        if name == "book-forge-orchestrator":
            permissions = (
                'permission:\n  "*": deny\n  skill:\n    "*": deny\n    book-forge: allow\n'
                '  read:\n    "*": allow\n  bash:\n    "python3 *book_forge.py*": allow\n'
            )
            instruction = (
                "Load the book-forge skill before acting. Route the request through its deterministic "
                "control plane. Never edit canonical universe files directly."
            )
        elif name == "book-forge-smoke":
            permissions = 'permission:\n  "*": deny\n  skill:\n    "*": deny\n    book-forge: allow\n'
            instruction = "Load the book-forge skill when requested, then return exactly the requested readiness token."
        else:
            permissions = 'permission:\n  "*": deny\n'
            instruction = (
                f"You are the Book Forge {name} role. Return only the task's requested output contract. "
                "You have no tools and must not assume context outside the supplied envelope."
            )
        body = (
            "---\n"
            f"description: Book Forge {name} role.\n"
            f"mode: {mode}\nmodel: {model}\nvariant: {variant}\nsteps: {steps}\n"
            f"{permissions}---\n\n{instruction}\n"
        )
        _write_bytes_atomic(agents / f"{name}.md", body.encode("utf-8"))
    # Chorus advisors — one per model in the catalog, plus synthesizer.
    models = list(chorus_models)
    if MODEL not in models:
        models = [MODEL] + [m for m in models if m != MODEL]
    for mid in models:
        name = _chorus_advisor_name(mid)
        cfg = CHORUS_MODEL_CONFIGS.get(mid, {})
        variant = str(cfg.get("default_effort", DEFAULT_EFFORT)) if isinstance(cfg, dict) else DEFAULT_EFFORT
        # Keep steps bounded like other editorial roles.
        body = (
            "---\n"
            f"description: Book Forge {name} chorus advisor.\n"
            f"mode: all\nmodel: {mid}\nvariant: {variant}\nsteps: 6\n"
            'permission:\n  "*": deny\n'
            "---\n\n"
            f"You are the Book Forge chorus advisor {name} ({mid}). "
            "Return only the requested chorus findings contract. "
            "You have no tools and must not assume context outside the supplied envelope.\n"
        )
        _write_bytes_atomic(agents / f"{name}.md", body.encode("utf-8"))
    # Synthesizer
    synthesizer, synth_variant = _role_pin(config, CHORUS_SYNTHESIZER_AGENT)
    _write_bytes_atomic(
        agents / f"{CHORUS_SYNTHESIZER_AGENT}.md",
        (
            "---\n"
            f"description: Book Forge {CHORUS_SYNTHESIZER_AGENT} role.\n"
            f"mode: all\nmodel: {synthesizer}\nvariant: {synth_variant}\nsteps: 8\n"
            'permission:\n  "*": deny\n'
            "---\n\n"
            "You are the Book Forge chorus synthesizer. Deduplicate and rank chorus findings. "
            "Return only the requested synthesis contract. "
            "You have no tools and must not assume context outside the supplied envelope.\n"
        ).encode("utf-8"),
    )
    # One agent per candidate model per base role, so a bake-off has every pin it
    # needs live at once — and the translator family exists for the same reason the
    # writer's does: the role whose output a reader could not follow is the one no
    # comparison had ever covered.
    for base, namer in (("writer", _writer_candidate_name), ("translator", _translator_candidate_name),
                        ("locale-reviser", _reviser_candidate_name)):
        base_mode, _base_variant, base_steps = ROLE_SPECS[base]
        for mid in models:
            _write_bytes_atomic(
                agents / f"{namer(mid)}.md",
                (
                    "---\n"
                    f"description: Book Forge {base} role, pinned to {mid}.\n"
                    f"mode: {base_mode}\nmodel: {mid}\nvariant: {BAKEOFF_VARIANT}\nsteps: {base_steps}\n"
                    'permission:\n  "*": deny\n'
                    "---\n\n"
                    f"You are the Book Forge {base} role. Return only the task's requested output contract. "
                    "You have no tools and must not assume context outside the supplied envelope.\n"
                ).encode("utf-8"),
            )
    allowed = (
        set(ROLE_SPECS)
        | {_chorus_advisor_name(m) for m in models}
        | {_writer_candidate_name(m) for m in models}
        | {_translator_candidate_name(m) for m in models}
        | {_reviser_candidate_name(m) for m in models}
        | {CHORUS_SYNTHESIZER_AGENT}
    )
    for stale in agents.glob("*.md"):
        if stale.stem not in allowed:
            stale.unlink()
            _note_written(stale)
    commands = stage / ".opencode" / "commands"
    commands.mkdir(parents=True, exist_ok=True)
    _write_bytes_atomic(
        commands / "book-forge.md",
        (
            "---\ndescription: Run a Book Forge universe workflow.\nagent: book-forge-orchestrator\n---\n\n"
            "Load the `book-forge` skill, then execute this request exactly: $ARGUMENTS\n"
        ).encode("utf-8"),
    )


def _seed_control_plane(stage: Path) -> None:
    plan = {"schema": SCHEMA_VERSION, "generation": 0, "tasks": [], "attempts": []}
    plan_bytes = _json_bytes(plan)
    plan_hash = _sha256_bytes(plan_bytes)
    _write_bytes_atomic(stage / ".book-forge" / "plan.json", plan_bytes)
    _write_bytes_atomic(stage / ".book-forge" / "plan.shadow.json", plan_bytes)
    _write_json(
        stage / ".book-forge" / "control.json",
        {
            "schema": SCHEMA_VERSION,
            "fencing_counter": 0,
            "plan_hash": plan_hash,
            "active_run": None,
            "desired_generation": 0,
        },
    )
    for name, value in {
        "state.json": {"schema": SCHEMA_VERSION, "source_locked": False},
        "artifact-deps.json": {"schema": SCHEMA_VERSION, "artifacts": {}, "edges": []},
        "currentness.json": {"schema": SCHEMA_VERSION, "artifacts": {}},
        "index.json": {"schema": SCHEMA_VERSION, "blocks": {}},
        "revdeps.json": {"schema": SCHEMA_VERSION, "dependencies": {}},
        "appearances.json": {"schema": SCHEMA_VERSION, "entities": {}},
        "provider.json": {"schema": SCHEMA_VERSION, "eligible_at": None},
    }.items():
        _write_json(stage / ".book-forge" / name, value)


def _canonical_language(value: str) -> str:
    if not re.fullmatch(r"[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8})*", value):
        raise BookForgeError(f"Invalid source language tag: {value}")
    parts = value.split("-")
    return "-".join([parts[0].lower(), *parts[1:]])


def _canonical_locale(value: str) -> str:
    if "/" in value or "\\" in value or ".." in value:
        raise BookForgeError(f"Unsafe language tag: {value}")
    if not re.fullmatch(r"[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8})*", value):
        raise BookForgeError(f"Invalid BCP 47 language tag: {value}")
    parts = value.split("-")
    language = parts[0].lower()
    if language in {"iw", "in", "ji", "sh"}:
        raise BookForgeError(f"Legacy language alias is not accepted: {language}")
    canonical = [language]
    for index, part in enumerate(parts[1:], start=1):
        if index == 1 and len(part) == 4 and part.isalpha():
            canonical.append(part.title())
        elif (len(part) == 2 and part.isalpha()) or (len(part) == 3 and part.isdigit()):
            canonical.append(part.upper())
        else:
            canonical.append(part.lower())
    return "-".join(canonical)


def _inside_git_repo(parent: Path) -> bool:
    result = subprocess.run(
        ["git", "-C", str(parent), "rev-parse", "--show-toplevel"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    return result.returncode == 0


# What a fresh clone does not need (M111): answers kept so that a resumed call is
# not paid twice, the transcript of every call, scratch, and output the engine
# rebuilds. Everything else the engine writes is committed by the step that wrote
# it. A run keeps its run.json and each attempt its two receipts, because `status`
# and the cost report read them; a repair round keeps its telemetry for the same
# reason. A final edition stays, because the artifact registry checks its hash.
ENGINE_GITIGNORE = (
    "# book-forge: cache, call transcripts and rebuildable output. The engine adds these lines and removes none.",
    "/.book-forge/call-cache/",
    "/.book-forge/publication/",
    "/.book-forge/chorus/.tmp/",
    "/.book-forge/chorus-*-latest.md",
    "/.book-forge/chorus/*/chorus-*-latest-post.md",
    "/.book-forge/runs/*/attempts/*/*",
    "!/.book-forge/runs/*/attempts/*/execution-receipt.json",
    "!/.book-forge/runs/*/attempts/*/promotion-receipt.json",
    "/.book-forge/repairs/*/*/*",
    "!/.book-forge/repairs/*/*/repair-telemetry.json",
    "/.book-forge/*.lock",
    "/dist/**/*.draft.*",
    "/dist/**/.*.rendering",
)

# The steps now open, innermost last. Each holds the paths the engine wrote or
# removed while it ran, so its commit carries those and nothing the author touched.
# Shared across threads: a step's audit windows and chorus advisors write from
# worker threads on the step's behalf.
_STEP_FRAMES: list[dict[str, object]] = []
_STEP_LOCK = threading.Lock()


def _note_written(path: Path | str) -> None:
    """Record a path the engine wrote or removed, for the open step's commit."""
    with _STEP_LOCK:
        if _STEP_FRAMES:
            _STEP_FRAMES[-1]["paths"].add(os.path.abspath(path))  # type: ignore[union-attr]


def _append_journal(path: Path, rows: list[dict[str, object]]) -> None:
    """Append rows to a journal under the project, one JSON object a line, for the open step's commit.

    The one append the engine makes (M120). `adopted.jsonl` and
    `sequence-repairs.jsonl` were appended in place and never noted, so the step
    that wrote them left them untracked."""
    if not rows:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    _note_written(path)


def _git(root: Path, args: list[str], paths: list[str] | None = None) -> subprocess.CompletedProcess:
    """Run git in the project; `paths` go on standard input, NUL-separated."""
    return subprocess.run(
        ["git", "-C", str(root), *args],
        input="".join(f"{path}\0" for path in paths) if paths is not None else None,
        capture_output=True,
        text=True,
        check=False,
    )


def _commit_written(root: Path | None, paths: set[str], label: str) -> set[str]:
    """Commit the paths a step wrote, and only those. Returns what is left uncommitted.

    A path git ignores is cache or transcript and is skipped; a removed path that
    git tracks is committed as a removal. Outside a git repo nothing happens, as
    before."""
    if not paths or root is None or not (root / "book-forge.yaml").is_file() or not _inside_git_repo(root):
        return set()
    relative: set[str] = set()
    for value in paths:
        path = Path(value)
        try:
            name = (path.parent.resolve() / path.name).relative_to(root).as_posix()
        except (OSError, ValueError):
            continue
        if name != "." and name.split("/", 1)[0] != ".git":
            relative.add(name)
    present = sorted(name for name in relative if (root / name).exists())
    removed = sorted(relative - set(present))
    ignored = set(_git(root, ["check-ignore", "--stdin", "-z"], present).stdout.split("\0")) if present else set()
    known: list[str] = []
    if removed:
        tracked = [name for name in _git(root, ["ls-files", "-z"]).stdout.split("\0") if name]
        prefixes = {"/".join(name.split("/")[:depth]) for name in tracked for depth in range(1, name.count("/") + 2)}
        known = [name for name in removed if name in prefixes]
    staged = [name for name in present if name not in ignored] + known
    if not staged:
        return set()
    added = _git(root, ["--literal-pathspecs", "add", "--pathspec-from-file=-", "--pathspec-file-nul"], staged)
    if added.returncode != 0:
        print(f"[git] {label}: nothing committed: {added.stderr.strip()[:300]}", file=sys.stderr)
        return set(paths)
    ours = set(staged)
    changed = [
        name for name in _git(root, ["diff", "--cached", "--name-only", "--relative", "-z"]).stdout.split("\0")
        if name and any("/".join(name.split("/")[:depth]) in ours for depth in range(1, name.count("/") + 2))
    ]
    if not changed:
        return set()
    commit = _git(root, ["--literal-pathspecs", "commit", "-q", "-m", f"book-forge: {label}", "--pathspec-from-file=-", "--pathspec-file-nul"], changed)
    if commit.returncode != 0:
        print(f"[git] {label}: nothing committed: {(commit.stderr or commit.stdout).strip()[:300]}", file=sys.stderr)
        return set(paths)
    return set()


def _ensure_gitignore(root: Path) -> None:
    """Add the engine's ignore lines that the project's `.gitignore` lacks, removing none.

    The lines from the first missing one on are appended, so a re-include still
    follows the line it re-includes from. A `.gitignore` with changes the author
    has not committed is extended and left uncommitted: committing it would carry
    the author's lines with it."""
    path = root / ".gitignore"
    try:
        text = path.read_text(encoding="utf-8") if path.is_file() else ""
    except (OSError, UnicodeDecodeError):
        return
    present = {line.strip() for line in text.splitlines()}
    first = next((index for index, line in enumerate(ENGINE_GITIGNORE) if line not in present), None)
    if first is None or not _inside_git_repo(root):
        return
    status = _git(root, ["status", "--porcelain", "--", ".gitignore"])
    lead = "" if not text or text.endswith("\n\n") else ("\n" if text.endswith("\n") else "\n\n")
    _write_bytes_atomic(path, (text + lead + "\n".join(ENGINE_GITIGNORE[first:]) + "\n").encode(), note=False)
    if status.returncode == 0 and not status.stdout:
        _commit_written(root, {str(path)}, "ignore cache and call transcripts")


@contextlib.contextmanager
def _engine_step(project: Path | str | None, label: str):
    """Commit what the engine writes inside the block, scoped to those paths.

    Only a promoted transaction used to commit, so weeks of design, repair and runs
    left a project with fifty modified files and thirteen untracked paths that no
    person wrote. A step nested in another commits first, under its own name, and
    hands what it could not commit to the step around it. A step that raises still
    commits what it wrote, so the plan's record of the failure is not left dirty."""
    root = Path(project).expanduser().resolve() if project is not None else None
    frame: dict[str, object] = {"paths": set(), "root": root, "label": label}
    with _STEP_LOCK:
        outermost = not _STEP_FRAMES
        _STEP_FRAMES.append(frame)
    stopped = False
    try:
        if outermost and root is not None and (root / "book-forge.yaml").is_file():
            try:
                _ensure_gitignore(root)
            except (OSError, subprocess.SubprocessError) as exc:
                print(f"[git] .gitignore not updated: {exc}", file=sys.stderr)
        yield
    except BaseException:
        stopped = True
        raise
    finally:
        with _STEP_LOCK:
            # By identity: two frames can hold equal contents.
            del _STEP_FRAMES[next(index for index, row in enumerate(_STEP_FRAMES) if row is frame)]
            written = set(frame["paths"])  # type: ignore[arg-type]
        try:
            left = _commit_written(root, written, label + (" (stopped)" if stopped else ""))
        except (OSError, subprocess.SubprocessError) as exc:
            print(f"[git] {label}: nothing committed: {exc}", file=sys.stderr)
            left = written
        if left:
            with _STEP_LOCK:
                if _STEP_FRAMES:
                    _STEP_FRAMES[-1]["paths"].update(left)  # type: ignore[union-attr]


def _commit_step_so_far(label: str | None = None) -> None:
    """Commit what the open step has written so far: a step inside a step, such as a repair round."""
    with _STEP_LOCK:
        if not _STEP_FRAMES:
            return
        frame = _STEP_FRAMES[-1]
        written = set(frame["paths"])  # type: ignore[arg-type]
        frame["paths"] = set()
    left = _commit_written(frame["root"], written, label or str(frame["label"]))  # type: ignore[arg-type]
    with _STEP_LOCK:
        frame["paths"].update(left)  # type: ignore[union-attr]


def _step(label):
    """Run the function as an engine step; `label(arguments)` names it in the commit."""
    def wrap(function):
        signature = inspect.signature(function)

        @functools.wraps(function)
        def stepped(*args, **kwargs):
            bound = signature.bind(*args, **kwargs)
            bound.apply_defaults()
            with _engine_step(bound.arguments.get("project"), label(bound.arguments)):
                return function(*args, **kwargs)
        return stepped
    return wrap


def _validate_existing(project: Path, title: str, source_language: str) -> dict[str, object]:
    config_path = project / "book-forge.yaml"
    if not config_path.is_file():
        raise BookForgeError(f"Refusing to initialize non-empty directory: {project}")
    try:
        config = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise BookForgeError(f"Existing project configuration is invalid: {exc}") from exc
    expected = {
        "schema": SCHEMA_VERSION,
        "title": title,
        "source_language": source_language,
        "universe": "UNI-0001",
        "model": MODEL,
    }
    for key, value in expected.items():
        if config.get(key) != value:
            raise BookForgeError(f"Existing project differs at {key}")
    return {"created": False, "project": str(project)}


def _build_project(stage: Path, title: str, source_language: str, initialize_git: bool, chorus_models: list[str] | None = None, style_preset: str | None = None, openrouter: dict[str, object] | None = None) -> None:
    _cm = list(chorus_models) if chorus_models is not None else list(CHORUS_DEFAULT_MODELS)
    _style = style_preset or DEFAULT_STYLE_PRESET
    config = {
        "schema": SCHEMA_VERSION,
        "title": title,
        "universe": "UNI-0001",
        "default_continuity": "CNT-0001",
        "source_language": source_language,
        "model": MODEL,
        "context": {"writer_max_input_tokens": 12000, "cold_reader_max_input_tokens": 8000, "technical_editor_max_input_tokens": 10000, "design_max_input_tokens": 16000, "hard_fail_on_overflow": True},
        "audit": {"input_budget": 32000},
        "chorus": {"enabled": True, "post_enabled": True, "models": _cm, "synthesizer": CHORUS_SYNTHESIZER},
        "style": {"preset": _style, "directives": []},
    }
    if openrouter:
        config["openrouter"] = dict(openrouter)
    _write_json(stage / "book-forge.yaml", config)
    _write_json(stage / "opencode.json", _opencode_config(_cm, config))
    _write_agents(stage, _cm, config)
    _write_json(
        stage / "universe" / "universe.yaml",
        {
            "schema": SCHEMA_VERSION,
            "id": "UNI-0001",
            "title": title,
            "kernel": "UNI-0001#kernel",
            "default_continuity": "CNT-0001",
        },
    )
    _write_json(
        stage / "universe" / "continuities.yaml",
        {"schema": SCHEMA_VERSION, "continuities": [{"id": "CNT-0001", "kind": "primary", "name": "Prime"}]},
    )
    _write_json(stage / "universe" / "collections.yaml", {"schema": SCHEMA_VERSION, "collections": []})
    _write_json(stage / "universe" / "relations.yaml", {"schema": SCHEMA_VERSION, "relations": []})
    _write_json(stage / "universe" / "timeline" / "eras.yaml", {"schema": SCHEMA_VERSION, "eras": []})
    _write_json(stage / "universe" / "timeline" / "events.yaml", {"schema": SCHEMA_VERSION, "events": []})
    (stage / "universe" / "kernel.md").write_text(
        "---\nid: UNI-0001\nkind: universe-kernel\n---\n\n"
        "## Kernel\n<!-- bf:block kernel -->\n\nDefine only invariants inherited by every continuity.\n",
        encoding="utf-8",
    )
    for directory in (
        stage / "universe" / "canon" / "topics",
        stage / "universe" / "canon" / "characters",
        stage / "universe" / "canon" / "places",
        stage / "universe" / "canon" / "factions",
        stage / "books",
        stage / "dist",
        stage / ".book-forge" / "runs",
    ):
        directory.mkdir(parents=True, exist_ok=True)
    _write_json(
        stage / ".book-forge" / "project.json",
        {"schema": SCHEMA_VERSION, "universe": "UNI-0001", "source_language": source_language},
    )
    _seed_control_plane(stage)
    (stage / "DEVPLAN.md").write_text(
        "# Universe Work Plan\n\nGenerated by book-forge. No tasks are scheduled yet.\n",
        encoding="utf-8",
    )
    (stage / "DEVPLAN-COMPLETED.md").write_text("# Completed Universe Tasks\n", encoding="utf-8")
    (stage / ".gitignore").write_text("\n".join(ENGINE_GITIGNORE) + "\n", encoding="utf-8")
    if initialize_git:
        subprocess.run(
            ["git", "init", "-b", "main", str(stage)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
            check=True,
        )


def init_project(
    project: Path | str,
    title: str,
    source_language: str = "en",
    *,
    fault_hook=None,
    chorus_models: list[str] | None = None,
    style_preset: str | None = None,
    openrouter_key_file: str | None = None,
    openrouter_app_name: str | None = None,
) -> dict[str, object]:
    if chorus_models is None:
        chorus_models = _prompt_chorus_models()
    if style_preset is None:
        style_preset = _prompt_style_preset()
    known = available_style_presets()
    if known and style_preset not in known:
        raise BookForgeError(f"Unknown style preset: {style_preset} (available: {', '.join(known)})")
    openrouter: dict[str, object] = {}
    if openrouter_key_file:
        openrouter["api_key_file"] = openrouter_key_file
    if openrouter_app_name:
        openrouter["app_name"] = openrouter_app_name
    _openrouter_settings({"openrouter": openrouter})
    target = Path(project).expanduser().resolve()
    language = _canonical_language(source_language)
    if target.exists() and any(target.iterdir()):
        return _validate_existing(target, title, language)

    target.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=f".{target.name}-book-forge-", dir=target.parent))
    target_was_empty = target.exists()
    try:
        _build_project(stage, title, language, initialize_git=not _inside_git_repo(target.parent), chorus_models=chorus_models, style_preset=style_preset, openrouter=openrouter)
        if fault_hook is not None:
            fault_hook("before_promote")
        if target_was_empty:
            target.rmdir()
        os.replace(stage, target)
        # Everything in a project init has just built is the engine's.
        _commit_written(target, {str(path) for path in target.rglob("*") if path.is_file() and ".git" not in path.relative_to(target).parts}, "init")
        return {"created": True, "project": str(target)}
    finally:
        if stage.exists():
            shutil.rmtree(stage)


def sync_runtime(project: Path | str) -> dict[str, object]:
    """Regenerate an existing universe's OpenCode configuration from the pins.

    `init` only validates an already-created project, so a change to the pinned
    model, variant ladder, or role matrix would otherwise reach existing
    universes only by hand. This rewrites the generated runtime surface —
    `opencode.json`, `.opencode/agents/`, `.opencode/commands/` — and touches
    neither `book-forge.yaml` nor any control-plane or canonical state.
    """
    root = _project_root(project)
    config = _read_json(root / "book-forge.yaml")
    chorus_models = _runtime_models(config)
    _write_json(root / "opencode.json", _opencode_config(chorus_models, config))
    _write_agents(root, chorus_models, config)
    return {
        "synced": True,
        "project": str(root),
        "model": MODEL,
        "default_effort": DEFAULT_EFFORT,
        "variants": VARIANT_EFFORTS,
        "roles": {name: dict(zip(("model", "variant"), _role_pin(config, name))) for name in ROLE_SPECS},
        "chorus_models": chorus_models,
        "chorus_synthesizer": _chorus_synthesizer(config),
        "roles_without_an_agent": _agents_behind_the_engine(root),
    }


def list_books(project: Path | str) -> list[dict[str, object]]:
    root = _project_root(project)
    books: list[dict[str, object]] = []
    for path in sorted((root / "books").glob("*/book.yaml")):
        book = _read_json(path)
        if path.parent.name != book.get("id"):
            raise BookForgeError(f"Book path and stable ID differ: {path}")
        books.append(book)
    return sorted(books, key=lambda item: str(item["id"]))


def _continuities(root: Path) -> dict[str, object]:
    return _read_json(root / "universe" / "continuities.yaml")


def add_continuity(
    project: Path | str,
    name: str,
    *,
    kind: str = "alternate",
    fork_from: str | None = None,
    imports: list[str] | None = None,
) -> dict[str, object]:
    root = _project_root(project)
    data = _continuities(root)
    rows = data.setdefault("continuities", [])
    if not isinstance(rows, list):
        raise BookForgeError("Invalid continuities registry")
    if kind not in {"primary", "alternate"}:
        raise BookForgeError(f"Invalid continuity kind: {kind}")
    if kind == "alternate" and not fork_from:
        raise BookForgeError("Alternate continuity requires fork_from")
    ids = [str(row["id"]) for row in rows if isinstance(row, dict)]
    if fork_from and fork_from not in ids:
        raise BookForgeError(f"Unknown fork continuity: {fork_from}")
    row: dict[str, object] = {
        "id": _next_id(ids, "CNT-"),
        "kind": kind,
        "name": name,
        "imports": [_block_record(value) for value in (imports or [])],
    }
    if fork_from:
        row["fork_from"] = fork_from
    rows.append(row)
    _write_json(root / "universe" / "continuities.yaml", data)
    return row


@_step(lambda arguments: "add-book")
def add_book(
    project: Path | str, title: str, *, continuity: str = "CNT-0001", author: str = ""
) -> dict[str, object]:
    root = _project_root(project)
    continuity_ids = {str(row["id"]) for row in _continuities(root)["continuities"]}
    if continuity not in continuity_ids:
        raise BookForgeError(f"Unknown continuity: {continuity}")
    books = list_books(root)
    book_id = _next_id([str(book["id"]) for book in books], "BOOK-")
    book = {"schema": SCHEMA_VERSION, "id": book_id, "title": title, "continuity": continuity, "order": len(books) + 1}
    if str(author).strip():
        book["author"] = str(author).strip()
    directory = root / "books" / book_id
    if directory.exists():
        raise BookForgeError(f"Book path collision: {directory}")
    directory.mkdir(parents=True)
    _write_json(directory / "book.yaml", book)
    _write_json(directory / "outline.yaml", {"schema": SCHEMA_VERSION, "chapters": []})
    _write_json(directory / "state.yaml", {"schema": SCHEMA_VERSION, "closed_chapters": []})
    _write_json(directory / "continuity.yaml", {"schema": SCHEMA_VERSION, "imports": [], "obligations": []})
    (directory / "design.md").write_text(
        f"---\nid: {book_id}\ncontinuity: {continuity}\n---\n\n# {title}\n\n<!-- bf:block premise -->\n",
        encoding="utf-8",
    )
    (directory / "reader-state.md").write_text("# Reader State\n", encoding="utf-8")
    _note_written(directory / "design.md")
    _note_written(directory / "reader-state.md")
    (directory / "manuscript" / "chapters").mkdir(parents=True)
    return book


def collection_add(project: Path | str, name: str, books: list[str]) -> dict[str, object]:
    root = _project_root(project)
    known = {str(book["id"]) for book in list_books(root)}
    if len(set(books)) != len(books) or not set(books) <= known:
        raise BookForgeError("Collection contains duplicate or unknown books")
    data = _read_json(root / "universe" / "collections.yaml")
    rows = data.setdefault("collections", [])
    ids = [str(row["id"]) for row in rows]
    row = {"id": _next_id(ids, "COL-"), "name": name, "books": list(books)}
    rows.append(row)
    _write_json(root / "universe" / "collections.yaml", data)
    return row


def collection_order(project: Path | str, collection_id: str, books: list[str]) -> dict[str, object]:
    root = _project_root(project)
    data = _read_json(root / "universe" / "collections.yaml")
    for row in data["collections"]:
        if row["id"] == collection_id:
            if set(row["books"]) != set(books) or len(books) != len(set(books)):
                raise BookForgeError("Order must contain every collection book exactly once")
            row["books"] = list(books)
            _write_json(root / "universe" / "collections.yaml", data)
            return row
    raise BookForgeError(f"Unknown collection: {collection_id}")


def collection_remove(project: Path | str, collection_id: str) -> None:
    root = _project_root(project)
    data = _read_json(root / "universe" / "collections.yaml")
    before = len(data["collections"])
    data["collections"] = [row for row in data["collections"] if row["id"] != collection_id]
    if len(data["collections"]) == before:
        raise BookForgeError(f"Unknown collection: {collection_id}")
    _write_json(root / "universe" / "collections.yaml", data)


def _ancestry_edges(relations: list[dict[str, object]]) -> dict[str, set[str]]:
    edges: dict[str, set[str]] = {}
    for row in relations:
        endpoints = row.get("endpoints", [])
        if row.get("type") == "sequel_of":
            edges.setdefault(str(endpoints[0]), set()).add(str(endpoints[1]))
        elif row.get("type") == "prequel_of":
            edges.setdefault(str(endpoints[1]), set()).add(str(endpoints[0]))
    return edges


def _reachable(edges: dict[str, set[str]], start: str, target: str) -> bool:
    frontier = [start]
    seen: set[str] = set()
    while frontier:
        node = frontier.pop()
        if node == target:
            return True
        if node not in seen:
            seen.add(node)
            frontier.extend(edges.get(node, set()))
    return False


def add_relation(
    project: Path | str,
    relation_type: str,
    endpoints: list[str],
    *,
    imports: list[str] | None = None,
    obligations: list[str] | None = None,
) -> dict[str, object]:
    root = _project_root(project)
    allowed = {"sequel_of", "prequel_of", "adaptation_of", "alternate_of", "parallel_to", "crossover"}
    if relation_type not in allowed:
        raise BookForgeError(f"Unknown relation type: {relation_type}")
    expected_arity = 2 if relation_type != "crossover" else None
    if (expected_arity and len(endpoints) != expected_arity) or (relation_type == "crossover" and len(endpoints) < 2):
        raise BookForgeError(f"Invalid arity for {relation_type}")
    if len(set(endpoints)) != len(endpoints):
        raise BookForgeError("Relation endpoints must be distinct")
    books = {str(book["id"]): book for book in list_books(root)}
    if not set(endpoints) <= books.keys():
        raise BookForgeError("Unknown relation endpoint")
    continuities = {str(books[value]["continuity"]) for value in endpoints}
    local_types = {"sequel_of", "prequel_of", "parallel_to", "crossover"}
    if relation_type in local_types and len(continuities) != 1:
        raise BookForgeError(f"{relation_type} must remain inside one continuity")
    if relation_type in {"adaptation_of", "alternate_of"} and len(continuities) > 1 and not imports:
        raise BookForgeError("Cross-continuity relations require explicit block imports")
    normalized = sorted(endpoints) if relation_type in {"parallel_to", "crossover"} else list(endpoints)
    data = _read_json(root / "universe" / "relations.yaml")
    rows = data.setdefault("relations", [])
    if any(row["type"] == relation_type and row["endpoints"] == normalized for row in rows):
        raise BookForgeError("Duplicate relation")
    if relation_type in {"sequel_of", "prequel_of"}:
        child, parent = normalized if relation_type == "sequel_of" else [normalized[1], normalized[0]]
        edges = _ancestry_edges(rows)
        if _reachable(edges, parent, child):
            raise BookForgeError("Ancestry relation would create a cycle")
    relation_ids = [str(row["id"]) for row in rows]
    obligation_ids = [str(item["id"]) for row in rows for item in row.get("obligations", [])]
    obligation_rows = []
    for text_value in obligations or []:
        obligation_id = _next_id(obligation_ids, "OBL-")
        obligation_ids.append(obligation_id)
        obligation_rows.append({"id": obligation_id, "text": text_value, "hash": hashlib.sha256(text_value.encode()).hexdigest()})
    row = {
        "id": _next_id(relation_ids, "REL-"),
        "type": relation_type,
        "endpoints": normalized,
        "imports": [_block_record(value) for value in (imports or [])],
        "obligations": obligation_rows,
    }
    rows.append(row)
    _write_json(root / "universe" / "relations.yaml", data)
    return row


MIGRATABLE_FILES = (
    "book-forge.yaml",
    "universe/universe.yaml",
    "universe/continuities.yaml",
    "universe/collections.yaml",
    "universe/relations.yaml",
)


def _validate_machine_state(root: Path, config: dict[str, object]) -> None:
    state = _read_json(root / ".book-forge" / "project.json")
    for key in ("universe", "source_language"):
        if state.get(key) != config.get(key):
            raise BookForgeError(f"Machine state differs from authored configuration at {key}; restore it or use status --repair-view")


def migrate_project(project: Path | str, mode: str, *, fault_hook=None) -> dict[str, object]:
    root = _project_root(project)
    if mode not in {"check", "dry-run", "apply", "rollback"}:
        raise BookForgeError(f"Unknown migration mode: {mode}")
    migrations_root = root / ".book-forge" / "migrations"
    if mode == "rollback":
        candidates = []
        if migrations_root.exists():
            for path in sorted(migrations_root.glob("MIG-*"), reverse=True):
                journal = _read_json(path / "journal.json")
                if journal.get("status") == "completed":
                    candidates.append((path, journal))
        if not candidates:
            raise BookForgeError("No completed migration is available to roll back")
        migration, journal = candidates[0]
        for relative in journal["files"]:
            backup = migration / "backup" / relative
            _write_bytes_atomic(root / relative, backup.read_bytes())
        journal["status"] = "rolled_back"
        _write_json(migration / "journal.json", journal)
        return {"rolled_back": True, "migration": migration.name, "to": journal["from"]}

    config = _read_json(root / "book-forge.yaml")
    schema = config.get("schema")
    if not isinstance(schema, int) or schema < 0 or schema > SCHEMA_VERSION:
        raise BookForgeError(f"Unsupported schema version: {schema}")
    _validate_machine_state(root, config)
    if schema == SCHEMA_VERSION:
        return {"compatible": True, "from": schema, "to": schema, "changes": []}
    if schema != 0:
        raise BookForgeError(f"No ordered migration from schema {schema}")
    changes: dict[str, bytes] = {}
    for relative in MIGRATABLE_FILES:
        path = root / relative
        data = _read_json(path)
        if data.get("schema") != 0:
            raise BookForgeError(f"Mixed schema versions at {relative}")
        data["schema"] = 1
        changes[relative] = (json.dumps(data, indent=2, sort_keys=True) + "\n").encode()
    report = {"compatible": True, "from": 0, "to": 1, "changes": list(changes)}
    if mode in {"check", "dry-run"}:
        return report

    migrations_root.mkdir(parents=True, exist_ok=True)
    migration_id = _next_id([path.name for path in migrations_root.glob("MIG-*")], "MIG-")
    migration = migrations_root / migration_id
    migration.mkdir()
    journal: dict[str, object] = {"schema": 1, "from": 0, "to": 1, "files": list(changes), "status": "preparing"}
    _write_json(migration / "journal.json", journal)
    for relative in changes:
        backup = migration / "backup" / relative
        backup.parent.mkdir(parents=True, exist_ok=True)
        backup.write_bytes((root / relative).read_bytes())
        _note_written(backup)
    installed: list[str] = []
    try:
        for relative, value in changes.items():
            _write_bytes_atomic(root / relative, value)
            installed.append(relative)
            if len(installed) == 1 and fault_hook:
                fault_hook("after_first_install")
        journal["status"] = "completed"
        journal["installed"] = installed
        _write_json(migration / "journal.json", journal)
    except BaseException:
        for relative in changes:
            _write_bytes_atomic(root / relative, (migration / "backup" / relative).read_bytes())
        journal["status"] = "restored_after_failure"
        _write_json(migration / "journal.json", journal)
        raise
    return {**report, "migration": migration_id}


# A model call that never answers used to hold the driver until a person noticed;
# one held it for two hours. Every opencode subprocess now runs under a clock.
OPENCODE_CALL_TIMEOUT = 900.0
OPENCODE_PROBE_TIMEOUT = 120.0
_OPENCODE_CONFIG_CACHE: dict[str, str] = {}


class OpencodeTimeout(BookForgeError):
    """An opencode subprocess passed its wall clock and was killed."""

    def __init__(self, what: str, timeout: float, stdout: str, stderr: str):
        super().__init__(f"OpenCode {what} produced no result in {int(timeout)}s")
        self.what = what
        self.timeout = timeout
        self.stdout = stdout
        self.stderr = stderr


def _opencode_config_source() -> Path | None:
    """The config file opencode would read on its own."""
    explicit = os.environ.get("OPENCODE_CONFIG")
    if explicit:
        candidate = Path(explicit)
        return candidate if candidate.is_file() else None
    directory = os.environ.get("OPENCODE_CONFIG_DIR")
    base = Path(directory) if directory else Path.home() / ".config" / "opencode"
    for name in ("opencode.json", "opencode.jsonc", "config.json"):
        candidate = base / name
        if candidate.is_file():
            return candidate
    return None


def _opencode_environment() -> dict[str, str]:
    """The environment every opencode subprocess runs in.

    Two things are taken out. The provider key, so a role cannot reach OpenRouter
    outside its pin. And the operator's MCP servers: opencode starts every server
    the config declares and waits for all of them before it opens a session, which
    `--pure` does not change — that flag disables plugins, not servers. A run stalled
    for two hours in that wait, on a server installed as `uvx <package>@latest` which
    resolves the package over the network at every launch. Ten of them started per
    call, and every book-forge role builds its envelope with no tools and calls none,
    so they were cost and risk with no use. Everything else the operator wrote — the
    provider, the model pin, the permissions — is passed through untouched.
    """
    environment = dict(os.environ)
    environment.pop("OPENROUTER_API_KEY", None)
    source = _opencode_config_source()
    if source is None:
        return environment
    cached = _OPENCODE_CONFIG_CACHE.get(str(source))
    if cached is None or not Path(cached).is_file():
        try:
            config = json.loads(source.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return environment
        if not isinstance(config, dict):
            return environment
        config.pop("mcp", None)
        target = Path(tempfile.gettempdir()) / f"book-forge-opencode-{_sha256_bytes(_json_bytes(config))[:16]}.json"
        _write_bytes_atomic(target, _json_bytes(config))
        cached = str(target)
        _OPENCODE_CONFIG_CACHE[str(source)] = cached
    environment["OPENCODE_CONFIG"] = cached
    return environment


def _run_opencode_process(
    argv: list[str], *, cwd: Path | str, env: dict[str, str], timeout: float, what: str, stdout_path: Path | None = None,
) -> subprocess.CompletedProcess:
    """Run one opencode subprocess, killing its whole group if the clock runs out.

    The group and not the child: opencode is a supervisor, and killing it alone
    leaves whatever it started running.

    `stdin` is closed, and that is not a detail. Left inherited, opencode gets
    whatever the caller had; when that is a live pipe — any non-interactive
    launcher, a script, CI, cron, a supervisor — it blocks on it and the call
    returns nothing for its whole wall clock, which the engine then records as
    `produced no result in {timeout}s` and attributes to the provider. Measured on
    landfall's CH-0002: seven calls launched from a background script produced
    zero provider events in 900s each, while five replays of the same argv, the
    same environment and the same envelope answered in 139-294s. The seventeen
    chapters written before it were protected only by having been launched with
    `nohup`, which points stdin at /dev/null as a side effect. No role reads
    standard input — the envelope arrives as attached files and the prompt as an
    argument — so there is nothing given up here.

    `stdout_path` sends standard output to that file instead of a pipe, and the
    result's `stdout` is read back from it. opencode 1.18.32 stops `export` at
    about 64 KB when its stdout is a pipe, and the transcript of a chapter call is
    72-193 KB; written to a file it comes back whole.
    """
    scratch = tempfile.mkdtemp(prefix="book-forge-oc-")
    env = {**env, "TMPDIR": scratch}
    sink = None

    def written(piped: str | None) -> str:
        if stdout_path is None:
            return piped or ""
        sink.close()  # type: ignore[union-attr]
        return Path(stdout_path).read_text(encoding="utf-8", errors="replace")

    try:
        if stdout_path is not None:
            sink = open(stdout_path, "wb")
        process = subprocess.Popen(
            argv,
            cwd=str(cwd),
            stdin=subprocess.DEVNULL,
            stdout=sink if sink is not None else subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            start_new_session=True,
        )
        try:
            stdout, stderr = process.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(os.getpgid(process.pid), signal.SIGKILL)
            except (ProcessLookupError, PermissionError, OSError):
                process.kill()
            stdout, stderr = process.communicate()
            raise OpencodeTimeout(what, timeout, written(stdout), stderr or "")
        return subprocess.CompletedProcess(argv, process.returncode, written(stdout), stderr)
    finally:
        if sink is not None:
            sink.close()
        shutil.rmtree(scratch, ignore_errors=True)


def _session_id_in(stream: str) -> str | None:
    """The first session id opencode put on the wire, if it got that far."""
    for line in (stream or "").splitlines():
        if not line.startswith("{"):
            continue
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if event.get("sessionID"):
            return str(event["sessionID"])
    return None


def _opencode_binary() -> str:
    binary = shutil.which("opencode")
    if binary:
        return binary
    fallback = Path.home() / ".opencode" / "bin" / "opencode"
    if fallback.is_file():
        return str(fallback)
    raise BookForgeError("OpenCode is not installed")


OPENCODE_MINIMUM = (1, 18, 18)
# What the engine actually calls. A CLI without one of these does not fail as a
# missing capability, it fails as something else entirely: an argv whose `--file`
# swallowed the prompt reported `File not found: Process the attached envelope`.
OPENCODE_RUN_FLAGS = ("--agent", "--file", "--format", "--variant", "--dir")
_OPENCODE_CHECKED: set[str] = set()


def _opencode_version(binary: str) -> tuple[str, tuple[int, ...]]:
    raw = subprocess.run([binary, "--version"], stdin=subprocess.DEVNULL, capture_output=True, text=True, check=True).stdout.strip()
    return raw, tuple(int(value) for value in re.findall(r"\d+", raw)[:3])


def _verify_opencode_cli(binary: str) -> None:
    """Check once per process that the CLI can do what the engine calls.

    Cheap by design — a version string and two help texts, no network — because it
    runs before the first dispatch and its whole purpose is to turn an unmet
    requirement into a sentence that names the flag.
    """
    if binary in _OPENCODE_CHECKED:
        return
    raw, numbers = _opencode_version(binary)
    if numbers < OPENCODE_MINIMUM:
        raise BookForgeError(
            f"book-forge requires OpenCode {'.'.join(map(str, OPENCODE_MINIMUM))} or newer; found {raw}"
        )
    help_result = subprocess.run([binary, "run", "--help"], stdin=subprocess.DEVNULL, capture_output=True, text=True, check=True)
    help_text = help_result.stdout + help_result.stderr
    missing = [flag for flag in OPENCODE_RUN_FLAGS if flag not in help_text]
    if missing:
        raise BookForgeError(
            f"OpenCode {raw} does not support {', '.join(missing)} on `run`; book-forge dispatches every "
            "role through it and cannot run without them"
        )
    probe = subprocess.run([binary, "debug", "agent", "--help"], stdin=subprocess.DEVNULL, capture_output=True, text=True)
    if probe.returncode != 0:
        raise BookForgeError(
            f"OpenCode {raw} has no `debug agent` subcommand; book-forge verifies each role's model pin "
            "with it before every call"
        )
    _OPENCODE_CHECKED.add(binary)


def _agents_behind_the_engine(root: Path) -> list[str]:
    """Roles the engine will dispatch that this project has no agent file for.

    `.opencode/agents/` is written when a project is created and never again, so a
    role added to the engine afterwards is silently unreachable — and for an
    advisory role, unreachable is indistinguishable from clean. Naming them is what
    turns that into something a person can see.
    """
    directory = root / ".opencode" / "agents"
    return sorted(role for role in ROLE_SPECS if not (directory / f"{role}.md").is_file())


def verify_runtime(project: Path | str) -> dict[str, object]:
    root = _project_root(project)
    binary = _opencode_binary()
    version = subprocess.run([binary, "--version"], stdin=subprocess.DEVNULL, capture_output=True, text=True, check=True).stdout.strip()
    numbers = re.findall(r"\d+", version)
    if tuple(map(int, numbers[:3])) < (1, 18, 18):
        raise BookForgeError(f"OpenCode 1.18.18 or newer is required; found {version}")
    models = subprocess.run([binary, "models", "openrouter"], stdin=subprocess.DEVNULL, capture_output=True, text=True, check=True).stdout
    if MODEL not in models:
        raise BookForgeError(f"Pinned model is unavailable: {MODEL}")
    help_result = subprocess.run([binary, "run", "--help"], stdin=subprocess.DEVNULL, capture_output=True, text=True, check=True)
    help_text = help_result.stdout + help_result.stderr
    for required in ("--format", "--session", *OPENCODE_RUN_FLAGS):
        if required not in help_text:
            raise BookForgeError(f"OpenCode lacks required run capability: {required}")
    debug = subprocess.run(
        [binary, "--pure", "debug", "config"], cwd=root, capture_output=True, text=True, check=True
    ).stdout
    resolved = json.loads(debug)
    if resolved.get("model") != MODEL:
        raise BookForgeError("Resolved OpenCode model differs from the project pin")
    config = _read_json(root / "book-forge.yaml")
    chorus_models = _chorus_models_from_config(config)
    return {
        "version": version,
        "model": MODEL,
        "variants": list(VARIANT_EFFORTS),
        "json_events": "--format" in help_text,
        "session_resume": "--session" in help_text,
        "chorus_models": chorus_models,
        "chorus_enabled": _chorus_enabled(config),
        "chorus_synthesizer": _chorus_synthesizer(config),
        "roles_without_an_agent": _agents_behind_the_engine(root),
    }


def _control(root: Path) -> dict[str, object]:
    return _read_json(root / ".book-forge" / "control.json")


def _load_plan(root: Path) -> dict[str, object]:
    path = root / ".book-forge" / "plan.json"
    plan_bytes = path.read_bytes()
    expected = _control(root).get("plan_hash")
    if _sha256_bytes(plan_bytes) != expected:
        raise BookForgeError("Canonical plan hash mismatch; use status --repair-view only after inspecting the change")
    try:
        plan = json.loads(plan_bytes)
    except json.JSONDecodeError as exc:
        raise BookForgeError(f"Invalid canonical plan: {exc}") from exc
    if not isinstance(plan, dict) or not isinstance(plan.get("tasks"), list) or not isinstance(plan.get("attempts"), list):
        raise BookForgeError("Canonical plan has an invalid shape")
    return plan


def _save_plan(root: Path, plan: dict[str, object], *, control: dict[str, object] | None = None) -> None:
    plan["generation"] = int(plan.get("generation", 0)) + 1
    value = _json_bytes(plan)
    _write_bytes_atomic(root / ".book-forge" / "plan.json", value)
    _write_bytes_atomic(root / ".book-forge" / "plan.shadow.json", value)
    state = control or _control(root)
    state["plan_hash"] = _sha256_bytes(value)
    _write_json(root / ".book-forge" / "control.json", state)


def add_task(
    project: Path | str,
    task_id: str,
    role: str,
    *,
    deps: list[str] | None = None,
    priority: int = 100,
    book_order: int = 0,
    chapter_order: int = 0,
    inputs: list[str] | None = None,
    outputs: list[str] | None = None,
) -> dict[str, object]:
    root = _project_root(project)
    plan = _load_plan(root)
    if (
        role not in ROLE_SPECS and role not in CHORUS_ADVISOR_SPECS and role not in CANDIDATE_MODELS
    ) or role in {"book-forge-orchestrator", "book-forge-smoke"}:
        raise BookForgeError(f"Invalid worker role: {role}")
    if any(task["id"] == task_id for task in plan["tasks"]):
        raise BookForgeError(f"Duplicate task: {task_id}")
    dependencies = deps or []
    known = {str(task["id"]) for task in plan["tasks"]}
    if not set(dependencies) <= known:
        raise BookForgeError("Task depends on an unknown or not-yet-declared task")
    task = {
        "id": task_id,
        "role": role,
        "deps": list(dependencies),
        "priority": priority,
        "book_order": book_order,
        "chapter_order": chapter_order,
        "inputs": list(inputs or []),
        "outputs": list(outputs or []),
        "state": "pending",
    }
    plan["tasks"].append(task)
    _save_plan(root, plan)
    render_plan(root)
    return task


def _task_depth(task_id: str, tasks: dict[str, dict[str, object]], cache: dict[str, int]) -> int:
    if task_id not in cache:
        deps = tasks[task_id].get("deps", [])
        cache[task_id] = 0 if not deps else 1 + max(_task_depth(str(dep), tasks, cache) for dep in deps)
    return cache[task_id]


def ready_frontier(project: Path | str) -> list[dict[str, object]]:
    root = _project_root(project)
    active = _control(root).get("active_run")
    if active:
        run_path = root / ".book-forge" / "runs" / str(active) / "run.json"
        if run_path.exists() and _read_json(run_path).get("state") != "running":
            return []
    plan = _load_plan(root)
    tasks = {str(task["id"]): task for task in plan["tasks"]}
    succeeded = {task_id for task_id, task in tasks.items() if task["state"] == "succeeded"}
    ready = [task for task in tasks.values() if task["state"] == "pending" and set(task["deps"]) <= succeeded]
    depths: dict[str, int] = {}
    return sorted(
        ready,
        key=lambda task: (
            int(task["priority"]),
            _task_depth(str(task["id"]), tasks, depths),
            int(task["book_order"]),
            int(task["chapter_order"]),
            str(task["id"]),
        ),
    )


# A deterministic failure is one a retry can answer: the answer was truncated, or
# unparseable, or failed validation. `outcome_unknown` is not one of them — the
# provider accepted the call and a retry may pay for it twice, which is a judgement
# about money and belongs to a person. Nor is `released`, and that absence is the
# point of it: a claim handed back after the work under it was done is not something
# to recover, and while releasing and failing were one function the recovery pass
# walked every rewritten slice looking for something to retry.
AUTO_RECOVERABLE_ATTEMPT_STATES = frozenset({"failed_length", "validation_failed", "orphaned"})
MAX_AUTO_RETRIES = 3


def _task_needs_a_person(plan: dict[str, object]) -> list[str]:
    """Tasks whose state only a person can resolve."""
    unknown = {str(row["task"]) for row in plan.get("attempts", []) if row.get("state") == "outcome_unknown"}
    return sorted(unknown | {str(row["id"]) for row in plan["tasks"] if row.get("state") == "outcome_unknown"})


def _return_blocked_run_to_running(root: Path, plan: dict[str, object]) -> None:
    """A run blocked by tasks that no longer block anyone is running again.

    `recover_before_dispatch` clears the recoverable tasks and `reset` drops the
    rest; without this the run kept reporting a block whose cause was gone.
    """
    control = _control(root)
    if not control.get("active_run"):
        return
    run_path = _run_path(root, str(control["active_run"]))
    run = _read_json(run_path)
    still_blocked = [row for row in plan["tasks"] if row.get("state") == "blocked"]
    if run.get("state") == "blocked" and not still_blocked and not _task_needs_a_person(plan):
        run["state"] = "running"
        run["desired_state"] = "running"
        _write_json(run_path, run)


def _last_failure(plan: dict[str, object], task_id: str) -> dict[str, object] | None:
    rows = [row for row in plan.get("attempts", []) if str(row.get("task")) == task_id and row.get("failure")]
    return rows[-1] if rows else None


def recover_before_dispatch(project: Path | str, *, task_id: str | None = None, now: float | None = None) -> dict[str, object]:
    """Undo the parking a deterministic failure left behind, so the next call proceeds.

    Three things used to stop a book and wait for a person to type what the engine
    already knew: an attempt whose lease expired and which the provider never
    accepted, a task blocked by a truncated or unparseable answer, and a run blocked
    by nothing but those. All three are cleared here, up to MAX_AUTO_RETRIES per task.
    An `outcome_unknown` anywhere is left exactly as it is.
    """
    root = _project_root(project)
    # A stale claim splits in two, and only `recover_run` knows the difference: an
    # attempt the provider never accepted goes back to pending, while one it did
    # accept becomes outcome_unknown and blocks the run, because a retry may pay for
    # a call that already completed. Without this the accepted case sat `running` for
    # ever and the next command answered `Task is not ready` — the one failure a
    # person must judge was the one nobody was told about.
    stale = recover_run(root, now=now)
    plan = _load_plan(root)
    changed = False
    recovered: list[str] = []
    exhausted: list[dict[str, object]] = []
    blocked = [row for row in plan["tasks"] if row.get("state") == "blocked"]
    for task in blocked:
        if task_id is not None and str(task["id"]) != task_id:
            continue
        failure = _last_failure(plan, str(task["id"]))
        if failure is not None and str(failure.get("state")) not in AUTO_RECOVERABLE_ATTEMPT_STATES:
            continue
        used = int(task.get("auto_retries", 0))
        if used >= MAX_AUTO_RETRIES:
            exhausted.append({"task": str(task["id"]), "retries": used, "failure": str((failure or {}).get("failure", ""))})
            continue
        task["auto_retries"] = used + 1
        task["state"] = "pending"
        task.pop("attempt", None)
        recovered.append(str(task["id"]))
        changed = True
    if changed:
        _save_plan(root, plan)
        render_plan(root)
    if recovered:
        print(f"[recover] returned to pending after a recoverable failure: {', '.join(recovered)}", file=sys.stderr)
    _return_blocked_run_to_running(root, plan)
    return {
        "recovered": sorted(set(recovered) | set(_task_of(plan, stale["orphaned"]))),
        "exhausted": exhausted,
        "needs_a_person": _task_needs_a_person(plan),
    }


def _task_of(plan: dict[str, object], attempt_ids: list[str]) -> list[str]:
    index = {str(row["id"]): str(row.get("task", "")) for row in plan.get("attempts", [])}
    return [index[value] for value in attempt_ids if index.get(value)]


# A lease is not a timeout, and 300 seconds was being used as one. It exists so a
# claim abandoned by a dead process can be reclaimed, which means it has to outlive
# the longest a *live* call can legitimately take — and that length is not a matter
# of opinion, it is the point at which this engine itself gives up.
#
# Measured over 294 calls on one book, against the 300s this used to be:
#   translation-critic  51 calls, median 433s, max 674s — 46 over the lease
#   reviser             52 calls, median 229s, max 609s — 14 over
#   writer              18 calls, median 309s, max 900s —  9 over
#   canon-auditor       24 calls, median 176s, max 900s —  5 over
#   technical-editor    28 calls, median 251s, max 308s —  4 over
# Half the roles ran routinely with a lapsed claim, and whether that became a
# failure was decided by whether anything called recovery inside the window. It
# surfaced as `Only a running attempt can be marked accepted`, three times in one
# night, looking like an intermittent defect of one role.
#
# The cost of the other direction, stated: a genuinely dead process holds its claim
# for a third longer before anyone can reclaim it. That is the right side to err on
# — reclaiming early breaks work that is still running.
LEASE_SECONDS = OPENCODE_CALL_TIMEOUT * 4 / 3


def _stale_agent_pins(root: Path) -> list[str]:
    """Roles whose `.opencode/agents/<role>.md` pins something other than book-forge.yaml.

    Read from the files `_write_agents` writes, without starting OpenCode, so a claim
    can be refused before it exists. A role with no agent file is not reported:
    `run_opencode_role` regenerates the runtime for that case itself. Every pinned
    role is compared, not only the one being claimed, because a role can run under
    another's agent (the verifier asks as the technical editor).
    """
    agents = root / ".opencode" / "agents"
    if not agents.is_dir():
        return []
    try:
        config = _project_config(root)
    except (OSError, ValueError, BookForgeError):
        return []
    stale = []
    for role in [*ROLE_SPECS, CHORUS_SYNTHESIZER_AGENT]:
        path = agents / f"{role}.md"
        if not path.is_file():
            continue
        header = path.read_text(encoding="utf-8").split("\n---", 1)[0]
        written = dict(re.findall(r"(?m)^(model|variant):\s*(\S+)\s*$", header))
        model, variant = _role_pin(config, role)
        if written.get("model") != model or written.get("variant") != variant:
            stale.append(
                f"{role} (agent {written.get('model', '?')} {written.get('variant', '?')}, "
                f"book-forge.yaml {model} {variant})"
            )
    return stale


def _refuse_stale_runtime(root: Path) -> None:
    stale = _stale_agent_pins(root)
    if stale:
        raise StaleRuntime(
            "The project's .opencode/agents do not match the pins in book-forge.yaml: "
            + "; ".join(stale)
            + ". Nothing was dispatched. Run `book-forge runtime sync` to regenerate them, then run again"
        )


def claim_task(
    project: Path | str,
    task_id: str,
    *,
    request_hash: str,
    now: float | None = None,
    lease_seconds: float = LEASE_SECONDS,
) -> dict[str, object]:
    root = _project_root(project)
    current_time = time.time() if now is None else now
    _refuse_stale_runtime(root)
    if not provider_ready(root, now=current_time):
        raise BookForgeError("Provider is rate-limited; dispatch is not yet eligible")
    recover_before_dispatch(root, task_id=task_id, now=current_time)
    run = start_run(root, now=current_time)
    if run["state"] != "running":
        raise BookForgeError(f"Run does not accept dispatch while {run['state']}")
    if not re.fullmatch(r"[0-9a-f]{64}", request_hash):
        raise BookForgeError("request_hash must be a lowercase SHA-256")
    plan = _load_plan(root)
    active_attempts = [row for row in plan["attempts"] if row["state"] in {"running", "promotion_pending"}]
    if len(active_attempts) >= 4:
        raise BookForgeError("Maximum subagent concurrency is four")
    ready_ids = {str(task["id"]) for task in ready_frontier(root)}
    if task_id not in ready_ids:
        raise BookForgeError(f"Task is not ready: {task_id}")
    control = _control(root)
    control["fencing_counter"] = int(control["fencing_counter"]) + 1
    fence = int(control["fencing_counter"])
    attempt_id = _next_attempt_id(root, plan)
    task = next(row for row in plan["tasks"] if row["id"] == task_id)
    task["state"] = "running"
    task["attempt"] = attempt_id
    attempt = {
        "id": attempt_id,
        "task": task_id,
        "role": task["role"],
        "fence": fence,
        "request_hash": request_hash,
        "state": "running",
        "run": run["id"],
        "provider_accepted": False,
        "heartbeat_at": current_time,
        "lease_expires_at": current_time + lease_seconds,
        "lease_seconds": float(lease_seconds),
        # Who is holding this. A stopped driver's claim used to be held for the rest
        # of its lease although the process was demonstrably gone.
        "owner_pid": os.getpid(),
    }
    plan["attempts"].append(attempt)
    capsule = {"schema": 1, "task": task, "attempt": attempt_id, "fence": fence, "request_hash": request_hash}
    attempt_dir = root / ".book-forge" / "runs" / str(run["id"]) / "attempts" / attempt_id
    _write_json(attempt_dir / "capsule.json", capsule)
    _write_json(attempt_dir / "intent.json", {"schema": 1, "accepted": False, **attempt})
    _save_plan(root, plan, control=control)
    render_plan(root)
    return {"attempt": attempt_id, "fence": fence, "capsule": str(attempt_dir / "capsule.json")}


def _attempt(plan: dict[str, object], attempt_id: str) -> dict[str, object]:
    for row in plan["attempts"]:
        if row["id"] == attempt_id:
            return row
    raise BookForgeError(f"Unknown attempt: {attempt_id}")


def _assert_fence(attempt: dict[str, object], fence: int) -> None:
    if int(attempt["fence"]) != fence:
        raise BookForgeError("Stale fencing token")


def _attempt_dir(root: Path, attempt: dict[str, object]) -> Path:
    return root / ".book-forge" / "runs" / str(attempt.get("run", "RUN-0001")) / "attempts" / str(attempt["id"])


def record_execution(
    project: Path | str,
    attempt_id: str,
    fence: int,
    *,
    output_hash: str,
    telemetry: dict[str, object] | None = None,
) -> dict[str, object]:
    root = _project_root(project)
    plan = _load_plan(root)
    attempt = _attempt(plan, attempt_id)
    _assert_fence(attempt, fence)
    if attempt["state"] != "running":
        raise BookForgeError("Attempt is not awaiting execution evidence")
    if not re.fullmatch(r"[0-9a-f]{64}", output_hash):
        raise BookForgeError("output_hash must be a lowercase SHA-256")
    receipt = {"schema": 1, "attempt": attempt_id, "task": attempt["task"], "fence": fence, "output_hash": output_hash, "outcome": "observed"}
    if telemetry:
        role = str(attempt["role"])
        expected_model, expected_variant = _role_pin(_project_config(root), role)
        expected_models = {expected_model, expected_model.split("/", 1)[1]}
        observed_model = str(telemetry.get("model"))
        # An answer from the role's fallback model (M64) names the pin it fell back from.
        fell_back = telemetry.get("fell_back_from") in expected_models
        if telemetry.get("provider") != "openrouter" or not (observed_model in expected_models or fell_back):
            raise BookForgeError("Provider receipt does not match the pinned OpenRouter model")
        if not fell_back and telemetry.get("variant") != expected_variant and telemetry.get("stepped_from") != expected_variant:
            # A re-ask one rung lower (M59) carries the pin it stepped from.
            raise BookForgeError(f"Provider variant {telemetry.get('variant')} does not match {role} pin {expected_variant}")
        receipt.update(telemetry)
    receipt_path = _attempt_dir(root, attempt) / "execution-receipt.json"
    if receipt_path.exists():
        raise BookForgeError("Execution receipt is immutable")
    _write_json(receipt_path, receipt)
    attempt["state"] = "promotion_pending"
    task = next(row for row in plan["tasks"] if row["id"] == attempt["task"])
    task["state"] = "promotion_pending"
    task["execution_receipt"] = str(receipt_path.relative_to(root))
    _save_plan(root, plan)
    render_plan(root)
    _settle_run(root)
    return receipt


def _safe_relative_target(root: Path, relative: str) -> Path:
    candidate = Path(relative)
    if candidate.is_absolute() or not candidate.parts or ".." in candidate.parts or candidate.parts[0] == ".book-forge":
        raise BookForgeError(f"Unsafe promotion target: {relative}")
    current = root
    for part in candidate.parts[:-1]:
        current = current / part
        if current.is_symlink():
            raise BookForgeError(f"Symlink escape in promotion target: {relative}")
    target = root / candidate
    try:
        target.resolve(strict=False).relative_to(root.resolve())
    except ValueError as exc:
        raise BookForgeError(f"Promotion target escapes project: {relative}") from exc
    if target.is_symlink():
        raise BookForgeError(f"Promotion target is a symlink: {relative}")
    return target


def _file_hash(path: Path) -> str | None:
    return _sha256_bytes(path.read_bytes()) if path.is_file() else None


def stage_outputs(project: Path | str, attempt_id: str, outputs: dict[str, str | bytes]) -> dict[str, object]:
    root = _project_root(project)
    plan = _load_plan(root)
    attempt = _attempt(plan, attempt_id)
    if attempt["state"] != "running":
        raise BookForgeError("Outputs can be staged only for a running attempt")
    task = next(row for row in plan["tasks"] if row["id"] == attempt["task"])
    declared = set(task.get("outputs", []))
    if set(outputs) != declared:
        raise BookForgeError("Staged outputs must exactly match the task's declared outputs")
    attempt_dir = _attempt_dir(root, attempt)
    rows = []
    for relative in sorted(outputs):
        target = _safe_relative_target(root, relative)
        value = outputs[relative].encode() if isinstance(outputs[relative], str) else outputs[relative]
        if CHAPTER_PROSE_PATH.fullmatch(relative):
            # Every draft, revision and note revision is staged here, so the book's
            # dash setting holds whichever step wrote the prose.
            value = _house_dashes(root, value.decode("utf-8")).encode("utf-8")
        staged = attempt_dir / "staged" / relative
        _write_bytes_atomic(staged, value)
        rows.append(
            {
                "path": relative,
                "base_hash": _file_hash(target),
                "target_hash": _sha256_bytes(value),
                "staged": str(staged.relative_to(root)),
            }
        )
    manifest = {"schema": 1, "attempt": attempt_id, "task": attempt["task"], "files": rows}
    _write_json(attempt_dir / "output-manifest.json", manifest)
    return manifest


def _scoped_git_commit(root: Path, paths: list[str], transaction_id: str, *, message: str | None = None) -> tuple[str | None, bool]:
    if not paths or not _inside_git_repo(root):
        return None, False
    add = subprocess.run(["git", "-C", str(root), "add", "--", *paths], capture_output=True, text=True, check=False)
    if add.returncode != 0:
        return None, True
    changed = subprocess.run(["git", "-C", str(root), "diff", "--cached", "--quiet", "--", *paths], check=False)
    if changed.returncode == 0:
        head = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True, text=True, check=False)
        return (head.stdout.strip() or None), False
    commit = subprocess.run(
        ["git", "-C", str(root), "commit", "-m", message or f"book-forge: promote {transaction_id}", "--", *paths],
        capture_output=True,
        text=True,
        check=False,
    )
    if commit.returncode != 0:
        return None, True
    head = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True, text=True, check=True)
    return head.stdout.strip(), False


def _complete_promoted_attempt(root: Path, attempt_id: str, receipt_path: Path) -> None:
    plan = _load_plan(root)
    attempt = _attempt(plan, attempt_id)
    if attempt["state"] == "succeeded":
        return
    attempt["state"] = "succeeded"
    task = next(row for row in plan["tasks"] if row["id"] == attempt["task"])
    task["state"] = "succeeded"
    task["promotion_receipt"] = str(receipt_path.relative_to(root))
    _save_plan(root, plan)
    render_plan(root)
    _settle_run(root)


def _refresh_registry_hashes(root: Path, rows: list[dict[str, object]]) -> None:
    """Keep the artifact registry in step with the pipeline's own promoted writes.

    A promoted transaction is the only sanctioned way a derived file changes, so
    an artifact registered on one of its paths must adopt the installed hash.
    Without this the row stays pinned to the first promote and the next
    `reconcile_artifacts` reads the pipeline's write as a hand edit."""
    registry_path = root / ".book-forge" / "artifact-deps.json"
    if not registry_path.is_file():
        return
    registry = _artifact_registry(root)
    installed = {str(row["path"]): str(row["target_hash"]) for row in rows}
    changed = False
    for artifact in registry.get("artifacts", {}).values():
        promoted_hash = installed.get(str(artifact["path"]))
        if promoted_hash is not None and promoted_hash != artifact["hash"]:
            artifact["hash"] = promoted_hash
            changed = True
    if changed:
        _write_json(registry_path, registry)


def _promoted_path_hashes(root: Path) -> dict[str, set[str]]:
    """Hashes the pipeline itself installed at each path, from transaction journals.

    Provenance for `reconcile_artifacts`: a derived file whose current hash was
    installed by a transaction is a pipeline write, not tampering."""
    promoted: dict[str, set[str]] = {}
    transactions = root / ".book-forge" / "transactions"
    if not transactions.is_dir():
        return promoted
    for path in sorted(transactions.glob("TXN-*/journal.json")):
        try:
            journal = _read_json(path)
        except (OSError, ValueError, BookForgeError):
            continue
        installed = {str(value) for value in journal.get("installed", [])}
        for row in journal.get("files", []):
            if str(row.get("path")) in installed:
                promoted.setdefault(str(row["path"]), set()).add(str(row["target_hash"]))
    return promoted


def _recover_transaction(root: Path, transaction: Path, *, fault_hook=None) -> dict[str, object]:
    journal_path = transaction / "journal.json"
    journal = _read_json(journal_path)
    if journal.get("state") == "completed":
        return journal
    for row in journal["files"]:
        target = _safe_relative_target(root, str(row["path"]))
        current = _file_hash(target)
        if current == row["target_hash"]:
            if row["path"] not in journal["installed"]:
                journal["installed"].append(row["path"])
                _write_json(journal_path, journal)
            continue
        if current != row["base_hash"]:
            journal["state"] = "blocked_conflict"
            journal["conflict"] = row["path"]
            _write_json(journal_path, journal)
            raise BookForgeError(f"Promotion conflict at {row['path']}; staged output was preserved")
        staged = root / row["staged"]
        if _file_hash(staged) != row["target_hash"]:
            raise BookForgeError(f"Staged output hash mismatch at {row['path']}")
        _write_bytes_atomic(target, staged.read_bytes())
        journal["installed"].append(row["path"])
        journal["state"] = "installing"
        _write_json(journal_path, journal)
        if fault_hook:
            fault_hook(f"after_install:{row['path']}")

    _refresh_registry_hashes(root, journal["files"])

    if not journal.get("commit_recorded"):
        commit, sync_pending = _scoped_git_commit(root, [str(row["path"]) for row in journal["files"]], str(journal["id"]))
        journal["commit"] = commit
        journal["sync_pending"] = sync_pending
        journal["commit_recorded"] = True
        journal["state"] = "committed" if not sync_pending else "sync_pending"
        _write_json(journal_path, journal)
        if fault_hook:
            fault_hook("after_commit")

    receipt_path = root / journal["receipt"]
    if not receipt_path.exists():
        receipt = {
            "schema": 1,
            "attempt": journal["attempt"],
            "task": journal["task"],
            "fence": journal["fence"],
            "transaction": journal["id"],
            "promoted": True,
            "commit": journal.get("commit"),
            "sync_pending": journal.get("sync_pending", False),
            "files": [{"path": row["path"], "hash": row["target_hash"]} for row in journal["files"]],
        }
        _write_json(receipt_path, receipt)
        journal["state"] = "receipted"
        _write_json(journal_path, journal)
        if fault_hook:
            fault_hook("after_receipt")
    _complete_promoted_attempt(root, str(journal["attempt"]), receipt_path)
    journal["state"] = "completed"
    _write_json(journal_path, journal)
    return journal


def recover_transactions(project: Path | str) -> list[dict[str, object]]:
    root = _project_root(project)
    transactions = root / ".book-forge" / "transactions"
    results = []
    if transactions.exists():
        for path in sorted(transactions.glob("TXN-*")):
            results.append(_recover_transaction(root, path))
    return results


def promote_task(project: Path | str, attempt_id: str, fence: int, *, fault_hook=None) -> dict[str, object]:
    root = _project_root(project)
    plan = _load_plan(root)
    attempt = _attempt(plan, attempt_id)
    _assert_fence(attempt, fence)
    if attempt["state"] != "promotion_pending":
        raise BookForgeError("Attempt is not ready for promotion")
    receipt_path = _attempt_dir(root, attempt) / "promotion-receipt.json"
    if receipt_path.exists():
        raise BookForgeError("Promotion receipt is immutable")
    attempt_dir = receipt_path.parent
    manifest_path = attempt_dir / "output-manifest.json"
    manifest = _read_json(manifest_path) if manifest_path.exists() else {"files": []}
    transaction_root = root / ".book-forge" / "transactions"
    transaction_root.mkdir(parents=True, exist_ok=True)
    transaction_id = _next_id([path.name for path in transaction_root.glob("TXN-*")], "TXN-")
    transaction = transaction_root / transaction_id
    transaction.mkdir()
    journal = {
        "schema": 1,
        "id": transaction_id,
        "attempt": attempt_id,
        "task": attempt["task"],
        "fence": fence,
        "files": manifest["files"],
        "installed": [],
        "receipt": str(receipt_path.relative_to(root)),
        "commit_recorded": False,
        "sync_pending": False,
        "state": "prepared",
    }
    _write_json(transaction / "journal.json", journal)
    if fault_hook:
        fault_hook("after_prepare")
    completed = _recover_transaction(root, transaction, fault_hook=fault_hook)
    return _read_json(root / completed["receipt"])


def _telemetry_bucket() -> dict[str, object]:
    return {
        "calls": 0,
        "estimated_input_tokens": 0,
        "provider_input_tokens": 0,
        "output_tokens": 0,
        "cost": 0.0,
        "latency_ms": 0,
    }


def _add_telemetry(bucket: dict[str, object], receipt: dict[str, object]) -> None:
    tokens = receipt.get("tokens") if isinstance(receipt.get("tokens"), dict) else {}
    bucket["calls"] = int(bucket["calls"]) + 1
    bucket["estimated_input_tokens"] = int(bucket["estimated_input_tokens"]) + int(receipt.get("estimated_input_tokens", 0) or 0)
    bucket["provider_input_tokens"] = int(bucket["provider_input_tokens"]) + int(tokens.get("input", 0) or 0)
    bucket["output_tokens"] = int(bucket["output_tokens"]) + int(tokens.get("output", 0) or 0)
    bucket["cost"] = float(bucket["cost"]) + float(receipt.get("cost", 0) or 0)
    bucket["latency_ms"] = int(bucket["latency_ms"]) + int(receipt.get("latency_ms", 0) or 0)


def _task_coordinates(task_id: str) -> dict[str, str | None]:
    book = re.search(r"BOOK-\d+", task_id)
    chapter = re.search(r"CH-\d+", task_id)
    locale = None
    if task_id.startswith("TRANSLATE-") and chapter:
        suffix = task_id.split(chapter.group(0), 1)[1].lstrip("-")
        locale = suffix or None
    return {
        "book": book.group(0) if book else None,
        "chapter": chapter.group(0) if chapter else None,
        "locale": locale,
    }


def telemetry_report(project: Path | str, *, strict: bool = False) -> dict[str, object]:
    root = _project_root(project)
    plan = _load_plan(root)
    tasks = {str(task["id"]): task for task in plan["tasks"]}
    attempts = {str(attempt["id"]): attempt for attempt in plan["attempts"]}
    receipts = []
    for path in sorted((root / ".book-forge" / "runs").glob("RUN-*/attempts/*/execution-receipt.json")):
        value = _read_json(path)
        value["_run"] = path.parts[-4]
        value["_path"] = str(path.relative_to(root))
        attempt = attempts.get(str(value.get("attempt")), {})
        value["_role"] = str(attempt.get("role") or tasks.get(str(value.get("task")), {}).get("role", "unknown"))
        receipts.append(value)
    # Chorus rounds are billed but bypass the attempt machinery, so their telemetry
    # is collected from the round file instead of an execution receipt.
    for path in sorted((root / ".book-forge" / "repairs").glob("*/*/repair-telemetry.json")):
        round_value = _read_json(path)
        for entry in round_value.get("advisors", []):
            receipts.append({**entry, "task": f"REPAIR-{round_value.get('book', '')}", "_run": "repair", "_path": str(path.relative_to(root)), "_role": "designer", "book": round_value.get("book")})
    for path in sorted((root / ".book-forge" / "chorus").glob("*/*/chorus-telemetry.json")):
        round_value = _read_json(path)
        for entry in round_value.get("advisors", []):
            if not isinstance(entry, dict):
                continue
            row = dict(entry)
            row["task"] = str(round_value.get("task", ""))
            row["_run"] = f"chorus/{path.parts[-3]}/{path.parts[-2]}"
            row["_path"] = str(path.relative_to(root))
            row["_role"] = str(entry.get("role", "unknown"))
            receipts.append(row)

    by_role: dict[str, dict[str, object]] = {}
    by_book: dict[str, dict[str, object]] = {}
    by_locale: dict[str, dict[str, object]] = {}
    by_run: dict[str, dict[str, object]] = {}
    usage = _telemetry_bucket()
    violations = []
    calls_by_chapter: dict[tuple[str, str], int] = {}
    calls_by_translation: dict[str, int] = {}
    calls_by_design: dict[str, int] = {}
    calls_by_audit: dict[str, int] = {}
    calls_by_sequence: dict[tuple[str, str, str], int] = {}
    for receipt in receipts:
        role = str(receipt["_role"])
        task_id = str(receipt.get("task", ""))
        coordinates = _task_coordinates(task_id)
        _add_telemetry(usage, receipt)
        for mapping, key in (
            (by_role, role),
            (by_book, coordinates["book"]),
            (by_locale, coordinates["locale"]),
            (by_run, str(receipt["_run"])),
        ):
            if key:
                bucket = mapping.setdefault(str(key), _telemetry_bucket())
                _add_telemetry(bucket, receipt)
        expected = ROLE_SPECS.get(role)
        # A chorus advisor and the style-review models run their own pinned model by
        # design; measuring them against the primary pin turned every style review into
        # a violation. Each is checked against its own pin instead.
        try:
            own = _expected_pin(role, _project_config(root))[0]
            pinned = {own, f"openrouter/{own}"}
        except BookForgeError:
            pinned = set()
        if receipt.get("provider") != "openrouter" or (pinned and str(receipt.get("model")) not in pinned):
            violations.append({"code": "model_pin", "task": task_id, "role": role, "detail": "provider or model differs from the role's OpenRouter pin"})
        try:
            expected_variant = _expected_pin(role, _project_config(root))[1]
        except BookForgeError:
            expected_variant = None
        if expected_variant and receipt.get("variant") != expected_variant:
            violations.append({"code": "variant_pin", "task": task_id, "detail": f"expected {expected_variant}, found {receipt.get('variant')}"})
        estimated = int(receipt.get("estimated_input_tokens", 0) or 0)
        provider_input = int((receipt.get("tokens") or {}).get("input", 0) or 0)
        chunk_telemetry = receipt.get("chunk_telemetry") or []
        if chunk_telemetry:
            # Chunked design: the aggregate receipt spans several per-chunk
            # calls, so budget and overhead are validated per chunk instead.
            for chunk in chunk_telemetry:
                chunk_estimated = int(chunk.get("estimated_input_tokens", 0) or 0)
                chunk_input = int((chunk.get("tokens") or {}).get("input", 0) or 0)
                if expected and chunk_estimated > _envelope_input_budget(root, role):
                    violations.append({"code": "envelope_budget", "task": task_id, "detail": f"{chunk_estimated} > {_envelope_input_budget(root, role)}"})
                if chunk_estimated and chunk_input > int(chunk_estimated * 1.25) + 256:
                    violations.append({"code": "provider_overhead", "task": task_id, "detail": f"provider {chunk_input}, estimated {chunk_estimated}"})
        else:
            if expected and estimated > _envelope_input_budget(root, role):
                violations.append({"code": "envelope_budget", "task": task_id, "detail": f"{estimated} > {_envelope_input_budget(root, role)}"})
            if estimated and provider_input > int(estimated * 1.25) + 256:
                violations.append({"code": "provider_overhead", "task": task_id, "detail": f"provider {provider_input}, estimated {estimated}"})
        if task_id.startswith("TRANSLATE-"):
            calls_by_translation[task_id] = calls_by_translation.get(task_id, 0) + 1
        elif task_id.startswith("DESIGN-"):
            scope = coordinates["book"] or "universe"
            calls_by_design[str(scope)] = calls_by_design.get(str(scope), 0) + 1
        elif task_id.startswith("AUDIT-"):
            calls_by_audit[task_id] = calls_by_audit.get(task_id, 0) + 1
        elif task_id.startswith("SEQ-") and coordinates["book"] and coordinates["chapter"]:
            # The sequence check (M101) reads a chapter after the reviser, twice in
            # its first round and once in each later one (`_sequence_call_budget`),
            # so it is budgeted apart from the five calls that draft, review and
            # revise it. The budget is per check: a revision
            # retried after a check left findings open, a style revision and a
            # `revise --sequence` each run one, and each receipt names its check.
            key = (str(coordinates["book"]), str(coordinates["chapter"]), str(receipt.get("sequence_check") or ""))
            calls_by_sequence[key] = calls_by_sequence.get(key, 0) + 1
        elif coordinates["book"] and coordinates["chapter"]:
            key = (str(coordinates["book"]), str(coordinates["chapter"]))
            calls_by_chapter[key] = calls_by_chapter.get(key, 0) + 1

    accepted_attempts = [attempt for attempt in plan["attempts"] if attempt.get("provider_accepted")]
    accepted_by_task: dict[str, int] = {}
    for attempt in accepted_attempts:
        task_id = str(attempt["task"])
        accepted_by_task[task_id] = accepted_by_task.get(task_id, 0) + 1
    receipt_attempts = {str(receipt.get("attempt")) for receipt in receipts}
    unattributed = [str(attempt["id"]) for attempt in accepted_attempts if str(attempt["id"]) not in receipt_attempts and attempt.get("state") not in {"outcome_unknown", "orphaned"}]
    for attempt_id in unattributed:
        violations.append({"code": "accepted_call_unattributed", "attempt": attempt_id, "detail": "accepted call lacks a receipt or explicit ambiguous state"})

    for (book_id, chapter_id), count in sorted(calls_by_chapter.items()):
        contract_path = root / "books" / book_id / "chapters" / f"{chapter_id}.json"
        pivotal = contract_path.is_file() and bool(_read_json(contract_path).get("pivotal"))
        limit = 7 if pivotal else 5
        if count > limit:
            violations.append({"code": "chapter_call_budget", "task": f"{book_id}/{chapter_id}", "detail": f"{count} > {limit}"})
    sequence_limit = _sequence_call_budget()
    for (book_id, chapter_id, check), count in sorted(calls_by_sequence.items()):
        if count > sequence_limit:
            where = f"{book_id}/{chapter_id}/sequence" + (f" ({check})" if check else "")
            violations.append({"code": "chapter_call_budget", "task": where, "detail": f"{count} > {sequence_limit}"})
    for task_id, count in sorted(calls_by_translation.items()):
        if count > 2:
            violations.append({"code": "translation_call_budget", "task": task_id, "detail": f"{count} > 2"})
    for scope, count in sorted(calls_by_design.items()):
        if count > 3:
            violations.append({"code": "design_call_budget", "task": scope, "detail": f"{count} > 3"})
    for task_id, count in sorted(calls_by_audit.items()):
        if count > 2:
            violations.append({"code": "audit_call_budget", "task": task_id, "detail": f"{count} > 2"})

    active = [attempt for attempt in plan["attempts"] if attempt.get("state") in {"running", "promotion_pending"}]
    if len(active) > 4:
        violations.append({"code": "concurrency", "detail": f"{len(active)} active attempts > 4"})
    currentness_path = root / ".book-forge" / "currentness.json"
    currentness = _read_json(currentness_path) if currentness_path.is_file() else {"artifacts": {}}
    stale = {key: value for key, value in currentness.get("artifacts", {}).items() if not value.get("current", True)}
    override_path = root / ".book-forge" / "budget-overrides.json"
    overrides = _read_json(override_path) if override_path.is_file() else {}
    if len(stale) > 20 and not overrides.get("invalidation_fanout"):
        violations.append({"code": "invalidation_fanout", "detail": f"{len(stale)} stale artifacts > 20 without override"})

    registry = _artifact_registry(root)
    missing_edges = []
    for artifact_id, artifact in registry.get("artifacts", {}).items():
        if not (root / str(artifact["path"])).is_file():
            missing_edges.append(f"missing path: {artifact_id}")
        for dependency in artifact.get("dependencies", []):
            if "#" not in dependency and dependency not in registry["artifacts"]:
                missing_edges.append(f"missing dependency: {artifact_id} -> {dependency}")
    if missing_edges:
        violations.append({"code": "artifact_dag", "detail": "; ".join(missing_edges)})

    provider = _read_json(root / ".book-forge" / "provider.json")
    retry_count = sum(max(0, count - 1) for count in accepted_by_task.values())
    ambiguous = [str(attempt["id"]) for attempt in plan["attempts"] if attempt.get("state") == "outcome_unknown"]
    resolved_attempts = {
        str(attempt["id"]): str(attempt["resolution"])
        for attempt in plan["attempts"]
        if attempt.get("resolution") is not None
    }
    stale_causes: dict[str, list[str]] = {key: list(value.get("causes", [])) for key, value in stale.items()}
    for state_path in sorted((root / "books").glob("*/translations/*/state.yaml")):
        state = _read_json(state_path)
        for chapter, causes in state.get("stale_causes", {}).items():
            stale_causes[f"{state_path.parent.relative_to(root)}:{chapter}"] = list(causes)
    report = {
        "valid": not violations,
        "calls": {"accepted": len(accepted_attempts), "with_receipts": len(receipts), "unattributed": unattributed},
        "usage": {key: value for key, value in usage.items() if key != "calls"},
        "by_role": dict(sorted(by_role.items())),
        "by_book": dict(sorted(by_book.items())),
        "by_locale": dict(sorted(by_locale.items())),
        "by_run": dict(sorted(by_run.items())),
        "retries": retry_count,
        "ambiguous_calls": ambiguous,
        "resolutions": resolved_attempts,
        "wait": {key: provider.get(key) for key in ("retry_after", "chosen_backoff", "wait_started_at", "eligible_at") if provider.get(key) is not None},
        "stale_causes": stale_causes,
        "artifact_dag": {"registered": len(registry.get("artifacts", {})), "missing": missing_edges},
        "violations": violations,
    }
    if strict and violations:
        raise BookForgeError("Telemetry budget validation failed: " + ", ".join(sorted({str(row["code"]) for row in violations})))
    return report


def _wrapped_lines(path: Path) -> list[dict[str, object]]:
    """Lines that look like soft-wrapped prose: end mid-sentence and the
    following line continues the same sentence. Authoritative for generated
    markdown artifacts (design, canon, drafts, reader-state)."""
    try:
        text_value = path.read_text(encoding="utf-8")
    except OSError:
        return []
    lines = text_value.split("\n")
    wrapped = []
    for position, line in enumerate(lines[:-1]):
        content = line.rstrip()
        if not content or len(content) < 40:
            continue
        if content.startswith(("#", "-", ">", "|", "<!--", "{", "[", "---", "```")):
            continue
        if not re.search(r"[a-zà-ù]$", content):
            continue
        following = lines[position + 1].strip()
        if not following or following.startswith(("#", "-", ">", "|", "<!--", "{", "[", "---", "```")):
            continue
        if re.search(r"^[a-zà-ù]", following):
            wrapped.append({"line": position + 1, "text": content[:90]})
    return wrapped


def _status_wrapped_lines(root: Path) -> dict[str, list[dict[str, object]]]:
    candidates = [root / "universe" / "worldbuilding.md", root / "universe" / "style.md"]
    for block in (root / "universe" / "canon").glob("**/*.md"):
        candidates.append(block)
    for book_dir in (root / "books").glob("BOOK-*"):
        for pattern in ("design.md", "reader-state.md", "work/*/draft.md", "manuscript/chapters/*.md"):
            candidates.extend(book_dir.glob(pattern))
    return {
        str(path.relative_to(root)): wrapped
        for path in sorted(candidates)
        if (wrapped := _wrapped_lines(path))
    }


def status_project(
    project: Path | str,
    *,
    book_id: str | None = None,
    run_id: str | None = None,
    locale: str | None = None,
) -> dict[str, object]:
    root = _project_root(project)
    plan = _load_plan(root)
    if book_id and book_id not in {str(book["id"]) for book in list_books(root)}:
        raise BookForgeError(f"Unknown book: {book_id}")
    selected_tasks = plan["tasks"]
    if book_id:
        path_marker = f"books/{book_id}/"
        selected_tasks = [
            task
            for task in selected_tasks
            if book_id in str(task["id"])
            or any(path_marker in str(value) for value in [*task.get("inputs", []), *task.get("outputs", [])])
        ]
    counts: dict[str, int] = {}
    for task in selected_tasks:
        counts[str(task["state"])] = counts.get(str(task["state"]), 0) + 1
    transaction_states: dict[str, int] = {}
    transactions = root / ".book-forge" / "transactions"
    if transactions.exists():
        for path in transactions.glob("TXN-*/journal.json"):
            state = str(_read_json(path)["state"])
            transaction_states[state] = transaction_states.get(state, 0) + 1
    control = _control(root)
    selected_run_id = run_id or control.get("active_run")
    run = None
    if selected_run_id:
        run_path = root / ".book-forge" / "runs" / str(selected_run_id) / "run.json"
        if not run_path.is_file():
            raise BookForgeError(f"Unknown run: {selected_run_id}")
        run = _read_json(run_path)
    telemetry = telemetry_report(root)
    scope: dict[str, object] = {}
    if book_id:
        scope["book"] = book_id
        scope["book_telemetry"] = telemetry["by_book"].get(book_id, _telemetry_bucket())
    if run_id:
        scope["run"] = run_id
        scope["run_telemetry"] = telemetry["by_run"].get(run_id, _telemetry_bucket())
    if locale:
        canonical = _canonical_locale(locale)
        locale_rows = []
        candidate_books = [book_id] if book_id else [str(book["id"]) for book in list_books(root)]
        for candidate in candidate_books:
            state_path = root / "books" / str(candidate) / "translations" / canonical / "state.yaml"
            if state_path.is_file():
                locale_rows.append({"book": candidate, "state": _read_json(state_path)})
        if not locale_rows:
            raise BookForgeError(f"No translation workspace for locale {canonical} in the selected scope")
        scope["locale"] = canonical
        scope["locales"] = locale_rows
        scope["locale_telemetry"] = telemetry["by_locale"].get(canonical, _telemetry_bucket())
    result = {
        "tasks": counts,
        "transactions": transaction_states,
        "plan_hash": control["plan_hash"],
        "run": run,
        "telemetry": telemetry,
    }
    wrapped = _status_wrapped_lines(root)
    if wrapped:
        result["wrapped_lines"] = wrapped
    uncarried = pending_carries(root, book_id=book_id, locale=locale)
    if uncarried:
        result["source_edits_not_confirmed"] = [
            {"translation": row["translation"], "source": row["source"], "paragraphs": None if row.get("changes") is None else len(row["changes"])}
            for row in uncarried
        ]
    flagged = _open_flags(root, book_id)
    if flagged:
        result["continuity_flags_open"] = [
            {"id": flag["id"], "book": flag["book"], "chapter": flag["chapter"], "earlier_chapter": flag["earlier_chapter"], "reason": flag["reason"]}
            for flag in flagged
        ]
    if scope:
        result["scope"] = scope
    return result


def _run_path(root: Path, run_id: str) -> Path:
    return root / ".book-forge" / "runs" / run_id / "run.json"


def start_run(project: Path | str, *, now: float | None = None) -> dict[str, object]:
    root = _project_root(project)
    control = _control(root)
    if control.get("active_run"):
        run = _read_json(_run_path(root, str(control["active_run"])))
        if run["state"] not in {"completed", "cancelled"}:
            return run
    runs_root = root / ".book-forge" / "runs"
    run_id = _next_id([path.name for path in runs_root.glob("RUN-*")], "RUN-")
    current_time = time.time() if now is None else now
    run = {
        "schema": 1,
        "id": run_id,
        "state": "running",
        "desired_state": "running",
        "desired_generation": int(control.get("desired_generation", 0)) + 1,
        "started_at": current_time,
    }
    _write_json(_run_path(root, run_id), run)
    control["active_run"] = run_id
    control["desired_generation"] = run["desired_generation"]
    _write_json(root / ".book-forge" / "control.json", control)
    return run


def _orphan_stale_attempts(plan: dict[str, object]) -> bool:
    """Orphan running attempts that never got provider acceptance and whose lease expired (definitively dead)."""
    import time as _time
    now = _time.time()
    changed = False
    for attempt in plan.get("attempts", []):
        if attempt.get("state") != "running":
            continue
        if attempt.get("provider_accepted"):
            continue
        lease = attempt.get("lease_expires_at")
        if isinstance(lease, (int, float)) and lease < now:
            attempt["state"] = "orphaned"
            # Also reset the task to pending so it can be retried
            task_id = attempt.get("task")
            for task in plan.get("tasks", []):
                if task.get("id") == task_id and task.get("state") == "running":
                    task["state"] = "pending"
                    break
            changed = True
    return changed

def _settle_run(project: Path | str) -> dict[str, object] | None:
    root = _project_root(project)
    # Auto-heal: orphan stale never-accepted attempts so ordinary pause can drain
    try:
        plan = _load_plan(root)
        if _orphan_stale_attempts(plan):
            _save_plan(root, plan)
            render_plan(root)
    except Exception:
        pass
    control = _control(root)
    if not control.get("active_run"):
        return None
    path = _run_path(root, str(control["active_run"]))
    run = _read_json(path)
    plan = _load_plan(root)
    task_states = {str(task["state"]) for task in plan["tasks"]}
    if run.get("desired_state") == "paused":
        if "outcome_unknown" in task_states:
            run["state"] = "blocked"
        elif task_states & {"running", "validating", "promotion_pending"}:
            run["state"] = "pausing"
        else:
            run["state"] = "paused"
    elif plan["tasks"] and task_states <= {"succeeded", "cancelled"}:
        run["state"] = "completed"
    _write_json(path, run)
    return run


def mark_provider_accepted(
    project: Path | str, attempt_id: str, session_id: str, *, now: float | None = None
) -> dict[str, object]:
    root = _project_root(project)
    plan = _load_plan(root)
    attempt = _attempt(plan, attempt_id)
    if attempt["state"] != "running":
        raise BookForgeError("Only a running attempt can be marked accepted")
    attempt["provider_accepted"] = True
    attempt["session_id"] = session_id
    current = time.time() if now is None else now
    attempt["accepted_at"] = current
    # One claim can cover many calls — a design is a spine and five chapter slices,
    # twenty minutes against a five-minute lease — and nothing else renews it. Past
    # the fifth minute a working attempt looked abandoned, and any recovery running
    # in that window converted live work into an unknown outcome and threw it away.
    # A provider answering is the one moment the work is demonstrably alive.
    attempt["heartbeat_at"] = current
    window = float(attempt.get("lease_seconds", LEASE_SECONDS))
    attempt["lease_expires_at"] = max(float(attempt.get("lease_expires_at", 0.0)), current + window)
    # And every other attempt this process still owns, because that is what a lease is
    # for: it detects a *dead owner*, and an owner is demonstrably alive whenever any of
    # its calls answers. A translation holds its claim across the whole read-back — the
    # chapter file is its output and the rewrite decides the text — so it makes one call
    # and then sits for as long as the reader, two rewriters and the critic take. With a
    # chain of writers that passed twenty minutes, the reaper found the translator's
    # lease expired, called the work an unknown outcome and blocked the run underneath a
    # process that was busy translating.
    for row in plan["attempts"]:
        if (
            row is not attempt
            and row.get("state") == "running"
            and row.get("owner_pid") == attempt.get("owner_pid")
        ):
            row["heartbeat_at"] = current
            row_window = float(row.get("lease_seconds", LEASE_SECONDS))
            row["lease_expires_at"] = max(float(row.get("lease_expires_at", 0.0)), current + row_window)
    _save_plan(root, plan)
    intent = _attempt_dir(root, attempt) / "intent.json"
    value = _read_json(intent)
    value["accepted"] = True
    value["session_id"] = session_id
    _write_json(intent, value)
    return attempt


def pause_run(project: Path | str, *, run_id: str | None = None, emergency: bool = False) -> dict[str, object]:
    root = _project_root(project)
    control = _control(root)
    if not control.get("active_run"):
        raise BookForgeError("No active run")
    if run_id and run_id != control["active_run"]:
        raise BookForgeError(f"Requested run {run_id} is not the active run {control['active_run']}")
    run_path = _run_path(root, str(control["active_run"]))
    run = _read_json(run_path)
    if run["state"] not in {"running", "pausing"}:
        raise BookForgeError(f"Run cannot pause while {run['state']}")
    run["desired_state"] = "paused"
    run["desired_generation"] = int(run["desired_generation"]) + 1
    run["state"] = "pausing"
    run["emergency"] = emergency
    _write_json(run_path, run)
    control["desired_generation"] = run["desired_generation"]
    _write_json(root / ".book-forge" / "control.json", control)
    # Ordinary pause should not wait forever on dead never-accepted attempts
    try:
        plan = _load_plan(root)
        if _orphan_stale_attempts(plan):
            _save_plan(root, plan)
            render_plan(root)
    except Exception:
        pass
    if emergency:
        plan = _load_plan(root)
        for attempt in plan["attempts"]:
            if attempt["state"] != "running":
                continue
            task = next(row for row in plan["tasks"] if row["id"] == attempt["task"])
            if attempt.get("provider_accepted"):
                attempt["state"] = "outcome_unknown"
                task["state"] = "outcome_unknown"
            else:
                attempt["state"] = "orphaned"
                task["state"] = "pending"
        _save_plan(root, plan)
        render_plan(root)
    return _settle_run(root)


def _block_descendants(plan: dict[str, object], task_id: str) -> None:
    blocked = {task_id}
    changed = True
    while changed:
        changed = False
        for task in plan["tasks"]:
            if task["id"] in blocked or set(task["deps"]) & blocked:
                if task["id"] not in blocked:
                    blocked.add(str(task["id"]))
                    changed = True
                task["state"] = "blocked"


def _last_validation_failure(plan: dict[str, object], task_id: str) -> dict[str, object] | None:
    rows = [row for row in plan["attempts"] if row.get("task") == task_id]
    if not rows:
        return None
    # Most recent first: an active validation failure, or an orphaned retry
    # that still carries the recorded failure (the capsule reuses it as
    # repair context once the task is pending again).
    for row in reversed(rows):
        if row.get("state") == "validation_failed":
            return row
        if row.get("state") == "orphaned" and row.get("resolution") == "retry" and row.get("failure"):
            return row
    return None


def _collect_validation_failures(plan: dict[str, object], task_id: str, limit: int = 5) -> list[object]:
    rows = [row for row in plan["attempts"] if row.get("task") == task_id]
    seen: set[str] = set()
    out: list[object] = []
    for row in reversed(rows):
        if row.get("state") not in {"validation_failed", "orphaned"}:
            continue
        failure = row.get("failure")
        if not failure:
            continue
        key = str(failure)[:500]
        if key in seen:
            continue
        seen.add(key)
        out.append(failure)
        if len(out) >= limit:
            break
    return out


def resume_run(
    project: Path | str,
    *,
    run_id: str | None = None,
    resolutions: dict[str, str] | None = None,
    blocked_resolutions: dict[str, str] | None = None,
) -> dict[str, object]:
    root = _project_root(project)
    control = _control(root)
    if not control.get("active_run"):
        raise BookForgeError("No active run")
    if run_id and run_id != control["active_run"]:
        raise BookForgeError(f"Requested run {run_id} is not the active run {control['active_run']}")
    # A killed driver leaves the run marked running with an accepted attempt whose
    # lease has expired. Recovering first turns that into the outcome_unknown the
    # caller is here to resolve, instead of refusing on a state resume can reach
    # itself and making them find `pause --emergency` by reading the source.
    recover_run(root)
    run_path = _run_path(root, str(control["active_run"]))
    run = _read_json(run_path)
    if run["state"] not in {"paused", "blocked"}:
        raise BookForgeError(
            f"Run cannot resume while {run['state']}: nothing is waiting on a decision. "
            "Use `pause` to stop it first, or let `advance` drive it."
        )
    plan = _load_plan(root)
    unknown_tasks = {str(task["id"]): task for task in plan["tasks"] if task["state"] == "outcome_unknown"}
    choices = resolutions or {}
    if set(unknown_tasks) != set(choices):
        raise BookForgeError("Every outcome_unknown task requires an explicit retry or abandon resolution")
    for task_id, task in unknown_tasks.items():
        choice = choices[task_id]
        if choice not in {"retry", "abandon"}:
            raise BookForgeError(f"Invalid unknown resolution for {task_id}: {choice}")
        # The task may carry no attempt: lease recovery marks a task
        # outcome_unknown from its attempt's side, and `_set_attempt_failure` pops
        # the pointer, so the two together produce a task in the one state that
        # requires a resolution and no attempt to resolve. Landfall reached it, and
        # `resume` died on `KeyError: 'attempt'` — the recovery command crashing on
        # the state its own recovery writes. The most recent attempt of the task is
        # the one the resolution is about.
        attempt = None
        if task.get("attempt"):
            attempt = _attempt(plan, str(task["attempt"]))
        else:
            owned = [row for row in plan["attempts"] if str(row.get("task")) == task_id]
            attempt = owned[-1] if owned else None
        if choice == "retry":
            if attempt is not None:
                attempt["state"] = "orphaned"
                attempt["resolution"] = "retry"
            task["state"] = "pending"
            task.pop("attempt", None)
        else:
            if attempt is not None:
                attempt["resolution"] = "abandon"
            _block_descendants(plan, task_id)
    retryable_blocked: dict[str, dict[str, object]] = {}
    for task in plan["tasks"]:
        if task["state"] != "blocked":
            continue
        failure = _last_validation_failure(plan, str(task["id"]))
        if failure is not None:
            retryable_blocked[str(task["id"])] = failure
            continue
        # A failed_length task is blocked but retryable: its last attempt is
        # marked failed_length, so surface that attempt for the explicit retry.
        attempts = [row for row in plan["attempts"] if row.get("task") == task["id"]]
        for attempt in reversed(attempts):
            if attempt["state"] == "failed_length":
                retryable_blocked[str(task["id"])] = attempt
                break
    blocked_choices = blocked_resolutions or {}
    if set(retryable_blocked) != set(blocked_choices):
        raise BookForgeError("Every validation-blocked task requires an explicit retry resolution")
    for task_id, attempt in retryable_blocked.items():
        choice = blocked_choices[task_id]
        if choice != "retry":
            raise BookForgeError(f"Invalid blocked resolution for {task_id}: {choice} (only retry is supported)")
        attempt["state"] = "orphaned"
        attempt["resolution"] = "retry"
        task = next(row for row in plan["tasks"] if row["id"] == task_id)
        task["state"] = "pending"
        task.pop("attempt", None)
    _save_plan(root, plan)
    render_plan(root)
    run["state"] = "running"
    run["desired_state"] = "running"
    run["desired_generation"] = int(run["desired_generation"]) + 1
    _write_json(run_path, run)
    control = _control(root)
    control["desired_generation"] = run["desired_generation"]
    _write_json(root / ".book-forge" / "control.json", control)
    return run


def set_rate_limit(project: Path | str, *, retry_after: float, now: float | None = None) -> dict[str, object]:
    if retry_after < 0:
        raise BookForgeError("Retry-After cannot be negative")
    root = _project_root(project)
    current_time = time.time() if now is None else now
    data = _read_json(root / ".book-forge" / "provider.json")
    data.update({"retry_after": retry_after, "chosen_backoff": retry_after, "wait_started_at": current_time, "eligible_at": current_time + retry_after})
    _write_json(root / ".book-forge" / "provider.json", data)
    return data


def provider_ready(project: Path | str, *, now: float | None = None) -> bool:
    root = _project_root(project)
    current_time = time.time() if now is None else now
    eligible = _read_json(root / ".book-forge" / "provider.json").get("eligible_at")
    return eligible is None or current_time >= float(eligible)


def recover_run(project: Path | str, *, now: float | None = None) -> dict[str, object]:
    root = _project_root(project)
    recover_transactions(root)
    current_time = time.time() if now is None else now
    plan = _load_plan(root)
    orphaned = []
    unknown = []
    for attempt in plan["attempts"]:
        if attempt["state"] != "running":
            continue
        expired = current_time > float(attempt.get("lease_expires_at", current_time + 1))
        owner = attempt.get("owner_pid")
        # A claim whose owner is no longer running is stale now, not when the clock
        # says so. The lease remains the fallback for a claim this machine cannot
        # answer for.
        orphaned_owner = isinstance(owner, int) and owner != os.getpid() and not _pid_alive(owner)
        if expired or orphaned_owner:
            task = next(row for row in plan["tasks"] if row["id"] == attempt["task"])
            if _is_chapter_verification(str(attempt["task"])) or _is_sequence_read(str(attempt["task"])):
                # A verifier's answer, and a sequence read's, is read only by the
                # process that asked it, to decide whether that process promotes its
                # revision. With the process gone nobody will read a late answer, so a
                # retry cannot pay twice for a result anyone uses: settled as failed,
                # not outcome_unknown.
                attempt["state"] = "validation_failed"
                reader = "Verification" if _is_chapter_verification(str(attempt["task"])) else "Sequence read"
                attempt["failure"] = f"{reader} owner died before the answer was read"
                task["state"] = "pending"
                task.pop("attempt", None)
                orphaned.append(str(attempt["id"]))
            elif attempt.get("held_for"):
                # A revision whose answer its process had already read, and was
                # checking (`_sequence_gate`) when it died. The answer lived in that
                # process only, so it is the window `_release_dead_revisions` settles
                # one step later, `running` instead of `promotion_pending`.
                attempt["state"] = "validation_failed"
                attempt["failure"] = f"Revision not promoted: its process died during the {attempt['held_for']}"
                task["state"] = "pending"
                task.pop("attempt", None)
                orphaned.append(str(attempt["id"]))
            elif attempt.get("provider_accepted"):
                attempt["state"] = "outcome_unknown"
                task["state"] = "outcome_unknown"
                unknown.append(str(attempt["id"]))
            else:
                attempt["state"] = "orphaned"
                task["state"] = "pending"
                task.pop("attempt", None)
                orphaned.append(str(attempt["id"]))
    released = _release_dead_revisions(root, plan)
    _save_plan(root, plan)
    render_plan(root)
    if unknown:
        control = _control(root)
        if control.get("active_run"):
            run_path = _run_path(root, str(control["active_run"]))
            run = _read_json(run_path)
            run["state"] = "blocked"
            _write_json(run_path, run)
    return {"orphaned": orphaned, "outcome_unknown": unknown, "released": released}


def _is_chapter_verification(task_id: str) -> bool:
    return re.fullmatch(r"VERIFY-BOOK-\d{4}-CH-\d{4}", task_id) is not None


def _is_sequence_read(task_id: str) -> bool:
    return re.fullmatch(r"SEQ-BOOK-\d{4}-CH-\d{4}-\d+(?:-[a-z0-9-]+)?", task_id) is not None


def _hold_answer(root: Path, attempt_id: str, purpose: str) -> None:
    """Mark a running attempt whose answer its own process is now reading.

    Recovery then settles it as failed if the process dies before it is promoted,
    instead of calling it an unknown outcome a person must resolve: nobody else
    can use the answer, so a retry cannot pay twice for a result anyone uses.
    """
    plan = _load_plan(root)
    attempt = _attempt(plan, attempt_id)
    if attempt.get("state") != "running":
        return
    attempt["held_for"] = purpose
    _save_plan(root, plan)


def _release_dead_revisions(root: Path, plan: dict[str, object]) -> list[str]:
    """Release a chapter revision staged by a process that died before promoting it.

    `review_and_close_chapter` records the revision (`promotion_pending`) and then
    asks the verifier in the same process. The exception path settles both claims;
    a SIGKILL raises nothing, and the revision stayed `promotion_pending` under a
    dead pid, which `claim_task` refuses — only a chapter reset reached it. A
    revision is released only when its owner is dead and no promotion transaction
    names it: a transaction in flight is `recover_transactions`' to finish.
    """
    in_transaction: set[str] = set()
    transactions = root / ".book-forge" / "transactions"
    if transactions.is_dir():
        for journal in transactions.glob("TXN-*/journal.json"):
            try:
                in_transaction.add(str(_read_json(journal).get("attempt")))
            except (OSError, ValueError):
                continue
    released = []
    for attempt in plan["attempts"]:
        if attempt["state"] != "promotion_pending":
            continue
        if re.fullmatch(r"REVISE-BOOK-\d{4}-CH-\d{4}", str(attempt["task"])) is None:
            continue
        owner = attempt.get("owner_pid")
        if not isinstance(owner, int) or owner == os.getpid() or _pid_alive(owner):
            continue
        if str(attempt["id"]) in in_transaction:
            continue
        attempt["state"] = "validation_failed"
        attempt["failure"] = "Revision not verified: its process died before promotion"
        task = next(row for row in plan["tasks"] if row["id"] == attempt["task"])
        task["state"] = "pending"
        task.pop("attempt", None)
        released.append(str(attempt["id"]))
    if released:
        print(f"[recover] released revisions whose process died before promotion: {', '.join(released)}", file=sys.stderr)
    return released


def record_late_result(project: Path | str, attempt_id: str, output_hash: str) -> dict[str, object]:
    root = _project_root(project)
    plan = _load_plan(root)
    attempt = _attempt(plan, attempt_id)
    if not attempt.get("provider_accepted") or attempt["state"] not in {"outcome_unknown", "orphaned"}:
        raise BookForgeError("Late result is not associated with an ambiguous accepted attempt")
    attempt["state"] = "orphaned"
    attempt["late_output_hash"] = output_hash
    path = _attempt_dir(root, attempt) / "orphaned-result.json"
    _write_json(path, {"schema": 1, "attempt": attempt_id, "output_hash": output_hash, "state": "orphaned"})
    _save_plan(root, plan)
    return attempt


def cleanup_attempt(project: Path | str, attempt_id: str) -> None:
    root = _project_root(project)
    plan = _load_plan(root)
    attempt = _attempt(plan, attempt_id)
    if attempt["state"] in {"running", "validating", "promotion_pending", "outcome_unknown", "orphaned"}:
        raise BookForgeError(f"Refusing cleanup for {attempt['state']} attempt")
    path = _attempt_dir(root, attempt) / "staged"
    if path.exists():
        shutil.rmtree(path)


BLOCK_MARKER = re.compile(r"<!--\s*bf:block\s+([a-z0-9][a-z0-9-]*)\s*-->")
IMPORT_MARKER = re.compile(r"<!--\s*bf:import\s+([A-Z][A-Z0-9-]*#[a-z0-9][a-z0-9-]*)\s*-->")


def _markdown_metadata(text_value: str) -> dict[str, str]:
    if not text_value.startswith("---\n") or "\n---\n" not in text_value[4:]:
        return {}
    header = text_value[4:].split("\n---\n", 1)[0]
    metadata = {}
    for line in header.splitlines():
        if ":" in line:
            key, value = line.split(":", 1)
            metadata[key.strip()] = value.strip()
    return metadata


def _artifact_registry(root: Path) -> dict[str, object]:
    return _read_json(root / ".book-forge" / "artifact-deps.json")


def rebuild_indexes(project: Path | str) -> dict[str, object]:
    root = _project_root(project)
    blocks: dict[str, dict[str, object]] = {}
    import_edges: dict[str, list[str]] = {}
    authored_roots = [root / "universe", root / "books"]
    for authored_root in authored_roots:
        if not authored_root.exists():
            continue
        for path in sorted(authored_root.rglob("*.md")):
            if "translations" in path.parts or "manuscript" in path.parts:
                continue
            text_value = path.read_text(encoding="utf-8")
            metadata = _markdown_metadata(text_value)
            owner = metadata.get("id")
            markers = list(BLOCK_MARKER.finditer(text_value))
            if markers and not owner:
                raise BookForgeError(f"Addressable blocks require frontmatter id: {path.relative_to(root)}")
            for index, marker in enumerate(markers):
                block_id = f"{owner}#{marker.group(1)}"
                end = markers[index + 1].start() if index + 1 < len(markers) else len(text_value)
                content = text_value[marker.end():end].strip().encode()
                if block_id in blocks:
                    raise BookForgeError(f"Duplicate addressable block: {block_id}")
                imports = IMPORT_MARKER.findall(text_value[marker.end():end])
                blocks[block_id] = {
                    "path": str(path.relative_to(root)),
                    "hash": _sha256_bytes(content),
                    "continuity": metadata.get("continuity"),
                    "imports": imports,
                }
                import_edges[block_id] = imports
    relations = _read_json(root / "universe" / "relations.yaml")
    for relation in relations.get("relations", []):
        for imported in relation.get("imports", []):
            if imported.get("block") not in blocks:
                raise BookForgeError(f"Dangling relation import: {imported.get('block')}")
    for owner, dependencies in import_edges.items():
        for dependency in dependencies:
            if dependency not in blocks:
                raise BookForgeError(f"Dangling block import: {owner} -> {dependency}")

    def visit(node: str, visiting: set[str], visited: set[str]) -> None:
        if node in visiting:
            raise BookForgeError(f"Block import cycle at {node}")
        if node in visited:
            return
        visiting.add(node)
        for dependency in import_edges.get(node, []):
            visit(dependency, visiting, visited)
        visiting.remove(node)
        visited.add(node)

    visited: set[str] = set()
    for block_id in blocks:
        visit(block_id, set(), visited)
    index = {"schema": 1, "blocks": blocks}
    _write_json(root / ".book-forge" / "index.json", index)
    _write_derived_dependency_views(root)
    return index


def _write_derived_dependency_views(root: Path) -> None:
    registry = _artifact_registry(root)
    revdeps: dict[str, list[str]] = {}
    appearances: dict[str, list[str]] = {}
    timeline: dict[str, list[str]] = {}
    for artifact_id, artifact in registry.get("artifacts", {}).items():
        for dependency in artifact.get("dependencies", []):
            revdeps.setdefault(str(dependency), []).append(str(artifact_id))
        for entity in artifact.get("entities", []):
            appearances.setdefault(str(entity), []).append(str(artifact_id))
        for event in artifact.get("events", []):
            timeline.setdefault(str(event), []).append(str(artifact_id))
    _write_json(root / ".book-forge" / "revdeps.json", {"schema": 1, "dependencies": {key: sorted(set(value)) for key, value in sorted(revdeps.items())}})
    _write_json(root / ".book-forge" / "appearances.json", {"schema": 1, "entities": {key: sorted(set(value)) for key, value in sorted(appearances.items())}, "events": {key: sorted(set(value)) for key, value in sorted(timeline.items())}})


def _dependency_hash(root: Path, dependency: str, registry: dict[str, object], index: dict[str, object]) -> str:
    if "#" in dependency:
        block = index["blocks"].get(dependency)
        if not block:
            raise BookForgeError(f"Dangling block dependency: {dependency}")
        return str(block["hash"])
    artifact = registry["artifacts"].get(dependency)
    if not artifact:
        raise BookForgeError(f"Dangling artifact dependency: {dependency}")
    return str(artifact["hash"])


def register_artifact(
    project: Path | str,
    artifact_id: str,
    kind: str,
    *,
    path: Path | str,
    dependencies: list[str] | None = None,
    entities: list[str] | None = None,
    events: list[str] | None = None,
    authored: bool = False,
) -> dict[str, object]:
    root = _project_root(project)
    target = Path(path).resolve() if Path(path).is_absolute() else (root / path).resolve()
    try:
        relative = target.relative_to(root)
    except ValueError as exc:
        raise BookForgeError("Artifact path escapes the project") from exc
    if not target.is_file():
        raise BookForgeError(f"Artifact path does not exist: {relative}")
    registry = _artifact_registry(root)
    if artifact_id in registry["artifacts"]:
        raise BookForgeError(f"Duplicate artifact: {artifact_id}")
    index = rebuild_indexes(root)
    dependency_list = list(dependencies or [])
    dependency_hashes = {dependency: _dependency_hash(root, dependency, registry, index) for dependency in dependency_list}
    row = {
        "kind": kind,
        "path": str(relative),
        "hash": _file_hash(target),
        "authored": authored,
        "dependencies": dependency_list,
        "dependency_hashes": dependency_hashes,
        "entities": list(entities or []),
        "events": list(events or []),
    }
    registry["artifacts"][artifact_id] = row
    if kind == "source-chapter":
        _snapshot_source(root, target)
    registry["edges"] = sorted(
        [{"from": dependency, "to": target_id} for target_id, artifact in registry["artifacts"].items() for dependency in artifact.get("dependencies", [])],
        key=lambda edge: (edge["from"], edge["to"]),
    )
    _write_json(root / ".book-forge" / "artifact-deps.json", registry)
    _write_derived_dependency_views(root)
    return row


def _source_chapter_artifact(root: Path, book_id: str, chapter_id: str) -> tuple[str, dict[str, object]]:
    """The one true row for a source chapter, wherever it gets registered from."""
    contract_path = root / "books" / book_id / "chapters" / f"{chapter_id}.json"
    contract = _read_json(contract_path) if contract_path.is_file() else {}
    pov = contract.get("pov")
    return (
        f"SOURCE-{book_id}-{chapter_id}",
        {
            "kind": "source-chapter",
            "path": root / "books" / book_id / "manuscript" / "chapters" / f"{chapter_id}.md",
            "dependencies": list(contract.get("imports", [])),
            "entities": [str(pov)] if pov else [],
        },
    )


def _translation_chapter_artifact(
    root: Path, book_id: str, chapter_id: str, locale: str, previous_id: str | None = None
) -> tuple[str, dict[str, object]]:
    dependencies = [
        f"SOURCE-{book_id}-{chapter_id}",
        f"LOCALE-STYLE-{book_id}-{locale}",
        f"LOCALE-GLOSSARY-{book_id}-{locale}",
        f"LOCALE-METADATA-{book_id}-{locale}",
    ]
    if previous_id:
        dependencies.append(previous_id)
    return (
        f"TRANSLATION-{book_id}-{chapter_id}-{locale}",
        {
            "kind": "translation-chapter",
            "path": root / "books" / book_id / "translations" / locale / "chapters" / f"{chapter_id}.md",
            "dependencies": dependencies,
            "entities": [],
        },
    )


def _ensure_artifact(root: Path, artifact_id: str, spec: dict[str, object]) -> bool:
    """Register a missing row, or complete one an earlier call site left partial.

    Registration is opportunistic — export knows a chapter's path but not its
    canon imports — and `if id not in registry` used to make the first caller's
    partial knowledge permanent, leaving rows that can never go stale. Returns
    True when the registry changed."""
    target = Path(str(spec["path"]))
    registry = _artifact_registry(root)
    row = registry["artifacts"].get(artifact_id)
    if row is None:
        if not target.is_file():
            return False
        register_artifact(
            root,
            artifact_id,
            str(spec["kind"]),
            path=target,
            dependencies=list(spec.get("dependencies") or []),
            entities=list(spec.get("entities") or []),
        )
        return True
    known = list(row.get("dependencies", []))
    missing = [dependency for dependency in (spec.get("dependencies") or []) if dependency not in known]
    entities = [entity for entity in (spec.get("entities") or []) if entity not in row.get("entities", [])]
    if not missing and not entities:
        return False
    index = rebuild_indexes(root)
    dependencies = known + missing
    row["dependencies"] = dependencies
    row["dependency_hashes"] = {
        dependency: _dependency_hash(root, dependency, registry, index) for dependency in dependencies
    }
    row["entities"] = list(row.get("entities", [])) + entities
    registry["edges"] = sorted(
        [{"from": dependency, "to": target_id} for target_id, artifact in registry["artifacts"].items() for dependency in artifact.get("dependencies", [])],
        key=lambda edge: (edge["from"], edge["to"]),
    )
    _write_json(root / ".book-forge" / "artifact-deps.json", registry)
    _write_derived_dependency_views(root)
    return True


def _ensure_translation_artifacts(root: Path, book_id: str, locale: str, chapter_ids: list[str]) -> list[str]:
    """Register the SOURCE/TRANSLATION chain for chapters already promoted.

    Rows are written after the promote, so a chapter translated before the
    registry existed leaves a hole the next chapter cannot depend on: its
    `previous` dependency dangles and registration raises with the output
    already on disk. Walking the promoted chapters in order closes the chain."""
    _ensure_locale_artifacts(root, book_id, locale)
    changed: list[str] = []
    previous_id: str | None = None
    for chapter_id in chapter_ids:
        source_id, source_spec = _source_chapter_artifact(root, book_id, chapter_id)
        if _ensure_artifact(root, source_id, source_spec):
            changed.append(source_id)
        if source_id not in _artifact_registry(root)["artifacts"]:
            continue
        translation_id, translation_spec = _translation_chapter_artifact(root, book_id, chapter_id, locale, previous_id)
        if not Path(str(translation_spec["path"])).is_file():
            continue
        if _ensure_artifact(root, translation_id, translation_spec):
            changed.append(translation_id)
        previous_id = translation_id
    return changed


def backfill_artifacts(project: Path | str, *, book: str | None = None, locale: str | None = None) -> dict[str, object]:
    """Complete the artifact registry for work promoted before it tracked that work.

    Idempotent: registers rows that are missing, completes rows whose
    dependencies were never recorded, and leaves everything else untouched."""
    root = _project_root(project)
    changed: list[str] = []
    for book_path in sorted((root / "books").glob("*/book.yaml")):
        book_id = book_path.parent.name
        if book and book_id != book:
            continue
        chapters = [path.stem for path in sorted((book_path.parent / "manuscript" / "chapters").glob("CH-*.md"))]
        for chapter_id in chapters:
            artifact_id, spec = _source_chapter_artifact(root, book_id, chapter_id)
            if _ensure_artifact(root, artifact_id, spec):
                changed.append(artifact_id)
        for state_path in sorted((book_path.parent / "translations").glob("*/state.yaml")):
            locale_id = state_path.parent.name
            if locale and locale_id != locale:
                continue
            state = _read_json(state_path)
            completed = [str(value) for value in state.get("completed_chapters", [])]
            ordered = [chapter for chapter in chapters if chapter in completed]
            changed.extend(_ensure_translation_artifacts(root, book_id, locale_id, ordered))
    return {"backfilled": sorted(set(changed)), "count": len(set(changed))}


def _snapshot_dir(root: Path) -> Path:
    return root / ".book-forge" / "source-text"


def _snapshot_source(root: Path, path: Path) -> None:
    """Keep the text behind a registered source hash, so a later hand edit can be
    diffed paragraph by paragraph against what the translations were made from."""
    digest = _file_hash(path)
    if digest is None:
        return
    target = _snapshot_dir(root) / f"{digest}.md"
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(path.read_bytes())
        _note_written(target)


def _paragraph_changes(old: str | None, new: str) -> list[dict[str, str]] | None:
    """Changed paragraphs as {old, new} pairs; None when the old text is unknown."""
    if old is None:
        return None
    import difflib

    before = [part.strip() for part in old.split("\n\n") if part.strip()]
    after = [part.strip() for part in new.split("\n\n") if part.strip()]
    changes: list[dict[str, str]] = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(a=before, b=after, autojunk=False).get_opcodes():
        if tag != "equal":
            changes.append({"old": "\n\n".join(before[i1:i2]), "new": "\n\n".join(after[j1:j2])})
    return changes


def _carries_path(root: Path) -> Path:
    return root / ".book-forge" / "carries.json"


def _read_carries(root: Path) -> list[dict[str, object]]:
    path = _carries_path(root)
    return list(_read_json(path).get("carries", [])) if path.is_file() else []


def pending_carries(project: Path | str, *, book_id: str | None = None, locale: str | None = None) -> list[dict[str, object]]:
    """Translations that were kept current through `adopt --keep-translations` and
    whose source edit has not been confirmed as carried."""
    root = _project_root(project)
    rows = [row for row in _read_carries(root) if not row.get("confirmed_at")]
    if book_id:
        rows = [row for row in rows if f"-{book_id}-" in str(row["translation"])]
    if locale:
        rows = [row for row in rows if str(row["translation"]).endswith(f"-{_canonical_locale(locale)}")]
    return rows


def confirm_carried(project: Path | str, book_id: str, locale: str, *, chapter_id: str | None = None, who: str = "") -> list[str]:
    """Record that the pending source edits were applied to these translations."""
    root = _project_root(project)
    carries = _read_carries(root)
    suffix = f"-{_canonical_locale(locale)}"
    confirmed: list[str] = []
    for row in carries:
        name = str(row["translation"])
        if row.get("confirmed_at") or f"-{book_id}-" not in name or not name.endswith(suffix):
            continue
        if chapter_id and f"-{chapter_id}-" not in name:
            continue
        row["confirmed_at"] = time.time()
        row["confirmed_by"] = who
        confirmed.append(name)
    _write_json(_carries_path(root), {"schema": 1, "carries": carries})
    return sorted(set(confirmed))


ADOPTABLE_KINDS = ("source-chapter", "translation-chapter")


def adopt_artifact(project: Path | str, artifact_id: str, reason: str = "", keep_dependents: bool = False) -> dict[str, object]:
    """Accept a hand edit of a source chapter as its current version.

    The registry pins the hash of the last promoted text, so a chapter fixed by
    hand fails every later reconcile. Adopting re-registers the file's present
    hash and keeps the old and new hash on record; dependents (the translations)
    then read as stale through the ordinary dependency comparison. With
    `keep_dependents` the dependents' pinned dependency hashes are moved to the
    new text, so work already done on them stays current (a wording-only fix).
    """
    root = _project_root(project)
    registry = _artifact_registry(root)
    artifact = registry["artifacts"].get(artifact_id)
    if artifact is None:
        raise BookForgeError(f"Unknown artifact: {artifact_id}")
    if artifact.get("kind") not in ADOPTABLE_KINDS:
        raise BookForgeError(f"Only a source-chapter or translation-chapter can be adopted; {artifact_id} is a {artifact.get('kind')}")
    target = root / str(artifact["path"])
    if not target.is_file():
        raise BookForgeError(f"Artifact path does not exist: {artifact['path']}")
    old_hash = str(artifact["hash"])
    new_hash = _file_hash(target)
    if new_hash != old_hash:
        artifact["hash"] = new_hash
        kept: list[str] = []
        old_snapshot = _snapshot_dir(root) / f"{old_hash}.md"
        changes = _paragraph_changes(old_snapshot.read_text(encoding="utf-8") if old_snapshot.is_file() else None, target.read_text(encoding="utf-8")) if artifact.get("kind") == "source-chapter" else None
        _snapshot_source(root, target)
        if keep_dependents:
            index = rebuild_indexes(root)
            for other_id, other in sorted(registry["artifacts"].items()):
                if artifact_id in other.get("dependencies", []):
                    other["dependency_hashes"][artifact_id] = _dependency_hash(root, artifact_id, registry, index)
                    kept.append(str(other_id))
        _write_json(root / ".book-forge" / "artifact-deps.json", registry)
        journal = root / ".book-forge" / "adopted.jsonl"
        row = {"at": time.time(), "artifact": artifact_id, "path": str(artifact["path"]), "old_hash": old_hash, "new_hash": new_hash, "reason": reason}
        if keep_dependents:
            row["kept_dependents"] = kept
            carries = _read_carries(root)
            for name in kept:
                if registry["artifacts"][name].get("kind") == "translation-chapter":
                    carries.append({"at": row["at"], "source": artifact_id, "translation": name, "old_hash": old_hash, "new_hash": new_hash, "reason": reason, "changes": changes})
            _write_json(_carries_path(root), {"schema": 1, "carries": carries})
        _append_journal(journal, [row])
    stale = reconcile_artifacts(root)
    return {"artifact": artifact_id, "old_hash": old_hash, "new_hash": new_hash, "stale": stale}


def reconcile_artifacts(project: Path | str) -> list[str]:
    root = _project_root(project)
    index = rebuild_indexes(root)
    registry = _artifact_registry(root)
    direct_stale: set[str] = set()
    promoted_hashes: dict[str, set[str]] | None = None
    for artifact_id, artifact in registry["artifacts"].items():
        target = root / artifact["path"]
        current_hash = _file_hash(target)
        if current_hash != artifact["hash"]:
            if not artifact.get("authored"):
                # A registry desynced by an earlier promote is repairable: accept the
                # hash only if a transaction journal shows the pipeline installed it.
                if promoted_hashes is None:
                    promoted_hashes = _promoted_path_hashes(root)
                if current_hash not in promoted_hashes.get(str(artifact["path"]), set()):
                    hint = (
                        f"; if the edit is intended, accept it with `book-forge adopt {artifact_id} --reason TEXT`"
                        if artifact.get("kind") in ADOPTABLE_KINDS
                        else ""
                    )
                    raise BookForgeError(f"Derived artifact was edited directly: {artifact_id}{hint}")
            artifact["hash"] = current_hash
        if artifact.get("kind") == "source-chapter":
            _snapshot_source(root, target)
        for dependency in artifact.get("dependencies", []):
            current_dependency = _dependency_hash(root, dependency, registry, index)
            if current_dependency != artifact["dependency_hashes"].get(dependency):
                direct_stale.add(str(artifact_id))
    revdeps = _read_json(root / ".book-forge" / "revdeps.json")["dependencies"]
    stale = set(direct_stale)
    frontier = list(direct_stale)
    while frontier:
        dependency = frontier.pop()
        for consumer in revdeps.get(dependency, []):
            if consumer not in stale:
                stale.add(consumer)
                frontier.append(consumer)
    _write_json(root / ".book-forge" / "artifact-deps.json", registry)
    _write_json(
        root / ".book-forge" / "currentness.json",
        {"schema": 1, "artifacts": {artifact_id: {"current": artifact_id not in stale, "causes": sorted(direct_stale) if artifact_id in stale else []} for artifact_id in sorted(registry["artifacts"])}},
    )
    return sorted(stale)


# What opencode asks the provider for when nobody says otherwise — its own
# `OUTPUT_TOKEN_MAX`, read out of the binary and confirmed live. The cap covers
# reasoning *and* completion together: a call made with the override set to 120
# came back `output: 56, reasoning: 64`. So a role's declared output budget can
# never be enforced as a limit on what it writes; what it can be is room that
# reasoning cannot take, which is why the override below is the provider's own
# default plus the role's budget rather than the budget alone.
#
# Measured over 288 answered calls on landfall, output and reasoning per call:
#
#   role                 out p50   out max   rsn p50   rsn max   sum max
#   translation-critic       733      3031     21121     30425     31565
#   technical-editor        1174      1721     24588     30762     31607
#   reviser                 6069     13133     13592     25014     31264
#   writer                  3954      9327     11597     23095     26699
#   translator              4345      9966     10167     16344     25071
#   cold-reader              590       968      3470      6377      6866
#
# The two roles whose answers come back empty are the two whose successful calls
# reach 31565 and 31607 — they are not failing at random, they are running out of
# room. No other role comes close.
OPENCODE_OUTPUT_TOKEN_MAX = 32000
OPENCODE_OUTPUT_TOKEN_MAX_ENV = "OPENCODE_EXPERIMENTAL_OUTPUT_TOKEN_MAX"
# Reasoning room above the provider's default, for the roles measured to need it
# (M64). Landfall's canon review on DeepSeek V4.1 Flash 1017, one 13,379-token
# envelope: at `medium` it reasoned 31,607 and 34,203 tokens and answered both
# times under 64,000 + 3,000; under 32,000 + 3,000 it spent all 35,000 three times
# in three, and at `low` once in two.
# canon-auditor on the same model spent 35,000 of 35,000 on reasoning with 0 output twice (variant high and medium) on a new book's universe audit; continuity-checker spent 36,000 of 36,000 on one Margherita chapter and one Landfall chapter, continuity-extractor 37,000 of 37,000 on Margherita CH-0004 (2026-11-10).
# On 2026-11-01 a writer on DeepSeek V4.1 Flash 1017 at `high` used all 38,000 tokens on reasoning and returned no answer, twice, on one chapter.
# The reviser at `low` already reached 31,264 of the 32,000 default (table above); since
# M101 it runs at `medium`, and is given the room the other roles at `medium` have.
REASONING_ROOM = {"technical-editor": 64000, "writer": 64000, "reviser": 64000, "translator": 64000, "locale-reader": 64000, "locale-reviser": 64000, "canon-auditor": 96000, "continuity-checker": 64000, "continuity-extractor": 64000, "continuity-reviser": 64000, "sequence-checker": 64000}

ROLE_BUDGETS = {
    "designer": (20000, 20000),
    "writer": (12000, 6000),
    "cold-reader": (8000, 2500),
    "technical-editor": (10000, 3000),
    "reviser": (14000, 8000),
    "canon-auditor": (32000, 3500),
    "translator": (16000, 6000),
    # Every finding quotes the source, the translation and the replacement, so a
    # chapter's worth of them is long. Landfall's first critic answer was cut
    # mid-string at 3000 and the whole pass was lost.
    "translation-critic": (24000, 9000),
    # It reads one chapter and answers in a few quoted stumbles: a small question
    # deliberately, since a reader who is asked for an essay starts writing one.
    "locale-reader": (16000, 3000),
    # The extractor reads a whole chapter and lists its facts with a quote each; the
    # checker reads every earlier chapter's list, which is short beside the prose.
    "continuity-extractor": (32000, 5000),
    "continuity-checker": (32000, 4000),
    "continuity-reviser": (40000, 3000),
    # One chapter and its contract in; up to SEQUENCE_MAX_FINDINGS findings out, each
    # with two quotes and an edit.
    "sequence-checker": (16000, 6000),
    # It returns the whole chapter and a record of every sentence it rewrote, so its
    # allowance is the translator's with room for the record.
    "locale-reviser": (16000, 7000),
    "judge": (10000, 6000),
}
# Chorus advisors reuse designer/auditor budgets (advisory, same context).
for _adv in list(CHORUS_ADVISOR_SPECS):
    ROLE_BUDGETS[_adv] = (16000, 3000)
ROLE_BUDGETS[CHORUS_SYNTHESIZER_AGENT] = (16000, 4000)
# A candidate is its base role: same envelope, same allowance, another pin.
for _cand, (_cand_model, _cand_base) in CANDIDATE_MODELS.items():
    ROLE_BUDGETS[_cand] = ROLE_BUDGETS[_cand_base]


def _enforce_budgets(root: Path) -> bool:
    """Whether the advisory ceilings are walls for this project.

    They were, and a book stopped every time its canon outgrew a number chosen
    months earlier. Off by default: the only wall that cannot be argued with is
    what the model can physically accept.
    """
    config_path = root / "book-forge.yaml"
    if not config_path.is_file():
        return False
    ctx = _read_json(config_path).get("context")
    return bool(ctx.get("enforce_budgets", False)) if isinstance(ctx, dict) else False


def _model_input_window(role: str, max_output_tokens: int, model: str = MODEL) -> int:
    """What the pinned model can actually accept, less its own answer.

    A quarter of the window is the hard wall: far above any real envelope, so it
    never stops a book, and low enough that a runaway accumulation still trips it
    instead of buying a million-token call.
    """
    limits = CHORUS_MODEL_CONFIGS.get(model, {}).get("limit") or {}
    context_window = int(limits.get("context") or 0)
    if context_window <= 0:
        return ROLE_BUDGETS[role][0] * 8
    return max(ROLE_BUDGETS[role][0], context_window // 4 - max_output_tokens - 768)


def _envelope_input_budget(root: Path, role: str) -> int:
    """Per-role advisory envelope size; project override wins over ROLE_BUDGETS.

    `book-forge.yaml` may raise any role's envelope ceiling under
    `context.<role>_max_input_tokens` (role dashes become underscores, e.g.
    `context.technical_editor_max_input_tokens` for the technical-editor).
    Legacy aliases remain: `context.design_max_input_tokens` (designer and
    chorus advisors, which share the same context contract) and
    `audit.input_budget` (canon-auditor). Defaults to the fixed role budget.
    Fail closed on a malformed override value."""
    default_input, _ = ROLE_BUDGETS[role]
    config_path = root / "book-forge.yaml"
    if config_path.is_file():
        config = _read_json(config_path)
        ctx = config.get("context")
        knob_name = f"{role.replace('-', '_')}_max_input_tokens"
        if isinstance(ctx, dict):
            knob = ctx.get(knob_name)
            if knob is not None:
                try:
                    return int(knob)
                except (TypeError, ValueError):
                    raise BookForgeError(f"context.{knob_name} must be an integer, got {knob!r}")
            if role == "designer" or role.startswith("advisor-"):
                knob = ctx.get("design_max_input_tokens")
                if knob is not None:
                    try:
                        return int(knob)
                    except (TypeError, ValueError):
                        raise BookForgeError(f"context.design_max_input_tokens must be an integer, got {knob!r}")
        audit_cfg = config.get("audit")
        if isinstance(audit_cfg, dict) and role == "canon-auditor":
            knob = audit_cfg.get("input_budget")
            if knob is not None:
                try:
                    return int(knob)
                except (TypeError, ValueError):
                    raise BookForgeError(f"audit.input_budget must be an integer, got {knob!r}")
    return default_input


def _estimate_deepseek_tokens(value: bytes, *, include_overhead: bool = False) -> int:
    # Conservative byte-based estimator pinned for the DeepSeek V4 Flash application
    # envelope. Provider telemetry calibrates the separately visible OpenCode overhead.
    estimate = (len(value) + 2) // 3
    estimate = (estimate * 115 + 99) // 100
    return estimate + (768 if include_overhead else 0)


def _block_content(root: Path, block_id: str, index: dict[str, object]) -> str:
    block = index["blocks"][block_id]
    text_value = (root / block["path"]).read_text(encoding="utf-8")
    local_name = block_id.split("#", 1)[1]
    markers = list(BLOCK_MARKER.finditer(text_value))
    for position, marker in enumerate(markers):
        if marker.group(1) == local_name:
            end = markers[position + 1].start() if position + 1 < len(markers) else len(text_value)
            content = text_value[marker.end():end].strip()
            # A canon file's name is its `# ...` heading, outside every block. An
            # imported block that does not carry the name would reach the writer
            # without the entity it is about, so the envelope prefixes it. The
            # stored canon and the block hash are untouched.
            heading = re.search(r"^#\s+(.+?)\s*$", text_value, re.MULTILINE)
            if heading:
                name = heading.group(1).strip()
                if not content.startswith(name) and not content.startswith(f"# {name}"):
                    content = f"# {name}\n{content}"
            return content
    raise BookForgeError(f"Indexed block cannot be materialized: {block_id}")


def _close_imports(index: dict[str, object], requested: list[str]) -> list[str]:
    closed: set[str] = set()
    frontier = list(requested)
    while frontier:
        block_id = frontier.pop()
        if block_id in closed:
            continue
        if block_id not in index["blocks"]:
            raise BookForgeError(f"Unknown context import: {block_id}")
        closed.add(block_id)
        frontier.extend(index["blocks"][block_id].get("imports", []))
    return sorted(closed)


def build_envelope(
    project: Path | str,
    *,
    role: str,
    task_capsule: dict[str, object],
    imports: list[str],
    state: dict[str, object],
    tools: list[dict[str, object]],
    max_output_tokens: int,
    input_budget: int | None = None,
    prompt_role: str | None = None,
) -> dict[str, object]:
    root = _project_root(project)
    if role not in ROLE_BUDGETS:
        raise BookForgeError(f"Role has no envelope budget: {role}")
    config = _project_config(root)
    try:
        pinned_model, pinned_variant = _role_pin(config, role)
    except BookForgeError:
        # An advisory role the project never declared has no pin to resolve. The
        # envelope still gets built and the call still runs; what it records is the
        # engine default, which is what it recorded for every role before pins were
        # per-role. A role that must account for itself is checked at the receipt.
        pinned_model, pinned_variant = MODEL, DEFAULT_EFFORT
    # A writer candidate is the writer with another pin: it reads the same prompt,
    # is held to the same register, and is measured against the same budget. Asking
    # it under its own name would give it a smaller envelope than the role it is
    # standing in for, and the comparison would be of two envelopes.
    base_role = CANDIDATE_MODELS[role][1] if role in CANDIDATE_MODELS else role
    if prompt_role is None and role in CANDIDATE_MODELS:
        prompt_role = base_role
    default_input, output_budget = ROLE_BUDGETS[base_role]
    budget = default_input if input_budget is None else input_budget
    if input_budget is None:
        budget = _envelope_input_budget(root, base_role)
    if max_output_tokens <= 0 or max_output_tokens > output_budget:
        raise BookForgeError(f"Output allowance {max_output_tokens} exceeds {role} budget {output_budget}")
    # The style review keeps each reviewer's model pin but not its chorus lens: the
    # instruction is what decides whether a pass asks for less or for more.
    prompt_path = Path(__file__).resolve().parents[1] / "assets" / "prompts" / f"{prompt_role or role}.md"
    if not prompt_path.is_file() and role.startswith("advisor-"):
        # An advisor's lens is pinned by filename, so a chorus model without its own
        # prompt would drop out of every run as a non-blocking failure. Let it advise
        # with the generic lens instead; every other role still fails hard.
        prompt_path = prompt_path.parent / "chorus-advisor.md"
    if not prompt_path.is_file():
        raise BookForgeError(f"Missing pinned role prompt: {prompt_path.name}")
    role_prompt = prompt_path.read_text(encoding="utf-8").strip()
    # The register is the project's, not the role's: a writer, a reviser and the
    # style pass must all judge sentences by the same standard, or the pass that
    # is meant to hold the register is the one that erodes it.
    if (prompt_role or role) in STYLE_PROMPT_ROLES:
        style_block = _style_block(_read_json(root / "book-forge.yaml"))
        if style_block:
            role_prompt = f"{role_prompt}\n\n{style_block}"
    clean_task = dict(task_capsule)
    if role in {"cold-reader", "technical-editor", "canon-auditor", "judge"}:
        clean_task.pop("author_history", None)
    index = rebuild_indexes(root)
    context = []
    if role != "cold-reader":
        for block_id in _close_imports(index, imports):
            context.append({"id": block_id, "hash": index["blocks"][block_id]["hash"], "content": _block_content(root, block_id, index)})
    payload = {
        "schema": 1,
        "model": pinned_model,
        "variant": pinned_variant,
        "role": role,
        "role_prompt": role_prompt,
        "task": clean_task,
        "context": context,
        "state": state,
        "tools": tools,
        "max_output_tokens": max_output_tokens,
    }
    envelope_bytes = (json.dumps(payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True) + "\n").encode()
    estimate = _estimate_deepseek_tokens(envelope_bytes, include_overhead=True)
    sections: list[tuple[str, object]] = [
        ("role_prompt", role_prompt),
        ("task", clean_task),
        ("state", state),
        ("tools", tools),
    ]
    sections.extend((f"context:{row['id']}", row) for row in context)
    contributors = sorted(
        [
            {
                "name": name,
                "estimated_tokens": _estimate_deepseek_tokens(
                    json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode()
                ),
            }
            for name, value in sections
        ],
        key=lambda row: (-int(row["estimated_tokens"]), str(row["name"])),
    )
    hard_ceiling = budget if (input_budget is not None or _enforce_budgets(root)) else _model_input_window(base_role, max_output_tokens, pinned_model)
    if estimate > hard_ceiling:
        raise ContextOverflowError(estimate, hard_ceiling, contributors)
    if estimate > budget:
        # Above the advisory ceiling but inside what the model accepts. Say so and
        # keep going: a number chosen before the book was written must not end it.
        print(
            f"[{role}] note, not an error: envelope {estimate} tokens is over the advisory "
            f"budget {budget}; the model accepts {hard_ceiling} and the call proceeds. "
            f"Largest contributor {contributors[0]['name']}. Do not raise the budget in "
            "book-forge.yaml — it is advisory by design",
            file=sys.stderr,
        )
    return {
        "payload": payload,
        "bytes": envelope_bytes,
        "hash": _sha256_bytes(envelope_bytes),
        "estimated_input_tokens": estimate,
        "max_output_tokens": max_output_tokens,
        "estimated_total_tokens": estimate + max_output_tokens,
        "input_budget": budget,
        "output_budget": output_budget,
        "estimator": "deepseek-v4-flash-conservative-v1",
        "opencode_overhead_allowance_tokens": 768,
        "contributors": contributors,
    }


def schedule_universe_design(
    project: Path | str, *, guided_answers: dict[str, object] | None = None
) -> list[dict[str, object]]:
    root = _project_root(project)
    brief_path = root / "universe" / "design-brief.json"
    if not brief_path.exists():
        _write_json(
            brief_path,
            {
                "schema": 1,
                "mode": "guided" if guided_answers else "autonomous",
                "answers": guided_answers or {},
                "scope": ["kernel", "chronology", "places", "factions", "characters", "themes", "style"],
            },
        )
    plan = _load_plan(root)
    existing = {str(task["id"]): task for task in plan["tasks"]}
    if "DESIGN-UNI-0001" not in existing:
        add_task(root, "DESIGN-UNI-0001", "designer", priority=10, inputs=["universe/design-brief.json"])
    plan = _load_plan(root)
    existing = {str(task["id"]): task for task in plan["tasks"]}
    if "AUDIT-UNI-0001" not in existing:
        add_task(root, "AUDIT-UNI-0001", "canon-auditor", deps=["DESIGN-UNI-0001"], priority=20)
    plan = _load_plan(root)
    return [next(task for task in plan["tasks"] if task["id"] == task_id) for task_id in ("DESIGN-UNI-0001", "AUDIT-UNI-0001")]


def _validate_id_rows(rows: object, prefix: str, name: str) -> list[dict[str, object]]:
    if not isinstance(rows, list):
        raise BookForgeError(f"Universe proposal field {name} must be a list")
    seen: set[str] = set()
    result = []
    for row in rows:
        if not isinstance(row, dict) or not re.fullmatch(fr"{prefix}-\d{{4}}", str(row.get("id", ""))):
            raise BookForgeError(f"Invalid stable ID in {name}")
        if row["id"] in seen:
            raise BookForgeError(f"Duplicate stable ID in {name}: {row['id']}")
        seen.add(str(row["id"]))
        result.append(row)
    return result


def validate_universe_design(project: Path | str, proposal: dict[str, object]) -> list[dict[str, object]]:
    root = _project_root(project)
    findings: list[dict[str, object]] = []
    laws = _validate_id_rows(proposal.get("kernel"), "LAW", "kernel")
    eras = _validate_id_rows(proposal.get("eras"), "ERA", "eras")
    events = _validate_id_rows(proposal.get("events"), "EVT", "events")
    _validate_id_rows(proposal.get("places"), "PLC", "places")
    _validate_id_rows(proposal.get("factions"), "FAC", "factions")
    _validate_id_rows(proposal.get("characters"), "CHR", "characters")
    if not laws:
        findings.append({"code": "kernel.empty", "severity": "blocking"})
    era_ids = {str(row["id"]) for row in eras}
    for row in eras:
        # An era named but not dated leaves the writer to choose a century. A brief
        # saying "contemporary" produced a novel with a postmistress writing arrivals
        # into a book, because nothing downstream ever stated a year.
        if not str(row.get("when") or "").strip():
            findings.append({"code": "era.undated", "severity": "blocking", "era": row["id"]})
        material = row.get("material")
        if not isinstance(material, list) or len([x for x in material if str(x).strip()]) < 3:
            findings.append({"code": "era.material-thin", "severity": "warning", "era": row["id"]})
    event_slots: set[tuple[str, int]] = set()
    for event in events:
        era = str(event.get("era", ""))
        if era not in era_ids:
            findings.append({"code": "event.unknown-era", "severity": "blocking", "event": event["id"], "era": era})
        slot = (era, int(event.get("order", 0)))
        if slot in event_slots:
            findings.append({"code": "event.order-conflict", "severity": "blocking", "event": event["id"]})
        event_slots.add(slot)
    continuity_ids = {str(row["id"]) for row in _continuities(root)["continuities"]}
    material = proposal.get("continuity_material", {})
    if not isinstance(material, dict) or not set(material) <= continuity_ids:
        findings.append({"code": "continuity.unknown", "severity": "blocking"})
    for category in ("kernel", "places", "factions", "characters"):
        for row in proposal.get(category, []):
            if not _row_summary(row):
                findings.append({"code": "canon-row.content-missing", "severity": "blocking", "row": row.get("id"), "category": category})
    if not isinstance(proposal.get("style"), dict) or not proposal.get("themes"):
        findings.append({"code": "creative-contract.incomplete", "severity": "blocking"})
    # M4: anti-laziness tiered checks (only when proposal has tiered structure or for 80k validation)
    try:
        findings.extend(_validate_tiered_cast(proposal, target_words=80000))
        findings.extend(_validate_places(proposal))
        findings.extend(_validate_graph(proposal))
    except Exception as exc:
        findings.append({"code": "tier.validation-error", "severity": "blocking", "detail": str(exc)})
    return findings


def _row_summary(row: dict[str, object]) -> str:
    explicit = row.get("summary")
    if isinstance(explicit, str) and explicit.strip():
        return explicit
    parts = [row.get(key) for key in ("fact", "description", "invariant", "statement", "law")]
    return " ".join(part.strip() for part in parts if isinstance(part, str) and part.strip())


def _normalize_universe_proposal(proposal: dict[str, object]) -> dict[str, object]:
    for category in ("kernel", "eras", "events", "places", "factions", "characters"):
        value = proposal.get(category)
        if not isinstance(value, dict):
            continue
        rows = []
        for key, row in value.items():
            if isinstance(row, dict):
                merged = dict(row)
                merged["id"] = str(key)
                if "name" not in merged and isinstance(merged.get("label"), str):
                    merged["name"] = merged["label"]
                rows.append(merged)
            elif isinstance(row, str):
                rows.append({"id": str(key), "summary": row})
            else:
                rows.append({"id": str(key)})
        proposal[category] = rows
    return proposal


CANON_DETAIL_BLOCKS = ("voice", "appearance", "past", "sensory", "want", "need", "flaw", "wound", "arc", "secret")

# M1: chunking guard — 41KB truncation fix: each design chunk must stay <15KB
DESIGN_CHUNK_MAX_BYTES = 15 * 1024
DESIGN_CHUNKS_UNIVERSE = ("kernel", "eras", "events", "places", "factions", "characters")
# Per-chunk output budget (8192-12288)
DESIGN_CHUNK_MAX_TOKENS = 8192


def chunk_bytes(obj: object) -> int:
    """Byte length of JSON-serialized chunk (deterministic)."""
    import json
    return len(json.dumps(obj, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode())


def assert_chunk_size(chunk: object, *, label: str = "chunk") -> None:
    size = chunk_bytes(chunk)
    if size > DESIGN_CHUNK_MAX_BYTES:
        raise BookForgeError(f"{label} exceeds {DESIGN_CHUNK_MAX_BYTES} bytes: {size}")


def split_proposal_into_chunks(proposal: dict[str, object]) -> list[dict[str, object]]:
    """Split universe proposal into per-category chunks each <15KB."""
    chunks: list[dict[str, object]] = []
    for key in DESIGN_CHUNKS_UNIVERSE:
        if key not in proposal:
            continue
        # M4: split characters into 2 sub-chunks (L1+L2 and L3+L4) to stay <15KB
        if key == "characters":
            try:
                c1, c2 = _split_characters(proposal[key])
                for idx, sub in enumerate([c1, c2], 1):
                    if not sub:
                        continue
                    chunk = {key: sub, "_subchunk": idx}
                    # strip _subchunk before size check? keep for trace but not counted
                    check_chunk = {key: sub}
                    assert_chunk_size(check_chunk, label=f"{key}-part{idx}")
                    chunks.append(chunk)
                continue
            except Exception:
                pass
        chunk = {key: proposal[key]}
        assert_chunk_size(chunk, label=key)
        chunks.append(chunk)
    # themes/style/continuity_material go with last chunk or own
    tail = {k: proposal[k] for k in ("themes", "style", "continuity_material", "book_local", "unresolved_questions") if k in proposal}
    if tail:
        assert_chunk_size(tail, label="tail")
        chunks.append(tail)
    return chunks


def _is_length_finish(result: dict[str, object]) -> bool:
    return str(result.get("finish", "")).lower() == "length"


def _run_with_length_retry(root, task_id: str, role: str, envelope: dict[str, object], runner, *, max_retries: int = 2):
    """Run role with retry on finish_reason==length. On exhaustion mark failed_length."""
    last_result = None
    last_claim = None
    for attempt in range(max_retries + 1):
        claim, result = _run_design_role(root, task_id, role, envelope, runner)
        last_claim, last_result = claim, result
        if not _is_length_finish(result):
            return claim, result
        if attempt < max_retries:
            # length → retry: orphan prior attempt so next claim can proceed
            plan = _load_plan(root)
            att = _attempt(plan, str(claim["attempt"]))
            att["state"] = "failed_length"
            att["failure"] = f"finish_reason==length attempt {attempt+1}"
            # keep attempt as failed_length but free task for retry
            task = next(row for row in plan["tasks"] if row["id"] == task_id)
            task["state"] = "pending"
            task.pop("attempt", None)
            _save_plan(root, plan)
            render_plan(root)
            print(f"[{role}] length truncation on attempt {attempt+1}/{max_retries+1} -> retry", file=__import__("sys").stderr)
            continue
        # exhausted: mark failed_length not outcome_unknown
        plan = _load_plan(root)
        att = _attempt(plan, str(claim["attempt"]))
        att["state"] = "failed_length"
        att["failure"] = "finish_reason==length after retries"
        task = next(row for row in plan["tasks"] if row["id"] == task_id)
        task["state"] = "blocked"
        task.pop("attempt", None)
        _save_plan(root, plan)
        render_plan(root)
        control = _control(root)
        if control.get("active_run"):
            run_path = _run_path(root, str(control["active_run"]))
            run = _read_json(run_path)
            run["state"] = "blocked"
            _write_json(run_path, run)
        raise BookForgeError(f"Design {task_id} failed_length after {max_retries+1} attempts")
    return last_claim, last_result  # type: ignore[return-value]


# M1 per-chunk design calls: the helper invokes the designer once per category
# (each call well inside the per-response output budget), then merges.
# Chapters per book-design call. Small enough that a heavy reasoning burn still
# leaves room for the slice's own output.
BOOK_DESIGN_SLICE_SIZE = 4
# The width the engine starts from before it knows anything about this book, and
# not the width it uses all the way through. Four rather than eight because eight
# is what landfall measured as too wide: its four-chapter slices all answered,
# producing 3151, 3732, 3833, 4011 and 3588 tokens of output, while eight-chapter
# slices had to be halved. Every later slice is sized from what the finished ones
# actually cost — see `_design_slice_width`.
#
# What a slice may spend on output before it is narrowed. Landfall's answering
# slices came in between 2420 and 4011 tokens, so this is the top of the band that
# worked rather than a ceiling nobody has reached.
DESIGN_SLICE_OUTPUT_TARGET = 4000
# A slice holding a chapter where something is revealed is narrowed before it is
# called rather than after it fails. Measured on landfall: 17-24 split to 17-20,
# then to 17-18, because CH-0017 and CH-0018 carry the first two withheld layers
# and their contracts hold far heavier plants and reveals than a chapter of
# crossing does. Three empty calls to discover what the withheld rows already said.
DESIGN_REVEAL_SLICE_SIZE = 2
# Measured in production, not on a probe: ten chapters failed at 9508 tokens of
# input with reasoning 31999 and no output, and five answered at 7638 with 16816 of
# reasoning. The first request has to be the size that answers.
# Measured again on landfall, where five almost never answered: window-6-10 came
# back empty, then 6-8, then 6-7, and only 6-6 and 7-7 answered — in a minute each.
# It is not the payload. A five-chapter window is 48400 bytes against the design's
# 150000, and a one-chapter window is 41803. What fails is the judgment: reading a
# run of chapters for contradictions is a question this model spends its whole
# completion budget on, and above a width it emits nothing. Headroom is deliberately
# on the small side — a window too narrow costs one extra call, a window too wide
# costs three empty ones and then the narrow calls anyway.
BOOK_AUDIT_SLICE_SIZE = 2
# One-line outline rows are small, so a slice can hold more of them than a slice
# of full chapter contracts can.
BOOK_OUTLINE_SLICE_SIZE = 12
# How far on either side of its own range a slice sees. The repair has used this
# rule since it stopped sending the whole book to rewrite one chapter.
DESIGN_NEIGHBOURS = 4
AUDIT_NEIGHBOURS = 4
# A schedule pass reads this many chapters and carries forward what they left
# open, so a promise made in chapter three is still checked at chapter forty
# without any one call reading the whole book.
# Measured across two full runs of landfall: an eight-chapter fold never once
# answered on this book. 1-8, 5-8, 17-24, 17-20, 21-24 and 25-26 all came back
# empty in both runs and were halved anyway, so eight bought three empty calls and
# then the narrow calls it would have made regardless. Four is the width that
# answered.
SCHEDULE_WINDOW_SIZE = 4
MAX_OPEN_PROMISES = 60
# What a promise looks like when it names the chapter it falls due in.
CHAPTER_REFERENCE = re.compile(r"CH-\d+", re.IGNORECASE)
# What one chunk may add to the envelope on top of the capsule every chunk
# shares. Measured before the call: over this, the engine splits rather than
# spending a question that cannot be answered.
CHUNK_PAYLOAD_TOKEN_BOUND = 6000
# What a chunk does not read. The base capsule is built for the call that needs
# the most and every other call carries it: the withheld chunk was handed 85102
# bytes of worldbuilding to return four rows, and came back empty three times.
CHUNK_DOES_NOT_READ = {
    "withheld": ("worldbuilding",),
}
# What the engine takes away when a chunk it cannot halve comes back empty. These
# are context rather than instruction: dropping them asks the same question with
# less in front of it, which is what has worked every time this ceiling was hit.
LAST_RESORT_CUT = ("worldbuilding", "chorus_report")


def _call_cache_path(root: Path, task_id: str, envelope: dict[str, object]) -> Path:
    return root / ".book-forge" / "call-cache" / str(task_id) / f"{envelope['hash']}.json"


def _cached_call(root: Path, task_id: str, envelope: dict[str, object]) -> dict[str, object] | None:
    """An answer this project already paid for, or None.

    A book design is around thirty calls and an hour and a half, and it writes its
    artifacts once, at the end. Landfall's was killed at the twenty-seventh call
    and the other twenty-six were lost: their answers sat on disk as raw text that
    nothing read back. The key is the envelope's hash, so a changed brief, canon or
    spine misses the cache — it cannot serve a stale answer to a question that has
    moved.
    """
    path = _call_cache_path(root, task_id, envelope)
    if not path.is_file():
        return None
    try:
        entry = _read_json(path)
    except (OSError, ValueError):
        return None
    result = entry.get("result")
    if not isinstance(result, dict) or not str(result.get("text") or "").strip():
        return None
    # The run that paid for this already counted it; charging it again would make
    # a resumed design look like it cost twice what it did.
    return {**result, "cost": 0.0, "cached": True}


def _remember_call(
    root: Path,
    task_id: str,
    envelope: dict[str, object],
    result: dict[str, object],
    chunk: dict[str, object] | None = None,
) -> None:
    """Remember an answer that was accepted, and only that.

    A truncation or an empty body must stay a failure: remembering one would
    freeze it in place, and no retry could ever get past it.
    """
    if str(result.get("finish")) == "length" or not str(result.get("text") or "").strip():
        return
    path = _call_cache_path(root, task_id, envelope)
    path.parent.mkdir(parents=True, exist_ok=True)
    _write_json(path, {
        "schema": 1,
        "hash": str(envelope["hash"]),
        "role": str(envelope.get("role", "")),
        # Which pass this was, so a repair can forget the passes it moved rather
        # than every pass the audit ever made.
        "chunk": {key: chunk.get(key) for key in ("category", "first_order", "last_order")} if isinstance(chunk, dict) else None,
        "remembered_at": time.time(),
        "result": {key: value for key, value in result.items() if key != "cached"},
    })


def backfill_call_cache(project: Path | str, *, run: str | None = None) -> dict[str, object]:
    """Remember answers a run paid for before the cache existed.

    Landfall's design was killed after twenty-six accepted answers that nothing
    read back. They are still on disk beside the envelopes that produced them,
    and an envelope's hash is the sha256 of exactly the bytes that were written,
    so the entries the cache would have made can be made now. A hash that no
    longer matches simply never hits: the worst this can do is nothing.
    """
    root = _project_root(project)
    runs_dir = root / ".book-forge" / "runs"
    run_ids = [run] if run else sorted(path.name for path in runs_dir.glob("RUN-*") if path.is_dir())
    remembered: list[str] = []
    skipped: list[str] = []

    def accepted_answers(attempt_dir: Path) -> int:
        return sum(1 for path in attempt_dir.glob("raw-*.txt") if "-attempt" not in path.name and path.stat().st_size > 0)

    for run_id in run_ids:
        # Most complete attempt first. Two attempts of the same run can answer the
        # identical question differently — both valid — and every later chunk
        # carries the spine in its capsule, so keeping the wrong one strands that
        # attempt's whole chain. Landfall lost fourteen chapter-contract answers
        # that way, to an attempt chosen by directory order. The answer worth
        # keeping is the one the rest of its attempt was built on.
        attempts = sorted((runs_dir / run_id).glob("attempts/*"), key=lambda path: (-accepted_answers(path), path.name))
        for attempt_dir in attempts:
            intent_path = attempt_dir / "intent.json"
            if not intent_path.is_file():
                continue
            task_id = str(_read_json(intent_path).get("task") or "")
            if not task_id:
                continue
            for envelope_path in sorted(attempt_dir.glob("envelope-*.json")):
                slug = envelope_path.name[len("envelope-"):-len(".json")]
                raw_path = attempt_dir / f"raw-{slug}.txt"
                where = f"{run_id}/{attempt_dir.name}/{slug}"
                if not raw_path.is_file() or not raw_path.read_text(encoding="utf-8", errors="replace").strip():
                    skipped.append(f"{where}: no accepted answer")
                    continue
                envelope_bytes = envelope_path.read_bytes()
                try:
                    role = str(_read_json(envelope_path).get("role") or "designer")
                except (OSError, ValueError):
                    skipped.append(f"{where}: envelope is not readable")
                    continue
                envelope = {"hash": _sha256_bytes(envelope_bytes), "role": role}
                if _call_cache_path(root, task_id, envelope).is_file():
                    skipped.append(f"{where}: already remembered")
                    continue
                _remember_call(root, task_id, envelope, {
                    "text": raw_path.read_text(encoding="utf-8", errors="replace"),
                    "finish": "stop",
                    "cost": 0.0,
                    "session_id": f"backfilled-{run_id}-{attempt_dir.name}",
                    "provider": "openrouter",
                    "model": MODEL,
                    "variant": ROLE_SPECS.get(role, ("all", "high", 5))[1],
                    "tokens": {},
                })
                remembered.append(f"{where} ({accepted_answers(attempt_dir)} accepted) -> {task_id}")
    return {"remembered": remembered, "skipped": skipped, "runs": run_ids}


def _forget_task_calls(root: Path, task_id: str, *, touching: list[int] | None = None) -> int:
    """Forget what a task was told, because what it will be asked has changed.

    The audit's passes are remembered so that a hung call or a kill costs the call
    and not the run. That is only sound while the proposal stands still: a repair
    rewrites chapters, and the auditor is never shown a chapter's beats, so its
    question can come out byte-identical and a remembered verdict would be handed
    straight back — the repair loop would spin without making a call.

    `touching` names the chapter orders a repair rewrote, and then only the passes
    those orders can reach are forgotten: a window whose range, widened by the
    neighbourhood it reads, contains one of them, and every fold from the earliest
    of them onward, because a fold carries its promises forward. A window on
    chapters twenty-one and twenty-two asks a question a change at chapter eight
    cannot reach. Without `touching`, everything goes — forgetting the whole audit
    is still what an audit-wide change deserves.
    """
    directory = root / ".book-forge" / "call-cache" / str(task_id)
    if not directory.is_dir():
        return 0
    changed = sorted(int(order) for order in (touching or []))
    forgotten = 0
    for entry in directory.glob("*.json"):
        if changed and not _pass_is_reached_by(entry, changed):
            continue
        entry.unlink()
        forgotten += 1
    return forgotten


def _pass_is_reached_by(entry: Path, changed: list[int]) -> bool:
    """Whether a remembered pass would answer differently now."""
    try:
        chunk = _read_json(entry).get("chunk")
    except (OSError, ValueError):
        return True
    if not isinstance(chunk, dict) or chunk.get("first_order") is None or chunk.get("last_order") is None:
        # Recorded before this was tracked, so it cannot be judged and goes.
        return True
    first, last = int(chunk["first_order"]), int(chunk["last_order"])
    if str(chunk.get("category")) == "schedule":
        return last >= changed[0]
    return any(first - AUDIT_NEIGHBOURS <= order <= last + AUDIT_NEIGHBOURS for order in changed)


def _caching_runner(root: Path, task_id: str, runner):
    """A runner that answers from the cache, and remembers what parses.

    Used for the chorus, whose advisors are advisory and whose failures are
    tolerated: an answer that did not parse is returned but never remembered, so
    the next run asks that advisor again rather than inheriting its bad reply.
    """
    def call(role, envelope, attempt_dir):
        cached = _cached_call(root, task_id, envelope)
        if cached is not None:
            return cached
        result = runner(role, envelope, attempt_dir)
        try:
            json.loads(str(result.get("text") or ""), strict=False)
        except ValueError:
            return result
        _remember_call(root, task_id, envelope, result)
        return result

    return call

UNIVERSE_DESIGN_CHUNKS: list[dict[str, object]] = [
    {"category": "kernel"},
    {"category": "eras"},
    {"category": "events"},
    {"category": "places"},
    {"category": "factions"},
    {"category": "characters", "part": "L1+L2"},
    {"category": "characters", "part": "L3+L4"},
    {"category": "tail", "keys": ["themes", "style", "continuity_material", "book_local", "unresolved_questions"]},
]


def _brief_rows(rows: object, keys: tuple[str, ...]) -> list[dict[str, object]]:
    return [
        {key: row[key] for key in keys if key in row}
        for row in rows if isinstance(rows, list) and isinstance(row, dict) and row.get("id")
    ] if isinstance(rows, list) else []


def _chunk_prior(chunk: dict[str, object], merged: dict[str, object]) -> dict[str, object]:
    """What the calls before this one already decided, for the universe chunks that depend on it.

    Chunks used to be asked in isolation, so each answered a question about a world
    it had not been shown: the events call invented ERA-0006 (no such era), put all
    twenty events in ERA-0001 against LAW-0015, and the second half of the cast
    named Lupe, Ramiro and Toño again under new ids. Only what a chunk must agree
    with is passed: eras with their summaries for the events, the names already
    given for the rest of the cast, and the ids that exist for the tail.
    """
    category = str(chunk.get("category"))
    if category == "events":
        return {"eras": _brief_rows(merged.get("eras"), ("id", "name", "when", "summary"))}
    if category == "characters" and chunk.get("part") == "L3+L4":
        return {"characters_so_far": _brief_rows(merged.get("characters"), ("id", "name", "tier"))}
    if category == "tail":
        return {
            "ids": {
                key: [str(row["id"]) for row in merged.get(key, []) if isinstance(row, dict) and row.get("id")]
                for key in ("kernel", "eras", "events", "places", "factions", "characters")
                if isinstance(merged.get(key), list)
            }
        }
    return {}


def _chunk_slug(chunk: dict[str, object]) -> str:
    part = str(chunk.get("part", ""))
    return f"{chunk['category']}{'-' + part.lower() if part else ''}"


def _dedupe_rows(rows: list[object]) -> list[object]:
    """Stable-id dedupe, last occurrence wins; non-id rows pass through in order."""
    out: list[object] = []
    index: dict[str, int] = {}
    for row in rows:
        if isinstance(row, dict) and row.get("id"):
            key = str(row["id"])
            if key in index:
                out[index[key]] = row
            else:
                index[key] = len(out)
                out.append(row)
        else:
            out.append(row)
    return out


def _merge_design_chunks(merged: dict[str, object], parsed: dict[str, object]) -> dict[str, object]:
    """Merge one parsed chunk into the proposal. List keys concatenate with
    stable-id dedupe (last wins); dict keys shallow-update; scalars last wins.
    A "tail" object ({themes, style, continuity_material, ...}) is unwrapped
    to the top level."""
    for key, value in parsed.items():
        if key == "tail" and isinstance(value, dict):
            for inner_key, inner_value in value.items():
                merged = _merge_design_chunks(merged, {inner_key: inner_value})
            continue
        if isinstance(value, list):
            if isinstance(merged.get(key), list):
                merged[key] = _dedupe_rows(merged[key] + value)
            else:
                merged[key] = value
        elif isinstance(value, dict):
            if isinstance(merged.get(key), dict):
                merged[key] = {**merged[key], **value}
            else:
                merged[key] = value
        else:
            merged[key] = value
    return merged


def _block_task_failed_length(root: Path, task_id: str, claim: dict[str, object]) -> None:
    plan = _load_plan(root)
    att = _attempt(plan, str(claim["attempt"]))
    att["state"] = "failed_length"
    att["failure"] = "finish_reason==length after retries"
    task = next(row for row in plan["tasks"] if row["id"] == task_id)
    task["state"] = "blocked"
    task.pop("attempt", None)
    _save_plan(root, plan)
    render_plan(root)
    control = _control(root)
    if control.get("active_run"):
        run_path = _run_path(root, str(control["active_run"]))
        run = _read_json(run_path)
        run["state"] = "blocked"
        _write_json(run_path, run)


def _run_design_chunked(
    root: Path,
    task_id: str,
    base_capsule: dict[str, object],
    imports: list[str],
    runner,
    *,
    chunks: list[dict[str, object]] | None = None,
    max_output_tokens: int = 12288,
) -> tuple[dict[str, object], dict[str, object], list[dict[str, object]], list[dict[str, object]]]:
    """Run the designer once per category chunk (M1), then merge the responses.

    One DAG claim covers the whole chunked run; per-chunk length truncation is
    retried locally up to 2 times, and exhaustion blocks the task as
    failed_length (never outcome_unknown). Returns (claim, merged_proposal,
    results, chunk_telemetry) where chunk_telemetry holds one per-call record
    {estimated_input_tokens, tokens} for budget validation.
    """
    chunk_specs = chunks if chunks is not None else UNIVERSE_DESIGN_CHUNKS
    request_hash = _sha256_bytes(
        _json_bytes({"task": task_id, "chunks": [_chunk_slug(c) for c in chunk_specs]})
    )
    claim = claim_task(root, task_id, request_hash=request_hash)
    attempt_dir = Path(claim["capsule"]).parent
    merged: dict[str, object] = {}
    results: list[dict[str, object]] = []
    chunk_telemetry: list[dict[str, object]] = []
    for chunk in chunk_specs:
        parsed, telemetry, chunk_results = _run_design_chunk(
            root, task_id, claim, attempt_dir, base_capsule, chunk, imports, runner, max_output_tokens, merged=merged
        )
        results.extend(chunk_results)
        chunk_telemetry.append(telemetry)
        merged = _merge_design_chunks(merged, parsed)
    return claim, merged, results, chunk_telemetry


def _run_design_chunk(
    root: Path,
    task_id: str,
    claim: dict[str, object],
    attempt_dir: Path,
    base_capsule: dict[str, object],
    chunk: dict[str, object],
    imports: list[str],
    runner,
    max_output_tokens: int,
    merged: dict[str, object] | None = None,
) -> tuple[dict[str, object], dict[str, object], list[dict[str, object]]]:
    """Run the designer for one chunk under an already-claimed task.

    Length truncation is retried locally up to three times. A chunk carrying a
    range of chapters is then handed back to the caller to be halved. A chunk
    carrying none — the spine, the withheld list, a repair — has no halving to
    fall back on, and used to block the whole design: landfall's withheld chunk
    came back empty three times and the driver restarted from the spine, paying
    nine chorus calls to arrive at the same wall. So it is asked once more with
    the bulk of its capsule removed before the task is blocked.
    """
    slug = _chunk_slug(chunk)
    unread = CHUNK_DOES_NOT_READ.get(str(chunk.get("category")), ())
    capsule = {key: value for key, value in base_capsule.items() if key not in unread}
    capsule["chunk"] = chunk
    prior = _chunk_prior(chunk, merged or {})
    if prior:
        capsule["prior"] = prior
    # What this chunk adds on top of the capsule every chunk shares. A truncation
    # discovered by the provider costs three calls and a blocked task; the same
    # answer measured here costs nothing, so a chunk that is plainly too big is
    # split before it is asked.
    payload_tokens = max(0, len(_json_bytes(capsule)) - len(_json_bytes(dict(base_capsule)))) // 4
    if payload_tokens > CHUNK_PAYLOAD_TOKEN_BOUND and _halve_chunk(chunk):
        print(
            f"[designer] {slug} carries {payload_tokens} tokens of its own, over the {CHUNK_PAYLOAD_TOKEN_BOUND} bound; splitting before the call",
            file=sys.stderr,
        )
        raise DesignChunkTruncated(chunk, [])

    results: list[dict[str, object]] = []

    def ask(value: dict[str, object], suffix: str = "") -> tuple[dict[str, object] | None, dict[str, object]]:
        envelope = build_envelope(
            root,
            role="designer",
            task_capsule=value,
            imports=imports,
            state={},
            tools=[],
            max_output_tokens=max_output_tokens,
        )
        _write_bytes_atomic(attempt_dir / f"envelope-{slug}{suffix}.json", envelope["bytes"])
        remembered = _cached_call(root, task_id, envelope)
        if remembered is not None:
            print(f"[designer] {slug}{suffix} answered from a call this project already paid for", file=sys.stderr)
            results.append(remembered)
            return remembered, envelope
        answer = None
        for attempt in range(3):
            try:
                answer = runner("designer", envelope, attempt_dir)
            except ProviderProducedNothing as timeout:
                # Nothing accepted, nothing paid for. A call that goes quiet is the
                # same event as an answer that came back empty, and the caller below
                # already splits, then asks for less, on exactly that.
                print(f"[designer] {slug}{suffix}: {timeout}", file=sys.stderr)
                return None, envelope
            results.append(answer)
            mark_provider_accepted(root, str(claim["attempt"]), str(answer["session_id"]))
            if answer["finish"] != "length":
                break
            _write_bytes_atomic(attempt_dir / f"raw-{slug}{suffix}-attempt{attempt + 1}.txt", str(answer.get("text", "")).encode())
        return answer, envelope

    result, envelope = ask(capsule)
    if result is None or _is_length_finish(result):
        if "first_order" in chunk and "last_order" in chunk:
            raise DesignChunkTruncated(chunk, results)
        dropped = [key for key in LAST_RESORT_CUT if key in capsule]
        if dropped:
            print(
                f"[designer] {slug} came back empty and cannot be halved; asking once more without {', '.join(dropped)}",
                file=sys.stderr,
            )
            result, envelope = ask({key: value for key, value in capsule.items() if key not in dropped}, suffix="-reduced")
    if result is None or _is_length_finish(result):
        _block_task_failed_length(root, task_id, claim)
        raise BookForgeError(f"Design {task_id} failed_length on chunk {slug}")
    _write_bytes_atomic(attempt_dir / f"raw-{slug}.txt", str(result.get("text", "")).encode())
    telemetry = {
        "chunk": slug,
        "estimated_input_tokens": envelope["estimated_input_tokens"],
        "tokens": result.get("tokens") or {},
    }
    try:
        # The engine decides the split now, so the only meaningful ceiling on one
        # answer is what a single call can physically produce.
        parsed = _parse_chunked_contract(str(result.get("text", "")), max_bytes=max_output_tokens * 4)
    except BookForgeError as exc:
        _set_attempt_failure(root, str(claim["attempt"]), block=True, reason=str(exc))
        raise
    _remember_call(root, task_id, envelope, result)
    return parsed, telemetry, results


class DesignChunkTruncated(BookForgeError):
    """A chapter slice did not fit in one answer; the caller may ask for less."""

    def __init__(self, chunk: dict[str, object], results: list[dict[str, object]]):
        super().__init__(f"Design chunk {_chunk_slug(chunk)} truncated")
        self.chunk = chunk
        self.results = results


def _ranged_chunks(
    category: str, first: int, last: int, width: int, reveal_orders: frozenset[int] = frozenset()
) -> list[dict[str, object]]:
    """Chunks of `width` over a range, narrowed where something is revealed.

    A slice that holds a reveal chapter is built narrow rather than discovered to
    be too wide: the withheld rows name the chapter each layer surfaces in, and the
    engine has them before it calls.
    """
    width = max(1, int(width))
    chunks: list[dict[str, object]] = []
    start = int(first)
    while start <= int(last):
        end = min(start + width - 1, int(last))
        if reveal_orders and any(order in reveal_orders for order in range(start, end + 1)):
            end = min(start + max(1, DESIGN_REVEAL_SLICE_SIZE) - 1, int(last))
        chunks.append({"category": category, "part": f"{start}-{end}", "first_order": start, "last_order": end})
        start = end + 1
    return chunks


def _design_slice_width(measured: list[tuple[int, int]]) -> int | None:
    """How wide the next slice may be, from what the finished ones actually cost.

    Sized by the heaviest chapter seen and not by the average, because the chapter
    that overruns a slice is the one that had most to say, and an average lets it
    hide behind the light chapters beside it. Landfall's per-chapter output ran
    788 tokens at chapters 1-4 and 1558 at 23-24 — a factor of two inside one book,
    which is why no single typed number is right for the next one.
    """
    heaviest = 0.0
    for span, output in measured:
        if span > 0 and output > 0:
            heaviest = max(heaviest, output / span)
    if heaviest <= 0:
        return None
    return max(1, min(BOOK_DESIGN_SLICE_SIZE, int(DESIGN_SLICE_OUTPUT_TARGET // heaviest)))


def _reveal_orders(spine: dict[str, object], outline: list[object]) -> frozenset[int]:
    """The chapter orders the withheld rows say something is revealed in."""
    by_id: dict[str, int] = {}
    for row in outline:
        if isinstance(row, dict) and row.get("id") and row.get("order"):
            by_id[str(row["id"]).upper()] = int(row["order"])
    orders: set[int] = set()
    for row in spine.get("withheld", []) if isinstance(spine.get("withheld"), list) else []:
        if not isinstance(row, dict):
            continue
        for match in CHAPTER_REFERENCE.findall(str(row.get("revealed_in") or "")):
            order = by_id.get(str(match).upper())
            if order:
                orders.add(order)
    return frozenset(orders)


def _book_design_chunks(
    chapter_count: int, *, width: int = BOOK_DESIGN_SLICE_SIZE, reveal_orders: frozenset[int] = frozenset()
) -> list[dict[str, object]]:
    """One chunk per slice of full chapter contracts, in order."""
    return _ranged_chunks("chapters", 1, chapter_count, width, reveal_orders)


def _book_outline_chunks(chapter_count: int) -> list[dict[str, object]]:
    """One chunk per slice of the book's one-line outline."""
    chunks: list[dict[str, object]] = []
    for start in range(1, chapter_count + 1, BOOK_OUTLINE_SLICE_SIZE):
        end = min(start + BOOK_OUTLINE_SLICE_SIZE - 1, chapter_count)
        chunks.append({"category": "outline", "part": f"{start}-{end}", "first_order": start, "last_order": end})
    return chunks


def _order_window(rows: list[object], first: int, last: int, neighbours: int) -> list[dict[str, object]]:
    """The rows around a slice's own range, and no more of the book than that."""
    low, high = first - neighbours, last + neighbours
    return [row for row in rows if isinstance(row, dict) and low <= int(row.get("order") or 0) <= high]


def _chapter_count_of(spine: dict[str, object]) -> int:
    try:
        return int(str(spine.get("chapter_count")).strip())
    except (TypeError, ValueError):
        return 0


def _outline_rows(parsed: object) -> list[dict[str, object]]:
    """The outline rows out of whatever shape the answer arrived in."""
    value = parsed
    if isinstance(value, dict):
        for key in ("chapter_outline", "outline", "chapters", "rows"):
            if isinstance(value.get(key), list):
                value = value[key]
                break
    return [row for row in value if isinstance(row, dict)] if isinstance(value, list) else []


# Where a book does its telling is the author's decision. The engine keeps one
# rule — never the first chapter, because a truth told there was withheld from
# nobody — and offers the default an author who says nothing most likely means.
DEFAULT_REVEAL_WINDOW = (2 / 3, 1.0)
REVEAL_CANDIDATE_CAP = 12


def _reveal_window(brief: object) -> tuple[float, float]:
    value = brief.get("reveal_window") if isinstance(brief, dict) else None
    if isinstance(value, dict):
        value = [value.get("from"), value.get("to")]
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        return DEFAULT_REVEAL_WINDOW
    try:
        first, last = float(value[0]), float(value[1])
    except (TypeError, ValueError):
        return DEFAULT_REVEAL_WINDOW
    first, last = max(0.0, min(1.0, first)), max(0.0, min(1.0, last))
    return (first, last) if first <= last else (last, first)


def _reveal_candidates(outline: list[dict[str, object]], chapter_count: int, brief: object = None) -> list[dict[str, object]]:
    """The chapters a withholding book may do its telling in.

    Bounded on purpose. The withheld chunk needs somewhere the author considers
    plausible, not the book: handing it the whole outline would make the one call
    whose answer is short depend on the book's length again.
    """
    first_fraction, last_fraction = _reveal_window(brief)
    first = max(2, int(chapter_count * first_fraction) or 2)
    last = max(first, min(chapter_count, int(round(chapter_count * last_fraction)) or chapter_count))
    inside = [row for row in outline if first <= int(row.get("order") or 0) <= last]
    return inside[:REVEAL_CANDIDATE_CAP]


def _run_ranged_chunks(
    chunks: list[dict[str, object]],
    *,
    run,
    capsule_for,
    collect,
    results: list[dict[str, object]],
    telemetry: list[dict[str, object]],
    on_unhalvable,
    resize=None,
) -> None:
    """Run a list of ranged chunks, asking for less from any that does not fit.

    The outline and the chapter contracts go through the same loop: both are a
    range of chapters, both come back truncated sometimes, and in both cases the
    answer is to ask for half rather than for the same thing again.
    """
    pending = list(chunks)
    while pending:
        chunk = pending.pop(0)
        try:
            parsed, chunk_telemetry, chunk_results = run(capsule_for(chunk), chunk)
        except DesignChunkTruncated as exc:
            halves = _halve_chunk(chunk)
            if not halves:
                on_unhalvable(chunk)
            print(
                f"[designer] {_chunk_slug(chunk)} truncated; splitting into "
                f"{', '.join(_chunk_slug(half) for half in halves)}",
                file=sys.stderr,
            )
            results.extend(exc.results)
            pending = halves + pending
            continue
        results.extend(chunk_results)
        telemetry.append(chunk_telemetry)
        collect(parsed, chunk)
        if resize is not None and pending:
            # What the slice just finished cost is the only measurement of this
            # book there is, and it arrives before the slices that would fail.
            pending = resize(pending, chunk, chunk_telemetry)


def _run_book_design_chunked(
    root: Path,
    task_id: str,
    base_capsule: dict[str, object],
    imports: list[str],
    runner,
    *,
    max_output_tokens: int = 12288,
) -> tuple[dict[str, object], dict[str, object], list[dict[str, object]], list[dict[str, object]]]:
    """Design a book in slices whose size does not follow the book's length.

    A whole 40-chapter proposal does not fit in one call. Measured on three
    consecutive attempts, reasoning consumed 27045, 29441 and 31998 tokens of a
    ceiling near 32000, leaving 4955, 2559 and finally zero tokens of output. So
    the engine decides the split rather than asking the model to split its own
    answer, which cannot help: several JSON objects share one output budget.

    The first split was spine-then-chapters, and it left the spine carrying one
    outline row per chapter — an answer whose size is the book's size. That is
    what failed on landfall: 15822 bytes cut off mid-sentence, then twice
    `input 42241, reasoning 31999, output 0`, and the spine is the one chunk
    `_halve_chunk` cannot rescue because it carries no range to halve. So the
    spine now returns only what is constant — premise, entry state, arc, exit
    boundary and how many chapters there are — the outline is sliced like
    everything else, and what a book withholds is a third chunk asked once the
    outline exists, so its `revealed_in` names a chapter that is real.

    Every slice reads a window: the outline rows and the digest of the chapters
    within `DESIGN_NEIGHBOURS` of its own range, never the whole book. What one
    slice cannot see, the audit's fold over the finished book does.
    """
    request_hash = _sha256_bytes(_json_bytes({"task": task_id, "chunks": ["spine", "outline", "withheld", "chapters"]}))
    claim = claim_task(root, task_id, request_hash=request_hash)
    attempt_dir = Path(claim["capsule"]).parent
    results: list[dict[str, object]] = []
    chunk_telemetry: list[dict[str, object]] = []

    def run(capsule, chunk):
        return _run_design_chunk(root, task_id, claim, attempt_dir, capsule, chunk, imports, runner, max_output_tokens)

    def unhalvable(chunk):
        _block_task_failed_length(root, task_id, claim)
        raise BookForgeError(f"Design {task_id} failed_length on chunk {_chunk_slug(chunk)}")

    spine, telemetry, spine_results = run(base_capsule, {"category": "spine"})
    spine = _unwrap_chunk(spine, "spine")
    results.extend(spine_results)
    chunk_telemetry.append(telemetry)

    # A spine that answered with the outline anyway is taken at its word: the rows
    # are paid for and correct, and asking for them again would cost calls to
    # arrive at what is already in hand.
    outline = _outline_rows(spine.get("chapter_outline"))
    chapter_count = _chapter_count_of(spine) or len(outline)
    if not chapter_count:
        _set_attempt_failure(root, str(claim["attempt"]), block=True, reason="spine returned neither a chapter count nor an outline")
        raise BookForgeError("Book design spine returned no chapter count")
    spine_core = {key: value for key, value in spine.items() if key not in {"chapter_outline", "chapter_count"}}

    if not outline:
        collected: list[dict[str, object]] = []
        _run_ranged_chunks(
            _book_outline_chunks(chapter_count),
            run=run,
            capsule_for=lambda chunk: {
                **base_capsule,
                "spine": spine_core,
                "chapter_count": chapter_count,
                "outline_so_far": _order_window(collected, int(chunk["first_order"]), int(chunk["last_order"]), DESIGN_NEIGHBOURS),
            },
            collect=lambda parsed, chunk: collected.extend(_outline_rows(parsed)),
            results=results,
            telemetry=chunk_telemetry,
            on_unhalvable=unhalvable,
        )
        by_order: dict[int, dict[str, object]] = {}
        for row in collected:
            by_order[int(row.get("order") or 0)] = row
        outline = [by_order[order] for order in sorted(by_order) if order]

    missing = [order for order in range(1, chapter_count + 1) if order not in {int(row.get("order") or 0) for row in outline}]
    if missing:
        reason = f"outline is missing chapters {missing[:10]} of {chapter_count}"
        _set_attempt_failure(root, str(claim["attempt"]), block=True, reason=reason)
        raise BookForgeError(f"Book design {reason}")

    brief = base_capsule.get("brief") if isinstance(base_capsule.get("brief"), dict) else {}
    if str(brief.get("reader_knowledge") or "").strip():
        parsed, telemetry, withheld_results = run(
            {
                **base_capsule,
                "spine": spine_core,
                "chapter_count": chapter_count,
                "reveal_candidates": _reveal_candidates(outline, chapter_count, brief),
            },
            {"category": "withheld"},
        )
        results.extend(withheld_results)
        chunk_telemetry.append(telemetry)
        rows = parsed.get("withheld") if isinstance(parsed, dict) else parsed
        spine_core["withheld"] = [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []

    merged: dict[str, object] = dict(spine_core)
    # A snapshot, not the accumulator: `_merge_design_chunks` mutates `merged` in
    # place, so sharing it would append each slice's chapters to the spine the next
    # slice receives — and a designer handed thirty-two chapters inside the field
    # meant to hold the book's spine stops writing and tries to re-read its envelope.
    spine_snapshot = json.loads(json.dumps(merged))
    # The withheld rows name the chapter each layer surfaces in, so the slices that
    # carry a reveal are built narrow instead of being discovered to be too wide.
    reveal_orders = _reveal_orders(spine_core, outline)
    if reveal_orders:
        print(
            f"[designer] narrowing the slices holding chapters "
            f"{', '.join(str(order) for order in sorted(reveal_orders))}: the withheld rows reveal there",
            file=sys.stderr,
        )
    measured: list[tuple[int, int]] = []

    def resize(pending, chunk, row):
        if str(chunk.get("category")) != "chapters" or not pending:
            return pending
        span = int(chunk["last_order"]) - int(chunk["first_order"]) + 1
        output = int(((row.get("tokens") or {}) or {}).get("output") or 0)
        if span > 0 and output > 0:
            measured.append((span, output))
        width = _design_slice_width(measured)
        if width is None:
            return pending
        rebuilt = _ranged_chunks(
            "chapters", int(pending[0]["first_order"]), int(pending[-1]["last_order"]), width, reveal_orders
        )
        if [(_chunk_slug(one)) for one in rebuilt] != [(_chunk_slug(one)) for one in pending]:
            print(
                f"[designer] {span} chapter(s) cost {output} output token(s); "
                f"the rest of the book goes {width} at a time",
                file=sys.stderr,
            )
        return rebuilt

    _run_ranged_chunks(
        _book_design_chunks(chapter_count, reveal_orders=reveal_orders),
        run=run,
        capsule_for=lambda chunk: {
            **base_capsule,
            "spine": spine_snapshot,
            "chapter_outline": _order_window(outline, int(chunk["first_order"]), int(chunk["last_order"]), DESIGN_NEIGHBOURS),
            "written_so_far": _design_digest(
                _order_window(merged.get("chapters", []), int(chunk["first_order"]), int(chunk["last_order"]), DESIGN_NEIGHBOURS)
            ),
        },
        collect=lambda parsed, chunk: _merge_design_chunks(merged, _unwrap_chunk(parsed, "chapters")),
        results=results,
        telemetry=chunk_telemetry,
        on_unhalvable=unhalvable,
        resize=resize,
    )
    return claim, merged, results, chunk_telemetry


def _halve_chunk(chunk: dict[str, object]) -> list[dict[str, object]]:
    """Split a chunk that covers a range of chapters in two.

    A chunk with no range — the design's spine — cannot be halved, and neither can
    a range of one. The audit reuses this: its passes carry the same two fields, so
    a pass that comes back empty is asked for half as much rather than for the same
    thing again.
    """
    if "first_order" not in chunk or "last_order" not in chunk:
        return []
    first, last = int(chunk["first_order"]), int(chunk["last_order"])
    if last <= first:
        return []
    middle = first + (last - first) // 2
    category = chunk.get("category", "chapters")
    return [
        {"category": category, "part": f"{first}-{middle}", "first_order": first, "last_order": middle},
        {"category": category, "part": f"{middle + 1}-{last}", "first_order": middle + 1, "last_order": last},
    ]


def _unwrap_chunk(value: object, name: str) -> object:
    """Take the answer however the model chose to label it.

    Asked for the book's spine, a designer replied `{"spine": {...}}` — the whole
    thing, correct, wrapped in the name of what it was asked for. The driver read the
    top level, found no outline and blocked the task, twice, discarding forty rows
    that had been paid for. `_merge_design_chunks` already unwraps this shape for the
    universe design's `tail`; there is no reason for the spine to be treated worse.
    """
    if isinstance(value, dict) and len(value) == 1 and name in value and isinstance(value[name], dict):
        return value[name]
    return value


def _design_digest(chapters: list[object]) -> list[dict[str, object]]:
    """What the slices before this one committed the book to.

    A slice used to see the spine and a one-line summary per chapter and nothing
    else, so a detail invented inside one slice's beats was invisible to the next:
    a grave held a man in one slice and a young woman in another. The digest carries
    identity and the promises — plants and reveals — and never the beats, so it stays
    small as the book grows.
    """
    digest = []
    for chapter in chapters:
        if not isinstance(chapter, dict):
            continue
        digest.append(
            {
                "id": chapter.get("id"),
                "order": chapter.get("order"),
                "title": chapter.get("title"),
                "pov": chapter.get("pov"),
                "plants": chapter.get("plants", []),
                "reveals": chapter.get("reveals", []),
            }
        )
    return digest


def _synthetic_chunk_result(results: list[dict[str, object]], merged: dict[str, object], *, role: str = "designer") -> dict[str, object]:
    """Aggregate per-chunk results into one result record for completion telemetry.

    The model and variant are the ones the chunks were answered at: completion
    verifies the receipt against the role's pin, and a record reporting anything
    else is rejected by the check that exists to catch a model swap. It used to
    report the engine default whatever the pin, so Ground Truth's canon auditor on
    GLM 5.3 Flash answered all 23 passes of a book and was refused (M66). With no
    answer to read them from, the role's default stands, as before."""
    answered = [row for row in results if row.get("model")]
    model = str(answered[-1]["model"]) if answered else MODEL_ID
    variant = str(answered[-1].get("variant") or ROLE_SPECS[role][1]) if answered else ROLE_SPECS[role][1]
    tokens = {"input": 0, "output": 0}
    cost = 0.0
    latency = 0
    session_id = None
    for row in results:
        row_tokens = row.get("tokens") or {}
        for key in ("input", "output"):
            if isinstance(row_tokens.get(key), (int, float)):
                tokens[key] = int(tokens[key]) + int(row_tokens[key])
        cost += float(row.get("cost") or 0)
        latency += int(row.get("latency_ms") or 0)
        session_id = row.get("session_id") or session_id
    return {
        "text": json.dumps(merged, ensure_ascii=False, sort_keys=True),
        "provider": "openrouter",
        "model": model,
        "variant": variant,
        "session_id": session_id,
        "tokens": tokens,
        "cost": cost,
        "latency_ms": latency,
        "finish": "stop",
    }


def _canon_markdown(row: dict[str, object], *, continuity: str | None = None) -> str:
    metadata = f"---\nid: {row['id']}\n"
    if continuity:
        metadata += f"continuity: {continuity}\n"
    metadata += "---\n\n"
    name = row.get("name", row["id"])
    body = f"# {name}\n\n<!-- bf:block summary -->\n{_row_summary(row)}\n"
    for block in CANON_DETAIL_BLOCKS:
        value = row.get(block)
        if isinstance(value, str) and value.strip():
            body += f"\n<!-- bf:block {block} -->\n{value.strip()}\n"
    # An era's date and its material facts are the two blocks a scene is answerable
    # to, and they are the reason the era is written as canon at all.
    when = row.get("when")
    if isinstance(when, (str, int)) and str(when).strip():
        body += f"\n<!-- bf:block when -->\n{str(when).strip()}\n"
    material = row.get("material")
    if isinstance(material, list) and material:
        lines = "\n".join(f"- {str(value).strip()}" for value in material if str(value).strip())
        if lines:
            body += f"\n<!-- bf:block material -->\n{lines}\n"
    return metadata + body


def _set_task_outputs(root: Path, task_id: str, outputs: list[str]) -> None:
    plan = _load_plan(root)
    task = next((row for row in plan["tasks"] if row["id"] == task_id), None)
    if not task or task["state"] != "pending":
        raise BookForgeError(f"Design task cannot accept outputs while {task['state'] if task else 'missing'}")
    task["outputs"] = sorted(outputs)
    _save_plan(root, plan)
    render_plan(root)


def _execute_materialized_task(root: Path, task_id: str, outputs: dict[str, str | bytes]) -> None:
    _set_task_outputs(root, task_id, list(outputs))
    request_hash = _sha256_bytes(_json_bytes({"task": task_id, "outputs": sorted(outputs)}))
    claim = claim_task(root, task_id, request_hash=request_hash)
    manifest = stage_outputs(root, claim["attempt"], outputs)
    output_hash = _sha256_bytes(_json_bytes(manifest))
    record_execution(root, claim["attempt"], claim["fence"], output_hash=output_hash)
    promote_task(root, claim["attempt"], claim["fence"])


def _complete_model_task(
    root: Path,
    task_id: str,
    claim: dict[str, object],
    outputs: dict[str, str | bytes],
    result: dict[str, object],
    envelope: dict[str, object],
) -> dict[str, object]:
    plan = _load_plan(root)
    task = next((row for row in plan["tasks"] if row["id"] == task_id), None)
    if not task or task.get("state") != "running" or task.get("attempt") != claim["attempt"]:
        raise BookForgeError(f"Model task is not owned by its active claim: {task_id}")
    task["outputs"] = sorted(outputs)
    _save_plan(root, plan)
    render_plan(root)
    manifest = stage_outputs(root, str(claim["attempt"]), outputs)
    receipt = record_execution(
        root,
        str(claim["attempt"]),
        int(claim["fence"]),
        output_hash=_sha256_bytes(_json_bytes(manifest)),
        telemetry=_provider_telemetry(result, envelope),
    )
    promote_task(root, str(claim["attempt"]), int(claim["fence"]))
    return receipt


def _universe_design_outputs(proposal: dict[str, object]) -> dict[str, str | bytes]:
    outputs: dict[str, str | bytes] = {
        "universe/design.json": _json_bytes({"schema": 1, **proposal}),
        "universe/timeline/eras.yaml": _json_bytes({"schema": 1, "eras": proposal["eras"]}),
        "universe/timeline/events.yaml": _json_bytes({"schema": 1, "events": proposal["events"]}),
        "universe/style.md": (
            "---\nid: STYLE-0001\n---\n\n# Style\n\n<!-- bf:block prose -->\n"
            + json.dumps(proposal["style"], ensure_ascii=False, sort_keys=True)
            + "\n"
        ),
    }
    law_imports = "\n".join(f"<!-- bf:import {row['id']}#summary -->" for row in proposal["kernel"])
    outputs["universe/kernel.md"] = (
        "---\nid: UNI-0001\nkind: universe-kernel\n---\n\n## Kernel\n<!-- bf:block kernel -->\n"
        f"{law_imports}\nThe following invariants are inherited by every continuity.\n"
    )
    # An era must be addressable or its date reaches nobody: only markdown under
    # universe/canon becomes a block, and a chapter is told to import the era it
    # happens in.
    for row in proposal["eras"]:
        outputs[f"universe/canon/eras/{row['id']}.md"] = _canon_markdown(row, continuity="CNT-0001")
    for category, directory in (("kernel", "topics"), ("places", "places"), ("factions", "factions"), ("characters", "characters")):
        for row in proposal[category]:
            continuity = None if category == "kernel" else "CNT-0001"
            outputs[f"universe/canon/{directory}/{row['id']}.md"] = _canon_markdown(row, continuity=continuity)
    return outputs


def apply_universe_design(project: Path | str, proposal: dict[str, object]) -> dict[str, object]:
    root = _project_root(project)
    findings = validate_universe_design(root, proposal)
    blocking = [finding for finding in findings if finding["severity"] == "blocking"]
    if blocking:
        raise BookForgeError(f"Universe design has blocking findings: {json.dumps(blocking, sort_keys=True)}")
    schedule_universe_design(root)
    outputs = _universe_design_outputs(proposal)
    _execute_materialized_task(root, "DESIGN-UNI-0001", outputs)
    audit = {"schema": 1, "state": "design_clean", "blocking": [], "checked": ["world-rules", "chronology", "identity", "scope", "imports"]}
    _execute_materialized_task(root, "AUDIT-UNI-0001", {"universe/design-audit.json": _json_bytes(audit)})
    rebuild_indexes(root)
    return audit


def schedule_book_design(project: Path | str, book_id: str) -> list[dict[str, object]]:
    root = _project_root(project)
    books = {str(book["id"]): book for book in list_books(root)}
    if book_id not in books:
        raise BookForgeError(f"Unknown book: {book_id}")
    design_id = f"DESIGN-{book_id}"
    audit_id = f"AUDIT-{book_id}"
    plan = _load_plan(root)
    existing = {str(task["id"]) for task in plan["tasks"]}
    if design_id not in existing:
        add_task(
            root,
            design_id,
            "designer",
            priority=30,
            book_order=int(books[book_id].get("order", 0)),
            inputs=[f"books/{book_id}/book.yaml", "universe/relations.yaml"],
        )
    plan = _load_plan(root)
    existing = {str(task["id"]) for task in plan["tasks"]}
    if audit_id not in existing:
        add_task(root, audit_id, "canon-auditor", deps=[design_id], priority=40, book_order=int(books[book_id].get("order", 0)))
    plan = _load_plan(root)
    return [next(task for task in plan["tasks"] if task["id"] == task_id) for task_id in (design_id, audit_id)]


def _write_book_brief(project: Path | str, book_id: str, brief: str) -> dict[str, object]:
    root = _project_root(project)
    books = {str(book["id"]): book for book in list_books(root)}
    if book_id not in books:
        raise BookForgeError(f"Unknown book: {book_id}")
    value = json.loads(brief)
    if not isinstance(value, dict):
        raise BookForgeError("book brief must be a JSON object")
    allowed = {"schema", "premise", "characters", "plot", "tone", "length_notes", "reader_knowledge", "reveal_window"}
    if not allowed & set(value):
        raise BookForgeError(f"book brief must contain at least one of: {sorted(allowed)}")
    value.setdefault("schema", 1)
    path = root / "books" / book_id / "book-brief.json"
    _write_json(path, value)
    return value


def _book_brief(root: Path, book_id: str) -> dict[str, object]:
    path = root / "books" / book_id / "book-brief.json"
    if not path.is_file():
        raise BookForgeError(
            f"No author brief for {book_id}: create books/{book_id}/book-brief.json "
            "(or pass --brief '<json>') with premise, characters, plot, tone, "
            "length_notes. design book will not invent a story."
        )
    return _read_json(path)


def _book_canon_context(root: Path, book_id: str, index: dict[str, object]) -> list[dict[str, object]]:
    blocks = index.get("blocks", {})
    wanted = ["UNI-0001#kernel"]
    for block_id in blocks:
        owner = block_id.split("#", 1)[0]
        if owner.startswith(("LAW-", "PLC-", "FAC-", "CHR-", "STYLE-")) and block_id.endswith("#summary"):
            wanted.append(block_id)
    wanted = sorted(set(wanted))
    closed = _close_imports(index, wanted)
    worldbuilding = root / "universe" / "worldbuilding.md"
    context = []
    for block_id in closed:
        context.append({"id": block_id, "hash": index["blocks"][block_id]["hash"], "content": _block_content(root, block_id, index)})
    if worldbuilding.is_file():
        context.append({"id": "worldbuilding.md", "hash": _file_hash(worldbuilding), "content": worldbuilding.read_text(encoding="utf-8")})
    return context


def _book_obligations(root: Path, book_id: str) -> tuple[dict[str, dict[str, object]], list[str]]:
    relations = _read_json(root / "universe" / "relations.yaml").get("relations", [])
    obligations = {}
    imports = []
    for relation in relations:
        if book_id not in relation.get("endpoints", []):
            continue
        for obligation in relation.get("obligations", []):
            obligations[str(obligation["id"])] = obligation
        imports.extend(str(item["block"]) for item in relation.get("imports", []))
    return obligations, sorted(set(imports))


ENGAGEMENT_TURN_KINDS = frozenset({"decision", "loss", "danger", "question", "reveal"})
CHAPTER_EXEMPT_KINDS = frozenset({"prologue", "interlude", "epilogue"})

_BEAT_BOOKKEEPING_PATTERNS = (
    re.compile(r"refs?:", re.IGNORECASE),
    re.compile(r"\bplants?\b\s*(?:#|\d)", re.IGNORECASE),
    re.compile(r"\bB[123]\s*Ch", re.IGNORECASE),
    re.compile(r"\bCh\.\s?\d", re.IGNORECASE),
    re.compile(r"writing-notes", re.IGNORECASE),
    re.compile(r"\bCHORUS\b"),
)

_MAX_BEAT_CHARACTERS = 450
_MAX_NEW_TERMS = 3
_BEAT_WANT = re.compile(r"\bwant(s|ed|ing)?\b", re.IGNORECASE)


def _beat_shape_problems(beats: object) -> list[str]:
    """Bookkeeping that belongs in the design's notes, not in a beat.

    A beat is staged by the writer, so a `Refs:` line, a plant number, a chapter
    reference or a note about `writing-notes` is invisible work: it tells the
    writer nothing to put on the page. Quoting the opening of the beat is enough
    for the designer to find the row again."""
    if not isinstance(beats, list):
        return []
    problems: list[str] = []
    for beat in beats:
        text_value = str(beat)
        quote = text_value[:90]
        if len(text_value) > 900:
            problems.append(f"beat is longer than 900 characters: {quote!r}")
            continue
        if any(pattern.search(text_value) for pattern in _BEAT_BOOKKEEPING_PATTERNS):
            problems.append(f"beat carries bookkeeping: {quote!r}")
    return problems


def _new_terms_problems(terms: object) -> list[str]:
    """Why a chapter's `new_terms` cannot be handed to a writer.

    The field is optional, so an absent value is not a problem. A present value
    must be a short list of objects that each name a coined word and define it in
    one plain sentence."""
    if terms is None:
        return []
    if not isinstance(terms, list):
        return ["new_terms is not a list"]
    problems: list[str] = []
    if len(terms) > _MAX_NEW_TERMS:
        problems.append(f"new_terms has {len(terms)} entries, more than {_MAX_NEW_TERMS}")
    for entry in terms:
        if (
            not isinstance(entry, dict)
            or not isinstance(entry.get("term"), str)
            or not entry["term"].strip()
            or not isinstance(entry.get("definition"), str)
            or not entry["definition"].strip()
        ):
            quote = str(entry)[:90]
            problems.append(f"new_terms entry needs a non-empty term and definition: {quote!r}")
    return problems


def _chapter_engagement_missing_fields(row: dict[str, object]) -> list[str]:
    missing: list[str] = []
    if not isinstance(row.get("want"), str) or not str(row.get("want")).strip():
        missing.append("want")
    if not isinstance(row.get("obstacle"), str) or not str(row.get("obstacle")).strip():
        missing.append("obstacle")
    turn = row.get("turn")
    if (
        not isinstance(turn, dict)
        or turn.get("kind") not in ENGAGEMENT_TURN_KINDS
        or not isinstance(turn.get("text"), str)
        or not str(turn.get("text")).strip()
    ):
        missing.append("turn")
    return missing


def _chapter_engagement_status(row: dict[str, object]) -> str:
    """Whether a chapter row carries what a reader needs from it.

    `ok` is a row with a want, an obstacle and a turn. `exempt` is a prologue,
    interlude or epilogue that says why it stands outside the spine. `invalid`
    is any other row: it lacks the three fields, or names a chapter_kind without
    a valid exemption. There is no legacy status; every contract must carry
    them before a book runs."""
    if row.get("chapter_kind"):
        if row.get("chapter_kind") in CHAPTER_EXEMPT_KINDS and str(row.get("exempt_reason") or "").strip():
            return "exempt"
        return "invalid"
    if _chapter_engagement_missing_fields(row):
        return "invalid"
    return "ok"


# A year as the beats write it. Plain on purpose: a number no era covers asks
# nothing, so "a 2000-metre dive" costs a finding only where an era spans 2000.
_BEAT_YEAR = re.compile(r"(?<!\d)\d{4}(?!\d)")


def _era_span(when: object) -> tuple[int, int] | None:
    """The first and last year an era's `when` names, or None for an undated era.

    A designer writes the date in words: `2009–2011`, `winter 2014-15`, `the
    1990s`, `2087`."""
    text = str(when or "")
    years = [int(value) for value in _BEAT_YEAR.findall(text)]
    for decade in re.findall(r"(?<!\d)(\d{3})0s\b", text):
        years += [int(decade) * 10, int(decade) * 10 + 9]
    for start, tail in re.findall(r"(?<!\d)(\d{4})\s*[–—-]\s*(\d{2})(?!\d)", text):
        end = int(start) // 100 * 100 + int(tail)
        years.append(end if end >= int(start) else end + 100)
    return (min(years), max(years)) if years else None


def _era_dates(root: Path) -> dict[str, str]:
    """Each era's `when`, from the timeline, or from its canon block where the timeline has none."""
    dates: dict[str, str] = {}
    path = root / "universe" / "timeline" / "eras.yaml"
    for row in _read_json(path).get("eras", []) if path.is_file() else []:
        if not isinstance(row, dict):
            continue
        # Older timelines call it `span`.
        when = row.get("when") or row.get("span")
        if row.get("id") and str(when or "").strip():
            dates[str(row["id"])] = str(when).strip()
    for era_path in sorted((root / "universe" / "canon" / "eras").glob("ERA-*.md")):
        if era_path.stem not in dates:
            when = _canon_block_text(era_path, "when")
            if when:
                dates[era_path.stem] = when
    return dates


def _importable_era_spans(root: Path, known_blocks: set[str]) -> dict[str, tuple[int, int]]:
    """The dated eras a chapter can import: an era with no canon block cannot be handed to anyone."""
    owners = {value.split("#", 1)[0] for value in known_blocks if value.startswith("ERA-")}
    spans = {era: _era_span(when) for era, when in _era_dates(root).items() if era in owners}
    return {era: span for era, span in spans.items() if span}


def _missing_eras(chapter: dict[str, object], spans: dict[str, tuple[int, int]]) -> list[dict[str, object]]:
    """The eras a chapter's beats date it into and its imports leave out.

    Chapters set in one year imported the era of five years before, so the writer,
    the reviewers and the audit never saw the era that held the date they staged.
    Every year a beat names needs an era that covers it, so a chapter set now that
    remembers an earlier year imports both."""
    beats = chapter.get("beats") if isinstance(chapter.get("beats"), list) else []
    years = sorted({int(value) for beat in beats for value in _BEAT_YEAR.findall(str(beat))})
    imported = {str(value).split("#", 1)[0] for value in chapter.get("imports", []) if isinstance(value, str)}
    missing: dict[str, list[int]] = {}
    for year in years:
        covering = [era for era, (first, last) in spans.items() if first <= year <= last]
        if not covering or imported & set(covering):
            continue
        # The narrowest era says the most about that year.
        era = min(covering, key=lambda value: (spans[value][1] - spans[value][0], value))
        missing.setdefault(era, []).append(year)
    return [{"era": era, "years": years} for era, years in sorted(missing.items())]


def _add_missing_era_imports(root: Path, proposal: dict[str, object]) -> list[str]:
    """Give every chapter the eras its beats name, the way the repair drops unknown imports.

    Which era covers a year is a lookup, not a design decision, so it is never a
    reason to fail a round or to ask the designer again. The blocks added are the
    ones the chapter already takes from its other era, or its summary and date."""
    known = set(rebuild_indexes(root)["blocks"])
    spans = _importable_era_spans(root, known)
    added: list[str] = []
    for chapter in proposal.get("chapters", []) if isinstance(proposal.get("chapters"), list) else []:
        if not isinstance(chapter, dict):
            continue
        for row in _missing_eras(chapter, spans):
            imports = [value for value in chapter.get("imports", []) if isinstance(value, str)]
            suffixes = sorted({value.split("#", 1)[1] for value in imports if value.startswith("ERA-") and "#" in value}) or ["summary", "when"]
            blocks = [f"{row['era']}#{suffix}" for suffix in suffixes if f"{row['era']}#{suffix}" in known]
            blocks = blocks or sorted(value for value in known if value.startswith(f"{row['era']}#"))
            chapter["imports"] = [*imports, *[value for value in blocks if value not in imports]]
            added.append(f"{chapter.get('id')} {row['era']} ({', '.join(str(year) for year in row['years'])})")
    if added:
        print(f"[designer] gave chapters the era their beats name: {'; '.join(added)}", file=sys.stderr)
    return added


def validate_book_design(
    project: Path | str,
    book_id: str,
    proposal: dict[str, object],
) -> list[dict[str, object]]:
    root = _project_root(project)
    if book_id not in {str(book["id"]) for book in list_books(root)}:
        raise BookForgeError(f"Unknown book: {book_id}")
    findings: list[dict[str, object]] = []
    chapters = proposal.get("chapters")
    if not isinstance(chapters, list) or not chapters:
        return [{"code": "chapters.empty", "severity": "blocking"}]
    ids = [str(chapter.get("id", "")) for chapter in chapters]
    if len(set(ids)) != len(ids) or any(not re.fullmatch(r"CH-\d{4}", value) for value in ids):
        findings.append({"code": "chapter.id", "severity": "blocking"})
    orders = [chapter.get("order") for chapter in chapters]
    if orders != list(range(1, len(chapters) + 1)):
        findings.append({"code": "chapter.order", "severity": "blocking"})
    for chapter in chapters:
        if not chapter.get("pov") or not chapter.get("beats"):
            findings.append({"code": "chapter.contract-incomplete", "severity": "blocking", "chapter": chapter.get("id")})
        if not isinstance(chapter.get("target_words"), int) or not 500 <= int(chapter.get("target_words", 0)) <= 10000:
            findings.append({"code": "chapter.target-words", "severity": "blocking", "chapter": chapter.get("id")})
        if _title_is_beat_prefix(chapter):
            findings.append({"code": "chapter.title-from-beat", "severity": "warning", "chapter": chapter.get("id"), "title": chapter.get("title")})
        chapter_id = str(chapter.get("id") or "")
        chapter_kind = chapter.get("chapter_kind")
        if chapter_kind and chapter_kind not in CHAPTER_EXEMPT_KINDS:
            findings.append({"code": "chapter.chapter-kind", "severity": "blocking", "chapter": chapter_id, "chapter_kind": chapter_kind, "message": f"{chapter_id} has an unknown chapter_kind {chapter_kind!r}"})
        elif chapter_kind and not str(chapter.get("exempt_reason") or "").strip():
            findings.append({"code": "chapter.exempt-reason", "severity": "blocking", "chapter": chapter_id, "field": "exempt_reason", "message": f"{chapter_id} names a chapter_kind but has no exempt_reason"})
        if _chapter_engagement_status(chapter) == "invalid":
            for field_name in _chapter_engagement_missing_fields(chapter):
                findings.append({"code": "chapter.engagement-missing", "severity": "blocking", "chapter": chapter_id, "field": field_name, "message": f"{chapter_id} is missing {field_name}"})
        beats = chapter.get("beats")
        if isinstance(beats, list):
            for beat in beats:
                if len(str(beat)) > _MAX_BEAT_CHARACTERS:
                    findings.append({
                        "code": "chapter.beat-too-long",
                        "severity": "blocking",
                        "chapter": chapter_id,
                        "message": f"{chapter_id} has a beat longer than {_MAX_BEAT_CHARACTERS} characters: {str(beat)[:90]!r}",
                    })
            want_count = len(_BEAT_WANT.findall("\n".join(str(beat) for beat in beats)))
            if want_count > 1:
                findings.append({
                    "code": "chapter.wants-in-beats",
                    "severity": "blocking",
                    "chapter": chapter_id,
                    "message": f"{chapter_id} uses want {want_count} times in its beats",
                })
        for terms_problem in _new_terms_problems(chapter.get("new_terms")):
            findings.append({"code": "chapter.new-terms", "severity": "blocking", "chapter": chapter_id, "message": f"{chapter_id}: {terms_problem}"})
        for problem in _beat_shape_problems(chapter.get("beats")):
            findings.append({"code": "chapter.beat-shape", "severity": "blocking", "chapter": chapter_id, "message": problem})
    index = rebuild_indexes(root)
    known_blocks = set(index["blocks"])
    known_characters = {value.split("#", 1)[0] for value in known_blocks if value.startswith("CHR-")}
    era_dates = _era_dates(root)
    era_spans = _importable_era_spans(root, known_blocks)
    for chapter in chapters:
        imports = [str(value) for value in chapter.get("imports", []) if isinstance(value, str)]
        unknown = sorted(value for value in imports if value not in known_blocks)
        if unknown:
            findings.append({"code": "chapter.import-unknown", "severity": "blocking", "chapter": chapter.get("id"), "imports": unknown})
        pov = str(chapter.get("pov") or "")
        # A chapter is only checkable by what it carries: the writer, the technical
        # editor and the reviser all build their envelope from this list, so a chapter
        # that imports nothing is written and judged with no world in front of it.
        # Asked of the character, not of the block. It used to be asked only for a
        # block already in the index, so the requirement disappeared exactly when
        # the block was missing: landfall reached six chapters whose POV had no
        # voice in canon at all, and nothing said so. A POV who is not in canon at
        # all is a different hole, and `chapter.import-unknown` is where it lands.
        missing = [
            value for value in (f"{pov}#summary", f"{pov}#voice")
            if pov in known_characters and value not in imports
        ]
        if missing:
            findings.append({"code": "chapter.import-pov", "severity": "blocking", "chapter": chapter.get("id"), "missing": missing})
        if any(value.startswith("PLC-") for value in known_blocks) and not any(value.startswith("PLC-") for value in imports):
            findings.append({"code": "chapter.import-place", "severity": "blocking", "chapter": chapter.get("id")})
        for row in _missing_eras(chapter, era_spans):
            years = ", ".join(str(year) for year in row["years"])
            findings.append({
                "code": "chapter.import-era",
                "severity": "blocking",
                "chapter": chapter.get("id"),
                "era": row["era"],
                "years": row["years"],
                "message": f"{chapter.get('id')} names {years} in its beats and imports no era that covers it; {row['era']} ({era_dates[row['era']]}) does",
            })
    required, _ = _book_obligations(root, book_id)
    assigned: dict[str, list[str]] = {obligation_id: [] for obligation_id in required}
    for chapter in chapters:
        for obligation_id in chapter.get("obligations", []):
            if obligation_id not in required:
                findings.append({"code": "obligation.unknown", "severity": "blocking", "obligation": obligation_id})
            else:
                assigned[obligation_id].append(str(chapter.get("id")))
    for obligation_id, targets in assigned.items():
        if len(targets) != 1:
            findings.append({"code": "obligation.target-count", "severity": "blocking", "obligation": obligation_id, "targets": targets})
    for row in _withheld_rows(proposal):
        if not row.get("id") or not str(row.get("fact") or "").strip() or not str(row.get("seen_as") or "").strip():
            findings.append({"code": "withheld.incomplete", "severity": "blocking", "withheld": row.get("id")})
        never = row.get("never_write", [])
        if not isinstance(never, list) or any(not isinstance(word, str) or not word.strip() for word in never):
            findings.append({"code": "withheld.never-write-shape", "severity": "blocking", "withheld": row.get("id")})
        target = str(row.get("revealed_in") or "")
        if target not in ids:
            findings.append({"code": "withheld.reveal-unknown", "severity": "blocking", "withheld": row.get("id"), "revealed_in": target})
        elif ids.index(target) == 0:
            # A truth revealed in chapter one was never withheld from anyone.
            findings.append({"code": "withheld.reveal-first-chapter", "severity": "blocking", "withheld": row.get("id")})
        told_by = str(row.get("told_by") or "")
        # Checked only where the project has characters at all, the way the place
        # import is: a project with no CHR- blocks has nobody to name as a teller.
        if told_by and any(value.startswith("CHR-") for value in known_blocks) and f"{told_by}#summary" not in known_blocks:
            findings.append({"code": "withheld.teller-unknown", "severity": "blocking", "withheld": row.get("id"), "told_by": told_by})
    if not proposal.get("premise") or len(proposal.get("arc", [])) < 3 or not proposal.get("entry_state") or not proposal.get("exit_boundary"):
        findings.append({"code": "book.arc-incomplete", "severity": "blocking"})
    return findings


def _withheld_rows(proposal: dict[str, object]) -> list[dict[str, object]]:
    rows = proposal.get("withheld")
    if not isinstance(rows, list):
        return []
    return [row for row in rows if isinstance(row, dict)]


def _withheld_for_chapter(rows: list[dict[str, object]], chapter_id: str, orders: dict[str, int]) -> list[dict[str, object]]:
    """The withheld list cut to what this chapter's writer is allowed to know.

    Before the chapter that reveals a row the cut carries `seen_as` — what a
    person living in the world experiences — and not `fact`. A writer cannot
    leak a truth it was never given, and before the reveal it does not need
    one: the clue it must drop is already written into that chapter's plants
    by the designer, who does know.
    """
    here = orders.get(chapter_id)
    cut: list[dict[str, object]] = []
    for row in rows:
        target = orders.get(str(row.get("revealed_in")))
        if here is None or target is None or here < target:
            status = "withheld"
        elif here == target:
            status = "revealed here"
        else:
            status = "known"
        item: dict[str, object] = {
            "id": row.get("id"),
            "seen_as": row.get("seen_as"),
            "revealed_in": row.get("revealed_in"),
            "told_by": row.get("told_by"),
            "status": status,
        }
        if status != "withheld":
            item["fact"] = row.get("fact")
        elif row.get("never_write"):
            item["never_write"] = row.get("never_write")
        cut.append(item)
    return cut


def _withheld_for_reader(contract: dict[str, object]) -> dict[str, object]:
    """The contract as the cold-reader gets it: no withheld fact, at any chapter.

    The cold-reader is the fresh reader. It is told which rows are deliberately
    withheld so that it stops reporting them as missing setup, and it is never
    told what they are — including at the chapter that reveals one, where its
    job is to say whether the prose delivered the revelation on its own.
    """
    rows = contract.get("withheld")
    if not isinstance(rows, list):
        return contract
    return {
        **contract,
        "withheld": [{key: value for key, value in row.items() if key not in {"fact", "never_write"}} for row in rows if isinstance(row, dict)],
    }


def _book_design_outputs(root: Path, book_id: str, proposal: dict[str, object]) -> dict[str, str | bytes]:
    obligations, relation_imports = _book_obligations(root, book_id)
    chapters = sorted(proposal["chapters"], key=lambda row: int(row["order"]))
    withheld = _withheld_rows(proposal)
    chapter_orders = {str(chapter["id"]): int(chapter["order"]) for chapter in chapters}
    # Withheld is written before Arc because both are one JSON line and the Arc
    # reader is greedy: a second list after it would be swallowed into the arc.
    withheld_section = f"## Withheld\n\n{json.dumps(withheld, ensure_ascii=False)}\n\n" if withheld else ""
    outputs: dict[str, str | bytes] = {
        f"books/{book_id}/design.md": (
            f"---\nid: {book_id}\ncontinuity: {next(book['continuity'] for book in list_books(root) if book['id'] == book_id)}\n---\n\n"
            f"# Premise\n\n<!-- bf:block premise -->\n{proposal['premise']}\n\n"
            f"{withheld_section}"
            f"## Arc\n\n{json.dumps(proposal['arc'], ensure_ascii=False)}\n"
        ),
        f"books/{book_id}/outline.yaml": _json_bytes({"schema": 1, "chapters": chapters}),
        f"books/{book_id}/continuity.yaml": _json_bytes(
            {
                "schema": 1,
                "imports": relation_imports,
                "obligations": [
                    {**obligation, "target": next(chapter["id"] for chapter in chapters if obligation_id in chapter.get("obligations", []))}
                    for obligation_id, obligation in sorted(obligations.items())
                ],
            }
        ),
        f"books/{book_id}/reader-state.md": (
            "# Reader State\n\n"
            f"Entry: {json.dumps(proposal['entry_state'], ensure_ascii=False, sort_keys=True)}\n\n"
            f"Intended exit: {json.dumps(proposal['exit_boundary'], ensure_ascii=False, sort_keys=True)}\n"
        ),
    }
    for chapter in chapters:
        # title is optional but preserved when designer provides it; writer uses it verbatim
        # when present. A title that is only the opening of its own beat is dropped: with the
        # field absent the writer produces a real heading, which beats a beat fragment.
        contract = {
            "schema": 1,
            "book": book_id,
            **{key: value for key, value in chapter.items() if not (key == "title" and _title_is_beat_prefix(chapter))},
            "imports": sorted(set(chapter.get("imports", []) + relation_imports)),
        }
        cut = _withheld_for_chapter(withheld, str(chapter["id"]), chapter_orders)
        if cut:
            contract["withheld"] = cut
        outputs[f"books/{book_id}/chapters/{chapter['id']}.json"] = _json_bytes(contract)
    return outputs


def _outline_json_style(text: str, value: object) -> tuple[bool, bool, str]:
    """The json.dumps settings that reproduce an outline file, or the default.

    Projects wrote outline.yaml with different settings over time. Changing it
    should not reformat every row, so the file's own settings are recovered by
    re-serializing what was parsed and comparing the bytes."""
    for ensure_ascii in (False, True):
        for sort_keys in (True, False):
            for newline in ("\n", ""):
                candidate = json.dumps(value, indent=2, ensure_ascii=ensure_ascii, sort_keys=sort_keys) + newline
                if candidate == text:
                    return ensure_ascii, sort_keys, newline
    return False, True, "\n"


_OUTLINE_SYNCED_FIELDS = (
    "beats",
    "want",
    "obstacle",
    "turn",
    "chapter_kind",
    "exempt_reason",
    "plants",
    "obligations",
)
_OUTLINE_REMOVABLE_FIELDS = frozenset({"want", "obstacle", "turn", "chapter_kind", "exempt_reason"})


def _written_chapter_ids(root: Path, book_id: str) -> set[str]:
    """Chapters a reshape must not move: closed ones and any with a draft or manuscript."""
    book_root = root / "books" / book_id
    written: set[str] = set()
    state_path = book_root / "state.yaml"
    if state_path.is_file():
        written.update(str(value) for value in _read_json(state_path).get("closed_chapters", []))
    for pattern in ("manuscript/**/CH-*", "work/CH-*/draft.md"):
        for path in book_root.glob(pattern):
            match = re.search(r"CH-\d{4}", str(path.relative_to(book_root)))
            if match:
                written.add(match.group(0))
    return written


def _write_reshaped_outputs(
    root: Path,
    book_id: str,
    proposal: dict[str, object],
    source_of: dict[str, str],
    old_contracts: dict[str, dict[str, object]],
    set_of: dict[str, dict[str, object]],
) -> None:
    """Write what a reshape changed and leave every other byte of the design alone.

    A contract that did not change is not rewritten: its formatting, and any field the
    outline never carried (a `tags` list), stay as they were. A contract that moved or
    changed keeps the fields of the one it came from.
    """
    book_root = root / "books" / book_id
    outputs = _book_design_outputs(root, book_id, proposal)
    for path, value in outputs.items():
        target = root / path
        name = Path(path).name
        if name == "reader-state.md" or (name == "design.md" and not _withheld_rows(proposal)):
            continue
        if name == "outline.yaml":
            text_before = target.read_text(encoding="utf-8") if target.is_file() else ""
            ensure_ascii, sort_keys, newline = _outline_json_style(text_before, json.loads(text_before)) if text_before else (False, True, "\n")
            payload = json.dumps(json.loads(value), indent=2, ensure_ascii=ensure_ascii, sort_keys=sort_keys) + newline
            _write_bytes_atomic(target, payload.encode())
        elif re.fullmatch(r"CH-\d{4}\.json", name):
            generated = json.loads(value)
            chapter_id = str(generated["id"])
            source = source_of.get(chapter_id)
            if source is None:
                contract = generated
            elif source == chapter_id and not set_of.get(chapter_id):
                # In place and untouched, except that a chapter before a reveal that moved
                # carries the reveal's new id in its withheld list.
                if old_contracts[source].get("withheld") == generated.get("withheld"):
                    continue
                contract = copy.deepcopy(old_contracts[source])
                if "withheld" in generated:
                    contract["withheld"] = generated["withheld"]
                else:
                    contract.pop("withheld", None)
            else:
                # The contract on disk is the base, not the outline row: the two have
                # drifted (a `tags` list, a `pivotal` marker) and the contract is what the
                # writer reads. Only the id, the order and the fields the plan set change.
                contract = copy.deepcopy(old_contracts[source])
                contract["id"] = chapter_id
                contract["order"] = generated["order"]
                for key in set_of.get(chapter_id, {}):
                    contract[key] = generated[key]
                if "withheld" in generated:
                    contract["withheld"] = generated["withheld"]
                else:
                    contract.pop("withheld", None)
            if target.is_file() and _read_json(target) == contract:
                continue
            _write_bytes_atomic(target, (json.dumps(contract, indent=2, ensure_ascii=False) + "\n").encode())
        else:
            if target.is_file() and name.endswith(".yaml") and _read_json(target) == json.loads(value):
                continue
            _write_bytes_atomic(target, value.encode() if isinstance(value, str) else value)


def reshape_book_design(project: Path | str, book_id: str, plan: dict[str, object]) -> dict[str, object]:
    """Merge, drop, insert and renumber the chapters of a designed book.

    `plan["chapters"]` is the new book, in order. An entry is `{"from": "CH-0023"}`,
    optionally with `set` (fields that replace the old ones) and `absorbs` (ids of
    dropped chapters whose place in the withheld list this chapter takes over), or
    `{"new": {...}}` for a chapter that did not exist. Chapters already written keep
    their id and position and take no `set`.
    """
    root = _project_root(project)
    proposal = _book_proposal_from_artifacts(root, book_id)
    old = {str(row["id"]): row for row in proposal["chapters"]}
    entries = plan.get("chapters")
    if not isinstance(entries, list) or not entries:
        raise BookForgeError("reshape plan needs a non-empty `chapters` list")
    written = _written_chapter_ids(root, book_id)
    new_rows: list[dict[str, object]] = []
    remap: dict[str, str] = {}
    source_of: dict[str, str] = {}
    set_of: dict[str, dict[str, object]] = {}
    used: set[str] = set()
    old_contracts = {
        path.stem: _read_json(path)
        for path in (root / "books" / book_id / "chapters").glob("CH-*.json")
    }
    for index, entry in enumerate(entries, start=1):
        new_id = f"CH-{index:04d}"
        if not isinstance(entry, dict) or ("from" in entry) == ("new" in entry):
            raise BookForgeError(f"reshape entry {index} must hold exactly one of `from` or `new`")
        if "from" in entry:
            source = str(entry["from"])
            if source not in old:
                raise BookForgeError(f"reshape entry {index} names {source}, which the design does not have")
            if source in used:
                raise BookForgeError(f"reshape names {source} twice")
            used.add(source)
            row = copy.deepcopy(old[source])
            row.update(entry.get("set") or {})
            remap[source] = new_id
            source_of[new_id] = source
            set_of[new_id] = dict(entry.get("set") or {})
            for dropped in entry.get("absorbs") or []:
                remap[str(dropped)] = new_id
            if source in written and (source != new_id or entry.get("set")):
                raise BookForgeError(f"{source} is already written and keeps its place and its contract")
        else:
            row = copy.deepcopy(entry["new"])
            if not isinstance(row, dict):
                raise BookForgeError(f"reshape entry {index}: `new` must be an object")
        if new_id in written and "from" not in entry:
            raise BookForgeError(f"{new_id} is already written and cannot be replaced")
        row["id"] = new_id
        row["order"] = index
        new_rows.append(row)
    for chapter_id in written:
        if chapter_id in old and chapter_id not in used:
            raise BookForgeError(f"{chapter_id} is already written and cannot be dropped")
    withheld = proposal.get("withheld") or []
    for item in withheld:
        target = str(item.get("revealed_in") or "")
        if not target:
            continue
        if target not in remap:
            raise BookForgeError(f"withheld row reveals in {target}, which the reshape drops and no chapter absorbs")
        item["revealed_in"] = remap[target]
    proposal["chapters"] = new_rows
    proposal["withheld"] = withheld
    # Once chapters are written `reader-state.md` holds the reader's current state, not
    # the designed entry and exit. A reshape does not own that file: it checks the design
    # without them and puts the file back as it found it.
    reader_path = root / "books" / book_id / "reader-state.md"
    reader_before = reader_path.read_text(encoding="utf-8") if reader_path.is_file() else None
    live_state = reader_before is not None and "Entry: {" not in reader_before
    if live_state:
        proposal["entry_state"] = proposal["entry_state"] or {"kept": "reader-state.md"}
        proposal["exit_boundary"] = proposal["exit_boundary"] or {"kept": "reader-state.md"}
    findings = validate_book_design(root, book_id, proposal)
    blocking = [finding for finding in findings if finding["severity"] == "blocking"]
    if blocking:
        raise BookForgeError(f"Reshaped design has blocking findings: {json.dumps(blocking, sort_keys=True)}")
    _write_reshaped_outputs(root, book_id, proposal, source_of, old_contracts, set_of)
    kept = {f"{row['id']}.json" for row in new_rows}
    removed = []
    for path in sorted((root / "books" / book_id / "chapters").glob("CH-*.json")):
        if path.name not in kept:
            path.unlink()
            _note_written(path)
            removed.append(path.stem)
    rebuild_indexes(root)
    task_id = f"AUDIT-{book_id}"
    if any(task["id"] == task_id for task in _load_plan(root)["tasks"]):
        _reopen_task(root, task_id)
    return {"book": book_id, "chapters": len(new_rows), "removed": removed, "remap": remap}


def design_sync_outline(project: Path | str, book_id: str) -> dict[str, object]:
    """Refresh a book's outline rows from its chapter contracts, with no model.

    `outline.yaml` is a copy of the contract rows. A contract repaired on disk
    leaves the copy stale, and the designer's next read sees the old answer.
    Fields the contract no longer carries are removed from the row when they are
    engagement fields; everything else is copied across. The file is written only
    when a field changed, and in the JSON style it already used."""
    root = _project_root(project)
    if book_id not in {str(book["id"]) for book in list_books(root)}:
        raise BookForgeError(f"Unknown book: {book_id}")
    path = root / "books" / book_id / "outline.yaml"
    if not path.is_file():
        raise BookForgeError(f"books/{book_id}/outline.yaml does not exist")
    text = path.read_text(encoding="utf-8")
    document = _read_json(path)
    try:
        json.loads(text)
    except json.JSONDecodeError:
        ensure_ascii, sort_keys, newline = False, True, "\n"
    else:
        ensure_ascii, sort_keys, newline = _outline_json_style(text, document)

    contracts: dict[str, dict[str, object]] = {}
    for contract_path in sorted((root / "books" / book_id / "chapters").glob("CH-*.json")):
        contract = _read_json(contract_path)
        contracts[str(contract.get("id") or contract_path.stem)] = contract

    changed = 0
    chapters = document.get("chapters")
    if isinstance(chapters, list):
        for row in chapters:
            if not isinstance(row, dict):
                continue
            contract = contracts.get(str(row.get("id") or ""))
            if contract is None:
                continue
            for field_name in _OUTLINE_SYNCED_FIELDS:
                if field_name in contract:
                    if field_name not in row or row[field_name] != contract[field_name]:
                        row[field_name] = contract[field_name]
                        changed += 1
                elif field_name in _OUTLINE_REMOVABLE_FIELDS and field_name in row:
                    del row[field_name]
                    changed += 1

    if changed:
        rendered = json.dumps(document, indent=2, ensure_ascii=ensure_ascii, sort_keys=sort_keys) + newline
        _write_bytes_atomic(path, rendered.encode("utf-8"))
    return {"book": book_id, "changed": changed}


def apply_book_design(project: Path | str, book_id: str, proposal: dict[str, object]) -> dict[str, object]:
    root = _project_root(project)
    findings = validate_book_design(root, book_id, proposal)
    blocking = [finding for finding in findings if finding["severity"] == "blocking"]
    if blocking:
        raise BookForgeError(f"Book design has blocking findings: {json.dumps(blocking, sort_keys=True)}")
    schedule_book_design(root, book_id)
    outputs = _book_design_outputs(root, book_id, proposal)
    _execute_materialized_task(root, f"DESIGN-{book_id}", outputs)
    audit = {
        "schema": 1,
        "book": book_id,
        "state": "design_clean",
        "blocking": [],
        "checked": ["pacing", "causality", "agency", "relations", "packetization"],
    }
    _execute_materialized_task(root, f"AUDIT-{book_id}", {f"books/{book_id}/design-audit.json": _json_bytes(audit)})
    return audit


def _run_design_role(
    root: Path,
    task_id: str,
    role: str,
    envelope: dict[str, object],
    runner,
) -> tuple[dict[str, object], dict[str, object]]:
    claim = claim_task(root, task_id, request_hash=str(envelope["hash"]))
    attempt_dir = Path(claim["capsule"]).parent
    _write_bytes_atomic(attempt_dir / "envelope.json", envelope["bytes"])
    try:
        result = runner(role, envelope, attempt_dir)
    except ProviderOutcomeUnknown as exc:
        if exc.session_id:
            mark_provider_accepted(root, str(claim["attempt"]), exc.session_id)
        plan = _load_plan(root)
        attempt = _attempt(plan, str(claim["attempt"]))
        attempt["state"] = "outcome_unknown"
        task = next(row for row in plan["tasks"] if row["id"] == task_id)
        task["state"] = "outcome_unknown"
        _save_plan(root, plan)
        raise
    except BookForgeError as exc:
        _set_attempt_failure(root, str(claim["attempt"]), block=True, reason=str(exc))
        raise
    mark_provider_accepted(root, str(claim["attempt"]), str(result["session_id"]))
    _write_bytes_atomic(attempt_dir / "raw-output.txt", str(result["text"]).encode())
    return claim, result


_EVIDENCE_ROW_RE = re.compile(r"\b(LAW|PLC|FAC|CHR|CH)-\d{4}\b")
_ERA_EVENT_RE = re.compile(r"\b(ERA|EVT)-\d{4}\b")
_CANON_DIRECTORIES = {"LAW": "topics", "PLC": "places", "FAC": "factions", "CHR": "characters"}


def _design_artifact_path(root: Path, scope: dict[str, object]) -> Path:
    if scope.get("scope") == "book" and scope.get("book"):
        return root / "books" / str(scope["book"]) / "design.md"
    return root / "universe" / "design.json"


def _reader_state_is_live(root: Path, book_id: str) -> bool:
    """Once chapters are written `reader-state.md` holds the reader's current state,
    not the designed entry and exit: a design pass reads around it and never rewrites it."""
    path = root / "books" / book_id / "reader-state.md"
    return path.is_file() and "Entry: {" not in path.read_text(encoding="utf-8") and path.read_text(encoding="utf-8").strip() != "# Reader State"


def _book_proposal_from_artifacts(root: Path, book_id: str) -> dict[str, object]:
    book_root = root / "books" / book_id
    design_text = (book_root / "design.md").read_text(encoding="utf-8")
    arc_match = re.search(r"## Arc\s*\n+\s*(\[.*\])", design_text, re.DOTALL)
    if not arc_match:
        raise BookForgeError(f"Promoted book design lacks an Arc section: books/{book_id}/design.md")
    outline = _read_json(book_root / "outline.yaml")
    reader = (book_root / "reader-state.md").read_text(encoding="utf-8")
    entry_match = re.search(r"^Entry: (\{.*\})$", reader, re.MULTILINE)
    exit_match = re.search(r"^Intended exit: (\{.*\})$", reader, re.MULTILINE)
    live = _reader_state_is_live(root, book_id)
    premise_match = re.search(r"<!--\s*bf:block\s+premise\s*-->([\s\S]*?)(?=\n##\s|<!--)", design_text)
    withheld_match = re.search(r"^## Withheld\s*\n+(\[.*\])\s*$", design_text, re.MULTILINE)
    return {
        "premise": premise_match.group(1).strip() if premise_match else "",
        "withheld": json.loads(withheld_match.group(1)) if withheld_match else [],
        "entry_state": json.loads(entry_match.group(1)) if entry_match else ({"kept": "reader-state.md"} if live else {}),
        "arc": json.loads(arc_match.group(1)),
        "exit_boundary": json.loads(exit_match.group(1)) if exit_match else ({"kept": "reader-state.md"} if live else {}),
        "chapters": outline.get("chapters", []),
    }


def _normalize_evidence_location(location: str) -> str:
    """Strip prose annotations from auditor-cited evidence locations.

    The canon-auditor often appends free prose after a stable location:
    `design_scope.premise — Silent Mind description`, or wraps the location
    in a parenthetical: `BEAT-0003 (design_scope.proposal.chapters[0].beats[2],
    unhashed in envelope)`. Normalize to the bare location before matching so
    binding fails closed only on genuinely unresolvable locations.
    """
    value = str(location).strip()
    parenthetical = re.search(r"\(([^()]*(?:design_scope|proposal|chapters|entry_state|exit_boundary|#)[^()]*)\)", value)
    if parenthetical:
        value = parenthetical.group(1).strip()
    value = re.split(r"\s*[—–]\s*", value, maxsplit=1)[0].strip()
    value = re.sub(r"\s*\([^()]*\)\s*$", "", value).strip()
    return value


def _resolve_evidence_target(root: Path, book_id: str | None, design_artifact: Path, location: str) -> Path | None:
    location = _normalize_evidence_location(location)
    book_scoped = re.match(r"^BOOK-\d{4}#(.+)$", location)
    if book_scoped:
        if not book_id or location.split("#", 1)[0] != book_id:
            return None
        suffix = book_scoped.group(1)
        chapter = re.match(r"^proposal/chapters/(CH-\d{4})(?:/|$)", suffix)
        if chapter:
            path = root / "books" / book_id / "chapters" / f"{chapter.group(1)}.json"
            if path.is_file():
                return path
        if re.fullmatch(r"CH-\d{4}", suffix):
            path = root / "books" / book_id / "chapters" / f"{suffix}.json"
            if path.is_file():
                return path
        if suffix.startswith("proposal"):
            return design_artifact if design_artifact.is_file() else None
        if re.match(r"(entry_state|exit_boundary)", suffix):
            path = root / "books" / book_id / "reader-state.md"
            return path if path.is_file() else None
        return None
    for match in _EVIDENCE_ROW_RE.finditer(location):
        prefix, row_id = match.group(1), match.group(0)
        if prefix == "CH":
            if book_id:
                path = root / "books" / book_id / "chapters" / f"{row_id}.json"
                if path.is_file():
                    return path
            continue
        path = root / "universe" / "canon" / _CANON_DIRECTORIES[prefix] / f"{row_id}.md"
        if path.is_file():
            return path
    for match in _ERA_EVENT_RE.finditer(location):
        prefix = match.group(1)
        path = root / "universe" / "timeline" / ("eras.yaml" if prefix == "ERA" else "events.yaml")
        if path.is_file():
            return path
    if location.startswith("proposal"):
        return design_artifact if design_artifact.is_file() else None
    envelope_scope = re.search(r"design_scope\.(.+)", location)
    if envelope_scope:
        if not book_id:
            return None
        suffix = envelope_scope.group(1)
        chapter = re.search(r"(?:^|\.)chapters(?:\[|\.)(CH-\d{4})\b", suffix)
        if chapter:
            path = root / "books" / book_id / "chapters" / f"{chapter.group(1)}.json"
            if path.is_file():
                return path
            return None
        if re.match(r"(entry_state|exit_boundary)", suffix):
            path = root / "books" / book_id / "reader-state.md"
            return path if path.is_file() else None
        if re.match(r"(premise|arc|proposal)", suffix):
            return design_artifact if design_artifact.is_file() else None
        return None
    block_match = re.fullmatch(r"[A-Z][A-Z0-9]*-\d{4}#[a-z0-9][a-z0-9-]*", location)
    if block_match:
        index = rebuild_indexes(root)
        block = index["blocks"].get(location)
        if block:
            return root / str(block["path"])
        return None
    candidate = root / location
    if candidate.is_file():
        return candidate
    return None


def _promise_chapters(*promise_lists: object) -> dict[str, str]:
    """Where each open promise was made.

    The schedule fold hands the auditor a vocabulary it did not have before — a
    promise with an id — and it cites one as evidence, which is the natural thing
    to do with an identifier it was just given. A promise is not an artifact, so
    the binder refused it and the whole audit died. The chapter that made the
    promise is an artifact, and the engine knows which one it is.
    """
    lookup: dict[str, str] = {}
    for rows in promise_lists:
        for row in rows if isinstance(rows, list) else []:
            if isinstance(row, dict) and str(row.get("id") or "").strip() and str(row.get("chapter") or "").strip():
                lookup[str(row["id"])] = str(row["chapter"])
    return lookup


def _bind_audit_evidence(
    root: Path,
    scope: dict[str, object],
    value: dict[str, object],
    promises: dict[str, str] | None = None,
) -> dict[str, object]:
    findings = value.get("findings")
    if not isinstance(findings, list):
        return value
    promises = promises or {}
    unverifiable: list[dict[str, object]] = []
    book_id = str(scope.get("book")) if scope.get("scope") == "book" and scope.get("book") else None
    design_artifact = _design_artifact_path(root, scope)
    bound: list[dict[str, object]] = []
    for finding in findings:
        if not isinstance(finding, dict):
            continue
        evidence = finding.get("evidence")
        if not isinstance(evidence, list):
            continue
        fixed = []
        unresolved: list[str] = []
        for item in evidence:
            if not isinstance(item, dict):
                continue
            location = promises.get(str(item.get("location", "")), str(item.get("location", "")))
            target = _resolve_evidence_target(root, book_id, design_artifact, location)
            if target is None:
                # Dropped, not raised. Failing closed on a citation nobody can look
                # up is right — a repair aimed at nothing is worse than no repair —
                # but enforcing it over the whole audit made one mistyped prefix
                # cost twenty-five completed passes. `PL-0001#summary` did exactly
                # that, on a project whose places are PLC-.
                unresolved.append(location)
                continue
            fixed.append({**item, "location": location, "hash": _file_hash(target)})
        if not fixed:
            # Nothing left to look up, so this cannot stand as a blocking finding.
            # It is set aside rather than dropped: the record keeps it, and a person
            # reads what the auditor was trying to say.
            unverifiable.append({**finding, "evidence": evidence, "unresolved": sorted(set(unresolved))})
            continue
        finding["evidence"] = fixed
        if unresolved:
            finding["unresolved_evidence"] = sorted(set(unresolved))
        bound.append(finding)
    return {"findings": bound, "unverifiable": unverifiable}


def _audit_digest(chapters: list[object]) -> list[dict[str, object]]:
    """One line per chapter, so a pass can place its window inside the whole book."""
    return [
        {key: chapter.get(key) for key in ("id", "order", "title", "pov")}
        for chapter in chapters
        if isinstance(chapter, dict)
    ]


def _audit_ledger(chapters: list[object]) -> list[dict[str, object]]:
    """What a contradiction between two distant chapters is made of.

    A grave that holds a man in chapter four and a young woman in chapter thirty-one
    is visible in what each chapter plants and reveals, and in nothing else the
    contract carries. Reading only these two fields lets one pass cover the whole
    book at a fifth of its weight.
    """
    return [
        {key: chapter.get(key) for key in ("id", "order", "title", "plants", "reveals")}
        for chapter in chapters
        if isinstance(chapter, dict)
    ]


def _book_audit_chunks(chapter_count: int) -> list[dict[str, object]]:
    """Windows of chapters read in full, then the book's promises read as a fold.

    The schedule pass used to be one call over every chapter's plants and reveals.
    That call's size is the book's size: it halved its way down from forty chapters
    to about ten, paying two or three empty calls per audit to discover at run time
    what can be decided here. It is now a walk in fixed windows, each handed what
    the previous one left open.
    """
    chunks: list[dict[str, object]] = []
    for start in range(1, chapter_count + 1, BOOK_AUDIT_SLICE_SIZE):
        end = min(start + BOOK_AUDIT_SLICE_SIZE - 1, chapter_count)
        chunks.append({"category": "window", "part": f"{start}-{end}", "first_order": start, "last_order": end})
    for start in range(1, chapter_count + 1, SCHEDULE_WINDOW_SIZE):
        end = min(start + SCHEDULE_WINDOW_SIZE - 1, chapter_count)
        chunks.append({"category": "schedule", "part": f"{start}-{end}", "first_order": start, "last_order": end})
    return chunks


def _audit_chunk_scope(
    scope: dict[str, object],
    chunk: dict[str, object],
    open_promises: list[dict[str, object]] | None = None,
) -> dict[str, object]:
    """The scope one audit pass reads: its own chapters, and the book near them."""
    proposal = scope.get("proposal") if isinstance(scope.get("proposal"), dict) else {}
    chapters = [row for row in proposal.get("chapters", []) if isinstance(row, dict)]
    first, last = int(chunk["first_order"]), int(chunk["last_order"])
    window = [row for row in chapters if first <= int(row.get("order") or 0) <= last]
    # The book's opening and its intended end bound the chapters at the book's
    # edges, and nothing else. Handed to a pass in the middle they read as its own
    # boundaries: a window on chapters nine and ten reported that the Candle was
    # "still cold in the Counting nave" and that Binta "does not yet know the Heart
    # exists" — the book's first page, quoted against its tenth chapter as a
    # contradiction. Three of landfall's four blocking findings were that mistake.
    orders = [int(row.get("order") or 0) for row in chapters] or [0]
    edges = set()
    if first <= min(orders) <= last:
        edges.add("entry_state")
    if first <= max(orders) <= last:
        edges.add("exit_boundary")
    rest = {
        key: value
        for key, value in proposal.items()
        if key != "chapters" and (key not in {"entry_state", "exit_boundary"} or key in edges)
    }
    sliced = dict(scope)
    if chunk.get("category") == "schedule":
        sliced["proposal"] = {**rest, "chapters": _audit_ledger(window)}
        sliced["open_promises"] = list(open_promises or [])
        sliced["pass"] = {
            "reading": f"chapters {first} to {last}, only what each one plants and reveals, against the promises still open when chapter {first - 1} ended",
            "look_for": "a promise on the open list answered here by a fact that contradicts it, revealed here having never been planted, or planted here a second time",
            "also_return": (
                "paid: the ids from open_promises that these chapters answer, as a list of id strings and nothing else. "
                "added: the promises these chapters make, each {\"id\",\"chapter\",\"promise\",\"expected_in\"} with one sentence for the promise. "
                "expected_in is a chapter id from this book or empty — never a chapter number you expect the book to reach. "
                "Return only what changed here — never the whole ledger back"
            ),
        }
    else:
        sliced["proposal"] = {**rest, "chapters": window}
        sliced["neighbourhood_digest"] = _audit_digest(_order_window(chapters, first, last, AUDIT_NEIGHBOURS))
        sliced["pass"] = {
            "reading": f"chapters {first} to {last} in full, against the arc and the chapters immediately around them",
            "look_for": "a contradiction inside these chapters, or one of them standing where the arc does not place it",
        }
    return sliced


def _carry_open_promises(
    carried: list[dict[str, object]],
    value: dict[str, object],
    slug: str,
    chapter_ids: set[str] | None = None,
) -> list[dict[str, object]]:
    """What this schedule window leaves open for the next one.

    The pass returns the difference — the ids it saw answered and the promises
    these chapters make — and the engine applies it. It used to be asked for the
    whole open set on the grounds that a difference would make the engine guess
    which promise a sentence meant. Promises carry ids, so it guesses nothing;
    and the whole set made the answer grow with the book, which is what killed
    landfall's audit at `schedule-11-11`: input 6087 tokens, reasoning 32000,
    output nothing, after an attempt that stopped mid-list on its eleventh
    promise. A window's answer is now the size of what that window changed.

    A pass that returns neither key keeps the carried set rather than dropping
    it: losing it silently would turn an unpaid promise into a clean book.

    A promise is dropped when it falls due in a chapter the book does not have.
    Thirty-nine of landfall's fifty-nine promises named CH-0030, CH-0033, CH-0035
    or CH-0040 in a twenty-six chapter book, and the auditor then reasoned soundly
    from a false premise — promised at forty, paid at twenty-three, so it fires
    early — and blocked six chapters on the last repair round available. The
    engine knows which chapters exist; a promise that names another one is a row
    it cannot use. An unspecified `expected_in` is kept: a promise the book has
    not yet placed is a real thing, and only a named chapter is checked — a value
    that is not a chapter id at all, "unknown" or "the finale", is read as
    unspecified rather than as a phantom, since what did the damage was a
    well-formed id for a chapter that is not there.
    """
    paid = value.get("paid")
    added = value.get("added")
    if not isinstance(paid, list) and not isinstance(added, list):
        # An older shape, or a pass that said nothing about the ledger.
        rows = value.get("open_promises")
        if not isinstance(rows, list):
            return carried
        return [row for row in rows if isinstance(row, dict) and str(row.get("promise") or "").strip()][:MAX_OPEN_PROMISES]
    settled = {str(row) for row in paid if str(row).strip()} if isinstance(paid, list) else set()
    unplaceable = sorted(settled - {str(row.get("id")) for row in carried if isinstance(row, dict)})
    if unplaceable:
        # A mistyped id costs that promise's bookkeeping, never the audit.
        print(
            f"[canon-auditor] {slug} reports paying {', '.join(unplaceable)}, which nothing carried; ignored",
            file=sys.stderr,
        )
    kept = [row for row in carried if isinstance(row, dict) and str(row.get("id")) not in settled]
    for row in added if isinstance(added, list) else []:
        if not (isinstance(row, dict) and str(row.get("promise") or "").strip()):
            continue
        phantom = sorted(
            {
                str(row[key]).strip()
                for key in ("chapter", "expected_in")
                if CHAPTER_REFERENCE.fullmatch(str(row.get(key) or "").strip())
                and str(row[key]).strip() not in chapter_ids
            }
        ) if chapter_ids else []
        if phantom:
            print(
                f"[canon-auditor] {slug} sets aside {row.get('id') or 'a promise'}: it falls due in "
                f"{', '.join(phantom)}, which this book does not have",
                file=sys.stderr,
            )
            continue
        kept.append(row)
    if len(kept) > MAX_OPEN_PROMISES:
        print(
            f"[canon-auditor] {slug} leaves {len(kept)} promises open, over the {MAX_OPEN_PROMISES} a pass may hold; "
            "carrying the most recent",
            file=sys.stderr,
        )
        kept = kept[-MAX_OPEN_PROMISES:]
    return kept


DESIGN_VOICE_SLICE_SIZE = 4


def _canon_block_text(path: Path, block: str) -> str | None:
    """The body of one `bf:block` in a canon file, or None if it is not there."""
    if not path.is_file():
        return None
    text = path.read_text()
    match = re.search(rf"<!--\s*bf:block\s+{re.escape(block)}\s*-->\n([\s\S]*?)(?=\n<!--\s*bf:block|\Z)", text)
    return match.group(1).strip() if match else None


def _with_canon_block(text: str, block: str, body: str) -> str:
    """A canon file with one block added, or replaced where it already stands.

    Returned rather than written: the file is an output of the task that produced
    it, so it is staged and promoted like every other, and a call that fails after
    the write leaves nothing half-changed on disk.
    """
    marker = re.compile(rf"<!--\s*bf:block\s+{re.escape(block)}\s*-->\n[\s\S]*?(?=\n<!--\s*bf:block|\Z)")
    replacement = f"<!-- bf:block {block} -->\n{body.strip()}\n"
    return marker.sub(replacement, text) if marker.search(text) else f"{text.rstrip()}\n\n{replacement}"


def _missing_pov_voices(root: Path, proposal: dict[str, object]) -> list[dict[str, object]]:
    """The POV characters this book takes whose canon has no voice.

    Landfall carried ten characters and one voice block. Three of its four points
    of view — Weyr, Ren, Flint — had none, so six chapters were about to be
    written with the character's summary and nothing about how they sound. The
    guard that should have caught it is the reason it passed: `validate` asks a
    chapter to import its POV's `#summary` and `#voice`, but only for a block
    that is in the index, so the requirement disappears exactly when the block is
    missing. A character canon does not describe at all is a different hole and
    stays with validation — there is no file here to write into.
    """
    index = rebuild_indexes(root)
    known = set(index["blocks"])
    taken: dict[str, list[str]] = {}
    for chapter in proposal.get("chapters", []) if isinstance(proposal.get("chapters"), list) else []:
        if not isinstance(chapter, dict):
            continue
        pov = str(chapter.get("pov") or "").strip()
        if pov and f"{pov}#summary" in known and f"{pov}#voice" not in known:
            taken.setdefault(pov, []).append(str(chapter.get("id") or ""))
    rows: list[dict[str, object]] = []
    for pov, chapters in sorted(taken.items()):
        path = root / "universe" / "canon" / "characters" / f"{pov}.md"
        name = next((line[2:].strip() for line in path.read_text().splitlines() if line.startswith("# ")), pov)
        rows.append({
            "id": pov,
            "name": name,
            "summary": _canon_block_text(path, "summary") or "",
            "chapters": sorted(chapters),
        })
    return rows


def _fill_missing_pov_voices(
    root: Path,
    book_id: str,
    proposal: dict[str, object],
    runner,
) -> list[str]:
    """Write the voice of every POV character the canon does not describe.

    A book cannot ask its designer for a block that does not exist — the ids it
    may import are the ones in the index — so the hole is filled after the design
    and before it is validated. The cast bounds the call, and the call is sliced,
    so this is the size of the points of view a book has and not of the book.
    """
    missing = _missing_pov_voices(root, proposal)
    if not missing:
        return []
    # The book's prose style belongs in a question about how someone sounds, but a
    # project need not have one yet.
    style = [value for value in ("STYLE-0001#prose",) if value in set(rebuild_indexes(root)["blocks"])]
    task_id = f"VOICES-{book_id}"
    plan = _load_plan(root)
    if not any(task["id"] == task_id for task in plan["tasks"]):
        add_task(root, task_id, "designer", priority=35, outputs=[
            f"universe/canon/characters/{row['id']}.md" for row in missing
        ])
    elif next(task["state"] for task in plan["tasks"] if task["id"] == task_id) == "succeeded":
        _reopen_task(root, task_id)
    written: list[str] = []
    outputs: dict[str, str | bytes] = {}
    for start in range(0, len(missing), DESIGN_VOICE_SLICE_SIZE):
        chunk = missing[start:start + DESIGN_VOICE_SLICE_SIZE]
        capsule = {
            "task": "voice",
            "characters": [
                {"id": row["id"], "name": row["name"], "summary": row["summary"], "pov_of": row["chapters"]}
                for row in chunk
            ],
            "required_output": {
                "voices": [
                    {
                        "id": "CHR-0000",
                        "voice": "One paragraph: the register this character narrates in, the rhythm of their sentences, "
                                 "what they notice first in a room, what they never say aloud, and one sample line in "
                                 "their own words. Written to be read by whoever writes their chapters.",
                    }
                ]
            },
        }
        envelope = build_envelope(
            root,
            role="designer",
            task_capsule=capsule,
            imports=[f"{row['id']}#summary" for row in chunk] + style,
            state={},
            tools=[],
            max_output_tokens=2048,
        )
        claim, result = _run_design_role(root, task_id, "designer", envelope, runner)
        try:
            value = _parse_contract_json(str(result["text"]))
        except BookForgeError as exc:
            _set_attempt_failure(root, str(claim["attempt"]), block=True, reason=str(exc))
            raise
        voices = {
            str(row.get("id")): str(row.get("voice") or "").strip()
            for row in (value.get("voices") or [])
            if isinstance(row, dict) and str(row.get("voice") or "").strip()
        }
        for row in chunk:
            body = voices.get(str(row["id"]))
            if not body:
                # One voice the designer skipped costs that character its block,
                # never the book's design: validation names it as a hole.
                print(f"[designer] no voice returned for {row['id']}; it stays missing", file=sys.stderr)
                continue
            path = root / "universe" / "canon" / "characters" / f"{row['id']}.md"
            outputs[f"universe/canon/characters/{row['id']}.md"] = _with_canon_block(path.read_text(), "voice", body)
            written.append(str(row["id"]))
        _complete_model_task(root, task_id, claim, outputs, result, envelope)
        if start + DESIGN_VOICE_SLICE_SIZE < len(missing):
            _reopen_task(root, task_id)
    if written:
        rebuild_indexes(root)
        for chapter in proposal.get("chapters", []) if isinstance(proposal.get("chapters"), list) else []:
            pov = str(chapter.get("pov") or "").strip()
            if pov in written:
                imports = [str(value) for value in chapter.get("imports", []) if isinstance(value, str)]
                if f"{pov}#voice" not in imports:
                    chapter["imports"] = sorted({*imports, f"{pov}#voice"})
        print(
            f"[designer] wrote the missing voice of {', '.join(written)}, and gave it to the chapters they narrate",
            file=sys.stderr,
        )
    return written


def _run_book_audit_chunked(
    root: Path,
    task_id: str,
    scope: dict[str, object],
    imports: list[str],
    runner,
    *,
    max_output_tokens: int = 3000,
) -> tuple[dict[str, object], list[dict[str, object]], list[dict[str, object]], dict[str, object]]:
    """Audit a book in engine-controlled passes under one claim.

    A forty-chapter design asked as one question came back empty five times: input
    34822 tokens, reasoning 32000, output 0, and the same at 18079 once the payload
    was cut. The same design asked ten chapters at a time answered at 10763 tokens
    with reasoning to spare. The question is not made easier by being asked again,
    so the engine asks it in pieces — and no piece is sized by the book: the window
    passes read a neighbourhood rather than the whole digest, and the schedule pass
    walks the book carrying its open promises forward.
    """
    proposal = scope.get("proposal") if isinstance(scope.get("proposal"), dict) else {}
    chapters = [row for row in proposal.get("chapters", []) if isinstance(row, dict)]
    request_hash = _sha256_bytes(_json_bytes({"task": task_id, "audit_passes": len(chapters)}))
    claim = claim_task(root, task_id, request_hash=request_hash)
    attempt_dir = Path(claim["capsule"]).parent
    results: list[dict[str, object]] = []
    findings: list[dict[str, object]] = []
    unverifiable: list[dict[str, object]] = []
    envelope: dict[str, object] = {}
    open_promises: list[dict[str, object]] = []
    # The chapters this book actually has, so a promise falling due outside them
    # is set aside rather than reasoned with.
    chapter_ids = {str(row.get("id")).strip() for row in chapters if str(row.get("id") or "").strip()}
    pending = list(_book_audit_chunks(len(chapters)))
    while pending:
        chunk = pending.pop(0)
        slug = _chunk_slug(chunk)
        required: dict[str, object] = {"findings": []}
        if chunk.get("category") == "schedule":
            required["paid"] = []
            required["added"] = []
        sliced_scope = _audit_chunk_scope(scope, chunk, open_promises)
        envelope = build_envelope(
            root,
            role="canon-auditor",
            task_capsule={"design_scope": sliced_scope, "required_output": required},
            imports=imports,
            state={},
            tools=[],
            max_output_tokens=max_output_tokens,
        )
        _write_bytes_atomic(attempt_dir / f"envelope-{slug}.json", envelope["bytes"])
        # Remembered, because five audits of this book died five different ways and
        # every retry re-ran all of it: roughly eight hours of provider time for a
        # verdict that never landed. Between a hung call and its retry the proposal
        # is identical, so replaying a paid answer is the same verdict to the same
        # question. What makes that sound is that a repair forgets first — see
        # `_forget_task_calls` — since a repair is the one moment the question moves
        # while the auditor's view of it does not.
        result = _cached_call(root, task_id, envelope)
        silent: BookForgeError | None = None
        if result is not None:
            print(f"[canon-auditor] {slug} answered from a call this project already paid for", file=sys.stderr)
        else:
            try:
                result = runner("canon-auditor", envelope, attempt_dir)
            except ProviderProducedNothing as timeout:
                # Nothing was accepted, so nothing was paid for and this is a pass
                # that gave no answer — which the rescue below already knows how to
                # handle. It used to end the run: landfall's re-audit died here with
                # six windows already answered.
                print(f"[canon-auditor] {slug}: {timeout}", file=sys.stderr)
                silent = timeout
        if silent is None:
            results.append(result)
            mark_provider_accepted(root, str(claim["attempt"]), str(result["session_id"]))
            _write_bytes_atomic(attempt_dir / f"raw-{slug}.txt", str(result.get("text", "")).encode())
        try:
            if silent is not None:
                raise silent
            value = _parse_contract_json(str(result["text"]))
        except BookForgeError as exc:
            halves = _halve_chunk(chunk)
            if halves:
                print(
                    f"[canon-auditor] {slug} returned no answer; splitting into "
                    f"{', '.join(_chunk_slug(half) for half in halves)}",
                    file=sys.stderr,
                )
                pending = halves + pending
                continue
            # A window of one chapter cannot be halved, and an audit that gives up
            # there ends the design and burns one of three attempts — landfall's
            # first audit died exactly that way on window-11-11. So it is asked once
            # more about the chapter alone, without the neighbourhood it was being
            # read against and without the canon blocks: a narrower question than
            # the one that went unanswered, which is the only thing that has ever
            # worked at this ceiling.
            print(
                f"[canon-auditor] {slug} cannot be split further; asking once more about it alone",
                file=sys.stderr,
            )
            reduced = {
                "design_scope": {
                    key: value_
                    for key, value_ in sliced_scope.items()
                    if key not in {"neighbourhood_digest", "book_digest", "open_promises"}
                },
                "required_output": required,
            }
            envelope = build_envelope(
                root,
                role="canon-auditor",
                task_capsule=reduced,
                imports=[],
                state={},
                tools=[],
                max_output_tokens=max_output_tokens,
            )
            _write_bytes_atomic(attempt_dir / f"envelope-{slug}-alone.json", envelope["bytes"])
            alone_exc = None
            value = None
            # The last resort keeps having no next resort for an answer that will not
            # parse: this model's common failure is a whole budget spent on reasoning,
            # and asking the identical question again buys the identical nothing.
            # Silence is the other failure and it is a window, so it is waited out
            # once — the same distinction every other retry here now makes.
            for alone_attempt in (1, 2):
                try:
                    result = runner("canon-auditor", envelope, attempt_dir)
                    results.append(result)
                    mark_provider_accepted(root, str(claim["attempt"]), str(result["session_id"]))
                    _write_bytes_atomic(attempt_dir / f"raw-{slug}-alone.txt", str(result.get("text", "")).encode())
                    value = _parse_contract_json(str(result["text"]))
                    alone_exc = None
                    break
                except BookForgeError as caught:
                    alone_exc = caught
                    if alone_attempt == 2 or not _is_silence(caught):
                        break
                    _wait_before_retry("canon-auditor", slug, alone_attempt, caught, runner)
            if alone_exc is not None:
                # The last resort has no next resort. Whatever comes back from it —
                # nothing, or something that will not parse — the window is recorded
                # as unread and the audit moves on. Ending here puts every pass that
                # did answer on the floor and asks a person, which is the thing this
                # whole line of work removes. The rescue used to cover only a silent
                # provider, and this model's common failure is the other one: an
                # answer that arrives with its whole budget spent on reasoning.
                silent_provider = _is_silence(alone_exc)
                print(
                    f"[canon-auditor] {slug} was asked again and "
                    + ("answered neither time" if silent_provider else "its second answer could not be read")
                    + "; the window is set aside unread",
                    file=sys.stderr,
                )
                unverifiable.append({
                    "id": f"A-{slug}-unread",
                    "pass": slug,
                    "severity": "note",
                    "issue": (
                        f"This pass was asked twice and produced no answer: {alone_exc}"
                        if silent_provider
                        else f"This pass was asked twice and its second answer could not be read: {alone_exc}"
                    ),
                    "unresolved": [slug],
                })
                continue
        try:
            bound = _bind_audit_evidence(root, scope, value, _promise_chapters(open_promises, value.get("open_promises")))
            rows = _validate_audit_output(bound)
            if chunk.get("category") == "schedule":
                open_promises = _carry_open_promises(open_promises, value, slug, chapter_ids)
        except BookForgeError as exc:
            _set_attempt_failure(root, str(claim["attempt"]), block=True, reason=f"{slug}: {exc}")
            raise
        _remember_call(root, task_id, envelope, result, chunk)
        for row in bound.get("unverifiable", []):
            row["id"] = f"A-{slug}-{row.get('id', '000')}"
            row["pass"] = slug
            print(
                f"[canon-auditor] {slug} set aside {row['id']} ({row.get('severity')}): "
                f"it cites {', '.join(row.get('unresolved', []))}, which cannot be looked up",
                file=sys.stderr,
            )
        unverifiable.extend(bound.get("unverifiable", []))
        for row in rows:
            # Five passes each numbering its findings from 001 would hand the repair
            # five different requests answering to one identifier; four style
            # reviewers already cost a chapter's worth of dispositions that way.
            row["id"] = f"A-{slug}-{row.get('id', '000')}"
            row["pass"] = slug
        findings.extend(rows)
    return claim, findings, results, envelope, unverifiable


def _auditor_question_hash() -> str:
    """What the auditor is asked, as one hash.

    A verdict on disk has no memory of what produced it, so a design whose audit
    already blocked repaired against findings written by an auditor that had just
    been corrected — three of landfall's four came from a pass reading the book's
    opening as its own boundary, and the fix that removed that reading left the
    conclusions standing. The call cache solves this shape for calls by keying on
    the envelope; a verdict needs the same key.
    """
    prompt = Path(__file__).resolve().parents[1] / "assets" / "prompts" / "canon-auditor.md"
    try:
        return _sha256_bytes(prompt.read_bytes())
    except OSError:
        return ""


TIMELINE_CATEGORIES = ("eras", "events")


def _timeline_rows(root: Path) -> dict[str, list[dict[str, object]]]:
    """The rows of `universe/timeline/eras.yaml` and `events.yaml`, as the book audit reads them."""
    rows: dict[str, list[dict[str, object]]] = {}
    for category in TIMELINE_CATEGORIES:
        path = root / "universe" / "timeline" / f"{category}.yaml"
        value = _read_json(path).get(category, []) if path.is_file() else []
        rows[category] = [row for row in value if isinstance(row, dict)] if isinstance(value, list) else []
    return rows


def _audit_timeline(root: Path) -> dict[str, list[dict[str, object]]]:
    """The universe's eras and events in the order they happen, compact.

    A window used to read only the canon its chapters import, and chapters set in
    one year imported the era of five years before: the timeline had a member join
    a year before the chapters staged his first afternoon, and no pass could see
    both. Every pass carries it now, whatever its chapters import."""
    rows = _timeline_rows(root)
    era_rows = [row for row in rows["eras"] if row.get("id")]
    event_rows = [row for row in rows["events"] if row.get("id")]

    def rank(row: dict[str, object], position: int) -> tuple[int, int]:
        try:
            return int(row.get("order") or 0), position
        except (TypeError, ValueError):
            return 0, position

    era_rows = [row for _, row in sorted(enumerate(era_rows), key=lambda item: rank(item[1], item[0]))]
    era_rank = {str(row["id"]): position for position, row in enumerate(era_rows)}
    event_rows = [
        row for _, row in sorted(
            enumerate(event_rows),
            key=lambda item: (era_rank.get(str(item[1].get("era")), len(era_rank)), *rank(item[1], item[0])),
        )
    ]
    dates = _era_dates(root)
    return {
        "eras": [
            {"id": str(row["id"]), "when": dates.get(str(row["id"]), ""), "summary": str(row.get("summary") or row.get("name") or "")}
            for row in era_rows
        ],
        "events": [
            {"id": str(row["id"]), "era": str(row.get("era") or ""), "summary": str(row.get("summary") or row.get("name") or row.get("invariant") or "")}
            for row in event_rows
        ],
    }


def _closed_chapter_ids(root: Path, book_id: str) -> set[str]:
    """The chapters whose prose is promoted: recorded closed, or in the manuscript."""
    book = root / "books" / book_id
    state_path = book / "state.yaml"
    closed = {str(value) for value in (_read_json(state_path).get("closed_chapters", []) if state_path.is_file() else [])}
    closed.update(path.stem for path in (book / "manuscript" / "chapters").glob("CH-*.md"))
    return closed


def _audited_design(root: Path, book_id: str) -> str:
    """What a book verdict judged: the design on disk and the timeline, as one hash.

    A repair rewrote twenty-six contracts and its re-audit never landed, so the
    stored verdict judged contracts no longer on disk, and the next design stage
    would have repaired against it again. A verdict is reused only for the design
    it read."""
    try:
        proposal = _book_proposal_from_artifacts(root, book_id)
    except (BookForgeError, OSError, ValueError):
        return ""
    return _sha256_bytes(_json_bytes({"proposal": proposal, "timeline": _audit_timeline(root)}))


def _design_audit_record(
    root: Path,
    task_id: str,
    scope: dict[str, object],
    imports: list[str],
    runner,
    output_path: str,
    *,
    raise_on_blocked: bool = True,
) -> dict[str, object]:
    # The cut lives here and nowhere else. It used to be applied by the callers, two
    # of the three remembered to, and the third — the path that runs when the design
    # is already promoted and only the audit is left — sent the whole proposal:
    # 34694 bytes of beats and 12034 of imports that no continuity check reads.
    # Every audit that failed took that path.
    if isinstance(scope.get("proposal"), dict):
        scope = {**scope, "proposal": _audit_proposal(scope["proposal"])}
    book_id = str(scope["book"]) if scope.get("scope") == "book" and scope.get("book") else None
    if book_id:
        # Every pass copies the scope, so each one reads the timeline and knows which
        # chapters are already written, whatever its own chapters import.
        timeline = _audit_timeline(root)
        if timeline["eras"] or timeline["events"]:
            scope = {**scope, "timeline": timeline}
        closed = sorted(_closed_chapter_ids(root, book_id))
        if closed:
            scope = {**scope, "closed_chapters": closed}
    chapters = [row for row in (scope.get("proposal") or {}).get("chapters", []) if isinstance(row, dict)]
    if len(chapters) > BOOK_AUDIT_SLICE_SIZE:
        claim, findings, results, envelope, unverifiable = _run_book_audit_chunked(root, task_id, scope, imports, runner)
        result = _synthetic_chunk_result(results, {"findings": findings}, role="canon-auditor")
    else:
        envelope = build_envelope(
            root,
            role="canon-auditor",
            task_capsule={"design_scope": scope, "required_output": {"findings": []}},
            imports=imports,
            state={},
            tools=[],
            max_output_tokens=3000,
        )
        claim, result = _run_design_role(root, task_id, "canon-auditor", envelope, runner)
        try:
            value = _parse_contract_json(str(result["text"]))
            bound = _bind_audit_evidence(root, scope, value)
            findings = _validate_audit_output(bound)
            unverifiable = bound.get("unverifiable", [])
        except BookForgeError as exc:
            _set_attempt_failure(root, str(claim["attempt"]), block=True, reason=str(exc))
            raise
    if unverifiable:
        # A citation nobody can look up is recorded and the run goes on. It used to
        # be a third verdict, `needs_review`, which asked a person — and which the
        # driver could not leave, since the gate that clears a design accepts only
        # `design_clean`, so the design stage was re-dispatched to be audited into
        # the same state again. The rows are on disk with the citations that did
        # not resolve; the verdict is taken on the findings the engine could bind.
        print(
            f"[canon-auditor] {len(unverifiable)} finding(s) set aside, cited nothing that resolves: "
            f"{', '.join(str(row.get('id')) for row in unverifiable)}. Recorded in {output_path}",
            file=sys.stderr,
        )
    record = {
        "schema": 1,
        "state": (
            "blocked" if any(row["severity"] == "blocking" for row in findings)
            else "design_clean"
        ),
        "findings": findings,
        "unverifiable": unverifiable,
        # What was asked, so that correcting the auditor invalidates its own
        # conclusions rather than leaving them to be repaired against.
        "question": _auditor_question_hash(),
    }
    if book_id:
        record["design"] = _audited_design(root, book_id)
    _complete_model_task(root, task_id, claim, {output_path: _json_bytes(record)}, result, envelope)
    if record["state"] == "blocked":
        # The verdict is on disk, but the job is not done: a task left `succeeded`
        # made status report a finished run over a design the auditor had refused.
        _reopen_task(root, task_id)
    if record["state"] == "blocked" and raise_on_blocked:
        raise BookForgeError(f"Independent design audit found blocking issues: {json.dumps(findings, sort_keys=True)}")
    return record


def _parse_chorus_models_arg(value: str | None, default: list[str]) -> list[str]:
    if not value:
        return list(default)
    parts = [p.strip() for p in value.split(",") if p.strip()]
    filtered = [m for m in parts if m.startswith("openrouter/") and "/" in m]
    if not filtered:
        raise BookForgeError("--chorus-models must be comma-separated openrouter/... IDs")
    return filtered


def _chorus_scope_id(scope: dict[str, object]) -> str:
    if scope.get("scope") == "book" and scope.get("book"):
        return f"book-{scope['book']}"
    return "universe"


def _validate_chorus_output(value: dict[str, object]) -> dict[str, object]:
    findings = value.get("findings")
    suggestions = value.get("suggestions")
    if not isinstance(findings, list):
        raise BookForgeError("Chorus output missing findings list")
    if suggestions is not None and not isinstance(suggestions, list):
        raise BookForgeError("Chorus output suggestions must be a list")
    for row in findings:
        if not isinstance(row, dict):
            raise BookForgeError("Chorus finding must be an object")
        for key in ("id", "severity", "issue"):
            if key not in row:
                raise BookForgeError(f"Chorus finding missing {key}")
        if row.get("severity") not in {"blocking", "warning", "note"}:
            raise BookForgeError("Chorus finding has invalid severity")
        evidence = row.get("evidence")
        if evidence is not None and not isinstance(evidence, list):
            raise BookForgeError("Chorus evidence must be a list")
    return {"findings": findings, "suggestions": list(suggestions or [])}


def run_chorus(
    project: Path | str,
    scope: dict[str, object],
    envelope: dict[str, object],
    chorus_models: list[str],
    *,
    provider=None,
) -> dict[str, object]:
    """Run chorus advisors (advisory-only, never writes canon)."""
    root = _project_root(project)
    runner = provider or run_opencode_role
    scope_id = _chorus_scope_id(scope)
    timestamp = str(int(time.time()))
    # Concurrency 2, advisory-only: record but never block design DAG.
    confirmed = ", ".join(chorus_models)
    print(f"Chorus enabled — advisors: {confirmed}", file=sys.stderr)

    # Build per-advisor envelopes (same context, different role).
    results: dict[str, dict[str, object]] = {}
    # Dispatch in waves of 2 (bounded concurrency).
    def dispatch_one(model: str) -> tuple[str, dict[str, object]]:
        advisor = _chorus_advisor_name(model)
        # Build a chorus-specific envelope (same imports/state but advisor role).
        adv_envelope = build_envelope(
            root,
            role=advisor,  # type: ignore[arg-type] — advisor is not in ROLE_SPECS but has its own agent
            task_capsule={"chorus_scope": scope, "task": envelope.get("task_capsule")},
            imports=list(envelope.get("imports", [])),  # type: ignore[arg-type]
            state=dict(envelope.get("state", {})),  # type: ignore[arg-type]
            tools=[],
            max_output_tokens=3000,
        )
        # Allow advisor roles that are not in ROLE_SPECS — use raw opencode dispatch.
        # We bypass claim_task/DAG and call runner directly (advisory, at-most-once not required).
        # Use a temp dir for advisory output.
        import tempfile as _tmp
        chorus_tmp_root = root / ".book-forge" / "chorus" / ".tmp"
        chorus_tmp_root.mkdir(parents=True, exist_ok=True)
        tmp = Path(_tmp.mkdtemp(prefix=f".chorus-{_chorus_slug(model)}-", dir=chorus_tmp_root))
        telemetry: dict[str, object] | None = None
        try:
            result = runner(advisor, adv_envelope, tmp)
            telemetry = _chorus_telemetry(result, adv_envelope)
            raw = _parse_contract_json(str(result["text"]))
            validated = _validate_chorus_output(raw)
            # Bind hashes for evidence (advisory, fail-closed per item, skip invalid instead of blocking).
            bound_findings = []
            for f in validated["findings"]:
                evidence = f.get("evidence") or []
                fixed_ev = []
                for item in evidence:
                    loc = str(item.get("location", ""))
                    # Reuse audit evidence binder logic but advisory: skip unresolved instead of raising global.
                    try:
                        target = _resolve_evidence_target(root, str(scope.get("book")) if scope.get("book") else None, _design_artifact_path(root, scope), loc)
                        if target is None:
                            fixed_ev.append({**item, "location": loc, "hash": item.get("hash", "unvalidated")})
                        else:
                            fixed_ev.append({**item, "location": loc, "hash": _file_hash(target)})
                    except Exception:
                        fixed_ev.append({**item, "location": loc, "hash": item.get("hash", "unvalidated")})
                bound_findings.append({**f, "evidence": fixed_ev})
            return advisor, {"findings": bound_findings, "suggestions": validated["suggestions"], "raw": raw, "envelope_hash": adv_envelope["hash"], "telemetry": telemetry}
        except Exception as exc:
            # Advisory-only: a malformed single advisor must not kill the run. The call
            # was still billed if it reached the provider, so its telemetry is kept.
            return advisor, {"findings": [], "suggestions": [], "error": str(exc), "envelope_hash": adv_envelope["hash"], "telemetry": telemetry}
        finally:
            import shutil as _sh
            if tmp.exists():
                _sh.rmtree(tmp)

    # Use ThreadPoolExecutor with max 2 for bounded concurrency.
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = {pool.submit(dispatch_one, m): m for m in chorus_models}
        for fut in futures:
            advisor, data = fut.result()
            results[advisor] = data

    # Persist advisory outputs.
    chorus_dir = root / ".book-forge" / "chorus" / scope_id / timestamp
    chorus_dir.mkdir(parents=True, exist_ok=True)
    for advisor, data in results.items():
        _write_json(chorus_dir / f"{advisor}.json", data)
    # A chorus call is billed like any other; without this the whole round is spend
    # nobody can account for, which is how "what did grok cost" became an estimate.
    _write_json(
        chorus_dir / "chorus-telemetry.json",
        {
            "schema": 1,
            "scope": scope_id,
            "timestamp": timestamp,
            "task": f"CHORUS-{scope_id}",
            "advisors": [
                {"role": advisor, **data["telemetry"]}
                for advisor, data in sorted(results.items())
                if isinstance(data.get("telemetry"), dict)
            ],
        },
    )
    # Human report
    report_lines = [f"# Chorus Report — {scope_id} — {timestamp}", "", f"Advisors: {confirmed}", ""]
    total_findings = sum(len(v["findings"]) for v in results.values())
    report_lines.append(f"Total findings: {total_findings}")
    report_lines.append("")
    for advisor, data in sorted(results.items()):
        if data.get("error"):
            report_lines.append(f"## {advisor} — FAILED (non-blocking)")
            report_lines.append(f"  error: {data['error']}")
            report_lines.append("")
            continue
        report_lines.append(f"## {advisor} — {len(data['findings'])} findings")
        for f in data["findings"]:
            report_lines.append(f"- **{f['id']}** ({f['severity']}): {f['issue']}")
            if f.get("suggestion"):
                report_lines.append(f"  suggestion: {f['suggestion']}")
        report_lines.append("")
    _write_bytes_atomic(chorus_dir / "chorus-report.md", "\n".join(report_lines).encode("utf-8"))
    # Also write to project root for discoverability (latest).
    _write_bytes_atomic(root / ".book-forge" / f"chorus-{scope_id}-latest.md", "\n".join(report_lines).encode("utf-8"))
    return {"scope": scope_id, "timestamp": timestamp, "advisors": sorted(results), "total_findings": total_findings, "dir": str(chorus_dir)}


def chorus_status(project: Path | str, book_id: str | None = None) -> dict[str, object]:
    root = _project_root(project)
    scopes = [f"book-{book_id}"] if book_id else ["universe", *[f"book-{b['id']}" for b in list_books(root)]]
    # Include universe always if book filter not exclusive.
    if book_id and "universe" not in scopes:
        scopes = [f"book-{book_id}"]
    elif not book_id:
        scopes = ["universe"] + [f"book-{b['id']}" for b in list_books(root)]
    result: dict[str, object] = {"scopes": []}
    for sid in scopes:
        cdir = root / ".book-forge" / "chorus" / sid
        runs = sorted([p.name for p in cdir.glob("*") if p.is_dir()]) if cdir.is_dir() else []
        latest = runs[-1] if runs else None
        synth = root / ".book-forge" / "chorus" / sid / (latest + "/chorus-synthesis.json") if latest else None
        has_synthesis = bool(synth and synth.is_file())
        result["scopes"].append({"scope": sid, "runs": runs, "latest": latest, "has_synthesis": has_synthesis, "stale": False})
    return result


def chorus_synthesize(project: Path | str, book_id: str | None = None, chorus_models: list[str] | None = None, *, provider=None) -> dict[str, object]:
    root = _project_root(project)
    scope_id = f"book-{book_id}" if book_id else "universe"
    cdir = root / ".book-forge" / "chorus" / scope_id
    if not cdir.is_dir():
        raise BookForgeError(f"No chorus runs for {scope_id}; run design or chorus first")
    latest = sorted([p.name for p in cdir.glob("*") if p.is_dir()])[-1]
    run_dir = cdir / latest
    # Collect all advisor outputs
    advisor_files = list(run_dir.glob("advisor-*.json"))
    if not advisor_files:
        raise BookForgeError(f"No advisor outputs in {run_dir}")
    all_findings: list[dict[str, object]] = []
    for af in advisor_files:
        data = _read_json(af)
        all_findings.extend(data.get("findings", []))  # type: ignore[arg-type]
    # Deduplicate by issue text (casefold) and rank severity blocking>warning>note
    seen: dict[str, dict[str, object]] = {}
    for f in all_findings:
        key = str(f.get("issue", "")).casefold().strip()
        if key not in seen:
            seen[key] = f
    rank = {"blocking": 0, "warning": 1, "note": 2}
    deduped = sorted(seen.values(), key=lambda r: (rank.get(str(r.get("severity")), 9), str(r.get("id"))))
    # Call synthesizer to rank/propose patches if provider available, else just dedup.
    synthesis = {"schema": 1, "scope": scope_id, "run": latest, "findings": deduped, "patches": [],
                 "synthesizer": _chorus_synthesizer(_project_config(root))}
    if provider or True:
        runner = provider or run_opencode_role
        try:
            synth_envelope = build_envelope(
                root,
                role=CHORUS_SYNTHESIZER_AGENT,  # type: ignore[arg-type]
                task_capsule={"chorus_scope": {"scope": scope_id}, "findings": deduped},
                imports=[],
                state={},
                tools=[],
                max_output_tokens=4000,
            )
            import tempfile as _tmp
            chorus_tmp_root = root / ".book-forge" / "chorus" / ".tmp"
            chorus_tmp_root.mkdir(parents=True, exist_ok=True)
            tmp = Path(_tmp.mkdtemp(prefix=".chorus-synth-", dir=chorus_tmp_root))
            try:
                result = runner(CHORUS_SYNTHESIZER_AGENT, synth_envelope, tmp)
                raw = _parse_contract_json(str(result["text"]))
                # Expect {"patches":[{"finding":"F-...","patch":"...","location":"..."}]}
                if isinstance(raw.get("patches"), list):
                    synthesis["patches"] = raw["patches"]
                if isinstance(raw.get("ranked_findings"), list) and raw["ranked_findings"]:
                    synthesis["findings"] = raw["ranked_findings"]
            finally:
                import shutil as _sh
                if tmp.exists():
                    _sh.rmtree(tmp)
        except Exception:
            pass
    _write_json(run_dir / "chorus-synthesis.json", synthesis)
    return synthesis

def _post_design_scope_id(scope: dict[str, object]) -> str:
    if scope.get("book"):
        return f"book-{scope['book']}"
    return str(scope.get("scope", "universe"))


def run_chorus_post_design(
    project: Path | str,
    scope: dict[str, object],
    product: dict[str, object],
    chorus_models: list[str],
    *,
    provider=None,
) -> dict[str, object]:
    """Post-design ensemble: re-reads the designer product at per-chapter granularity (M2)."""
    root = _project_root(project)
    runner = provider or run_opencode_role
    scope_id = _post_design_scope_id(scope)
    # Build product-centric envelope — writer must be able to execute without inference.
    # For books, surface each chapter's beats/pov/plants/reveals inline so cheap flash/low gets complete instructions.
    task_capsule: dict[str, object] = {"scope": scope, "product": product}
    # Include chapter summary for per-chapter verification
    if isinstance(product.get("chapters"), list):
        task_capsule["chapters"] = product["chapters"]
    if isinstance(product.get("premise"), str):
        task_capsule["premise"] = product["premise"]
    if isinstance(product.get("arc"), list):
        task_capsule["arc"] = product["arc"]
    imports = scope.get("imports") or []
    if not isinstance(imports, list):
        imports = []
    # Use available canon imports as envelope imports (bounded by design_max_input_tokens)
    # product itself is already in capsule; imports provide LAW/character grounding
    # Map to run_chorus scope shape: it expects scope dict + envelope
    # Build a dedicated envelope for advisors: they see product, not brief
    # Reuse run_chorus internals but with product capsule
    base_envelope = build_envelope(
        root,
        role="designer",
        task_capsule=task_capsule,
        imports=list(imports)[:30],
        state={},
        tools=[],
        max_output_tokens=3000,
    )
    # Dispatch with post suffix so outputs go to -post dir
    # We call run_chorus with a post-scoped scope id
    post_scope = {**scope, "_post": True}
    # Run chorus but rename dir after
    result = run_chorus(project, {**scope, "product": product}, base_envelope, chorus_models, provider=runner)
    # Rename timestamp dir to -post to distinguish
    # run_chorus already wrote to .book-forge/chorus/<scope_id>/<ts> ; move to <ts>-post
    try:
        orig = Path(result["dir"])
        post_dir = Path(str(orig) + "-post")
        if orig.exists() and not post_dir.exists():
            orig.rename(post_dir)
            _note_written(post_dir)
            result["dir"] = str(post_dir)
            # Also update latest symlink file
            report = post_dir / "chorus-report.md"
            if report.is_file():
                (Path(result["dir"]).parent / f"chorus-{scope_id}-latest-post.md").write_bytes(report.read_bytes())
    except Exception:
        pass
    # Enrich result with blocking check
    # Collect findings from post dir
    findings = []
    try:
        pd = Path(result["dir"])
        for jf in pd.glob("advisor-*.json"):
            import json as _js
            data = _js.loads(jf.read_text(encoding="utf-8"))
            findings.extend(data.get("findings", []))
    except Exception:
        pass
    result["findings"] = findings
    result["blocking_or_warning"] = [f for f in findings if str(f.get("severity")) in ("blocking","warning")]
    return result


def _enforce_post_chorus_gate(post_result: dict[str, object], scope_id: str) -> None:
    blockers = post_result.get("blocking_or_warning", [])
    if blockers:
        import json as _js
        raise BookForgeError(f"Post-design chorus blocked ({scope_id}): {len(blockers)} blocking|warning findings — run chorus synthesize and apply, or pass --no-post-chorus to bypass. Sample: {_js.dumps(blockers[:3], sort_keys=True)[:800]}")



def _latest_chorus_report(project: Path | str, scope_id: str) -> dict[str, object] | None:
    root = _project_root(project)
    cdir = root / ".book-forge" / "chorus" / scope_id
    if not cdir.is_dir():
        return None
    runs = sorted([p.name for p in cdir.glob("*") if p.is_dir()])
    if not runs:
        return None
    latest = runs[-1]
    report_path = cdir / latest / "chorus-synthesis.json"
    if report_path.is_file():
        return _read_json(report_path)
    # Fallback to raw advisor findings
    run_dir = cdir / latest
    findings = []
    for af in run_dir.glob("advisor-*.json"):
        data = _read_json(af)
        findings.extend(data.get("findings", []))
    return {"findings": findings, "patches": []} if findings else None





def _latest_chorus_report(project: Path | str, scope_id: str) -> dict[str, object] | None:
    root = _project_root(project)
    cdir = root / ".book-forge" / "chorus" / scope_id
    if not cdir.is_dir():
        return None
    runs = sorted([p.name for p in cdir.glob("*") if p.is_dir()])
    if not runs:
        return None
    latest = runs[-1]
    report_path = cdir / latest / "chorus-synthesis.json"
    if report_path.is_file():
        return _read_json(report_path)
    # Fallback to raw advisor findings
    run_dir = cdir / latest
    findings = []
    for af in run_dir.glob("advisor-*.json"):
        data = _read_json(af)
        findings.extend(data.get("findings", []))
    return {"findings": findings, "patches": []} if findings else None

def _reset_universe_design_tasks(root: Path) -> None:
    """Receipted reset of the universe design cycle for an explicit refresh.

    Orphans every prior attempt (resolution: refresh) and returns both tasks
    to pending. Fail closed when any book exists: post-book canon changes
    flow through artifact currentness and repair, never wholesale redesign.
    """
    if list_books(root):
        raise BookForgeError("Universe redesign is refused once books exist; canon changes must flow through audit and repair")
    plan = _load_plan(root)
    for task_id in ("DESIGN-UNI-0001", "AUDIT-UNI-0001"):
        task = next((row for row in plan["tasks"] if row["id"] == task_id), None)
        if task is None or task["state"] == "pending":
            continue
        attempt_id = task.get("attempt")
        if attempt_id:
            attempt = _attempt(plan, str(attempt_id))
            if attempt["state"] not in {"orphaned"}:
                attempt["state"] = "orphaned"
                attempt["resolution"] = "refresh"
        for attempt in plan["attempts"]:
            if attempt["task"] == task_id and attempt["state"] in {
                "running", "succeeded", "validation_failed", "released", "outcome_unknown", "blocked",
            }:
                attempt["state"] = "orphaned"
                attempt["resolution"] = "refresh"
        task["state"] = "pending"
        task.pop("attempt", None)
        task["outputs"] = []
    _save_plan(root, plan)
    render_plan(root)


def _sweep_orphaned_canon(root: Path, proposal: dict[str, object]) -> list[str]:
    """Remove canon files whose IDs the refreshed proposal no longer declares."""
    live_ids = {str(row["id"]) for category in ("kernel", "places", "factions", "characters") for row in proposal.get(category, [])}
    swept: list[str] = []
    for directory in ("topics", "places", "factions", "characters"):
        folder = root / "universe" / "canon" / directory
        if not folder.is_dir():
            continue
        for path in sorted(folder.glob("*.md")):
            if path.stem not in live_ids:
                path.unlink()
                _note_written(path)
                swept.append(str(path.relative_to(root)))
    return swept


UNIVERSE_REPAIR_CATEGORIES = ("kernel", "eras", "events", "places", "factions", "characters")


def _record_decisions(root: Path, path: str, round_number: int, value: dict[str, object], findings: list[dict[str, object]]) -> None:
    """Append the choices a repair made, so the author reads them after the fact."""
    raw = value.get("decisions")
    if not isinstance(raw, list):
        return
    rows = []
    for item in raw:
        if isinstance(item, dict) and (item.get("choice") or item.get("decision")):
            rows.append({
                "round": round_number,
                "finding": item.get("finding"),
                "choice": str(item.get("choice") or item.get("decision")),
                "rows": [str(v) for v in item.get("rows", [])] if isinstance(item.get("rows"), list) else [],
            })
        elif isinstance(item, str) and item.strip():
            rows.append({"round": round_number, "finding": None, "choice": item.strip(), "rows": []})
    if not rows:
        return
    target = root / path
    stored = _read_json(target) if target.is_file() else {}
    stored = stored if isinstance(stored, dict) else {}
    stored["schema"] = 1
    stored["decisions"] = [*stored.get("decisions", []), *rows]
    _write_json(target, stored)


def _ask_designer_for_rows(
    root: Path,
    proposal: dict[str, object],
    capsule: dict[str, object],
    scope: list[str],
    round_dir: Path,
    runner,
    *,
    label: str,
    slug: str,
    categories: tuple[str, ...] = UNIVERSE_REPAIR_CATEGORIES,
    removable: bool = True,
    tolerated: list[dict[str, object]] | None = None,
) -> tuple[dict[str, object], dict[str, object], dict[str, object], dict[str, object]]:
    """Ask the designer for the universe rows in `scope` and return the proposal with them in place.

    Only rows of `categories` whose id is in `scope` are taken from the answer; a row it
    adds is ignored, and `remove` is honoured only when `removable`. The result is checked
    with `validate_universe_design`, and a refusal is sent back with the validator's words
    until UNIVERSE_REPAIR_VALIDATION_ATTEMPTS answers have been refused. `tolerated` lists
    blocking findings the proposal had before the repair, which the answer is not asked to
    fix. Returns the proposal, the parsed answer, the raw answer and the envelope."""
    tolerated = tolerated or []
    validation_errors: list[object] = []
    for attempt in range(UNIVERSE_REPAIR_VALIDATION_ATTEMPTS):
        if validation_errors:
            # The designer is told what the validator refused (a cast row over its
            # word limit, say) and answers again, instead of the round being lost.
            capsule["repair"] = {**capsule["repair"], "validation_errors": validation_errors}
        envelope = build_envelope(
            root, role="designer", task_capsule=capsule, imports=["UNI-0001#kernel"], state={}, tools=[], max_output_tokens=12288
        )
        _write_bytes_atomic(round_dir / f"envelope-{slug}.json", envelope["bytes"])
        answer = runner("designer", envelope, round_dir)
        _write_bytes_atomic(round_dir / f"raw-{slug}.txt", str(answer.get("text", "")).encode())
        try:
            value = _parse_chunked_contract(str(answer.get("text", "")), max_bytes=12288 * 4)
        except BookForgeError as exc:
            raise BookForgeError(f"{label} produced no usable answer: {exc}") from exc
        removed = (
            {str(v) for v in value.get("remove", []) if str(v) in scope}
            if removable and isinstance(value.get("remove"), list) else set()
        )
        repaired = {
            str(row["id"]): row
            for category in categories
            for row in value.get(category, []) if isinstance(row, dict) and str(row.get("id")) in scope
        }
        if not repaired and not removed:
            raise BookForgeError(f"{label} named none of the rows it was asked to correct")
        candidate = dict(proposal)
        for category in categories:
            candidate[category] = [
                repaired.get(str(row.get("id")), row)
                for row in proposal.get(category, []) if str(row.get("id")) not in removed
            ]
        blocking_findings = [
            row for row in validate_universe_design(root, candidate)
            if row["severity"] == "blocking" and row not in tolerated
        ]
        if not blocking_findings:
            return candidate, value, answer, envelope
        validation_errors = blocking_findings
    raise BookForgeError(f"Repaired universe has blocking findings: {json.dumps(validation_errors, sort_keys=True)}")


def _repair_blocked_universe(root, proposal, audit, runner):
    """Rewrite the canon rows a blocking finding names, then audit again.

    A blocked universe audit used to end the run, and the only way on was
    `--refresh`, which asks every chunk again (about ten calls) and returns a new
    set of mistakes. The findings already name the rows, so the designer is asked
    for those rows alone, with the rest of the world in front of it, and may name
    rows to drop (a character who is a second copy of another). Bounded by
    UNIVERSE_REPAIR_ROUNDS; a finding naming no row of the universe is left for
    the caller to halt on.
    """
    for round_number in range(1, UNIVERSE_REPAIR_ROUNDS + 1):
        findings = _blocking(audit)
        if not findings:
            return proposal, audit
        rows = {
            str(row["id"]): category
            for category in UNIVERSE_REPAIR_CATEGORIES
            for row in proposal.get(category, []) if isinstance(row, dict) and row.get("id")
        }
        scope = sorted({str(v) for finding in findings for v in finding.get("repair_scope", []) if str(v) in rows})
        if not scope:
            return proposal, audit
        # What the design wrote before this round is its own commit; the round is the next.
        _commit_step_so_far()
        _log_step(7, 7, f"universe repair {round_number}/{UNIVERSE_REPAIR_ROUNDS} on {', '.join(scope)}", "→")
        round_dir = root / ".book-forge" / "repairs" / "universe" / f"round-{round_number}"
        round_dir.mkdir(parents=True, exist_ok=True)
        capsule = {
            "scope": "universe",
            "chunk": {"category": "repair", "part": "universe"},
            "repair": {
                "reason": "the independent canon audit found blocking contradictions",
                "findings": [row for row in findings if set(str(v) for v in row.get("repair_scope", [])) & set(scope)],
                "rewrite_only": scope,
                "decide": REPAIR_DECIDES,
                "answer": (
                    "one JSON object keyed by category (kernel, eras, events, places, factions, characters), each a list of "
                    "the corrected rows with the SAME ids; to drop a row that duplicates another, list its id under "
                    "\"remove\"; also list under \"decisions\" each choice you made ({finding, choice, rows}); never add an id that was not sent"
                ),
            },
            "world": {
                category: _brief_rows(
                    [row for row in proposal.get(category, []) if str(row.get("id")) not in scope],
                    ("id", "name", "when", "era", "order", "summary", "tier"),
                )
                for category in UNIVERSE_REPAIR_CATEGORIES
            },
            "rows_to_rewrite": [
                row for category in UNIVERSE_REPAIR_CATEGORIES for row in proposal.get(category, [])
                if isinstance(row, dict) and str(row.get("id")) in scope
            ],
        }
        proposal, value, answer, envelope = _ask_designer_for_rows(
            root, proposal, capsule, scope, round_dir, runner, label="Universe repair", slug="repair"
        )
        _record_decisions(root, "universe/design-decisions.json", round_number, value, findings)
        for path, content in _universe_design_outputs(proposal).items():
            _write_bytes_atomic(root / path, content.encode() if isinstance(content, str) else content)
        _sweep_orphaned_canon(root, proposal)
        rebuild_indexes(root)
        _write_json(
            round_dir / "repair-telemetry.json",
            {"schema": 1, "round": round_number, "advisors": [{"role": "designer", **_chorus_telemetry(answer, envelope)}]},
        )
        _reopen_task(root, "AUDIT-UNI-0001")
        _forget_task_calls(root, "AUDIT-UNI-0001", touching=[])
        audit = _design_audit_record(
            root, "AUDIT-UNI-0001", {"scope": "universe", "proposal": proposal}, ["UNI-0001#kernel"], runner,
            "universe/design-audit.json", raise_on_blocked=False,
        )
        _commit_step_so_far(f"design repair universe round {round_number}")
    return proposal, audit


@_step(lambda arguments: "design universe")
def execute_universe_design(project: Path | str, *, provider=None, chorus_models: str | None = None, no_chorus: bool = False, no_post_chorus: bool = False, with_chorus_context: bool = False, refresh: bool = False, skip_brief: bool = False) -> dict[str, object]:
    root = _project_root(project)
    runner = provider or run_opencode_role
    tasks = schedule_universe_design(root)
    if refresh:
        _reset_universe_design_tasks(root)
    elif all(task["state"] == "succeeded" for task in tasks):
        # Only a clean verdict is a finished job, and only while it answers the
        # question the auditor asks today: correcting the auditor has to invalidate
        # its own conclusions rather than leave them to be built on.
        record = _read_json(root / "universe" / "design-audit.json")
        if record.get("state") == "design_clean" and record.get("question") == _auditor_question_hash():
            return {**record, "calls": 0}
        if record.get("state") == "design_clean":
            print("[canon-auditor] the stored verdict was written under a different auditor; auditing again", file=sys.stderr)
        _reopen_task(root, "AUDIT-UNI-0001")
    plan = _load_plan(root)
    design_task = next(task for task in plan["tasks"] if task["id"] == "DESIGN-UNI-0001")
    if design_task["state"] == "succeeded":
        proposal = _read_json(root / "universe" / "design.json")
        audit = _design_audit_record(
            root,
            "AUDIT-UNI-0001",
            {"scope": "universe", "proposal": proposal},
            ["UNI-0001#kernel"],
            runner,
            "universe/design-audit.json",
            raise_on_blocked=False,
        )
        proposal, audit = _repair_blocked_universe(root, proposal, audit, runner)
        if _blocking(audit):
            raise BookForgeError(f"Independent design audit found blocking issues: {json.dumps(audit['findings'], sort_keys=True)}")
        return {**audit, "calls": 1}
    # 00-BRIEF gate default ON (M2)
    if _should_brief_gate(root, "universe", skip_flag=skip_brief):
        raise BookForgeError(f"brief.missing: 00-BRIEF gate blocks design universe — answer 7 questions in universe/design-brief.json or pass --skip-brief / usa default")
    brief = _read_json(root / "universe" / "design-brief.json")
    config = _read_json(root / "book-forge.yaml")
    _chorus_default = _chorus_models_from_config(config)
    _chorus_effective = _parse_chorus_models_arg(chorus_models, _chorus_default) if chorus_models else _chorus_default
    _failures = _collect_validation_failures(plan, "DESIGN-UNI-0001", limit=5)
    if _failures:
        # Scope-aware hint: book design fails on chunk size / JSON, not tier words
        is_chunk_error = any("chunk exceeds" in str(f) or "chapters.empty" in str(f) or "not contract JSON" in str(f) for f in _failures)
        if is_chunk_error:
            hint = "emit the proposal as multiple top-level JSON objects each <15360 bytes (15KB); list keys (chapters) concatenate across objects in order; keep each object valid JSON; for 40 chapters emit e.g. one object with premise/arc/entry_state/exit_boundary and 2-3 objects with slices of chapters"
        else:
            hint = "word count is combined across summary+voice+appearance+past+want+need+flaw+wound+arc+secret joined with space (validate.py word_count with word-boundary regex); tier.*.words and tier.*.count are enforced; include tier field"
        repair_context = {"repair": {"validation_errors": _failures, "validation_error": str(_failures[0]), "hint": hint}}
    else:
        repair_context = {}
    should_chorus = (not no_chorus) and _chorus_enabled(config)
    base_capsule = {
        "scope": "universe",
        "brief": brief,
        "continuities": _continuities(root)["continuities"],
        **repair_context,
        **({"chorus_report": _latest_chorus_report(root, "universe")} if with_chorus_context and _latest_chorus_report(root, "universe") else {}),
        "required_output": {
                "kernel": "LAW-#### rows: {id, name, summary}",
                "eras": "ERA-#### rows: {id, name, summary}",
                "events": "EVT-#### rows: {id, name, summary, era, order} — era must be the stable ERA-#### id of an era you emitted",
                "places": "PLC-#### rows: {id, name, summary, sensory, tier} — tiered: L1 3-5, L2 5-8, L3 6-12, total >= 14 places",
                "factions": "FAC-#### rows: {id, name, summary}",
                "characters": "CHR-#### rows: {id, name, tier, summary, voice, appearance, past, want, need, flaw, wound, arc, secret} — tiered cast (M4): L1 1-3 protagonists 250-350 words each (combined across summary+voice+appearance+past+want+need+flaw+wound+arc+secret joined with space, counted as word-boundary regex exactly as validate.py) must include want/need/flaw/wound/arc/voice/secret, L2 4-7 secondaries 150-200 words combined same count, L3 6-12 recurring 60-90 words combined, L4 10-20 walk-ons one line (<20 words combined), total named characters >= 22; emit characters in at most two sub-chunks (L1+L2, then L3+L4) if needed to stay <15KB each",
                "themes": ["theme"],
                "style": {"tense": "past", "person": "third-limited"},
                "continuity_material": {"CNT-0001": ["stable IDs"]},
                "book_local": {},
                "unresolved_questions": [],
            },
    }
    envelope = build_envelope(
        root,
        role="designer",
        task_capsule=base_capsule,
        imports=["UNI-0001#kernel"],
        state={},
        tools=[],
        max_output_tokens=12288,
    )
    _log_step(1, 7, "brief gate", "→")
    _log_step(1, 7, "brief gate", "✓")
    _log_step(2, 7, "chorus", "→")
    if should_chorus:
        try:
            run_chorus(root, {"scope": "universe", "proposal": brief}, envelope, _chorus_effective, provider=runner)
            _log_step(2, 7, "chorus", "✓")
        except Exception as exc:
            print(f"Chorus advisory failed (non-blocking): {exc}", file=sys.stderr)
            _log_step(2, 7, "chorus", "✗")
    else:
        _log_step(2, 7, "chorus", "✓ (skipped)")
    _log_step(3, 7, "designer envelope", "✓")
    _log_step(4, 7, "designer call", "→")
    claim, merged, results, chunk_telemetry = _run_design_chunked(
        root, "DESIGN-UNI-0001", base_capsule, ["UNI-0001#kernel"], runner
    )
    result = _synthetic_chunk_result(results, merged)
    result["chunk_telemetry"] = chunk_telemetry
    _log_step(4, 7, "designer call", "✓")
    _log_step(5, 7, "validate", "→")
    try:
        proposal = _normalize_universe_proposal(merged)
        findings = validate_universe_design(root, proposal)
        if any(row["severity"] == "blocking" for row in findings):
            _log_step(5, 7, "validate", "✗")
            raise BookForgeError(f"Universe design has blocking findings: {json.dumps(findings, sort_keys=True)}")
        _log_step(5, 7, "validate", "✓")
    except BookForgeError as exc:
        _set_attempt_failure(root, str(claim["attempt"]), block=True, reason=str(exc))
        raise
    _log_step(6, 7, "promote", "→")
    _complete_model_task(root, "DESIGN-UNI-0001", claim, _universe_design_outputs(proposal), result, envelope)
    _sweep_orphaned_canon(root, proposal)
    rebuild_indexes(root)
    _log_step(6, 7, "promote", "✓")
    _log_step(7, 7, "audit", "→")
    audit = _design_audit_record(
        root,
        "AUDIT-UNI-0001",
        {"scope": "universe", "proposal": proposal},
        ["UNI-0001#kernel"],
        runner,
        "universe/design-audit.json",
        raise_on_blocked=False,
    )
    proposal, audit = _repair_blocked_universe(root, proposal, audit, runner)
    if _blocking(audit):
        _log_step(7, 7, "audit", "✗")
        raise BookForgeError(f"Independent design audit found blocking issues: {json.dumps(audit['findings'], sort_keys=True)}")
    _log_step(7, 7, "audit", "✓")
    # M2: post-design ensemble — re-read product at per-chapter granularity (places/characters/themes)
    if (not no_chorus) and (not no_post_chorus) and _chorus_post_enabled(config):
        _log_step(7, 7, "post-chorus", "→")
        try:
            post = run_chorus_post_design(root, {"scope": "universe", "imports": ["UNI-0001#kernel"]}, proposal, _chorus_effective, provider=runner)
            chorus_synthesize(root, book_id=None)  # synthesize post run as well (dedup)
            _enforce_post_chorus_gate(post, "universe")
            _log_step(7, 7, "post-chorus", "✓")
        except BookForgeError:
            _log_step(7, 7, "post-chorus", "✗")
            raise
        except Exception as exc:
            print(f"Post-chorus advisory failed (non-blocking): {exc}", file=__import__("sys").stderr)
            _log_step(7, 7, "post-chorus", "✗ (advisory)")
    # M3 summary
    arts = list(_universe_design_outputs(proposal).keys()) + ["universe/design-audit.json"]
    _log_summary(arts)
    return {**audit, "calls": len(results) + 1}


def _book_design_base_capsule(
    root: Path,
    book_id: str,
    *,
    repair_context: dict[str, object] | None = None,
    chorus_report: dict[str, object] | None = None,
) -> tuple[dict[str, object], list[str]]:
    """The designer's view of a book, and the canon it is given, built from disk.

    It used to be a local of `execute_book_design`, which meant the repair round
    could only run on the path that had just designed the book. A design that is
    already promoted and fails its audit later reaches the repair with no capsule to
    rebuild from, and the engine refused the book instead of fixing the four chapters
    the findings named. Both paths read the same world now.
    """
    book = next(row for row in list_books(root) if row["id"] == book_id)
    brief = _book_brief(root, book_id)
    obligations, relation_imports = _book_obligations(root, book_id)
    index = rebuild_indexes(root)
    context = _book_canon_context(root, book_id, index)
    worldbuilding = next((row["content"] for row in context if row["id"] == "worldbuilding.md"), None)
    imports = sorted({row["id"] for row in context if row["id"] != "worldbuilding.md"})
    chapter_imports = sorted(set(["UNI-0001#kernel", *relation_imports]))
    config = _read_json(root / "book-forge.yaml")
    repair_context = repair_context or {}
    capsule = {
            "scope": "book",
            # The brief is the author talking to the engine and may be in any language;
            # the book is written in this one. Without it the designer guesses from the
            # brief and returns forty titles in the wrong language.
            "source_language": str(config.get("source_language", "en")),
            # The context rows are summaries only, so without this the designer cannot
            # know that a voice block or an era block exists, and validation demands a
            # name it was never shown. Names cost bytes; content costs the envelope.
            "available_blocks": sorted(index["blocks"]),
            "book": book,
            "brief": brief,
            "worldbuilding": worldbuilding,
            **repair_context,
            "relations": [row for row in _read_json(root / "universe" / "relations.yaml").get("relations", []) if book_id in row.get("endpoints", [])],
            "obligations": list(obligations.values()),
            "required_output": {
                "premise": "string",
                "chapter_count": "how many chapters this book has; a number, decided in the spine and fixed from then on",
                "withheld": [
                    {
                        "id": "WH-0001",
                        "fact": "the truth, stated plainly",
                        "seen_as": "what a person living in the world experiences in its place",
                        "revealed_in": "the chapter that tells it, never CH-0001",
                        "told_by": "stable character ID of whoever says it",
                        "never_write": ["words that give the fact away and must not appear before revealed_in"],
                    }
                ],
                "entry_state": {},
                "arc": ["at least three causal turns"],
                "exit_boundary": {},
                "chapters": [
                    {
                        "id": "CH-0001",
                        "order": 1,
                        "title": "two to six words naming what the chapter is about; never the opening words of a beat, never a truncated sentence, never a chapter number or numeral prefix (order carries the sequence)",
                        "pov": "stable character ID",
                        "beats": ["causal beat"],
                        "want": "one sentence: what the POV character wants in this chapter",
                        "new_terms": [
                            {"term": "a coined word this chapter introduces", "definition": "one plain sentence defining it"}
                        ],
                        "obstacle": "one sentence: what stands in the way",
                        "turn": {"kind": "decision|loss|danger|question|reveal", "text": "how the chapter ends"},
                        "chapter_kind": None,
                        "exempt_reason": None,
                        "plants": [],
                        "reveals": [],
                        "target_words": 2000,
                        "imports": (
                            "the ids of the canon blocks this chapter depends on, taken from the context you were given: "
                            f"always {chapter_imports}, plus the POV character's #summary and #voice, plus every place the "
                            "chapter is set in, plus the era of every year its beats name: a chapter set now that remembers "
                            "an earlier year imports both eras. Whoever writes and whoever checks this chapter "
                            "sees only what you list here"
                        ),
                        "obligations": "identifiers taken from the task's obligations list and nothing else; empty when that list is empty. Your own setups go in plants and their payoffs in reveals",
                        "pivotal": None,
                    }
                ],
            },
    }
    if chorus_report:
        capsule["chorus_report"] = chorus_report
    return capsule, imports


@_step(lambda arguments: f"design book {arguments['book_id']}")
def execute_book_design(project: Path | str, book_id: str, *, provider=None, chorus_models: str | None = None, no_chorus: bool = False, no_post_chorus: bool = False, with_chorus_context: bool = False, skip_brief: bool = False) -> dict[str, object]:
    root = _project_root(project)
    runner = provider or run_opencode_role
    tasks = schedule_book_design(root, book_id)
    if all(task["state"] == "succeeded" for task in tasks):
        record = _read_json(root / "books" / book_id / "design-audit.json")
        # A blocking verdict is a job that ran, not a job that finished. Returning it
        # here left the book with no way forward that did not involve reopening a task
        # by hand: the repair rounds live further down this function and were never
        # reached again. Reopening the audit costs a re-audit, which is what the
        # caller asked for by invoking the design at all.
        # Only a clean verdict is a finished job. A blocked one has a repair to run,
        # and returning it here left the book with no way forward that did not
        # involve reopening a task by hand.
        #
        # And clean is not enough on its own: the verdict has to answer the
        # question the auditor asks today. The check for that lives further down,
        # behind this return, so it was reachable only by a verdict that was not
        # clean — which is every case where it does not matter.
        if record.get("state") == "design_clean" and record.get("question") == _auditor_question_hash():
            return {**record, "calls": 0}
        if record.get("state") == "design_clean":
            print("[canon-auditor] the stored verdict was written under a different auditor; auditing again", file=sys.stderr)
        _reopen_task(root, f"AUDIT-{book_id}")
    plan = _load_plan(root)
    design_task = next(task for task in plan["tasks"] if task["id"] == f"DESIGN-{book_id}")
    if design_task["state"] == "succeeded":
        proposal = _book_proposal_from_artifacts(root, book_id)
        voices = _fill_missing_pov_voices(root, book_id, proposal, runner)
        eras = _add_missing_era_imports(root, proposal)
        if voices or eras:
            # The contracts are already on disk here, so the imports the fill just
            # added have to be written back before anything reads them again.
            proposal = _write_book_design_outputs(root, book_id, proposal, report_drift=True)
        base_capsule, imports = _book_design_base_capsule(root, book_id)
        stored = _read_json(root / "books" / book_id / "design-audit.json") if (root / "books" / book_id / "design-audit.json").is_file() else {}
        if stored and stored.get("question") != _auditor_question_hash():
            # The auditor has changed since this verdict was written, so its findings
            # answer a question the engine no longer asks. A record from before this
            # was recorded at all has no question and is stale by the same rule.
            print("[canon-auditor] the stored verdict was written under a different auditor; auditing again", file=sys.stderr)
            _reopen_task(root, f"AUDIT-{book_id}")
            stored = {}
        elif _blocking(stored) and stored.get("design") != _audited_design(root, book_id):
            # Its findings name contracts that are no longer on disk: a repair round
            # whose re-audit never landed left them standing over the repaired book.
            print("[canon-auditor] the stored verdict judged a design that has changed since; auditing again", file=sys.stderr)
            stored = {}
        # A blocking verdict already on disk is the list to repair against. Auditing
        # first spends eleven calls to rediscover it, and the auditor does not name
        # the same chapters twice running, so the round would aim at a target that
        # moves between rounds. The re-audit still happens, at the end, to check the
        # work rather than to restate the problem.
        audit = stored if _blocking(stored) else _design_audit_record(
            root,
            f"AUDIT-{book_id}",
            {"scope": "book", "book": book_id, "proposal": proposal},
            imports,
            runner,
            f"books/{book_id}/design-audit.json",
            raise_on_blocked=False,
        )
        # Reaching the audit on this path used to cost the book its repair: it raised
        # on the first blocking finding, while the path that had just designed the
        # book handed the same findings to the designer and asked for the named
        # chapters again. A design does not deserve less help for being older.
        proposal, audit = _repair_blocked_design(root, book_id, proposal, audit, base_capsule, imports, runner)
        if _blocking(audit):
            raise BookForgeError(f"Independent design audit found blocking issues: {json.dumps(_blocking(audit), sort_keys=True)}")
        return {**audit, "calls": 1}
    if _should_brief_gate(root, "book", book_id=book_id, skip_flag=skip_brief):
        raise BookForgeError(f"brief.missing: 00-BRIEF gate blocks design book {book_id} — answer 7 questions in books/{book_id}/book-brief.json or pass --skip-brief / usa default")
    brief = _book_brief(root, book_id)
    config = _read_json(root / "book-forge.yaml")
    _chorus_default = _chorus_models_from_config(config)
    _chorus_effective = _parse_chorus_models_arg(chorus_models, _chorus_default) if chorus_models else _chorus_default
    should_chorus = (not no_chorus) and _chorus_enabled(config)
    _failures = _collect_validation_failures(plan, f"DESIGN-{book_id}", limit=5)
    if _failures:
        # Scope-aware hint: book design fails on chunk size / JSON, not tier words
        is_import_error = any("chapter.import" in str(f) for f in _failures)
        is_chunk_error = any("chunk exceeds" in str(f) or "chapters.empty" in str(f) or "not contract JSON" in str(f) for f in _failures)
        if is_import_error:
            hint = ("every chapter's imports must name ids from available_blocks in this task, and must include "
                    "UNI-0001#kernel, the POV character's #summary AND #voice, at least one PLC-* block, and the "
                    "era block for when the chapter happens; the context rows you see are summaries only, so read "
                    "the ids from available_blocks rather than assuming which blocks exist")
        elif is_chunk_error:
            hint = "emit the proposal as multiple top-level JSON objects each <15360 bytes (15KB); list keys (chapters) concatenate across objects in order; keep each object valid JSON; for 40 chapters emit e.g. one object with premise/arc/entry_state/exit_boundary and 2-3 objects with slices of chapters"
        else:
            hint = "word count is combined across summary+voice+appearance+past+want+need+flaw+wound+arc+secret joined with space (validate.py word_count with word-boundary regex); tier.*.words and tier.*.count are enforced; include tier field"
        repair_context = {"repair": {"validation_errors": _failures, "validation_error": str(_failures[0]), "hint": hint}}
    else:
        repair_context = {}
    base_capsule, imports = _book_design_base_capsule(
        root,
        book_id,
        repair_context=repair_context,
        chorus_report=_latest_chorus_report(root, f"book-{book_id}") if with_chorus_context else None,
    )
    envelope = build_envelope(
        root,
        role="designer",
        task_capsule=base_capsule,
        imports=imports,
        state={},
        tools=[],
        max_output_tokens=12288,
    )
    task_id = f"DESIGN-{book_id}"
    _log_step(1, 7, "brief gate", "✓")
    _log_step(2, 7, "chorus", "→")
    if should_chorus:
        try:
            run_chorus(root, {"scope": "book", "book": book_id, "brief": brief}, envelope, _chorus_effective, provider=_caching_runner(root, task_id, runner))
            _log_step(2, 7, "chorus", "✓")
        except Exception as exc:
            print(f"Chorus advisory failed (non-blocking): {exc}", file=sys.stderr)
            _log_step(2, 7, "chorus", "✗")
    else:
        _log_step(2, 7, "chorus", "✓ (skipped)")
    _log_step(3, 7, "designer envelope", "✓")
    _log_step(4, 7, "designer call", "→")
    claim, merged, results, chunk_telemetry = _run_book_design_chunked(root, task_id, base_capsule, imports, runner)
    result = _synthetic_chunk_result(results, merged)
    result["chunk_telemetry"] = chunk_telemetry
    _log_step(4, 7, "designer call", f"✓ ({len(chunk_telemetry)} slices)")
    _log_step(5, 7, "validate", "→")
    try:
        proposal = merged
        # The designer may only import ids that are in the index, so a POV whose
        # voice was never written cannot be imported by the book that needs it.
        # The hole is filled here, before the guard that now requires it.
        _fill_missing_pov_voices(root, book_id, proposal, runner)
        _add_missing_era_imports(root, proposal)
        findings = validate_book_design(root, book_id, proposal)
        if any(row["severity"] == "blocking" for row in findings):
            _log_step(5, 7, "validate", "✗")
            raise BookForgeError(f"Book design has blocking findings: {json.dumps(findings, sort_keys=True)}")
        _log_step(5, 7, "validate", "✓")
    except BookForgeError as exc:
        _set_attempt_failure(root, str(claim["attempt"]), block=True, reason=str(exc))
        raise
    _log_step(6, 7, "promote", "→")
    _complete_model_task(root, task_id, claim, _book_design_outputs(root, book_id, proposal), result, envelope)
    _log_step(6, 7, "promote", "✓")
    _log_step(7, 7, "audit", "→")
    audit = _design_audit_record(
        root,
        f"AUDIT-{book_id}",
        {"scope": "book", "book": book_id, "proposal": proposal},
        imports,
        runner,
        f"books/{book_id}/design-audit.json",
        raise_on_blocked=False,
    )
    proposal, audit = _repair_blocked_design(
        root, book_id, proposal, audit, base_capsule, imports, runner
    )
    if _blocking(audit):
        _log_step(7, 7, "audit", "✗")
        raise BookForgeError(
            f"Independent design audit found blocking issues: {json.dumps(audit['findings'], sort_keys=True)}"
        )
    _log_step(7, 7, "audit", "✓")
    # M2: post-design ensemble — re-read book product (arc + chapters per-chapter beats/POV)
    if (not no_chorus) and (not no_post_chorus) and _chorus_post_enabled(config):
        _log_step(7, 7, "post-chorus", "→")
        try:
            post = run_chorus_post_design(root, {"scope": "book", "book": book_id, "imports": imports}, proposal, _chorus_effective, provider=runner)
            chorus_synthesize(root, book_id=book_id)
            _enforce_post_chorus_gate(post, f"book-{book_id}")
            _log_step(7, 7, "post-chorus", "✓")
        except BookForgeError:
            _log_step(7, 7, "post-chorus", "✗")
            raise
        except Exception as exc:
            print(f"Post-chorus advisory failed (non-blocking): {exc}", file=__import__("sys").stderr)
            _log_step(7, 7, "post-chorus", "✗ (advisory)")
    arts = list(_book_design_outputs(root, book_id, proposal).keys()) + [f"books/{book_id}/design-audit.json"]
    _log_summary(arts)
    return {**audit, "calls": 2}


AUDIT_CHAPTER_DROP = ("imports", "beats")


def _audit_proposal(proposal: dict[str, object]) -> dict[str, object]:
    """What a continuity audit reads, and nothing else.

    A forty-chapter proposal made the auditor spend its whole ceiling thinking:
    input 41478 tokens, reasoning 32000, output 0. Measured field by field, the
    chapters were beats 34694 bytes, plants 17232, imports 12034, reveals 10924.
    Imports go because `validate_book_design` already owns them; beats go because
    they are the staging, and a contradiction between chapters lives in what each
    one plants, reveals and promises. An auditor that answers catches more than one
    that runs out of room.

    A beat that names a year stays, as `dated_beats`: it is checked against the
    timeline, and a date staged in a beat reached the page because no pass saw it.
    """
    chapters = []
    for chapter in proposal.get("chapters", []):
        if not isinstance(chapter, dict):
            continue
        row = {key: value for key, value in chapter.items() if key not in AUDIT_CHAPTER_DROP}
        beats = chapter.get("beats") if isinstance(chapter.get("beats"), list) else []
        dated = [str(beat) for beat in beats if _BEAT_YEAR.search(str(beat))]
        if dated:
            row["dated_beats"] = dated
        chapters.append(row)
    return {**proposal, "chapters": chapters}


MAX_DESIGN_REPAIR_ROUNDS = 2
UNIVERSE_REPAIR_VALIDATION_ATTEMPTS = 2
# A finding often turns on a choice the brief leaves open (which of two orders, who owns a
# clause, what sets a consequence off). The designer makes it; the repair never waits for
# the author, who reads the result rather than being asked for it.
REPAIR_DECIDES = (
    "when a finding turns on a choice the brief does not settle, choose the option that best serves the brief "
    "and the rest of the canon, apply it in every row involved, and do not leave it open or ask"
)
# A universe is one document the whole book rests on: a real one cleared 6 findings in two
# rounds and had one blocking left, so it gets a third.
UNIVERSE_REPAIR_ROUNDS = 3


def _blocking(audit: dict[str, object]) -> list[dict[str, object]]:
    return [row for row in audit.get("findings", []) if row.get("severity") == "blocking"]


# The repair asked for ten chapter contracts in one answer and got an empty file.
REPAIR_SLICE_SIZE = 4


def _repair_chunk(ids: list[str]) -> dict[str, object]:
    return {"category": "repair", "ids": list(ids), "part": ids[0] if len(ids) == 1 else f"{ids[0]}-{ids[-1]}"}


def _repair_slices(scope: list[str]) -> list[dict[str, object]]:
    """The chapters a round must rewrite, a few per call."""
    return [_repair_chunk(scope[index:index + REPAIR_SLICE_SIZE]) for index in range(0, len(scope), REPAIR_SLICE_SIZE)]


def _halve_repair_slice(chunk: dict[str, object]) -> list[dict[str, object]]:
    """Ask for half as many chapters. One chapter cannot be split further."""
    ids = list(chunk.get("ids") or [])
    if len(ids) <= 1:
        return []
    middle = len(ids) // 2
    return [_repair_chunk(ids[:middle]), _repair_chunk(ids[middle:])]


# Two either side: enough for a rewritten chapter to know what it is handed and what
# it must hand on, without carrying the book.
REPAIR_NEIGHBOURS = 2


def _repair_neighbourhood(proposal: dict[str, object], ids: list[str], findings: list[dict[str, object]]) -> list[dict[str, object]]:
    """The chapters one repair slice actually reasons about.

    It used to be handed a digest of every chapter it was not rewriting. Measured on
    a one-chapter repair: 34787 bytes of a 75216-byte envelope, against 2530 for the
    chapter being rewritten. Halving the slice cannot touch that, because the part
    that dominates is the part that does not shrink with the slice — and a repair
    that is refused at one chapter has nowhere left to go.

    What a slice needs is what it reasons about: the chapters its findings name, and
    the ones on either side of what it rewrites, so a promise made just before and
    collected just after still holds.
    """
    chapters = [row for row in proposal.get("chapters", []) if isinstance(row, dict)]
    orders = {str(row.get("id")): int(row.get("order") or 0) for row in chapters}
    wanted = {str(value) for finding in findings for value in finding.get("repair_scope", [])}
    for value in ids:
        centre = orders.get(value)
        if centre is None:
            continue
        wanted.update(
            str(row.get("id")) for row in chapters
            if abs(int(row.get("order") or 0) - centre) <= REPAIR_NEIGHBOURS
        )
    rewriting = set(ids)
    return _design_digest([row for row in chapters if str(row.get("id")) in wanted and str(row.get("id")) not in rewriting])


def _repair_targets(
    findings: list[dict[str, object]],
    proposal: dict[str, object],
    closed: set[str],
    timeline: set[str] | frozenset[str] = frozenset(),
) -> tuple[list[str], dict[str, str]]:
    """The chapters a repair round rewrites, and the closed ones it must reopen.

    A closed chapter's prose is on the page, so a contradiction between it and an
    open chapter is resolved in the open one. A finding that names closed chapters
    and a timeline row in `timeline` is resolved in the timeline, which moves to
    match the prose. A finding that names closed chapters only has nowhere else to
    go: the latest of them is reopened, keyed to the finding that needs it, and the
    earlier ones stand as the reader met them."""
    orders = {str(row.get("id")): int(row.get("order") or 0) for row in proposal.get("chapters", []) if isinstance(row, dict)}
    targets: set[str] = set()
    reopen: dict[str, str] = {}
    for finding in findings:
        scope = {str(value) for value in finding.get("repair_scope", [])}
        named = sorted(value for value in scope if value in orders)
        unwritten = [value for value in named if value not in closed]
        if unwritten:
            targets.update(unwritten)
        elif named and not scope & set(timeline):
            latest = max(named, key=lambda value: orders[value])
            targets.add(latest)
            reopen.setdefault(latest, str(finding.get("id")))
    return sorted(targets), reopen


def _timeline_repair_scope(root: Path, findings: list[dict[str, object]]) -> list[str]:
    """The `ERA-` and `EVT-` rows a book-audit round's findings name, among those the timeline holds."""
    rows = _timeline_rows(root)
    known = {str(row["id"]) for category in TIMELINE_CATEGORIES for row in rows[category] if row.get("id")}
    return sorted({str(value) for finding in findings for value in finding.get("repair_scope", []) if str(value) in known})


# What a closed chapter's contract tells the timeline repair: where it sits and what it stages.
_TIMELINE_CLOSED_FIELDS = ("id", "order", "title", "pov", "beats", "plants", "reveals")


def _repair_timeline_rows(root, book_id, round_number, round_dir, findings, scope, runner) -> dict[str, object]:
    """Rewrite the eras and events a book-audit finding names, and nothing else.

    Since the book audit reads the timeline (M109) it blocks on findings whose
    `repair_scope` names only `EVT-` rows: every event assigned to the first era, two
    events in the opposite order to a closed chapter. The chapter repair could not
    reach those rows, so the design halted blocked after its last round. The designer
    is asked for the named rows alone, with the same ids, none added and none removed,
    and is given the rest of the timeline and the closed chapters' contracts as facts
    that stand: a closed chapter's prose is on the page, so the timeline moves to match it.

    The rows come from `universe/timeline/`, which is what the audit read, inside the
    proposal of `universe/design.json`. Only the timeline files, the canon of the eras
    the repair rewrote and `design.json` are written: canon the author edited after the
    universe was designed stays as it is. A blocking universe finding the proposal had
    before the repair does not refuse the answer. The universe audit judged the old
    timeline, so it is due again; the book stage does not wait for it.

    Returns the call's telemetry row."""
    design_path = root / "universe" / "design.json"
    design = _read_json(design_path) if design_path.is_file() else {}
    proposal = {**{key: value for key, value in design.items() if key != "schema"}, **_timeline_rows(root)}
    tolerated = [row for row in validate_universe_design(root, proposal) if row["severity"] == "blocking"]
    chapters_dir = root / "books" / book_id / "chapters"
    closed = []
    for chapter_id in sorted(_closed_chapter_ids(root, book_id)):
        path = chapters_dir / f"{chapter_id}.json"
        if not path.is_file():
            continue
        contract = _read_json(path)
        row = {key: contract[key] for key in _TIMELINE_CLOSED_FIELDS if key in contract}
        row["eras"] = sorted({str(value).split("#", 1)[0] for value in contract.get("imports", []) if str(value).startswith("ERA-")})
        closed.append(row)
    capsule = {
        "scope": "universe",
        "chunk": {"category": "repair", "part": "timeline"},
        "repair": {
            "reason": f"the independent audit of {book_id} found blocking contradictions in the timeline",
            "findings": [row for row in findings if {str(v) for v in row.get("repair_scope", [])} & set(scope)],
            "rewrite_only": scope,
            "decide": REPAIR_DECIDES,
            "closed_chapters_stand": (
                "closed_chapters are written and their prose is on the page; where the timeline and a closed "
                "chapter disagree, change the timeline so that it agrees with the chapter"
            ),
            "answer": (
                "one JSON object {\"eras\": [...], \"events\": [...]} holding the corrected rows with the SAME ids; "
                "never add an id and never remove one; also list under \"decisions\" each choice you made ({finding, choice, rows})"
            ),
        },
        "world": {
            category: _brief_rows(
                [row for row in proposal[category] if str(row.get("id")) not in scope],
                ("id", "name", "when", "era", "order", "summary"),
            )
            for category in TIMELINE_CATEGORIES
        },
        "closed_chapters": closed,
        "rows_to_rewrite": [
            row for category in TIMELINE_CATEGORIES for row in proposal[category] if str(row.get("id")) in scope
        ],
    }
    candidate, value, answer, envelope = _ask_designer_for_rows(
        root, proposal, capsule, scope, round_dir, runner,
        label="Timeline repair", slug="repair-timeline", categories=TIMELINE_CATEGORIES, removable=False, tolerated=tolerated,
    )
    # `_universe_design_outputs` needs every category; a project whose universe was not
    # designed by the engine has only the timeline, and only the timeline is written.
    outputs = _universe_design_outputs({"kernel": [], "places": [], "factions": [], "characters": [], "style": {}, **candidate})
    written = [
        "universe/timeline/eras.yaml",
        "universe/timeline/events.yaml",
        *(f"universe/canon/eras/{row_id}.md" for row_id in scope if row_id.startswith("ERA-")),
    ]
    if design_path.is_file():
        written.append("universe/design.json")
    for path in written:
        content = outputs[path]
        _write_bytes_atomic(root / path, content.encode() if isinstance(content, str) else content)
    _record_decisions(root, "universe/design-decisions.json", round_number, value, findings)
    rebuild_indexes(root)
    _reopen_task(root, "AUDIT-UNI-0001")
    print(f"[designer] repair round {round_number} rewrote timeline rows {', '.join(scope)}", file=sys.stderr)
    return {"role": "designer", "slice": "timeline", **_chorus_telemetry(answer, envelope)}


def _repair_blocked_design(root, book_id, proposal, audit, base_capsule, imports, runner):
    """Rewrite the chapters a blocking finding names, then audit again.

    Every finding already says which chapters it touches, so stopping to ask a
    person which four chapters to fix asks them to read what the engine was told.
    Bounded: if the audit still blocks after the rounds are spent, the caller halts
    with the findings, as before.

    Sliced, because a single call asking for ten rewritten contracts against a
    34473-token envelope returned an empty file. Each slice carries only the
    findings that name its chapters; a slice that comes back unusable is halved and
    asked again, and one that cannot be halved raises rather than returning as
    though the repair had nothing to do — which is how the empty answer was read.

    A finding that names `ERA-` or `EVT-` rows has them rewritten first, in the same
    round (`_repair_timeline_rows`), so the chapter repair and the re-audit read the
    corrected timeline; a round whose findings name only timeline rows runs too. A
    finding that names neither a chapter nor a timeline row is left for the caller.
    """
    for round_number in range(1, MAX_DESIGN_REPAIR_ROUNDS + 1):
        findings = _blocking(audit)
        if not findings:
            return proposal, audit
        chapters = {str(row["id"]): row for row in proposal.get("chapters", [])}
        timeline_scope = _timeline_repair_scope(root, findings)
        targets, reopen = _repair_targets(findings, proposal, _closed_chapter_ids(root, book_id), set(timeline_scope))
        if not targets and not timeline_scope:
            return proposal, audit
        # Written and staying written for this round: never asked for, never taken back.
        closed = sorted(_closed_chapter_ids(root, book_id) - set(reopen))
        # What the design wrote before this round is its own commit; the round is the next.
        _commit_step_so_far()
        _log_step(7, 7, f"audit repair {round_number}/{MAX_DESIGN_REPAIR_ROUNDS} on {', '.join([*timeline_scope, *targets])}", "→")
        round_dir = root / ".book-forge" / "repairs" / book_id / f"round-{round_number}"
        round_dir.mkdir(parents=True, exist_ok=True)
        spine = {key: value for key, value in proposal.items() if key != "chapters"}
        rewritten: dict[str, object] = {}
        advisors: list[dict[str, object]] = []
        round_decisions: list[object] = []
        if timeline_scope:
            advisors.append(_repair_timeline_rows(root, book_id, round_number, round_dir, findings, timeline_scope, runner))
        # The chapters are rewritten against the timeline as it now stands, as the audit reads it.
        timeline = _audit_timeline(root)
        pending = _repair_slices(targets)
        while pending:
            chunk = pending.pop(0)
            ids = list(chunk["ids"])
            slug = str(chunk["part"])
            slice_findings = [row for row in findings if set(str(v) for v in row.get("repair_scope", [])) & set(ids)]
            repair_capsule = {
                "reason": "the independent canon audit found blocking contradictions",
                "findings": slice_findings,
                "rewrite_only": ids,
                "decide": REPAIR_DECIDES,
            }
            if closed:
                repair_capsule["closed_chapters"] = closed
            if chunk.get("correction"):
                repair_capsule["correction"] = chunk["correction"]
            capsule = {
                **base_capsule,
                "chunk": {"category": "repair", "part": slug},
                "spine": spine,
                "written_so_far": [
                    {**row, "closed": True} if str(row.get("id")) in closed else row
                    for row in _repair_neighbourhood(proposal, ids, slice_findings)
                ],
                "repair": repair_capsule,
                "chapters_to_rewrite": [chapters[value] for value in ids],
            }
            if timeline["eras"] or timeline["events"]:
                capsule["timeline"] = timeline
            repair_envelope = build_envelope(
                root, role="designer", task_capsule=capsule, imports=imports, state={}, tools=[], max_output_tokens=12288
            )
            _write_bytes_atomic(round_dir / f"envelope-repair-{slug}.json", repair_envelope["bytes"])
            try:
                repaired = runner("designer", repair_envelope, round_dir)
            except ProviderProducedNothing as timeout:
                # Nothing accepted, nothing paid for: the same event as an answer
                # that will not parse, and the halving below is what handles it.
                print(f"[designer] repair {slug}: {timeout}", file=sys.stderr)
                repaired = {"text": ""}
            else:
                advisors.append({"role": "designer", "slice": slug, **_chorus_telemetry(repaired, repair_envelope)})
            _write_bytes_atomic(round_dir / f"raw-repair-{slug}.txt", str(repaired.get("text", "")).encode())
            try:
                value = _parse_chunked_contract(str(repaired.get("text", "")), max_bytes=12288 * 4)
                rows = {str(row["id"]): row for row in value.get("chapters", []) if isinstance(row, dict) and row.get("id")}
            except BookForgeError:
                rows = {}
            returned_closed = sorted(key for key in rows if key in closed)
            if returned_closed:
                for key in returned_closed:
                    rows.pop(key)
                print(f"[designer] repair {slug} returned closed {', '.join(returned_closed)}; kept as written", file=sys.stderr)
            if not rows:
                halves = _halve_repair_slice(chunk)
                if not halves:
                    _write_json(
                        round_dir / "repair-telemetry.json",
                        {"schema": 1, "book": book_id, "round": round_number, "advisors": advisors},
                    )
                    raise BookForgeError(f"Design repair for {slug} produced no usable answer after halving to one chapter")
                print(
                    f"[designer] repair {slug} returned no answer; splitting into "
                    f"{', '.join(str(half['part']) for half in halves)}",
                    file=sys.stderr,
                )
                pending = halves + pending
                continue
            moved = sorted(
                f"{key} was sent at order {chapters[key].get('order')} and came back at order {row.get('order')}"
                for key, row in rows.items()
                if key in chapters and row.get("order") != chapters[key].get("order")
            )
            if moved:
                # The designer's instinct is right — the event does belong earlier —
                # but a chapter cannot move: ids carry the reading order, other
                # chapters point at these by id, and the writer is handed its past by
                # id. Ask again for the same fix expressed as an exchange of content.
                if chunk.get("correction"):
                    raise BookForgeError(f"Design repair for {slug} renumbered chapters twice: {'; '.join(moved)}")
                print(f"[designer] repair {slug} renumbered chapters; asking again in place", file=sys.stderr)
                pending = [{**chunk, "correction": {
                    "problem": moved,
                    "rule": "every chapter keeps the id and the order it was given",
                    "instead": "exchange what the chapters contain, so the earlier chapter carries the earlier event and both keep their number",
                }}] + pending
                continue
            long_beats = sorted(
                f"{key} has a beat of {len(str(beat))} characters"
                for key, row in rows.items() if isinstance(row.get("beats"), list)
                for beat in row["beats"] if len(str(beat)) > _MAX_BEAT_CHARACTERS
            )
            if long_beats:
                if chunk.get("correction"):
                    raise BookForgeError(f"Design repair for {slug} returned over-long beats twice: {'; '.join(long_beats)}")
                print(f"[designer] repair {slug} returned over-long beats; asking again", file=sys.stderr)
                pending = [{**chunk, "correction": {
                    "problem": long_beats,
                    "rule": f"a beat stays under {_MAX_BEAT_CHARACTERS} characters",
                    "instead": "split the long beat into two shorter beats, or cut it to the action the writer must stage",
                }}] + pending
                continue
            # An import the universe has no block for is a designer slip, not a design
            # decision: drop it here and say so, instead of failing the whole round.
            known = set(rebuild_indexes(root)["blocks"])
            for key, row in rows.items():
                if isinstance(row.get("imports"), list):
                    gone = [value for value in row["imports"] if isinstance(value, str) and value not in known]
                    if gone:
                        row["imports"] = [value for value in row["imports"] if value not in gone]
                        print(f"[designer] repair dropped unknown imports from {key}: {', '.join(gone)}", file=sys.stderr)
            rewritten.update(rows)
            round_decisions.extend(value.get("decisions", []) if isinstance(value.get("decisions"), list) else [])
        # The repair runs outside the DAG, like a chorus round: its own attempt is
        # already promoted, so its cost is recorded beside it and folded into the
        # report rather than being lost.
        _write_json(
            round_dir / "repair-telemetry.json",
            {"schema": 1, "book": book_id, "round": round_number, "advisors": advisors},
        )
        proposal = {**proposal, "chapters": [rewritten.get(str(row.get("id")), row) for row in proposal.get("chapters", [])]}
        eras = _add_missing_era_imports(root, proposal)
        blocking_findings = [row for row in validate_book_design(root, book_id, proposal) if row["severity"] == "blocking"]
        if blocking_findings:
            raise BookForgeError(f"Repaired design has blocking findings: {json.dumps(blocking_findings, sort_keys=True)}")
        if rewritten or eras:
            # A round that rewrote only the timeline leaves the book's files as they are,
            # unless a date it moved gives a chapter an era to import.
            proposal = _write_book_design_outputs(root, book_id, proposal, reopened=set(reopen))
        _record_decisions(root, f"books/{book_id}/design-decisions.json", round_number, {"decisions": round_decisions}, findings)
        for chapter_id, finding_id in sorted(reopen.items()):
            if chapter_id not in rewritten:
                continue
            # Its contract now says something its prose does not, so the prose goes and
            # the chapter is drafted again from the repaired contract.
            reset_book(root, book_id, scope="prose", chapter=chapter_id, confirm=True)
            print(
                f"[designer] repair round {round_number} reopened {chapter_id}: only its prose can answer "
                f"{finding_id}, so it will be drafted again",
                file=sys.stderr,
            )
        # The proposal changed, so the audit that judged the old one is stale and the
        # task is genuinely due again — and what it was told is stale with it, or the
        # remembered verdict would answer a question the repair has just moved.
        _reopen_task(root, f"AUDIT-{book_id}")
        touched = sorted(
            int(row.get("order") or 0)
            for row in proposal.get("chapters", [])
            if str(row.get("id")) in rewritten
        )
        if timeline_scope:
            # Every pass carries the timeline, so no remembered pass was asked today's question.
            forgotten = _forget_task_calls(root, f"AUDIT-{book_id}")
            if forgotten:
                print(
                    f"[designer] repair round {round_number}: forgot {forgotten} audit passes, all of which read the timeline",
                    file=sys.stderr,
                )
        else:
            forgotten = _forget_task_calls(root, f"AUDIT-{book_id}", touching=touched)
            if forgotten:
                print(
                    f"[designer] repair round {round_number}: forgot {forgotten} audit passes that chapters "
                    f"{', '.join(str(order) for order in touched)} can reach",
                    file=sys.stderr,
                )
        audit = _design_audit_record(
            root,
            f"AUDIT-{book_id}",
            {"scope": "book", "book": book_id, "proposal": proposal},
            imports,
            runner,
            f"books/{book_id}/design-audit.json",
            raise_on_blocked=False,
        )
        _commit_step_so_far(f"design repair {book_id} round {round_number}")
    return proposal, audit

def _reopen_task(root: Path, task_id: str) -> None:
    """Return a completed task to the frontier because its input changed."""
    plan = _load_plan(root)
    task = next((row for row in plan["tasks"] if str(row["id"]) == task_id), None)
    if task is None:
        return
    task["state"] = "pending"
    task.pop("attempt", None)
    task.pop("execution_receipt", None)
    _save_plan(root, plan)
    render_plan(root)


_CONTRACT_ONLY_FIELDS = frozenset({"schema", "book", "withheld"})


def _hold_closed_contracts(
    root: Path, book_id: str, proposal: dict[str, object], reopened: set[str], report_drift: bool
) -> tuple[dict[str, object], dict[str, dict[str, object]]]:
    """The proposal with each closed chapter's row set to its contract, and the contracts to write.

    A closed chapter's prose was drafted from the contract on disk, so the contract keeps every
    field it has and only its imports grow. Its outline row takes the contract's fields and keeps
    what only the outline carries. A chapter in `reopened` is written from the proposal."""
    chapters_dir = root / "books" / book_id / "chapters"
    held = _closed_chapter_ids(root, book_id) - reopened
    disk: dict[str, dict[str, object]] = {}
    for chapter_id in sorted(held):
        path = chapters_dir / f"{chapter_id}.json"
        if path.is_file():
            disk[chapter_id] = _read_json(path)
    _, relation_imports = _book_obligations(root, book_id)
    rows: list[dict[str, object]] = []
    contracts: dict[str, dict[str, object]] = {}
    drifted: list[str] = []
    for row in proposal["chapters"]:
        chapter_id = str(row.get("id"))
        contract = disk.get(chapter_id)
        if contract is None:
            rows.append(row)
            path = chapters_dir / f"{chapter_id}.json"
            if report_drift and path.is_file():
                other = _read_json(path)
                if any(key != "imports" and key in other and other[key] != value for key, value in row.items()):
                    drifted.append(chapter_id)
            continue
        on_disk = [value for value in contract.get("imports", []) if isinstance(value, str)]
        added = sorted({*row.get("imports", []), *relation_imports} - set(on_disk))
        kept = {**contract, "imports": on_disk + added}
        contracts[chapter_id] = kept
        synced = {key: value for key, value in row.items() if key not in _OUTLINE_SYNCED_FIELDS or key in kept}
        synced.update({key: value for key, value in kept.items() if key not in _CONTRACT_ONLY_FIELDS})
        rows.append(synced)
    if drifted:
        print(f"[designer] outline and contract disagreed for {', '.join(sorted(drifted))}; wrote the outline's", file=sys.stderr)
    return {**proposal, "chapters": rows}, contracts


def _write_book_design_outputs(
    root: Path, book_id: str, proposal: dict[str, object], *, reopened: set[str] | frozenset[str] = frozenset(), report_drift: bool = False
) -> dict[str, object]:
    """Rewrite the promoted design artifacts after a repair round or an import fill.

    Closed chapters keep their contracts (see `_hold_closed_contracts`); `reopened` names the
    ones a repair round rewrites on purpose. Returns the proposal as written, so the audit
    that follows reads the closed chapters as they stand on disk."""
    live = _reader_state_is_live(root, book_id)
    proposal, kept = _hold_closed_contracts(root, book_id, proposal, set(reopened), report_drift)
    for path, value in _book_design_outputs(root, book_id, proposal).items():
        if live and path.endswith("/reader-state.md"):
            continue
        chapter = re.fullmatch(rf"books/{re.escape(book_id)}/chapters/(CH-\d{{4}})\.json", path)
        if chapter and chapter.group(1) in kept:
            if _read_json(root / path) == kept[chapter.group(1)]:
                continue
            value = _json_bytes(kept[chapter.group(1)])
        _write_bytes_atomic(root / path, value.encode() if isinstance(value, str) else value)
    rebuild_indexes(root)
    return proposal


def _parse_contract_json(text_value: str) -> dict[str, object]:
    stripped = text_value.strip()
    if stripped.startswith("```"):
        lines = stripped.splitlines()
        if len(lines) >= 3 and lines[-1].strip() == "```":
            stripped = "\n".join(lines[1:-1])
            if stripped.lstrip().startswith("json\n"):
                stripped = stripped.lstrip()[5:]
    start = stripped.find("{")
    if start < 0:
        raise MalformedAnswer("Model output contains no JSON object")
    try:
        value, _ = json.JSONDecoder(strict=False).raw_decode(stripped[start:])
    except json.JSONDecodeError as exc:
        raise MalformedAnswer(f"Model output is not contract JSON: {exc}") from exc
    if not isinstance(value, dict):
        raise MalformedAnswer("Model output contract must be an object")
    return value


def _parse_chunked_contract(text_value: str, *, max_bytes: int = DESIGN_CHUNK_MAX_BYTES) -> dict[str, object]:
    """Parse a designer response that may contain multiple top-level JSON
    objects — one per category (M1 per-chunk generation) — and merge them
    into a single proposal.

    Each top-level object is treated as a chunk and must stay below
    DESIGN_CHUNK_MAX_BYTES (M1). List keys are concatenated in order (e.g.
    characters emitted in two sub-chunks L1+L2 / L3+L4), dict keys are
    shallow-updated, and scalar keys take the last non-conflicting value.
    A single monolithic object is also accepted but is still size-checked.
    """
    stripped = text_value.strip()
    if stripped.startswith("```"):
        lines = stripped.splitlines()
        if len(lines) >= 3 and lines[-1].strip() == "```":
            stripped = "\n".join(lines[1:-1])
            if stripped.lstrip().startswith("json\n"):
                stripped = stripped.lstrip()[5:]
    start = stripped.find("{")
    if start < 0:
        raise BookForgeError("Model output contains no JSON object")
    decoder = json.JSONDecoder(strict=False)
    merged: dict[str, object] = {}
    pos = start
    found = 0
    length = len(stripped)
    while pos < length:
        pos = stripped.find("{", pos)
        if pos < 0:
            break
        try:
            value, end = decoder.raw_decode(stripped, pos)
        except json.JSONDecodeError:
            # Not a JSON object here (e.g. prose brace); keep scanning.
            pos += 1
            continue
        if not isinstance(value, dict):
            raise BookForgeError("Model output contract must be an object")
        found += 1
        chunk_size = len(json.dumps(value, ensure_ascii=False))
        if chunk_size > max_bytes:
            raise BookForgeError(f"Design chunk exceeds {max_bytes} bytes: {chunk_size}")
        # Accept both direct category keys and the labeled form
        # {"_contract": "kernel", "rows": [...]}.
        contract = value.get("_contract")
        if isinstance(contract, str) and "rows" in value and contract not in value:
            value = {contract: value["rows"]}
        for key, chunk_value in value.items():
            if key in merged and isinstance(merged[key], list) and isinstance(chunk_value, list):
                merged[key] = merged[key] + chunk_value
            else:
                merged[key] = chunk_value
        pos = end
    if found == 0:
        raise BookForgeError("Model output contains no JSON object")
    return merged


# A numbering marker needs its separator, so "Six Spoke, and the Sky Screamed" is a
# title while "III — Six Spoke..." and "Chapter Two — ..." are numbering.
_TITLE_NUMBERING = re.compile(r"^(?:[Cc]hapter\s+\S+|[IVXLCDM]+|\d+)\s*[—–:.)-]\s*\S")


def _invented_title_problem(contract: dict[str, object], prose: str) -> str | None:
    """Hold the writer to the title rule when there is no contract title to fall back on.

    `_with_contract_heading` repairs a heading only when the contract names one,
    and the design-time guard never sees this chapter again, so a chapter designed
    without a title takes whatever the writer invents with nothing behind it."""
    if str(contract.get("title") or "").strip():
        return None
    first = prose.lstrip().split("\n", 1)[0]
    if not first.startswith("#"):
        return "Writer output has no chapter title line"
    heading = first.lstrip("# ").strip()
    if not heading:
        return "Writer output has an empty chapter title"
    if _TITLE_NUMBERING.match(heading):
        return f"Invented title carries a numbering prefix: {heading!r}"
    if _title_is_beat_prefix({"title": heading, "beats": contract.get("beats", [])}):
        return f"Invented title repeats the opening of a beat: {heading!r}"
    return None


def _never_write_hit(word: str, prose: str) -> bool:
    if word == word.lower():
        return bool(re.search(rf"\b{re.escape(word)}\b", prose, re.IGNORECASE))
    spellings = "|".join(re.escape(value) for value in dict.fromkeys((word, word.upper())))
    return bool(re.search(rf"\b(?:{spellings})\b", prose))


def _withheld_leak(contract: dict[str, object], prose: str) -> dict[str, object] | None:
    """The one mechanical check standing behind a withheld fact.

    The truth is in the canon every chapter imports — LAW-0001 states a whole
    Landing in one sentence — so cutting `fact` out of the contract removes the
    temptation, not the knowledge, and a prompt rule is otherwise the only thing
    between it and the page. A withheld row may name the words that give it away.
    Before the chapter that reveals it, any of those words in the prose fails the
    draft, and the writer is told which one it used.
    """
    rows = contract.get("withheld")
    if not isinstance(rows, list):
        return None
    for row in rows:
        if not isinstance(row, dict) or row.get("status") != "withheld":
            continue
        words = [str(word).strip() for word in (row.get("never_write") or []) if str(word).strip()]
        # A word the author capitalised is a name and is matched as written, plus
        # its all-caps rendering for headings and epigraphs; an all-lowercase word
        # is matched in any case. Without the distinction the entry `Earth` also
        # rejects the earth under a character's feet, sending a correct chapter
        # back to be written again.
        found = sorted(word for word in words if _never_write_hit(word, prose))
        if found:
            return {"id": row.get("id"), "revealed_in": row.get("revealed_in"), "words": ", ".join(found)}
    return None


# A character of dialogue in `_narration`: every one is replaced by it, so offsets
# into the narration are offsets into the paragraph.
DIALOGUE_MASK = "\x00"


def _narration(paragraph: str) -> str:
    """`paragraph` with its dialogue masked: every character within straight or curly
    double quotes, the quotes included, becomes DIALOGUE_MASK.

    A quote still open at the end of the paragraph runs to its end, as a speech that
    continues into the next paragraph does.
    """
    out: list[str] = []
    inside = False
    for character in paragraph:
        if character == "“":
            inside = True
        elif character == "”":
            inside = False
        elif character == '"':
            inside = not inside
        else:
            out.append(DIALOGUE_MASK if inside else character)
            continue
        out.append(DIALOGUE_MASK)
    return "".join(out)


def _prose_sentences(prose: str) -> list[tuple[str, str]]:
    """Every sentence of the prose's paragraphs, exactly as written, beside its narration.

    Headings and scene breaks hold none. A sentence ends at `.`, `!`, `?` or `…` in
    the narration, with any closing marks after it, before a space or the end of the
    paragraph; a full stop inside dialogue ends nothing, so a line of dialogue stays
    in the sentence around it.
    """
    rows: list[tuple[str, str]] = []
    for block in re.split(r"\n\s*\n", prose):
        text = block.strip()
        if not text or text.startswith("#") or re.fullmatch(r"[*\s]+|-{3,}", text):
            continue
        masked = _narration(text)
        start = 0
        for match in re.finditer(r"[.!?…]+[)\]’'*_]*(?=\s|$)", masked):
            if text[start : match.end()].strip():
                rows.append((text[start : match.end()].strip(), masked[start : match.end()].strip()))
            start = match.end()
        if text[start:].strip():
            rows.append((text[start:].strip(), masked[start:].strip()))
    return rows


# The model's own correction left in the prose (M106): "sixteen floors below—Wait,
# no, fourteen", "November 14—no, that was later". Measured on one bench of six
# drafts, one carried two. In narration only; a character may correct themself in a
# line of dialogue. `Wait:` counts inside a sentence, not opening one.
SELF_CORRECTION_MARKERS = (
    re.compile(r"(?:—|--)\s?Wait\b"),
    re.compile(r"\bWait, no\b"),
    re.compile(r"(?:—|--)\s?[Nn]o, that was\b"),
)
SELF_CORRECTION_REFUSAL = "Writer output corrects itself in its narration"


def _self_corrections(prose: str) -> list[str]:
    """The sentences whose narration holds a self-correction marker, as written."""
    found: list[str] = []
    for sentence, narration in _prose_sentences(prose):
        inside = any(
            narration[: match.start()].replace(DIALOGUE_MASK, "").strip(" \t\n*_‘’'(")
            for match in re.finditer(r"\bWait:", narration)
        )
        if inside or any(marker.search(narration) for marker in SELF_CORRECTION_MARKERS):
            found.append(sentence)
    return found


def validate_writer_output(contract: dict[str, object], text_value: str) -> dict[str, object]:
    value = _parse_contract_json(text_value)
    prose = value.get("prose_markdown")
    if not isinstance(prose, str) or not prose.strip():
        raise BookForgeError("Writer output has no prose_markdown")
    if not isinstance(value.get("beat_map"), list) or len(value["beat_map"]) < len(contract.get("beats", [])):
        raise BookForgeError("Writer output has an incomplete beat map")
    if not isinstance(value.get("consequences"), list):
        raise BookForgeError("Writer output has no consequence disclosure")
    if re.search(r"\b(?:TODO|TBD)\b|\[(?:INSERT|PLACEHOLDER)[^]]*\]", prose, re.IGNORECASE):
        raise BookForgeError("Writer output contains a placeholder")
    leak = _withheld_leak(contract, prose)
    if leak:
        raise BookForgeError(
            f"Prose uses what {leak['id']} withholds until {leak['revealed_in']}: {leak['words']}. "
            "Write what the people notice and do instead; the reader is not told this yet"
        )
    title_problem = _invented_title_problem(contract, prose)
    if title_problem:
        raise BookForgeError(title_problem)
    words = len(re.findall(r"\b[\w’'-]+\b", prose, re.UNICODE))
    target = int(contract["target_words"])
    lower = max(1, int(target * 0.70))
    upper = int(target * 1.40)
    if not lower <= words <= upper:
        raise BookForgeError(f"Writer output word count {words} is outside {lower}..{upper}")
    # Last, so that a refusal for it means every other gate passed: the sequence
    # check compares how many there are before and after an edit.
    corrections = _self_corrections(prose)
    if corrections:
        quoted = "; ".join(f'"{" ".join(sentence.split())}"' for sentence in corrections)
        raise BookForgeError(
            f"{SELF_CORRECTION_REFUSAL}: {quoted}. Write the fact once, as it is, with no trace of the correction"
        )
    value["word_count"] = words
    return value


# `opencode run` truncates every line of an attached file at 2000 characters, and a
# compact envelope is one line, so a role would receive its first 2000 characters and
# never see its own task. Indenting does not save it: JSON escapes the newlines inside
# a canon block, so an 85 KB markdown value stays on one line however the document is
# formatted. The wire rendering below bounds every line for any content whatsoever.
WIRE_MAX_LINE = 1200
WIRE_CHUNK = 700
WIRE_CHUNK_KEY = "__chunks__"
# `opencode run` also truncates a whole attachment at about 50 KB, and JSON keys are
# serialised in sorted order, so on a large envelope `task` — the contract — is exactly
# what gets cut. The envelope is therefore delivered in as many parts as it needs,
# smallest first, so the contract always arrives in the first one.
WIRE_MAX_ATTACHMENT = 36000
WIRE_PROMPT = (
    "Process the attached envelope and return the requested output contract. "
    "The envelope may arrive split across several attached files: merge them in the "
    "order given — later objects add keys, and values that are lists concatenate. "
    f'A value written as {{"{WIRE_CHUNK_KEY}": ["...", "..."]}} is one string split for '
    "transport: concatenate its parts in order, adding nothing between them."
)


def _wire_split(value: str, chunk: int) -> list[str]:
    """Cut a string into pieces of at most `chunk` characters, preferring a cut just
    after a newline so the pieces read as the lines they already are. Concatenating
    the pieces returns the original exactly — no separator is introduced."""
    pieces: list[str] = []
    start = 0
    while start < len(value):
        end = min(start + chunk, len(value))
        if end < len(value):
            newline = value.rfind("\n", start + 1, end + 1)
            if newline > start:
                end = newline + 1
        pieces.append(value[start:end])
        start = end
    return pieces


def _wire_encode(value: object, chunk: int) -> object:
    if isinstance(value, str):
        if len(value) <= chunk:
            return value
        return {WIRE_CHUNK_KEY: _wire_split(value, chunk)}
    if isinstance(value, list):
        return [_wire_encode(row, chunk) for row in value]
    if isinstance(value, dict):
        return {key: _wire_encode(row, chunk) for key, row in value.items()}
    return value


def _wire_decode(value: object) -> object:
    if isinstance(value, dict):
        if set(value) == {WIRE_CHUNK_KEY} and isinstance(value[WIRE_CHUNK_KEY], list):
            return "".join(str(part) for part in value[WIRE_CHUNK_KEY])
        return {key: _wire_decode(row) for key, row in value.items()}
    if isinstance(value, list):
        return [_wire_decode(row) for row in value]
    return value


def _wire_merge(base: object, part: object) -> object:
    """Merge one transport part into the whole. Inverse of `_wire_partition`."""
    if isinstance(base, dict) and isinstance(part, dict):
        if WIRE_CHUNK_KEY in base and WIRE_CHUNK_KEY in part:
            return {WIRE_CHUNK_KEY: list(base[WIRE_CHUNK_KEY]) + list(part[WIRE_CHUNK_KEY])}
        merged = dict(base)
        for key, value in part.items():
            merged[key] = _wire_merge(merged[key], value) if key in merged else value
        return merged
    if isinstance(base, list) and isinstance(part, list):
        return base + part
    return part


def _wire_partition(value: object, budget: int) -> list[object]:
    """Split a structure into parts that each serialise under `budget`.

    Smallest first: a dict emits everything that already fits in one part before it
    descends into the keys that do not, so the contract is never in the tail. Merging
    the parts in order returns the original.
    """
    if _wire_size(value) <= budget:
        return [value]
    if isinstance(value, dict):
        if WIRE_CHUNK_KEY in value and isinstance(value[WIRE_CHUNK_KEY], list):
            return [{WIRE_CHUNK_KEY: piece} for piece in _wire_group(value[WIRE_CHUNK_KEY], budget)]
        small = {key: item for key, item in value.items() if _wire_size({key: item}) <= budget}
        parts: list[object] = []
        for group in _wire_group([{key: item} for key, item in sorted(small.items())], budget):
            merged: dict[str, object] = {}
            for row in group:
                merged.update(row)
            if merged:
                parts.append(merged)
        for key, item in value.items():
            if key in small:
                continue
            parts.extend({key: piece} for piece in _wire_partition(item, budget))
        return parts or [value]
    if isinstance(value, list):
        parts = []
        for group in _wire_group(value, budget):
            parts.extend([group] if _wire_size(group) <= budget or len(group) == 1 else [[row] for row in group])
        return parts or [value]
    return [value]


def _wire_hoist_contract(parts: list[object]) -> list[object]:
    """Pull the small head of the task into the first part.

    Every part is attached and every part arrives, but the first one is what a reader
    sees first, and it should be the one that says what to do rather than the bulk of
    the worldbuilding.
    """
    if len(parts) < 2 or not isinstance(parts[0], dict):
        return parts
    for index in range(1, len(parts)):
        candidate = parts[index]
        if not isinstance(candidate, dict) or set(candidate) != {"task"}:
            continue
        rest = parts[1:index] + parts[index + 1:]
        merged = _wire_merge(parts[0], candidate)
        if _wire_size(merged) <= WIRE_MAX_ATTACHMENT:
            return [merged] + rest
        # The head did not fit beside the canon context. The context is bulk and the
        # contract is not, so the context moves out and the contract stays first.
        head = {key: value for key, value in parts[0].items() if key != "context"}
        evicted = {key: value for key, value in parts[0].items() if key == "context"}
        merged = _wire_merge(head, candidate)
        if evicted and _wire_size(merged) <= WIRE_MAX_ATTACHMENT:
            return [merged, evicted] + rest
        break
    return parts


def _wire_size(value: object) -> int:
    return len(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=1))


def _wire_group(rows: list, budget: int) -> list[list]:
    """Greedily pack rows into groups that each serialise under `budget`."""
    groups: list[list] = []
    current: list = []
    for row in rows:
        candidate = current + [row]
        if current and _wire_size(candidate) > budget:
            groups.append(current)
            current = [row]
        else:
            current = candidate
    if current:
        groups.append(current)
    return groups


def _wire_attachments(payload: object, directory: Path) -> list[Path]:
    """Write the envelope as one or more attachments, contract first.

    The parts are decoded and merged back before the call; a rendering that does not
    reproduce the canonical payload is refused rather than sent.
    """
    encoded = json.loads(_wire_bytes(payload).decode())
    # Wrapping a piece back under its key costs bytes the recursion did not budget
    # for, so the split is verified and the budget halved until every part fits.
    budget = WIRE_MAX_ATTACHMENT
    while True:
        parts = _wire_partition(encoded, budget)
        if all(_wire_size(part) <= WIRE_MAX_ATTACHMENT for part in parts) or budget <= 512:
            break
        budget = max(512, budget // 2)
    parts = _wire_hoist_contract(parts)
    oversized = [part for part in parts if _wire_size(part) > WIRE_MAX_ATTACHMENT]
    if oversized:
        # One indivisible value is larger than a single attachment. Refusing is the
        # honest answer: sending it means the provider silently truncates it.
        raise BookForgeError(
            f"Envelope holds a single value of {_wire_size(oversized[0])} bytes that cannot be split "
            f"below the {WIRE_MAX_ATTACHMENT}-byte attachment limit; shorten it at the source"
        )
    rebuilt: object = {}
    for part in parts:
        rebuilt = _wire_merge(rebuilt, part)
    if _wire_decode(rebuilt) != payload:
        raise BookForgeError("Wire attachments do not merge back to the canonical envelope")
    paths: list[Path] = []
    for index, part in enumerate(parts, 1):
        name = "envelope.wire.json" if len(parts) == 1 else f"envelope.wire.part{index:02d}.json"
        path = directory / name
        _write_bytes_atomic(path, (json.dumps(part, ensure_ascii=False, sort_keys=True, indent=1) + "\n").encode())
        paths.append(path)
    return paths


def _wire_bytes(payload: object) -> bytes:
    """Render an envelope so that no line can exceed WIRE_MAX_LINE.

    A chunk is measured in source characters, but a line is measured after JSON
    escaping, and an escape can double a character. So the rendering is checked and
    the chunk halved until it holds — the loop terminates because a one-character
    chunk serialises to a bounded line.
    """
    chunk = WIRE_CHUNK
    while True:
        rendered = json.dumps(_wire_encode(payload, chunk), ensure_ascii=False, sort_keys=True, indent=1) + "\n"
        if max((len(line) for line in rendered.split("\n")), default=0) <= WIRE_MAX_LINE or chunk <= 1:
            break
        chunk = max(1, chunk // 2)
    decoded = _wire_decode(json.loads(rendered))
    if decoded != payload:
        raise BookForgeError("Wire envelope does not decode back to the canonical envelope")
    return rendered.encode()


def run_opencode_role(
    role: str, envelope: dict[str, object], attempt_dir: Path, variant: str | None = None, model: str | None = None,
) -> dict[str, object]:
    # Chorus advisors are allowed despite not being in ROLE_SPECS.
    if (
        role not in ROLE_SPECS
        and role not in CHORUS_ADVISOR_SPECS
        and role not in CANDIDATE_MODELS
        and role != CHORUS_SYNTHESIZER_AGENT
    ):
        raise BookForgeError(f"Role cannot run headlessly: {role}")
    if role in ROLE_SPECS and ROLE_SPECS[role][0] not in {"all", "primary"}:
        raise BookForgeError(f"Role cannot run headlessly: {role}")
    root = _project_root_from(attempt_dir)
    binary = _opencode_binary()
    _verify_opencode_cli(binary)
    environment = _opencode_environment()
    def probe_agent() -> subprocess.CompletedProcess:
        return _run_opencode_process(
            [binary, "--pure", "debug", "agent", role],
            cwd=root,
            env=environment,
            timeout=OPENCODE_PROBE_TIMEOUT,
            what=f"agent probe for {role}",
        )

    resolved_result = probe_agent()
    if resolved_result.returncode != 0 and not (root / ".opencode" / "agents" / f"{role}.md").is_file():
        # `.opencode/agents/` is written when a project is created and never again,
        # so a role added to the engine afterwards reaches an existing universe only
        # through `runtime sync` — and nothing runs it. The `locale-reader` shipped
        # with a prompt, a budget and seven tests, and landfall's first translation
        # after it dispatched a role the project could not resolve. Regenerating from
        # config is the same operation `runtime sync` performs, so the state stays
        # reproducible and nothing here is written by hand. Guarded on the file being
        # absent: an opencode that is broken for another reason must not make every
        # call rewrite the runtime.
        print(f"[{role}] the project has no agent for this role; regenerating its runtime from config", file=sys.stderr)
        sync_runtime(root)
        resolved_result = probe_agent()
    if resolved_result.returncode != 0:
        raise BookForgeError(f"OpenCode could not resolve agent {role}: {resolved_result.stderr.strip()}")
    resolved = json.loads(resolved_result.stdout)
    resolved_model = resolved.get("model", {})
    expected_model_id, expected_variant = _expected_pin(role, _project_config(root))
    if (
        resolved.get("name") != role
        or resolved_model.get("providerID") != "openrouter"
        or resolved_model.get("modelID") != expected_model_id
        or resolved.get("variant") != expected_variant
    ):
        raise BookForgeError(
            f"OpenCode resolves {role} to "
            f"{resolved_model.get('providerID')}/{resolved_model.get('modelID')} variant "
            f"{resolved.get('variant')}, but book-forge pins {expected_model_id} variant "
            f"{expected_variant}. The project's .opencode/agents are stale — run "
            "`book-forge runtime sync` to regenerate them"
        )
    # The role's declared budget, made real. Until now `max_output_tokens` was a
    # number written into the payload and read by the model as advice, while the
    # request always asked the provider for 32000 whatever the role declared — so
    # a model could spend the whole ceiling reasoning and have nothing left to
    # write, which is how the technical editor and the translation critic failed
    # all night. The override is the provider's own default plus this role's
    # budget, because the cap is shared between reasoning and completion. The
    # budget is room for the answer only while reasoning stops short of the
    # provider's default: Landfall's technical editor on DeepSeek V4.1 Flash 1017
    # spent all 35000 on reasoning, at `high` and at `medium` alike (M64).
    declared = int(json.loads(envelope["bytes"]).get("max_output_tokens") or 0)
    if declared > 0:
        room = REASONING_ROOM.get(role, OPENCODE_OUTPUT_TOKEN_MAX)
        environment = {**environment, OPENCODE_OUTPUT_TOKEN_MAX_ENV: str(room + declared)}
    started = time.monotonic()
    envelope_path = attempt_dir / "envelope.json"
    _write_bytes_atomic(envelope_path, envelope["bytes"])
    # The canonical bytes stay the audit surface and keep the hash on the receipt; the
    # wire rendering is what the provider is handed, and it is refused unless it decodes
    # back to those same bytes.
    for stale in attempt_dir.glob("envelope.wire.part*.json"):
        stale.unlink()
    wire_paths = _wire_attachments(json.loads(envelope["bytes"]), attempt_dir)
    argv = [
            binary,
            "run",
            "--pure",
            "--dir",
            str(root),
            "--agent",
            role,
            "--format",
            "json",
            "--title",
            f"book-forge-{attempt_dir.name.lower()}",
            # `opencode run` declares `-f, --file` as a yargs array, so it consumes
            # every following non-flag token. A prompt placed after it is parsed as
            # a second file path and the call dies with "File not found: Process the
            # attached envelope...". The message positional goes first.
            WIRE_PROMPT,
            "--file",
            *[str(path) for path in wire_paths],
    ]
    if variant:
        # A re-ask one rung lower (M59). The agent file keeps its own effort; the
        # flag goes after the role so that `--agent` keeps its value.
        after_role = argv.index("--agent") + 2
        argv[after_role:after_role] = ["--variant", variant]
    if model:
        # The role's fallback model, asked once after every rung spent its ceiling
        # (M64). The agent keeps its prompt and permissions; only the model moves.
        after_role = argv.index("--agent") + 2
        argv[after_role:after_role] = ["--model", model]
    answered_by = model.split("/", 1)[1] if model else expected_model_id
    try:
        result = _run_opencode_process(
            argv, cwd=root, env=environment, timeout=OPENCODE_CALL_TIMEOUT, what=f"call for {role}"
        )
    except OpencodeTimeout as exc:
        _write_bytes_atomic(attempt_dir / "provider-events.jsonl", exc.stdout.encode())
        # Whether this costs money decides how it is reported. A session id on the
        # wire means the provider accepted the call and a retry may pay for it twice,
        # which is a judgement for a person. Nothing on the wire means nothing was
        # accepted and the attempt can simply be tried again.
        session_id = _session_id_in(exc.stdout)
        if session_id:
            raise ProviderOutcomeUnknown(session_id, str(exc)) from exc
        raise ProviderProducedNothing(str(exc)) from exc
    _write_bytes_atomic(attempt_dir / "provider-events.jsonl", result.stdout.encode())
    events = []
    for line in result.stdout.splitlines():
        if line.startswith("{"):
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    session_ids = [str(event["sessionID"]) for event in events if event.get("sessionID")]
    session_id = session_ids[0] if session_ids else None
    if result.returncode != 0 or not session_id:
        # The provider's own words, when it gave any. `stderr` is OpenCode describing
        # a call it could not complete, which reads the same for every cause; the
        # reason is in the event stream already parsed above.
        said = _provider_errors_in(events)
        told = "; ".join(said)
        if _is_provider_limit(said):
            raise ProviderLimitReached(f"The provider refused the call and asking again will not clear it: {told}")
        if _refused_before_answering(events):
            raise ProviderProducedNothing(f"The provider refused the call before answering: {told}")
        if session_id:
            raise ProviderOutcomeUnknown(
                session_id,
                f"OpenCode ended without a complete result: {told or result.stderr.strip()}",
            )
        raise BookForgeError(f"OpenCode failed before provider acceptance: {told or result.stderr.strip()}")
    finishes = [event["part"] for event in events if event.get("type") == "step_finish" and isinstance(event.get("part"), dict)]
    # M1: handle length truncation explicitly — do not map to outcome_unknown; surface finish for retry
    completed = [part for part in finishes if part.get("reason") in ("stop", "length")]
    if not completed:
        raise ProviderOutcomeUnknown(session_id, "Accepted call has no terminal stop event")
    raw_finish = completed[-1]
    if raw_finish.get("reason") == "length":
        # still extract text/tokens but mark as length for caller retry
        pass
    try:
        # To a file, not a pipe: through a pipe opencode stops the export at about
        # 64 KB, the JSON does not parse, and the receipt below falls back to events
        # (430 of 508 calls in the call caches of one machine, M105).
        export = _run_opencode_process(
            [binary, "export", session_id], cwd=root, env=environment, timeout=OPENCODE_PROBE_TIMEOUT,
            what="transcript export", stdout_path=attempt_dir / "session-export.json",
        )
    except OpencodeTimeout:
        # The answer is already in hand; a transcript that will not come back is not
        # worth losing it over.
        export = subprocess.CompletedProcess([binary, "export", session_id], 1, "", "")
    receipt = None
    try:
        if export.returncode == 0:
            receipt = json.loads(export.stdout)
    except json.JSONDecodeError:
        receipt = None
    texts = [event["part"]["text"] for event in events if event.get("type") == "text" and isinstance(event.get("part", {}).get("text"), str)]
    if not texts:
        if raw_finish.get("reason") == "length":
            # M1: zero-output length truncation — surface finish="length" so the
            # caller retries; do not map to outcome_unknown. length != unknown.
            return {
                "text": "",
                "provider": "openrouter",
                "model": answered_by,
                "variant": variant or resolved["variant"],
                "session_id": session_id,
                "tokens": raw_finish.get("tokens", {}),
                "cost": raw_finish.get("cost", 0),
                "latency_ms": int((time.monotonic() - started) * 1000),
                "finish": "length",
            }
        raise ProviderOutcomeUnknown(session_id, "Accepted call produced no observable text")
    if receipt is not None:
        info = receipt["info"]
        if info.get("agent") != role:
            raise BookForgeError(f"OpenCode fell back from {role} to {info.get('agent')}")
        tokens = info.get("tokens", raw_finish.get("tokens", {}))
        cost = info.get("cost", raw_finish.get("cost", 0))
    else:
        tokens = raw_finish.get("tokens", {})
        cost = raw_finish.get("cost", 0)
    return {
        "text": texts[-1],
        "provider": "openrouter",
        "model": answered_by,
        "variant": variant or resolved["variant"],
        "session_id": session_id,
        "tokens": tokens,
        "cost": cost,
        "latency_ms": int((time.monotonic() - started) * 1000),
        "finish": raw_finish["reason"],
        "session_export": "complete" if receipt is not None else "truncated-fallback-to-events",
    }


def _set_attempt_failure(root: Path, attempt_id: str, *, block: bool, reason: str) -> None:
    plan = _load_plan(root)
    attempt = _attempt(plan, attempt_id)
    attempt["state"] = "validation_failed"
    attempt["failure"] = reason
    task = next(row for row in plan["tasks"] if row["id"] == attempt["task"])
    task["state"] = "blocked" if block else "pending"
    task.pop("attempt", None)
    _save_plan(root, plan)
    render_plan(root)
    if block:
        control = _control(root)
        if control.get("active_run"):
            run_path = _run_path(root, str(control["active_run"]))
            run = _read_json(run_path)
            run["state"] = "blocked"
            _write_json(run_path, run)


def _release_claim(
    root: Path, attempt_id: str, *, note: str,
    result: dict[str, object] | None, envelope: dict[str, object] | None,
) -> None:
    """Hand a claim back after the work under it was done, with the receipt of its call.

    A stage that runs several calls under one task id — the reviser over five
    slices, the reader over the same five, the critic over a chapter it then
    repairs — has to release the claim between calls and return the task to
    `pending`. Until this existed the only function that did was the one that
    records a failure, so every rewritten slice of landfall CH-0003 sits in
    `plan.json` as `validation_failed` with `passage revised` in the field meant
    for what went wrong. The attempt log is the audit surface, and on it a run
    that worked was indistinguishable from one that failed six times.

    The note goes in its own field. `failure` is what a later capsule may be
    handed as repair context, and `passage revised` is not something a model
    should ever be told went wrong with its last answer.

    A call the provider answered was paid for, so its receipt is written here, in
    the attempt's directory, as `record_execution` writes one for promoted work,
    with the outcome `released` (M120). Without it `status` counted no tokens or
    cost for these calls and reported each as `accepted_call_unattributed`: every
    passage check, every ledger call, every locale read. `result` and `envelope`
    are the call's answer and what it was asked; None for a claim no provider
    answered, which has no receipt to write.
    """
    plan = _load_plan(root)
    attempt = _attempt(plan, attempt_id)
    if attempt.get("provider_accepted") and result is not None and envelope is not None:
        receipt = _attempt_dir(root, attempt) / "execution-receipt.json"
        if not receipt.exists():
            _write_json(receipt, {
                "schema": 1, "attempt": attempt_id, "task": attempt["task"], "fence": attempt["fence"],
                "outcome": "released", **_chorus_telemetry(result, envelope),
            })
    attempt["state"] = "released"
    attempt["note"] = note
    task = next(row for row in plan["tasks"] if row["id"] == attempt["task"])
    task["state"] = "pending"
    task.pop("attempt", None)
    _save_plan(root, plan)
    render_plan(root)


def _ensure_draft_task(root: Path, book_id: str, chapter_id: str) -> dict[str, object]:
    task_id = f"DRAFT-{book_id}-{chapter_id}"
    plan = _load_plan(root)
    existing = next((task for task in plan["tasks"] if task["id"] == task_id), None)
    if existing:
        return existing
    book = next((item for item in list_books(root) if item["id"] == book_id), None)
    if not book:
        raise BookForgeError(f"Unknown book: {book_id}")
    return add_task(
        root,
        task_id,
        "writer",
        priority=50,
        book_order=int(book.get("order", 0)),
        chapter_order=int(chapter_id.split("-")[-1]),
        inputs=[f"books/{book_id}/chapters/{chapter_id}.json"],
        outputs=[
            f"books/{book_id}/work/{chapter_id}/draft.md",
            f"books/{book_id}/work/{chapter_id}/beat-map.json",
            f"books/{book_id}/work/{chapter_id}/consequences.json",
        ],
    )


def draft_chapter(
    project: Path | str,
    book_id: str,
    chapter_id: str,
    *,
    provider=None,
) -> dict[str, object]:
    root = _project_root(project)
    contract_path = root / "books" / book_id / "chapters" / f"{chapter_id}.json"
    contract = _read_json(contract_path)
    if contract.get("book") != book_id or contract.get("id") != chapter_id:
        raise BookForgeError("Chapter contract identity mismatch")
    if contract.get("pivotal"):
        raise BookForgeError("Pivotal chapters must use the judge workflow")
    _require_clean_design(root, book_id, chapter_id, provider)
    # The design stage may have repaired this very contract.
    contract = _read_json(contract_path)
    _ensure_draft_task(root, book_id, chapter_id)
    runner = provider or run_opencode_role
    last_error = ""
    for call_number in (1, 2):
        capsule = dict(contract)
        if last_error:
            capsule["repair"] = {"attempt": call_number, "validation_error": last_error}
        state_path = root / "books" / book_id / "state.yaml"
        state = _read_json(state_path)
        envelope = build_envelope(
            root,
            role="writer",
            task_capsule=capsule,
            imports=list(contract.get("imports", [])),
            state={"book_state": state, "previous_chapter_tail": state.get("previous_chapter_tail", "")},
            tools=[],
            max_output_tokens=min(6000, max(1000, int(contract["target_words"]) * 2)),
        )
        claim = claim_task(root, f"DRAFT-{book_id}-{chapter_id}", request_hash=str(envelope["hash"]))
        attempt_dir = Path(claim["capsule"]).parent
        _write_bytes_atomic(attempt_dir / "envelope.json", envelope["bytes"])
        try:
            result = runner("writer", envelope, attempt_dir)
            mark_provider_accepted(root, claim["attempt"], str(result["session_id"]))
            parsed = validate_writer_output(contract, str(result["text"]))
        except ProviderOutcomeUnknown as exc:
            if exc.session_id:
                mark_provider_accepted(root, claim["attempt"], exc.session_id)
            plan = _load_plan(root)
            attempt = _attempt(plan, claim["attempt"])
            attempt["state"] = "outcome_unknown"
            task = next(row for row in plan["tasks"] if row["id"] == attempt["task"])
            task["state"] = "outcome_unknown"
            _save_plan(root, plan)
            raise
        except BookForgeError as exc:
            last_error = str(exc)
            _set_attempt_failure(root, claim["attempt"], block=call_number == 2, reason=last_error)
            if call_number == 2:
                raise BookForgeError(f"Chapter draft blocked after one repair: {last_error}") from exc
            _wait_before_retry("writer", chapter_id, call_number, exc, runner)
            continue
        outputs = {
            f"books/{book_id}/work/{chapter_id}/draft.md": str(parsed["prose_markdown"]).rstrip() + "\n",
            f"books/{book_id}/work/{chapter_id}/beat-map.json": _json_bytes({"schema": 1, "chapter": chapter_id, "beats": parsed["beat_map"]}),
            f"books/{book_id}/work/{chapter_id}/consequences.json": _json_bytes({"schema": 1, "chapter": chapter_id, "consequences": parsed["consequences"]}),
        }
        manifest = stage_outputs(root, claim["attempt"], outputs)
        telemetry = {key: result[key] for key in ("provider", "model", "variant", "session_id", "tokens", "cost", "latency_ms", "finish")}
        telemetry.update({"envelope_hash": envelope["hash"], "estimated_input_tokens": envelope["estimated_input_tokens"], "call_number": call_number})
        receipt = record_execution(
            root,
            claim["attempt"],
            claim["fence"],
            output_hash=_sha256_bytes(_json_bytes(manifest)),
            telemetry=telemetry,
        )
        promote_task(root, claim["attempt"], claim["fence"])
        return {"state": "drafted", "book": book_id, "chapter": chapter_id, "calls": call_number, "receipt": receipt}
    raise BookForgeError("Unreachable draft workflow state")


def _resolve_catalogue_model(name: str) -> str:
    """A catalogue model from what a person would type for it."""
    if name in CHORUS_MODEL_CONFIGS:
        return name
    for candidate in CHORUS_MODEL_CONFIGS:
        if name in {candidate.split("/", 1)[1], candidate.split("/")[-1], _chorus_slug(candidate)}:
            return candidate
    raise BookForgeError(
        f"Not a catalogue model: {name}. Known: {', '.join(sorted(CHORUS_MODEL_CONFIGS))}"
    )


def prune_glossary(project: Path | str, book_id: str, locale: str, *, apply: bool = False) -> dict[str, object]:
    """Re-derive a glossary through the rule that now governs what enters it.

    `_append_glossary` stops the next ordinary word from becoming a permanent row,
    and does nothing about the ones already there — landfall reached 219 rows with
    whole sentences among them, each read into every call for the rest of the book.
    A route rather than a one-off script, because every project that ran the old
    behaviour has the same rows and the fix has to reach them the same way.

    Reports by default and changes nothing; `apply` moves what is not a term into
    the locale's notes, where a one-time correction is still worth having.
    """
    root = _project_root(project)
    locale_root = root / "books" / book_id / "translations" / locale
    path = locale_root / "glossary.md"
    kept, dropped = [], []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.startswith("- **") or "**" not in line[4:]:
            kept.append(line)
            continue
        source, rest = line[4:].split("**", 1)
        arrow = GLOSSARY_CONDITIONAL_ARROW if GLOSSARY_CONDITIONAL_ARROW in rest else "→"
        target = rest.split(arrow, 1)[1].split(" — ", 1)[0] if arrow in rest else ""
        if _is_glossary_term({"source": source, "translation": target, "note": ""}):
            kept.append(line)
        else:
            dropped.append({"source": source.strip(), "translation": target.strip(), "row": line})
    # Rows that keep a word instead of rendering it. The compliance check cannot test
    # them — `misread → misread` is satisfied by doing nothing — so reading the
    # glossary is the only place the decision is ever put back in front of a person.
    # `has_reason` is the mechanical half of the question: a row with no note at all
    # states nothing. A row with a note may still not say why, and no check can tell.
    kept_words = [
        {"term": term, "has_reason": bool(note.strip())}
        for term, note in _glossary_kept_rows(path.read_text(encoding="utf-8"))
    ]
    report = {
        "book": book_id, "locale": locale,
        "rows_before": sum(1 for line in path.read_text(encoding="utf-8").splitlines() if line.startswith("- **")),
        "rows_after": sum(1 for line in kept if line.startswith("- **")),
        "moved": len(dropped), "applied": apply,
        "examples": [row["source"][:70] for row in dropped[:8]],
        "kept_in_source_language": kept_words,
    }
    unexplained = [row["term"] for row in kept_words if not row["has_reason"]]
    if unexplained:
        print(
            f"[glossary] {len(unexplained)} row(s) keep a word in the source language and say nothing about "
            "why, so the next reader cannot tell a deliberate alien word from an untranslated one: "
            + ", ".join(unexplained),
            file=sys.stderr,
        )
    if apply and dropped:
        _write_json(locale_root / "notes" / "from-the-glossary.json",
                    {"schema": 1, "moved": dropped, "why": "not a term: kept beside the locale, not read into every call"})
        _write_bytes_atomic(path, ("\n".join(kept).rstrip() + "\n").encode("utf-8"))
    print(
        f"[glossary] {report['rows_before']} row(s), {report['moved']} of them not terms"
        + (" — moved to notes/from-the-glossary.json" if apply and dropped else " (reporting only; pass --apply to move them)"),
        file=sys.stderr,
    )
    return report


def rewrite_bakeoff(  # noqa: PLR0913 - a comparison names its book, chapter, locale and field
    project: Path | str, book_id: str, chapter_id: str, locale: str, models: list[str], *,
    provider=None, passages: int = 0,
) -> dict[str, object]:
    """The monolingual rewrite compared across models, on one chapter already translated.

    `passages` bounds how much of the chapter each candidate rewrites; 0 is all of it.
    A dozen paragraphs is enough to tell a writer of the language from one that is not,
    and it holds the opening, which is the part every reader reads. Bounding it also
    keeps the comparison runnable on a machine that is doing something else: this one
    killed two full-chapter bake-offs for memory while six unrelated agents held two
    gigabytes.

    This is the call that decides whether the book reads, and the only one in the
    pipeline whose envelope carries no source — a passage, the style and the glossary,
    against the translator's thirty thousand tokens — so it is the cheapest place in
    the pipeline to buy quality and the last one that was still on the writer's model.

    Every candidate rewrites the identical Italian, so what varies is the writer and
    nothing else. Nothing is promoted and the chapter on disk is not touched.
    """
    root = _project_root(project)
    runner = provider or run_opencode_role
    locale_root = root / "books" / book_id / "translations" / locale
    contract = _read_json(root / "books" / book_id / "chapters" / f"{chapter_id}.json")
    translated = (locale_root / "chapters" / f"{chapter_id}.md").read_text(encoding="utf-8")
    style = (locale_root / "style.md").read_text(encoding="utf-8")
    glossary = (locale_root / "glossary.md").read_text(encoding="utf-8")
    resolved: list[str] = []
    for name in models:
        model = _resolve_catalogue_model(str(name).strip())
        if model not in resolved:
            resolved.append(model)
    if not resolved:
        raise BookForgeError("A bake-off needs at least one model")
    config = _project_config(root)
    catalogue = _runtime_models(config)
    union = catalogue + [model for model in resolved if model not in catalogue]
    _write_json(root / "opencode.json", _opencode_config(union, config))
    _write_agents(root, union, config)

    prefix = f"books/{book_id}/work/{chapter_id}/rewrite-bakeoff-{locale}"
    slices = _paragraph_slices(translated)
    if passages > 0:
        slices = slices[:passages]
    rows: list[dict[str, object]] = []
    for model in resolved:
        slug = _chorus_slug(model)
        role = _reviser_candidate_name(model)
        started = time.monotonic()
        row: dict[str, object] = {"model": model, "state": "unusable"}
        try:
            pieces, changed, cost = [], [], 0.0
            for first, last, passage in slices:
                task_id = f"BAKEREW-{slug}-{book_id}-{chapter_id}-{locale}"
                for attempt_number in (1, 2):
                    if not any(t["id"] == task_id for t in _load_plan(root)["tasks"]):
                        add_task(root, task_id, role, priority=40, outputs=[])
                    else:
                        _reopen_task(root, task_id)
                    claim = None
                    try:
                        envelope = build_envelope(
                            root, role=role, prompt_role="locale-reviser",
                            task_capsule=_locale_reviser_capsule(
                                chapter_id, passage, style, glossary, [], first=first, last=last, of=len(slices),
                            ),
                            imports=[], state={}, tools=[],
                            max_output_tokens=ROLE_BUDGETS["locale-reviser"][1],
                        )
                        claim = claim_task(root, task_id, request_hash=str(envelope["hash"]))
                        result = runner(role, envelope, Path(claim["capsule"]).parent)
                        mark_provider_accepted(root, claim["attempt"], str(result.get("session_id") or ""))
                        answer = _parse_contract_json(str(result["text"]))
                        piece = str(answer.get("revised_markdown") or "")
                        if not piece.strip() or len(piece.split("\n\n")) != len(passage.split("\n\n")):
                            piece = passage
                        attempt_changed = answer.get("changed") or []
                        attempt_cost = float(result.get("cost") or 0.0)
                        _release_claim(root, claim["attempt"], note="bake-off passage", result=result, envelope=envelope)
                        pieces.append(piece)
                        changed.extend(attempt_changed)
                        cost += attempt_cost
                        break
                    except Exception as error:  # noqa: BLE001 - one passage failing is data, not a stop
                        if claim is not None:
                            try:
                                _set_attempt_failure(
                                    root, claim["attempt"], block=False, reason=str(error)[:200],
                                )
                            except BookForgeError:
                                pass
                        if attempt_number == 1:
                            print(
                                f"[rewrite-bakeoff] {slug} failed a passage, asking again: {str(error)[:200]}",
                                file=sys.stderr,
                            )
                            continue
                        raise
            rewritten = "\n\n".join(pieces)
            _write_bytes_atomic(root / prefix / slug / "rewrite.md", rewritten.encode("utf-8"))
            words = len(re.findall(WORD_RE, rewritten, re.UNICODE))
            findings = _ask_locale_reader(
                root, book_id, locale, chapter_id, rewritten, style, runner,
                task_id=f"BAKEREWREAD-{slug}-{book_id}-{chapter_id}-{locale}",
            )
            counted = [f for f in findings if str(f.get("severity")) in {"blocking", "warning"}]
            row.update({
                "state": "written", "words": words, "rewritten_sentences": len(changed),
                "defects": len(counted),
                "defects_per_1000_words": round(len(counted) * 1000 / max(1, words), 2),
                "cost": round(cost, 4), "seconds": round(time.monotonic() - started, 1),
                "path": f"{prefix}/{slug}/rewrite.md",
                "opening": rewritten.split("\n\n")[1][:220] if len(rewritten.split("\n\n")) > 1 else "",
            })
            print(
                f"[rewrite-bakeoff] {model}: {len(changed)} sentence(s) rewritten, {len(counted)} defect(s) "
                f"left = {row['defects_per_1000_words']}/1000, ${cost:.4f}, {row['seconds']}s",
                file=sys.stderr,
            )
        except Exception as unusable:  # noqa: BLE001 - one candidate failing is data
            row.update({"state": "unusable", "detail": str(unusable)[:200],
                        "seconds": round(time.monotonic() - started, 1)})
            print(f"[rewrite-bakeoff] {model} produced no usable rewrite: {row['detail']}", file=sys.stderr)
        rows.append(row)
    ranked = sorted([r for r in rows if r["state"] == "written"],
                    key=lambda r: (r["defects_per_1000_words"], r["cost"]))
    index = {"schema": 1, "book": book_id, "chapter": chapter_id, "locale": locale,
             "candidates": rows, "ranking": [r["model"] for r in ranked]}
    _write_json(root / prefix / "bakeoff.json", index)
    return index


def _bakeoff_translation(  # noqa: PLR0913 - one candidate, everything one translation needs
    root: Path, book_id: str, chapter_id: str, locale: str, model: str, prefix: str,
    *, contract: dict[str, object], source: str, style: str, locale_root: Path,
    checks: dict[str, object], runner,
) -> dict[str, object]:
    """One candidate's translation and score, with the one retry the normal path gives.

    Without it the route measures luck on the first call as much as translation. On
    the first real bake-off, one candidate returned no JSON object and OpenCode closed
    on another after seventeen seconds, and both were recorded as though they could
    not translate Italian. Neither failure was about Italian.
    """
    slug = _chorus_slug(model)
    role = _translator_candidate_name(model)
    task_id = f"BAKETR-{slug}-{book_id}-{chapter_id}-{locale}"
    path = f"{prefix}/{slug}/translation.md"
    row: dict[str, object] = {"model": model, "variant": BAKEOFF_VARIANT, "state": "unusable"}
    started = time.monotonic()
    for attempt_number in (1, 2):
        if not any(task["id"] == task_id for task in _load_plan(root)["tasks"]):
            add_task(root, task_id, role, priority=40, outputs=[path])
        else:
            _reopen_task(root, task_id)
        claim = None
        try:
            envelope = build_envelope(
                root,
                role=role,
                task_capsule={
                    "book": book_id,
                    "chapter": chapter_id,
                    "source_language": _read_json(root / "book-forge.yaml")["source_language"],
                    "target_locale": locale,
                    "source_markdown": source,
                    "contract": contract,
                    "locale_style": style,
                    "glossary": (locale_root / "glossary.md").read_text(encoding="utf-8"),
                    "metadata": _read_json(locale_root / "metadata.yaml"),
                },
                imports=list(contract.get("imports", [])),
                state={"previous_boundary": ""},
                tools=[],
                max_output_tokens=min(6000, max(1000, int(contract.get("target_words", 2000)) * 2)),
            )
            claim = claim_task(root, task_id, request_hash=str(envelope["hash"]))
            result = runner(role, envelope, Path(claim["capsule"]).parent)
            mark_provider_accepted(root, claim["attempt"], str(result.get("session_id") or ""))
            value = _parse_contract_json(str(result["text"]))
            # Counted, not disqualifying. This route gives no repairs where the normal
            # path gives two, so a first-attempt rule break would drop a model out of
            # the comparison entirely — and the incumbent went that way on the first
            # real bake-off, leaving nothing to compare it against.
            problems = _translation_validation(source, {**value, "_locale": locale}, checks)
            translated = str(value["translated_markdown"])
            if not translated.strip():
                raise BookForgeError("no translated_markdown")
            _complete_model_task(root, task_id, claim, {path: translated.rstrip() + "\n"}, result, envelope)
            words = len(re.findall(WORD_RE, translated, re.UNICODE))
            findings = _ask_locale_reader(
                root, book_id, locale, chapter_id, translated, style, runner,
                task_id=f"BAKEREAD-{slug}-{book_id}-{chapter_id}-{locale}",
            )
            counted = [f for f in findings if str(f.get("severity")) in {"blocking", "warning"}]
            total = len(counted) + len(problems)
            row.update({
                "state": "drafted",
                "attempts": attempt_number,
                "words": words,
                "defects": total,
                "read_defects": len(counted),
                "rule_breaks": problems,
                "blocking": sum(1 for f in counted if f["severity"] == "blocking"),
                "defects_per_1000_words": round(total * 1000 / max(1, words), 2),
                "cost": float(result.get("cost") or 0.0),
                "seconds": round(time.monotonic() - started, 1),
                "path": path,
                "worst": [str(f.get("translated") or "")[:160] for f in counted[:3]],
            })
            return row
        except Exception as unusable:  # noqa: BLE001 - one candidate failing is data, not a stop
            row.update({"state": "unusable", "detail": str(unusable)[:200], "attempts": attempt_number,
                        "seconds": round(time.monotonic() - started, 1)})
            if claim is not None:
                try:
                    _set_attempt_failure(root, claim["attempt"], block=False, reason=str(unusable)[:200])
                except BookForgeError:
                    pass
            if attempt_number == 1:
                print(f"[bakeoff] {slug} failed its first call, asking again: {row['detail']}", file=sys.stderr)
                continue
            print(f"[bakeoff] {slug} produced no usable translation: {row['detail']}", file=sys.stderr)
    return row


def translate_bakeoff(  # noqa: PLR0913 - a comparison names its book, chapter, locale and field
    project: Path | str,
    book_id: str,
    chapter_id: str,
    locale: str,
    models: list[str],
    *,
    provider=None,
) -> dict[str, object]:
    """Translate one chapter under several models, score each, promote none.

    The writer has had a bake-off since the beginning and the translator never did,
    so the one role whose output a person could not read is the one no comparison
    had ever covered — and it was pinned to the writer's model because that is what
    the project happened to be using.

    **Scored by the monolingual reader, never against a reference translation.**
    Refinement is measured to lower string similarity while human readers rate the
    result better (arXiv 2306.03856), so similarity to a model answer would rank the
    candidates backwards. What is counted is what a reader of the target language
    stumbles on, per thousand words, which is the defect this whole entry is about.
    """
    root = _project_root(project)
    runner = provider or run_opencode_role
    locale_root = root / "books" / book_id / "translations" / locale
    if not locale_root.is_dir():
        raise BookForgeError(f"No translation workspace for {locale}")
    contract = _read_json(root / "books" / book_id / "chapters" / f"{chapter_id}.json")
    source = (root / "books" / book_id / "manuscript" / "chapters" / f"{chapter_id}.md").read_text(encoding="utf-8")
    style = (locale_root / "style.md").read_text(encoding="utf-8")
    resolved: list[str] = []
    for name in models:
        model = _resolve_catalogue_model(str(name).strip())
        if model not in resolved:
            resolved.append(model)
    if len(resolved) < 2:
        raise BookForgeError("A bake-off compares at least two models")
    config = _project_config(root)
    catalogue = _runtime_models(config)
    union = catalogue + [model for model in resolved if model not in catalogue]
    _write_json(root / "opencode.json", _opencode_config(union, config))
    _write_agents(root, union, config)

    prefix = f"books/{book_id}/work/{chapter_id}/bakeoff-{locale}"
    checks = _locale_checks(locale_root)
    rows: list[dict[str, object]] = []
    for model in resolved:
        row = _bakeoff_translation(
            root, book_id, chapter_id, locale, model, prefix,
            contract=contract, source=source, style=style, locale_root=locale_root,
            checks=checks, runner=runner,
        )
        rows.append(row)

    ranked = sorted(
        [row for row in rows if row["state"] == "drafted"],
        key=lambda row: (row["defects_per_1000_words"], row["cost"]),
    )
    index = {
        "schema": 1, "book": book_id, "chapter": chapter_id, "locale": locale,
        "scored_by": "locale-reader, defects per thousand words",
        "candidates": rows,
        "ranking": [row["model"] for row in ranked],
    }
    _write_json(root / prefix / "bakeoff.json", index)
    for row in rows:
        if row["state"] == "drafted":
            print(
                f"[bakeoff] {row['model']}: {row['defects']} defect(s) in {row['words']} words "
                f"= {row['defects_per_1000_words']}/1000, ${row['cost']:.4f}, {row['seconds']}s",
                file=sys.stderr,
            )
    print(
        f"[bakeoff] {len(ranked)}/{len(resolved)} translations of {chapter_id} in {prefix}/. "
        "Nothing promoted: read them and pin the winner in book-forge.yaml, then `runtime sync`.",
        file=sys.stderr,
    )
    return index


def draft_bakeoff(
    project: Path | str,
    book_id: str,
    chapter_id: str,
    models: list[str],
    *,
    provider=None,
) -> dict[str, object]:
    """Draft one chapter under several models and promote none of them.

    Which prose convinces is the one judgement in this pipeline that belongs to a
    person, so this route stops at three drafts on disk. Every candidate is handed
    the identical capsule at the identical effort, and what each one cost is
    recorded beside its draft, because a model that reads better and costs four
    times as much is a different decision from one that only reads better.
    """
    root = _project_root(project)
    runner = provider or run_opencode_role
    contract = _read_json(root / "books" / book_id / "chapters" / f"{chapter_id}.json")
    if contract.get("book") != book_id or contract.get("id") != chapter_id:
        raise BookForgeError("Chapter contract identity mismatch")
    resolved: list[str] = []
    for name in models:
        model = _resolve_catalogue_model(str(name).strip())
        if model not in resolved:
            resolved.append(model)
    if len(resolved) < 2:
        raise BookForgeError("A bake-off compares at least two models")
    config = _project_config(root)
    # The candidates must be resolvable before they are claimed: a model outside the
    # project's chorus has no agent and no catalogue entry, and would die at the probe
    # with a claim already taken. Regenerating the runtime over the union is the same
    # operation `runtime sync` performs, so the state stays reproducible from config.
    catalogue = _runtime_models(config)
    union = catalogue + [model for model in resolved if model not in catalogue]
    _write_json(root / "opencode.json", _opencode_config(union, config))
    _write_agents(root, union, config)

    prefix = f"books/{book_id}/work/{chapter_id}/bakeoff"
    claims = []
    for model in resolved:
        slug = _chorus_slug(model)
        role = _writer_candidate_name(model)
        task_id = f"BAKE-{slug}-{book_id}-{chapter_id}"
        outputs = [f"{prefix}/{slug}/draft.md", f"{prefix}/{slug}/beat-map.json", f"{prefix}/{slug}/consequences.json"]
        plan = _load_plan(root)
        if not any(task["id"] == task_id for task in plan["tasks"]):
            add_task(root, task_id, role, priority=40, outputs=outputs)
        envelope = build_envelope(
            root,
            role=role,
            prompt_role="writer",
            task_capsule=dict(contract),
            imports=list(contract.get("imports", [])),
            state={
                "book_state": _read_json(root / "books" / book_id / "state.yaml"),
                "previous_chapter_tail": "",
            },
            tools=[],
            max_output_tokens=min(6000, max(1000, int(contract["target_words"]) * 2)),
        )
        claim = claim_task(root, task_id, request_hash=str(envelope["hash"]))
        claims.append((model, slug, role, task_id, outputs, envelope, claim, Path(claim["capsule"]).parent))

    def _ask(entry):
        """The provider call and nothing else.

        The plan is one file behind one hash, and three threads writing it raced:
        each read a plan the next had already replaced, and the third died on a
        hash mismatch with two drafts paid for. Every mutation is made on the way
        back, in order, where the bookkeeping is single-file again.
        """
        _model, _slug, role, _task_id, _outputs, envelope, _claim, attempt_dir = entry
        _write_bytes_atomic(attempt_dir / "envelope.json", envelope["bytes"])
        started = time.monotonic()
        try:
            return {"result": runner(role, envelope, attempt_dir), "seconds": round(time.monotonic() - started, 1)}
        except BookForgeError as exc:
            return {"error": str(exc), "seconds": round(time.monotonic() - started, 1)}

    with ThreadPoolExecutor(max_workers=len(claims)) as executor:
        answers = list(executor.map(_ask, claims))

    outcomes = []
    for entry, answer in zip(claims, answers):
        model, slug = entry[0], entry[1]
        claim = entry[6]
        if "error" in answer:
            outcomes.append({"model": model, "slug": slug, "state": "no_answer", "detail": answer["error"], "seconds": answer["seconds"]})
            continue
        result = answer["result"]
        mark_provider_accepted(root, claim["attempt"], str(result.get("session_id") or ""))
        try:
            parsed = validate_writer_output(contract, str(result["text"]))
        except BookForgeError as exc:
            # A candidate that will not produce a usable chapter is a result about
            # that candidate, not a reason to throw away the drafts that landed.
            outcomes.append({"model": model, "slug": slug, "state": "unusable", "detail": str(exc), "seconds": answer["seconds"], "result": result})
            continue
        outcomes.append({"model": model, "slug": slug, "state": "drafted", "parsed": parsed, "result": result, "seconds": answer["seconds"]})

    candidates = []
    for entry, outcome in zip(claims, outcomes):
        model, slug, role, task_id, outputs, envelope, claim, _attempt_dir = entry
        row = {
            "model": model,
            "variant": BAKEOFF_VARIANT,
            "slug": slug,
            "task": task_id,
            "state": outcome["state"],
            "seconds": outcome["seconds"],
        }
        if outcome["state"] != "drafted":
            row["detail"] = outcome.get("detail", "")
            _set_attempt_failure(root, claim["attempt"], block=False, reason=str(row["detail"]))
            candidates.append(row)
            print(f"[bakeoff] {slug} produced no usable draft: {row['detail']}", file=sys.stderr)
            continue
        parsed, result = outcome["parsed"], outcome["result"]
        prose = str(parsed["prose_markdown"]).rstrip() + "\n"
        manifest = stage_outputs(root, claim["attempt"], {
            outputs[0]: prose,
            outputs[1]: _json_bytes({"schema": 1, "chapter": chapter_id, "beats": parsed["beat_map"]}),
            outputs[2]: _json_bytes({"schema": 1, "chapter": chapter_id, "consequences": parsed["consequences"]}),
        })
        record_execution(
            root,
            claim["attempt"],
            claim["fence"],
            output_hash=_sha256_bytes(_json_bytes(manifest)),
            telemetry=_provider_telemetry(result, envelope),
        )
        promote_task(root, claim["attempt"], claim["fence"])
        row.update({
            "draft": outputs[0],
            "words": len(prose.split()),
            "target_words": int(contract["target_words"]),
            "cost": result.get("cost"),
            "tokens": result.get("tokens"),
        })
        candidates.append(row)

    index = {
        "schema": 1,
        "book": book_id,
        "chapter": chapter_id,
        "title": contract.get("title"),
        "variant": BAKEOFF_VARIANT,
        "promoted": None,
        "candidates": sorted(candidates, key=lambda row: str(row["slug"])),
    }
    _write_json(root / prefix / "bakeoff.json", index)
    drafted = [row for row in candidates if row["state"] == "drafted"]
    print(
        f"[bakeoff] {len(drafted)}/{len(candidates)} drafts of {chapter_id} in {prefix}/. "
        "Nothing was promoted and the chapter is not closed.",
        file=sys.stderr,
    )
    return index


ADVANCE_STAGES = ("design", "chapters", "translate", "export")
MAX_STAGE_ATTEMPTS = 3


class AdvanceBusy(BookForgeError):
    """Another driver already holds this book."""


def _advance_lock_path(root: Path, book_id: str) -> Path:
    return root / ".book-forge" / f"advance-{book_id}.lock"


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


@contextlib.contextmanager
def _advance_lock(root: Path, book_id: str):
    """Refuse a second driver on the same book.

    Two `advance` processes contend for the same claims: one orphans the other's
    attempt and both pay for work that is thrown away. A lock naming the live pid
    turns that into a sentence instead of a corrupted run. A lock left by a dead
    process is stale and taken over.
    """
    path = _advance_lock_path(root, book_id)
    if path.is_file():
        try:
            holder = int(path.read_text(encoding="utf-8").split()[0])
        except (ValueError, IndexError, OSError):
            holder = 0
        if holder and holder != os.getpid() and _pid_alive(holder):
            raise AdvanceBusy(
                f"another driver (advance or translate) is already driving {book_id} (pid {holder}); "
                "wait for it rather than starting a second one — two drivers on one book "
                "contend for the same claims"
            )
    _write_bytes_atomic(path, f"{os.getpid()}\n".encode(), note=False)
    try:
        yield
    finally:
        try:
            if path.is_file() and path.read_text(encoding="utf-8").strip() == str(os.getpid()):
                path.unlink()
        except OSError:
            pass


def _retry_dead_translate_tasks(root: Path, book_id: str, locale: str) -> list[str]:
    """Resolve as `retry` the outcome_unknown tasks of this book and locale.

    Called with the book's driver lock held, so no process is driving them: a task
    still marked in flight belongs to a process that is gone. Tasks outside this
    book and locale are left for a person, and the run is not resumed past them."""
    recover_run(root)
    plan = _load_plan(root)
    unknown = sorted(str(task["id"]) for task in plan["tasks"] if task["state"] == "outcome_unknown")
    if not unknown:
        return []
    own = f"-{book_id}-"
    if any(own not in task or not task.endswith(f"-{_canonical_locale(locale)}") for task in unknown):
        return []
    resume_run(root, resolutions={task: "retry" for task in unknown})
    print(f"[translate] retrying tasks left unresolved by a process that is gone: {', '.join(unknown)}", file=sys.stderr)
    return unknown


def run_translate_locked(project: Path | str, book_id: str, locale: str, *, run_all: bool, retry_dead: bool = False, accept_flags: bool = False):
    """`translate next|run` under the book's driver lock.

    A second translate process on one project orphans the first one's attempts and
    blocks the run on a plan-hash mismatch; the lock turns that into a refusal that
    names the process already driving."""
    root = _project_root(project)
    with _advance_lock(root, book_id):
        if retry_dead:
            _retry_dead_translate_tasks(root, book_id, locale)
        return translate_next(project, book_id, locale, run_all=run_all, accept_flags=accept_flags)


class AdvanceHalted(BookForgeError):
    """The driver stopped on something only a person can decide."""


def _halt_if_a_person_is_needed(state: dict[str, object], *, context: str = "") -> None:
    """Every halt names the failure, the task, and the command that resolves it."""
    suffix = f" ({context})" if context else ""
    if state["needs_a_person"]:
        raise AdvanceHalted(
            "outcome unknown for "
            + ", ".join(state["needs_a_person"])
            + " — the provider accepted the call and a retry may pay twice; resolve with "
            f"`resume --resolve-unknown TASK:retry|abandon`{suffix}"
        )
    if state["exhausted"]:
        row = state["exhausted"][0]
        raise AdvanceHalted(
            f"{row['task']} failed {row['retries']} times in a row and will not be retried again: {row['failure']}{suffix}"
        )


def _advance_needs_design(root: Path, book_id: str) -> bool:
    outline = root / "books" / book_id / "outline.yaml"
    if not outline.is_file():
        return True
    if not _read_json(outline).get("chapters"):
        return True
    if not any((root / "books" / book_id / "chapters").glob("CH-*.json")):
        return True
    # Contracts on disk are not a finished design. A book whose audit has never
    # succeeded reported "stages none" and did nothing, so the check that clears it
    # could never be reached by the stage that owns it.
    states = {str(task["id"]): str(task["state"]) for task in _load_plan(root)["tasks"]}
    if states.get(f"AUDIT-{book_id}") != "succeeded":
        return True
    # And an audit that ran and blocked is not a finished design either. Reported as
    # done, the stage that owns the repair was never dispatched, and the driver
    # printed "stages none" beside five blocking findings it had just listed.
    audit_path = root / "books" / book_id / "design-audit.json"
    if not audit_path.is_file():
        return True
    # A clean verdict counts only when today's auditor wrote it. One written before
    # the audit read the timeline reported "ready to write" for a design that
    # `design book` would have audited again.
    verdict = _read_json(audit_path)
    return verdict.get("state") != "design_clean" or verdict.get("question") != _auditor_question_hash()


def _design_blocks_drafting(root: Path, book_id: str, chapter_id: str | None = None) -> bool:
    """Whether the book has a design audit to wait for and it has not cleared the design.

    Contracts written without the engine's design have no audit task and nothing
    to wait for. Asked about one chapter, the answer is whether the audit holds that
    chapter (`_drafting_holds`)."""
    if chapter_id is not None:
        return chapter_id in _drafting_holds(root, book_id)
    tasks = {str(task["id"]) for task in _load_plan(root)["tasks"]}
    return f"AUDIT-{book_id}" in tasks and _advance_needs_design(root, book_id)


def _chapter_orders(root: Path, book_id: str) -> dict[str, int]:
    """Each chapter's place in the book: its contract's `order`, or its outline row's when it has no contract."""
    book = root / "books" / book_id
    outline = book / "outline.yaml"
    rows = list(_read_json(outline).get("chapters", [])) if outline.is_file() else []
    rows += [_read_json(path) for path in sorted((book / "chapters").glob("CH-*.json"))]
    orders: dict[str, int] = {}
    for row in rows:
        if not isinstance(row, dict) or not row.get("id"):
            continue
        try:
            orders[str(row["id"])] = int(row.get("order") or 0)
        except (TypeError, ValueError):
            orders[str(row["id"])] = 0
    return orders


TIMELINE_ROW_PREFIXES = ("ERA-", "EVT-")


def _drafting_holds(root: Path, book_id: str) -> dict[str, list[str]]:
    """The chapters the design audit holds from drafting, each with the blocking findings that hold it.

    A 36-chapter design still blocked after two repair rounds, each re-read of a window
    raising findings in different chapters between 13 and 24, and chapters 2 and 3,
    which no finding named, waited for a whole-book verdict that did not converge. A
    closed chapter is never rewritten by a later repair (M113), so a chapter that comes
    before every chapter a blocking finding names is drafted from a contract that stands.

    A blocking finding holds the chapters from the earliest one its `repair_scope` names,
    in the book's order, to the last. One that names an `ERA-` or `EVT-` row, or no
    chapter of the book, holds every chapter. Every chapter is held, with no finding to
    name, while there is no verdict to read this way: none, one from an earlier auditor
    (M116), one that judged a design that has changed since, a clean one whose audit is
    due again, or a design that has not finished. Ordered as the book reads."""
    states = {str(task["id"]): str(task["state"]) for task in _load_plan(root)["tasks"]}
    if f"AUDIT-{book_id}" not in states or not _advance_needs_design(root, book_id):
        return {}
    orders = dict(sorted(_chapter_orders(root, book_id).items(), key=lambda item: (item[1], item[0])))
    path = root / "books" / book_id / "design-audit.json"
    verdict = _read_json(path) if path.is_file() else {}
    findings = _blocking(verdict)
    if (
        states.get(f"DESIGN-{book_id}") != "succeeded"
        or verdict.get("state") != "blocked"
        or not findings
        or verdict.get("question") != _auditor_question_hash()
        or verdict.get("design") != _audited_design(root, book_id)
    ):
        return {chapter: [] for chapter in orders}
    first = min(orders.values(), default=0)
    holds: dict[str, list[str]] = {}
    for finding in findings:
        scope = finding.get("repair_scope") or []
        scope = [str(scope)] if isinstance(scope, str) else [str(value) for value in scope]
        named = [orders[value] for value in scope if value in orders]
        whole = not named or any(value.startswith(TIMELINE_ROW_PREFIXES) for value in scope)
        start = first if whole else min(named)
        for chapter in (chapter for chapter, order in orders.items() if order >= start):
            held = holds.setdefault(chapter, [])
            if str(finding.get("id")) not in held:
                held.append(str(finding.get("id")))
    return {chapter: holds[chapter] for chapter in orders if chapter in holds}


def _held_summary(holds: dict[str, list[str]]) -> str:
    """`3 chapters from CH-0004 (F-0001, F-0002)`, for a log line."""
    if not holds:
        return "no chapter"
    ids = sorted({value for values in holds.values() for value in values})
    return (
        f"{len(holds)} chapter{'s' if len(holds) != 1 else ''} from {next(iter(holds))} "
        f"({', '.join(ids) if ids else 'until the design is audited again'})"
    )


def _standing_findings(root: Path, book_id: str) -> str:
    path = root / "books" / book_id / "design-audit.json"
    rows = _blocking(_read_json(path)) if path.is_file() else []
    return "; ".join(
        f"{row.get('id')} ({', '.join(str(value) for value in row.get('repair_scope', [])) or 'no chapter'}): "
        f"{str(row.get('issue', ''))[:160]}"
        for row in rows
    )


class DesignHoldsChapter(BookForgeError):
    """The design audit still holds a chapter after the design stage ran for it."""


def _require_clean_design(root: Path, book_id: str, chapter_id: str, provider=None) -> bool:
    """Run the design stage before a chapter is drafted from a design the audit holds it on.

    `run --book` drafted, reviewed and promoted three chapters while the audit stood
    blocked and its re-audit pending, because only `advance` asked whether the
    design was clean. Every path that drafts for promotion asks here; a bake-off
    promotes nothing and does not. A chapter the audit does not hold
    (`_drafting_holds`) is drafted at once, the design stage left for the first
    chapter it holds. The stage repairs every blocking finding, not only those that
    hold this chapter. What the stage leaves holding the chapter stops the command
    with the findings that stand, and nothing is drafted. True when the stage ran
    and released the chapter."""
    holds = _drafting_holds(root, book_id)
    if chapter_id not in holds:
        if holds:
            print(f"[run] {book_id}: drafting {chapter_id}; the design audit holds {_held_summary(holds)}", file=sys.stderr)
        return False
    standing = _standing_findings(root, book_id)
    print(
        f"[run] {book_id}: the design audit holds {chapter_id}"
        + (f" ({standing.count('; ') + 1} blocking findings stand)" if standing else "")
        + "; running the design stage before it is drafted",
        file=sys.stderr,
    )
    failure: BookForgeError | None = None
    try:
        execute_book_design(root, book_id, provider=provider)
    except BookForgeError as exc:
        # A limit, an unknown outcome or a context overflow says more than this would.
        if type(exc) is not BookForgeError:
            raise
        failure = exc
    holds = _drafting_holds(root, book_id)
    if chapter_id not in holds:
        return True
    reason = str(failure or "")
    # The audit's own refusal lists the findings as JSON; they are named below.
    stopped = f" The design stage stopped: {reason[:400]}" if reason and not reason.startswith("Independent design audit found blocking issues") else ""
    held_by = f"held by {', '.join(holds[chapter_id])}" if holds[chapter_id] else "held until the design is audited again"
    raise DesignHoldsChapter(
        f"{book_id} {chapter_id} is not drafted: its design audit has not cleared it ({held_by}). "
        f"Standing findings: {_standing_findings(root, book_id) or 'none recorded'}.{stopped}"
    ) from failure


def advance_book(
    project: Path | str,
    book_id: str,
    *,
    locales: list[str] | None = None,
    until: str = "export",
    provider=None,
    max_steps: int = 4000,
) -> dict[str, object]:
    """Carry a book from where it stands to where it is asked to stop.

    Every stage recovers before it dispatches, so a truncated answer, an
    unparseable one or a claim whose lease expired costs a retry instead of a
    person at the keyboard. The driver halts on exactly two things: a task whose
    outcome only a person can resolve, and a task that has spent its retries.
    """
    if until not in ADVANCE_STAGES:
        raise BookForgeError(f"Unknown stage: {until} ({', '.join(ADVANCE_STAGES)})")
    root = _project_root(project)
    runner = provider or run_opencode_role
    if book_id not in {str(book["id"]) for book in list_books(root)}:
        raise BookForgeError(f"Unknown book: {book_id}")
    _assert_engagement_contracts_ready(root, book_id)
    wanted = ADVANCE_STAGES[: ADVANCE_STAGES.index(until) + 1]
    done: dict[str, object] = {"book": book_id, "stages": [], "chapters": 0, "halted": None}
    lock = _advance_lock(root, book_id)
    lock.__enter__()

    def guard() -> None:
        state = recover_before_dispatch(root)
        _halt_if_a_person_is_needed(state)

    def stage(name: str, action) -> object:
        """Run one stage, recovering and retrying when it fails.

        Recovery used to happen only between stages, so a failure inside one
        reached the caller as the engine's own message with the run left blocked
        and nothing said about what to do next.
        """
        last = ""
        failure: BookForgeError | None = None
        for attempt in range(MAX_STAGE_ATTEMPTS):
            guard()
            try:
                return action()
            except AdvanceHalted:
                raise
            except ProviderLimitReached:
                # Settled before the call was made: three attempts spend three
                # windows of latency for the same refusal.
                raise
            except BookForgeError as exc:
                last = str(exc)
                failure = exc
                state = recover_before_dispatch(root)
                _halt_if_a_person_is_needed(state, context=f"{name} failed: {last}")
                # Recovery is not the licence to retry — a healthy run is. A failure
                # that settles cleanly leaves nothing to recover, which is the
                # better-behaved case and used to be the fatal one: the technical
                # editor spent its ceiling on CH-0005 and the stage gave up on the
                # first ask, on a role that answers 15 times in 18 and once answered
                # the identical envelope that had just come back empty.
                how = "recovered and retrying" if state["recovered"] else "retrying"
                if attempt + 2 <= MAX_STAGE_ATTEMPTS:
                    print(
                        f"[advance] {name} failed ({last}); {how} {attempt + 2}/{MAX_STAGE_ATTEMPTS}",
                        file=sys.stderr,
                    )
        raise AdvanceHalted(
            f"{name} failed {MAX_STAGE_ATTEMPTS} times in a row: {last}. "
            "Read the attempt's raw output before spending another call."
        ) from failure

    if "design" in wanted and _advance_needs_design(root, book_id):
        # A design whose audit blocks only on later chapters goes to the chapters at
        # once: the repair rounds are spent when the chapter stage reaches a chapter
        # the audit holds. Contracts with no engine audit get the design stage as before.
        upcoming = _next_chapter_to_draft(root, book_id) if "chapters" in wanted else None
        holds = _drafting_holds(root, book_id) if upcoming else {}
        if upcoming and holds and upcoming not in holds:
            print(f"[advance] {book_id}: drafting from {upcoming} first; the design audit holds {_held_summary(holds)}", file=sys.stderr)
        else:
            _log_step(1, len(wanted), "design", "→")
            stage("design", lambda: execute_book_design(root, book_id, provider=runner))
            done["stages"].append("design")

    if "chapters" in wanted:
        for step in range(max_steps):
            try:
                stage("chapters", lambda: run_next(root, book_id=book_id, provider=runner))
            except AdvanceHalted as exc:
                if "No ordinary chapter draft is ready" in str(exc):
                    break
                if isinstance(exc.__cause__, DesignHoldsChapter):
                    # The design stage ran for this chapter and the audit still holds
                    # it: the chapters before it are drafted and the receipt names
                    # what is held and why.
                    done["halted"] = str(exc.__cause__)
                    break
                raise
            done["chapters"] = int(done["chapters"]) + 1
            _log_step(2, len(wanted), f"chapters ({done['chapters']} steps)", "→")
        else:
            raise AdvanceHalted(f"chapter loop did not settle within {max_steps} steps")
        done["stages"].append("chapters")

    targets = list(locales or [])
    if done["halted"]:
        # A book with chapters held is not translated or exported.
        wanted = [name for name in wanted if name in {"design", "chapters"}]
    if "translate" in wanted and targets:
        for locale in targets:
            _log_step(3, len(wanted), f"translate {locale}", "→")
            stage(f"translate {locale}", lambda locale=locale: translate_next(root, book_id, locale, provider=runner, run_all=True))
        done["stages"].append("translate")

    if "export" in wanted:
        editions = {}
        source_language = str(_read_json(root / "book-forge.yaml").get("source_language", "en"))
        for language in [source_language, *targets]:
            _log_step(4, len(wanted), f"export {language}", "→")
            editions[language] = {
                "epub": export_epub(root, book_id, language),
                "pdf": export_pdf(root, book_id, language),
            }
        done["editions"] = editions
        done["stages"].append("export")

    lock.__exit__(None, None, None)
    done["ready"] = _advance_receipt(root, book_id)
    _log_receipt(done)
    return done


def _advance_receipt(root: Path, book_id: str) -> dict[str, object]:
    """What the driver produced, so the caller does not have to go and look."""
    book = root / "books" / book_id
    outline = book / "outline.yaml"
    chapters = sorted(outline.parent.glob("chapters/CH-*.json"))
    plan = _load_plan(root)
    states = {str(task["id"]): str(task["state"]) for task in plan["tasks"] if book_id in str(task["id"])}
    receipt = {
        "outline_chapters": len(_read_json(outline).get("chapters", [])) if outline.is_file() else 0,
        "chapter_contracts": len(chapters),
        "manuscript_chapters": len(list((book / "manuscript" / "chapters").glob("CH-*.md"))),
        "tasks": states,
        "cost": round(float(telemetry_report(root).get("by_book", {}).get(book_id, {}).get("cost", 0.0)), 4),
    }
    audit_path = book / "design-audit.json"
    audit = _read_json(audit_path) if audit_path.is_file() else {}
    blocking = [row for row in audit.get("findings", []) if row.get("severity") == "blocking"]
    receipt["design_audit"] = {"state": audit.get("state"), "blocking": len(blocking), "ran": audit_path.is_file()}
    # Contracts on disk are not readiness. The independent audit reads the design
    # against canon, and a blocking finding there means the book would be written
    # around a contradiction.
    receipt["ready_to_write"] = bool(
        receipt["outline_chapters"]
        and receipt["chapter_contracts"] == receipt["outline_chapters"]
        and states.get(f"DESIGN-{book_id}") == "succeeded"
        # An absent verdict is not a clean one: a book was reported ready to write on
        # the strength of an audit that had never run.
        and audit_path.is_file()
        and not blocking
    )
    if blocking:
        receipt["blocked_by"] = [
            {"id": row.get("id"), "issue": str(row.get("issue", ""))[:200], "chapters": row.get("repair_scope", [])}
            for row in blocking
        ]
    closed = _closed_chapter_ids(root, book_id)
    held = {chapter: ids for chapter, ids in _drafting_holds(root, book_id).items() if chapter not in closed}
    if held:
        receipt["held"] = held
    return receipt


def _next_chapter_to_draft(root: Path, book_id: str) -> str | None:
    """The chapter `run --book` would draft next: the first contract, as it reads them, with no prose on the page."""
    book = root / "books" / book_id
    for contract_path in sorted((book / "chapters").glob("CH-*.json")):
        chapter_id = str(_read_json(contract_path).get("id") or contract_path.stem)
        if not (book / "manuscript" / "chapters" / f"{chapter_id}.md").exists():
            return chapter_id
    return None


def _log_receipt(done: dict[str, object]) -> None:
    ready = done.get("ready") or {}
    print(
        f"[advance] stages {', '.join(done['stages']) or 'none'} · "
        f"outline {ready.get('outline_chapters', 0)} chapters · "
        f"contracts {ready.get('chapter_contracts', 0)} · "
        f"manuscript {ready.get('manuscript_chapters', 0)} · "
        f"cost ${ready.get('cost', 0)} · "
        f"{'ready to write' if ready.get('ready_to_write') else 'NOT ready to write'}"
        + (f" — design audit blocking on {', '.join(str(row['id']) for row in ready.get('blocked_by', []))}" if ready.get("blocked_by") else "")
        + (f" — holds {_held_summary(ready['held'])}" if ready.get("held") else ""),
        file=sys.stderr,
    )


def _assert_engagement_contracts_ready(root: Path, book_id: str) -> None:
    """Stop a run at the contracts that cannot be written yet.

    The gate reads the contracts on disk, not the outline copy: a designer may
    have repaired a row without syncing the outline, and the writer is handed the
    contract. A contract without a valid exemption and the three engagement
    fields is refused before a model is called."""
    problems: list[str] = []
    for chapter_id, row in _engagement_chapter_entries(root, book_id):
        if _chapter_engagement_status(row) != "invalid":
            continue
        parts: list[str] = []
        missing = _chapter_engagement_missing_fields(row)
        if missing:
            parts.append("missing " + ", ".join(missing))
        chapter_kind = row.get("chapter_kind")
        if chapter_kind and chapter_kind not in CHAPTER_EXEMPT_KINDS:
            parts.append(f"has unknown chapter_kind {chapter_kind!r}")
        elif chapter_kind and not str(row.get("exempt_reason") or "").strip():
            parts.append(f"has chapter_kind {chapter_kind!r} without an exempt_reason")
        problems.append(f"{chapter_id} {' and '.join(parts) if parts else 'is invalid'}")
    if problems:
        raise BookForgeError(
            "Chapter contracts cannot run: "
            + "; ".join(problems)
            + f". Repair the contracts under books/{book_id}/chapters before running."
        )


@_step(lambda arguments: f"run {arguments['task_id'] or arguments['book_id'] or 'next'}")
def run_next(
    project: Path | str,
    *,
    book_id: str | None = None,
    task_id: str | None = None,
    provider=None,
) -> dict[str, object]:
    """One step of the run, with a call refused before it was answered asked again.

    A technical-editor call refused for content (403, `data_inspection_failed`) with
    nothing written ended `run --book`, and the next `run` asked the identical
    question and passed. Nothing was accepted, so the step is dispatched again
    here, after the silence wait, as the next command would dispatch it and reusing
    what it would reuse, until a task it failed has been refused MAX_AUTO_RETRIES
    times in this command. A limit and an accepted call of unknown outcome are not
    refusals of this kind and leave at once, as before.
    """
    root = _project_root(project)
    refused: dict[str, int] = {}
    while True:
        seen = len(_load_plan(root)["attempts"])
        try:
            return _run_next_step(root, book_id=book_id, task_id=task_id, provider=provider)
        except BookForgeError as failure:
            refusal = _refusal_behind(failure)
            if refusal is None:
                raise
            failed = [row for row in _load_plan(root)["attempts"][seen:] if row.get("state") == "validation_failed"]
            for row in failed:
                refused[str(row["task"])] = refused.get(str(row["task"]), 0) + 1
            # No settled attempt means a claim is still held, and the next dispatch
            # would only be told `Task is not ready` in place of the refusal.
            if not failed or max(refused.values()) > MAX_AUTO_RETRIES:
                raise
            tasks = ", ".join(sorted({str(row["task"]) for row in failed}))
            asked = max(refused[str(row["task"])] for row in failed)
            print(f"[run] {tasks}: {refusal}; asking again {asked + 1}/{MAX_AUTO_RETRIES + 1}", file=sys.stderr)
            _wait_before_retry("run", tasks, asked, refusal, provider or run_opencode_role)


def _refusal_behind(failure: BaseException | None) -> ProviderProducedNothing | None:
    """The refusal a failure is, or the one a stage wrapped it around (`raise ... from`)."""
    while failure is not None:
        if isinstance(failure, ProviderProducedNothing):
            return failure
        failure = failure.__cause__
    return None


def _run_next_step(
    root: Path,
    *,
    book_id: str | None = None,
    task_id: str | None = None,
    provider=None,
) -> dict[str, object]:
    if task_id:
        match = re.fullmatch(r"DRAFT-(BOOK-\d{4})-(CH-\d{4})", task_id)
        if not match:
            raise BookForgeError(f"Task route is not executable by run yet: {task_id}")
        return draft_chapter(root, match.group(1), match.group(2), provider=provider)
    books = list_books(root)
    if book_id:
        books = [book for book in books if book["id"] == book_id]
        if not books:
            raise BookForgeError(f"Unknown book: {book_id}")
        _assert_engagement_contracts_ready(root, book_id)
    for book in sorted(books, key=lambda row: (int(row.get("order", 0)), str(row["id"]))):
        for contract_path in sorted((root / "books" / str(book["id"]) / "chapters").glob("CH-*.json")):
            contract = _read_json(contract_path)
            draft_path = root / "books" / str(book["id"]) / "work" / str(contract["id"]) / "draft.md"
            final_path = root / "books" / str(book["id"]) / "manuscript" / "chapters" / f"{contract['id']}.md"
            if final_path.exists():
                if _closed_style_pending(root, str(book["id"]), str(contract["id"])):
                    return recheck_style_closed_chapter(root, str(book["id"]), str(contract["id"]), contract, provider or run_opencode_role)
                continue
            if _require_clean_design(root, str(book["id"]), str(contract["id"]), provider):
                # The design stage may have repaired contracts and reopened a chapter
                # before this one, so the book is read again from its first chapter.
                return _run_next_step(root, book_id=book_id, task_id=task_id, provider=provider)
            if contract.get("pivotal") and not draft_path.exists():
                return produce_pivotal_chapter(root, str(book["id"]), str(contract["id"]), provider=provider)
            if draft_path.exists():
                return review_and_close_chapter(root, str(book["id"]), str(contract["id"]), provider=provider)
            if not draft_path.exists():
                return draft_chapter(root, str(book["id"]), str(contract["id"]), provider=provider)
    raise BookForgeError("No ordinary chapter draft is ready; design a book or use the pivotal workflow")


def _closed_style_pending(root: Path, book_id: str, chapter_id: str) -> bool:
    """A closed chapter is pending style recheck when style review is enabled
    and its STYLE-* advisory outputs are not materialized, or its style-only
    revision has not landed yet."""
    try:
        config = _read_json(root / "book-forge.yaml")
    except Exception:
        config = {}
    if not _style_review_enabled(config):
        return False
    plan = _load_plan(root)
    reviser_id = f"REVISE-STYLE-{book_id}-{chapter_id}"
    if any(t["id"] == reviser_id and t["state"] in {"pending", "running"} for t in plan["tasks"]):
        return True
    reviews = root / "books" / book_id / "reviews" / chapter_id
    return not any(reviews.glob("style-*.json"))


def _with_contract_heading(prose: str, contract: dict[str, object]) -> str:
    """Promote a chapter under its contract title, whichever path wrote the prose.

    The title used to be enforced only on the branch where the style check found
    nothing, so a chapter that went through the reviser kept whatever heading the
    model returned: Landfall shipped `Chapter Two — ...` and `III — ...` against
    contract titles carrying neither prefix, three conventions in one book."""
    title = str(contract.get("title") or "").strip()
    lines = prose.split("\n")
    if not title or not lines or not lines[0].startswith("#"):
        return prose
    if lines[0].lstrip("# ").strip() == title:
        return prose
    lines[0] = f"# {title}"
    return "\n".join(lines)


def _title_is_beat_prefix(chapter: dict[str, object]) -> bool:
    """True when a designer's title is only the opening words of its own beat.

    Measured on Landfall's twenty-one designer titles: the beat heads run from two
    words (`At waelu`) to six (`At the counting the floor is`), so a four-word floor
    caught none of the short ones. At floors 3 and 2 alike, none of the six titles
    known to be good is flagged — including the three-word `The Mistimed Dawn`.
    The floor is 2 because the errors are not symmetric: a false positive costs a
    suggestion and the writer names the chapter instead, a false negative ships a
    broken title through both editions and the translation. One word is left alone;
    a single common word coincides with a beat's opening too easily to mean anything."""
    title = re.sub(r"\s+", " ", str(chapter.get("title") or "")).strip()
    if len(title.split()) < 2:
        return False
    beats = chapter.get("beats")
    if not isinstance(beats, list):
        return False
    return any(re.sub(r"\s+", " ", str(beat)).strip().casefold().startswith(title.casefold()) for beat in beats)


def recheck_style_closed_chapter(
    root: Path,
    book_id: str,
    chapter_id: str,
    contract: dict[str, object],
    runner,
) -> dict[str, object]:
    """Style-check a closed chapter (advisory). If findings surface, re-revise
    the manuscript prose with the reviser; never re-opens state.yaml/reader-state.
    The reviser is told the chapter's kept sentences (M114), and a revision that
    drops one is refused: the chapter keeps its prose."""
    ms_path = root / "books" / book_id / "manuscript" / "chapters" / f"{chapter_id}.md"
    if not ms_path.is_file():
        raise BookForgeError(f"No manuscript prose for closed chapter {chapter_id}")
    prose = ms_path.read_text(encoding="utf-8")
    style_findings = _call_style_review(root, book_id, chapter_id, contract, prose, runner) + _repetition_findings(prose)
    # What the last sequence check of a style revision left open is owed a disposition.
    style_findings += _sequence_rejected_findings(root, book_id, chapter_id)
    title = str(contract.get("title") or "").strip()
    if not style_findings and title:
        lines = prose.split("\n")
        if lines and lines[0].startswith("#") and lines[0].lstrip("# ").strip() != title:
            lines[0] = f"# {title}"
            # Deterministic repair, no model call: still atomic, still recorded in the
            # registry and in git, so it cannot desync the artifact hash the way a bare
            # write_text did.
            relative = str(ms_path.relative_to(root))
            payload = ("\n".join(lines).rstrip() + "\n").encode()
            _write_bytes_atomic(ms_path, payload)
            _refresh_registry_hashes(root, [{"path": relative, "target_hash": _sha256_bytes(payload)}])
            _scoped_git_commit(root, [relative], f"heading-{chapter_id}", message=f"book-forge: repair heading {book_id} {chapter_id}")
            return {"state": "style_clean", "book": book_id, "chapter": chapter_id, "findings": 0, "heading": title}
        return {"state": "style_clean", "book": book_id, "chapter": chapter_id, "findings": 0}
    if not style_findings:
        return {"state": "style_clean", "book": book_id, "chapter": chapter_id, "findings": 0}
    reviser_id = f"REVISE-STYLE-{book_id}-{chapter_id}"
    sequence_output = f"books/{book_id}/reviews/{chapter_id}/sequence.json"
    plan = _load_plan(root)
    if not any(t["id"] == reviser_id for t in plan["tasks"]):
        add_task(
            root,
            reviser_id,
            "reviser",
            deps=[],
            priority=70,
            outputs=[
                f"books/{book_id}/manuscript/chapters/{chapter_id}.md",
                f"books/{book_id}/reviews/{chapter_id}/style-dispositions.json",
                sequence_output,
            ],
        )
    else:
        _declare_sequence_output(root, reviser_id, sequence_output)
    keep = _kept_sentences(root, book_id, chapter_id, prose)
    envelope = build_envelope(
        root,
        role="reviser",
        task_capsule={
            "book": book_id, "chapter": chapter_id, "contract": contract, "draft": prose, "findings": style_findings,
            "mode": "style-only", **({"keep": keep} if keep else {}),
        },
        imports=list(contract.get("imports", [])),
        state={},
        tools=[],
        max_output_tokens=_reviser_budget(contract, style_findings),
    )
    claim = claim_task(root, reviser_id, request_hash=str(envelope["hash"]))
    attempt_dir = Path(claim["capsule"]).parent
    _write_bytes_atomic(attempt_dir / "envelope.json", envelope["bytes"])
    try:
        result = runner("reviser", envelope, attempt_dir)
    except ProviderProducedNothing as refused:
        # Settled here so `run_next` can claim it again in the same process (M110).
        _set_attempt_failure(root, claim["attempt"], block=False, reason=str(refused))
        raise
    mark_provider_accepted(root, claim["attempt"], str(result["session_id"]))
    try:
        value = _parse_contract_json(str(result["text"]))
        validated = _validate_revision(contract, value, style_findings, [], baseline_prose=prose)
        lost = [sentence for sentence in keep if _quoted(sentence) not in _quoted(validated["prose_markdown"])]
        if lost:
            raise BookForgeError(f"The style revision of {chapter_id} drops a kept sentence: {_quoted_sentences(lost)}")
    except BookForgeError as exc:
        _set_attempt_failure(root, claim["attempt"], block=True, reason=str(exc))
        raise
    checked_prose, sequence_record = _sequence_gate(
        root, book_id, chapter_id, contract, str(validated["prose_markdown"]), runner,
        reviser_task=reviser_id, reviser_attempt=str(claim["attempt"]),
        gate_contract=_revision_measure(contract, prose),
        settled=_sequence_settled(style_findings, value.get("dispositions")),
    )
    outputs = {
        f"books/{book_id}/manuscript/chapters/{chapter_id}.md": _with_contract_heading(checked_prose, contract).rstrip() + "\n",
        f"books/{book_id}/reviews/{chapter_id}/style-dispositions.json": _json_bytes({"schema": 1, "chapter": chapter_id, "dispositions": value["dispositions"]}),
        sequence_output: _json_bytes(sequence_record),
    }
    manifest = stage_outputs(root, claim["attempt"], outputs)
    receipt = record_execution(
        root,
        claim["attempt"],
        claim["fence"],
        output_hash=_sha256_bytes(_json_bytes(manifest)),
        telemetry=_provider_telemetry(result, envelope),
    )
    promote_task(root, claim["attempt"], claim["fence"])
    _sequence_rejected_path(root, book_id, chapter_id).unlink(missing_ok=True)
    _note_written(_sequence_rejected_path(root, book_id, chapter_id))
    passages = _revise_sequence_notes(root, book_id, chapter_id, sequence_record, runner)
    calls = 4 + sum(len(row["calls"]) for row in sequence_record["rounds"]) + int((passages or {}).get("calls") or 0)
    return {
        "state": "style_revised", "book": book_id, "chapter": chapter_id, "calls": calls, "findings": len(style_findings),
        "receipt": receipt["attempt"], **({"passages": passages} if passages else {}),
    }


# The calls this review pass makes, as (key, role, task prefix, output).
#
# The technical editor is two of them. Its capsule grew with the book — 19429
# characters of context at CH-0004, 35126 at CH-0009, 48037 at CH-0010 — while the
# prose it reads stayed flat, because what grows is the canon a chapter imports and
# the blocks themselves fatten as chapters close and write back into them. This
# engine slices against that shape everywhere else and the role that gates every
# chapter had none of it.
#
# Split by dimension, which is a line the role's own answer already draws. The
# contract half is asked with no imports at all: the contract, the chapter's own
# state, and the consequence extraction, all of which are read off the prose in
# front of it. The canon half keeps the imports and is asked the four checks whose
# answer lives in a block. The first no longer follows the book's length; the
# second still does, and that is inherent to the question.
REVIEW_CALLS = (
    ("cold-reader", "cold-reader", "REVIEW-COLD", "cold-reader.json"),
    ("technical-editor", "technical-editor", "REVIEW-TECH", "technical-editor.json"),
    ("technical-contract", "technical-editor", "REVIEW-TECHC", "technical-editor-contract.json"),
)
# A stranger reads the chapter and the prose before it, nothing else. Three
# chapters is enough to carry a voice and the state of the story without turning
# the read into a recall test; chapter one reads with no prior text at all.
COLD_READER_PRIOR_CHAPTERS = 3
# What each half of the technical review is asked, in the capsule as well as in the
# prompt, so neither half reports a defect it was not given the material to judge.
TECHNICAL_ASKED = {
    "technical-editor": ["voice", "knowledge", "place", "era"],
    "technical-contract": ["contract", "state", "consequences"],
}


def _ensure_review_tasks(root: Path, book_id: str, chapter_id: str) -> dict[str, dict[str, object]]:
    draft_id = f"DRAFT-{book_id}-{chapter_id}"
    plan = _load_plan(root)
    if not any(task["id"] == draft_id and task["state"] == "succeeded" for task in plan["tasks"]):
        raise BookForgeError("Chapter must have a promoted draft before review")
    specs = [
        (
            f"{prefix}-{book_id}-{chapter_id}",
            role,
            [draft_id],
            [f"books/{book_id}/reviews/{chapter_id}/{output}"],
        )
        for _, role, prefix, output in REVIEW_CALLS
    ]
    existing = {str(task["id"]) for task in plan["tasks"]}
    for task_id, role, deps, outputs in specs:
        if task_id not in existing:
            add_task(root, task_id, role, deps=deps, priority=60, outputs=outputs)
    reviser_id = f"REVISE-{book_id}-{chapter_id}"
    sequence_output = f"books/{book_id}/reviews/{chapter_id}/sequence.json"
    plan = _load_plan(root)
    reviser = next((task for task in plan["tasks"] if task["id"] == reviser_id), None)
    if reviser is None:
        add_task(
            root,
            reviser_id,
            "reviser",
            deps=[spec[0] for spec in specs],
            priority=70,
            outputs=[
                f"books/{book_id}/manuscript/chapters/{chapter_id}.md",
                f"books/{book_id}/state.yaml",
                f"books/{book_id}/reader-state.md",
                f"books/{book_id}/reviews/{chapter_id}/dispositions.json",
                f"books/{book_id}/reviews/{chapter_id}/previous-synthetic.md",
                f"books/{book_id}/coldread-state/{chapter_id}.md",
                sequence_output,
            ],
        )
    else:
        _declare_sequence_output(root, reviser_id, sequence_output)
    plan = _load_plan(root)
    ids = [spec[0] for spec in specs] + [reviser_id]
    return {task_id: next(task for task in plan["tasks"] if task["id"] == task_id) for task_id in ids}


def _declare_sequence_output(root: Path, task_id: str, output: str) -> None:
    """Add the sequence record to a reviser task an older engine declared without it.

    `stage_outputs` refuses anything but an exact match of the declared outputs, so
    a REVISE task created before M101 could not stage the record it now writes. A
    task that already succeeded is history and is left as it is.
    """
    plan = _load_plan(root)
    task = next((row for row in plan["tasks"] if row["id"] == task_id), None)
    if task is None or task.get("state") == "succeeded" or output in task.get("outputs", []):
        return
    task["outputs"] = list(task.get("outputs", [])) + [output]
    _save_plan(root, plan)
    render_plan(root)


def _provider_telemetry(result: dict[str, object], envelope: dict[str, object], call_number: int = 1) -> dict[str, object]:
    telemetry = {key: result[key] for key in ("provider", "model", "variant", "session_id", "tokens", "cost", "latency_ms", "finish")}
    for key in ("stepped_from", "fell_back_from"):
        if result.get(key):
            telemetry[key] = result[key]
    telemetry.update({"envelope_hash": envelope["hash"], "estimated_input_tokens": envelope["estimated_input_tokens"], "call_number": call_number})
    if "chunk_telemetry" in result:
        telemetry["chunk_telemetry"] = result["chunk_telemetry"]
    return telemetry


def _chorus_telemetry(result: dict[str, object], envelope: dict[str, object]) -> dict[str, object]:
    """Telemetry for an advisory call, tolerant by design.

    `_provider_telemetry` indexes the provider's answer and is right to: a promoted
    task must account for itself. A chorus advisor is advisory, and the run already
    refuses to die on a malformed one — so it must not die on a missing telemetry
    field either. Whatever the provider reported is recorded, the rest is None. The
    receipt of a released claim (M120) is written from it too."""
    telemetry = {key: result.get(key) for key in ("provider", "model", "variant", "session_id", "tokens", "cost", "latency_ms", "finish")}
    for key in ("stepped_from", "fell_back_from"):
        if result.get(key):
            telemetry[key] = result[key]
    telemetry.update({"envelope_hash": envelope["hash"], "estimated_input_tokens": envelope["estimated_input_tokens"]})
    return telemetry


REVIEW_FINDING_FIELDS = frozenset({"id", "dimension", "severity", "evidence", "issue", "fix_required"})
# What the cold reader reports beside its findings. Its answer bound limits how
# many findings it may list; these three have bounds of their own.
COLD_READER_MAX_EVENTS = 5
COLD_READER_MAX_UNDEFINED_TERMS = 8
REVIEW_MAX_UNDEFINED_TERMS_DEFAULT = 3


def _validate_findings(
    value: dict[str, object], *, technical: bool
) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    """The findings this review can be acted on, and the ones it cannot.

    Raising on the first unreadable finding threw away the readable ones with it.
    Measured on CH-0004, the first chapter written after the writer and the reviser
    were put on one hand: the cold reader answered in well-formed JSON with several
    usable findings, one of them carrying `evidence` as a sentence instead of the
    object the contract asks for and no `fix_required`. That one field discarded the
    review, then the chapter, then a run of twenty-six.

    This is the rule the rest of the engine already follows — what a model returns
    that cannot be used is set aside and recorded, and the run goes on. The critic
    does it for a finding that cites nothing, the auditor for evidence it cannot
    resolve. A review where *nothing* survives is still a failure, because that is
    an answer nobody can act on and the retry exists for it.
    """
    findings = value.get("findings")
    if not isinstance(findings, list):
        raise BookForgeError("Review output has no findings list")
    usable: list[dict[str, object]] = []
    set_aside: list[dict[str, object]] = []
    seen = set()
    for index, finding in enumerate(findings, start=1):
        if not isinstance(finding, dict):
            set_aside.append({"position": index, "why": "the finding is not an object", "finding": finding})
            continue
        missing = sorted(REVIEW_FINDING_FIELDS - finding.keys())
        if technical and "objective" not in finding:
            missing.append("objective")
        if missing:
            set_aside.append({
                "position": index,
                "id": finding.get("id"),
                "why": f"missing {', '.join(missing)}",
                "finding": finding,
            })
            continue
        if finding["id"] in seen or finding["severity"] not in {"blocking", "warning", "note"}:
            set_aside.append({
                "position": index,
                "id": finding.get("id"),
                "why": "duplicate id or invalid severity",
                "finding": finding,
            })
            continue
        seen.add(finding["id"])
        usable.append(finding)
    if findings and not usable:
        raise BookForgeError("Review finding is missing required evidence fields")
    return usable, set_aside


def _validate_cold_reader_result(value: dict[str, object]) -> None:
    """The three reports the cold reader owes beside its findings.

    `findings` is bounded by `answer_bound`; what happened, what a stranger could
    not define and what is at stake are the reader's own evidence that the chapter
    moves and can be followed, so they have bounds of their own. An answer without
    them is refused like any other malformed review: the retry exists to get one
    that carries them.
    """
    events = value.get("events")
    if not isinstance(events, list):
        raise BookForgeError("Cold-reader output has no events list")
    if len(events) > COLD_READER_MAX_EVENTS:
        raise BookForgeError(
            f"Cold-reader output has {len(events)} events; the bound is {COLD_READER_MAX_EVENTS}"
        )
    if any(not isinstance(event, str) for event in events):
        raise BookForgeError("Cold-reader events must be strings")
    terms = value.get("undefined_terms")
    if not isinstance(terms, list):
        raise BookForgeError("Cold-reader output has no undefined_terms list")
    if len(terms) > COLD_READER_MAX_UNDEFINED_TERMS:
        raise BookForgeError(
            f"Cold-reader output has {len(terms)} undefined terms; "
            f"the bound is {COLD_READER_MAX_UNDEFINED_TERMS}"
        )
    if any(
        not isinstance(term, dict)
        or not isinstance(term.get("term"), str)
        or not isinstance(term.get("quote"), str)
        for term in terms
    ):
        raise BookForgeError("Cold-reader undefined_terms must be objects with term and quote")
    stakes = value.get("stakes")
    if not isinstance(stakes, str):
        raise BookForgeError("Cold-reader output has no stakes line")


def _review_max_undefined_terms(root: Path) -> int:
    """`review.max_undefined_terms`, or three when the project does not set it."""
    review = _project_config(root).get("review")
    named = review.get("max_undefined_terms") if isinstance(review, dict) else None
    if isinstance(named, int) and not isinstance(named, bool) and named >= 0:
        return named
    return REVIEW_MAX_UNDEFINED_TERMS_DEFAULT


def _cold_reader_engine_findings(root: Path, value: dict[str, object]) -> list[dict[str, object]]:
    """The blocking findings the engine adds after the cold reader's report.

    A chapter where nobody does anything that changes the situation, or where the
    protagonist has nothing to gain or lose, does not move; too many undefined terms
    is a stranger lost in the first pages. Each finding carries the offending report
    as evidence and states the count against the limit it broke.
    """
    events = list(value["events"])
    terms = list(value["undefined_terms"])
    stakes = str(value["stakes"])
    findings: list[dict[str, object]] = []

    def add(dimension: str, evidence: list[object], issue: str) -> None:
        findings.append({
            "id": f"F-ENG-{len(findings) + 1:04d}",
            "dimension": dimension,
            "severity": "blocking",
            "source": "engine",
            "evidence": evidence,
            "issue": issue,
            "fix_required": True,
        })

    if not events:
        add(
            "pacing",
            events,
            f"No event: 0 of at most {COLD_READER_MAX_EVENTS} lines say what a character "
            "does that changes the situation",
        )
    if not stakes.strip():
        add("pacing", [], "No stakes: 0 of 1 line says what the protagonist can gain or lose here")
    limit = _review_max_undefined_terms(root)
    if len(terms) > limit:
        add("clarity", terms, f"{len(terms)} undefined terms, over the limit of {limit}")
    return findings


def _materialize_review_result(
    root: Path,
    task_id: str,
    claim: dict[str, object],
    envelope: dict[str, object],
    result: dict[str, object],
    value: dict[str, object],
) -> dict[str, object]:
    plan = _load_plan(root)
    task = next(row for row in plan["tasks"] if row["id"] == task_id)
    output = str(task["outputs"][0])
    manifest = stage_outputs(root, claim["attempt"], {output: _json_bytes({"schema": 1, **value})})
    receipt = record_execution(
        root,
        claim["attempt"],
        claim["fence"],
        output_hash=_sha256_bytes(_json_bytes(manifest)),
        telemetry=_provider_telemetry(result, envelope),
    )
    promote_task(root, claim["attempt"], claim["fence"])
    return receipt


def _cold_reader_capsule(
    root: Path,
    book_id: str,
    chapter_id: str,
    contract: dict[str, object],
    draft: str,
) -> dict[str, object]:
    """The stranger's whole world: this chapter and the prose just before it.

    No contract, no synopsis, no reader-state and no `coldread-state`: those carry
    the canon the writer and reviser work from, and a reader holding them knows
    every invented term before the prose has had to earn it.
    """
    title = str(contract.get("title") or "").strip()
    if not title:
        title = next((line[2:].strip() for line in draft.splitlines() if line.startswith("# ")), "")
    prior: list[dict[str, object]] = []
    manuscript_dir = root / f"books/{book_id}/manuscript/chapters"
    if manuscript_dir.is_dir():
        for path in sorted(manuscript_dir.glob("*.md")):
            if path.stem < chapter_id:
                prior.append({"chapter": path.stem, "prose": path.read_text(encoding="utf-8")})
    return {
        "book": book_id,
        "chapter": chapter_id,
        "title": title,
        "prose": draft,
        "prior_chapters": prior[-COLD_READER_PRIOR_CHAPTERS:],
        "answer_bound": f"Report at most {REVIEW_MAX_FINDINGS} findings, most severe first.",
    }


def _call_parallel_reviews(
    root: Path,
    book_id: str,
    chapter_id: str,
    contract: dict[str, object],
    draft: str,
    writer_consequences: dict[str, object],
    runner,
) -> tuple[dict[str, object], dict[str, object], list[dict[str, object]]]:
    materialized = {}
    for key, _, prefix, output in REVIEW_CALLS:
        task_id = f"{prefix}-{book_id}-{chapter_id}"
        review_path = root / f"books/{book_id}/reviews/{chapter_id}/{output}"
        plan = _load_plan(root)
        task = next((row for row in plan["tasks"] if row["id"] == task_id), None)
        if review_path.is_file() and task and task["state"] == "succeeded":
            materialized[key] = _read_json(review_path)
    if len(materialized) == len(REVIEW_CALLS):
        return (
            materialized["cold-reader"],
            _merge_technical_halves(materialized["technical-editor"], materialized["technical-contract"]),
            [],
        )
    jobs = []
    # A pass of two roles can half-succeed, and the resume above only understood
    # total success. On CH-0005 the cold reader answered, was validated and
    # promoted, the technical editor beside it spent its ceiling and raised, and
    # the retry re-claimed both — dying on `Only a running attempt can be marked
    # accepted` for the one already promoted. A partial result is not no result:
    # whatever answered is reused, and only what did not is asked again.
    if materialized:
        print(
            f"[review] {chapter_id}: reusing the {', '.join(sorted(materialized))} answer already paid for",
            file=sys.stderr,
        )
    # Two halves of one role, and the second is the reason this pass exists in this
    # shape: a claim per half, so a run that dies between them pays for one call
    # again and not for both.
    for key, role, prefix, _ in REVIEW_CALLS:
        task_id = f"{prefix}-{book_id}-{chapter_id}"
        if key in materialized:
            continue
        capsule = {
            "book": book_id, "chapter": chapter_id, "contract": contract, "prose": draft,
            # The bound the engine owns, in the question rather than only in the
            # prompt. Measured on the translation critic across twelve calls: the
            # unbounded question answered 0 of 4 and stopped at the reasoning
            # ceiling every time, the bounded one answered 4 of 4, and halving the
            # text it read did not help. This role gates a chapter, so it cannot be
            # set aside when it fails to answer.
            "answer_bound": f"Report at most {REVIEW_MAX_FINDINGS} findings, most severe first.",
        }
        if key == "cold-reader":
            capsule = _cold_reader_capsule(root, book_id, chapter_id, contract, draft)
        if key in TECHNICAL_ASKED:
            capsule["asked"] = TECHNICAL_ASKED[key]
        if key == "technical-contract":
            capsule["writer_consequences"] = writer_consequences.get("consequences", [])
            # The whole point of the half: the questions it is asked are answered
            # against the prose and the contract, so it is asked without the canon
            # whose size follows how far the book has got.
            capsule["has_full_canon"] = False
        envelope = build_envelope(
            root,
            role=role,
            task_capsule=capsule,
            imports=[] if key == "technical-contract" else list(contract.get("imports", [])),
            state={},
            tools=[],
            max_output_tokens=2500 if key == "cold-reader" else 3000,
        )
        claim = claim_task(root, task_id, request_hash=str(envelope["hash"]))
        attempt_dir = Path(claim["capsule"]).parent
        _write_bytes_atomic(attempt_dir / "envelope.json", envelope["bytes"])
        jobs.append((key, role, task_id, envelope, claim, attempt_dir))
    # Held from the moment they are claimed, and dropped as each is promoted. The
    # calls themselves can raise — a reviewer that spends its ceiling on every
    # re-ask does — and a claim left behind by that becomes `outcome_unknown` and
    # stops the run for a person.
    unsettled = {task_id: claim for _, _, task_id, _, claim, _ in jobs}

    def abandon(reason: str) -> None:
        for _, claim in unsettled.items():
            try:
                _set_attempt_failure(root, claim["attempt"], block=False, reason=reason)
            except BookForgeError:
                pass

    parsed: dict[str, dict[str, object]] = dict(materialized)
    receipts_by_key: dict[str, dict[str, object]] = {}

    def settle(key, role, task_id, envelope, claim, result) -> None:
        """Validate and promote one review the moment it returns.

        The batch used to promote nothing until all three futures had finished, so a
        `run --next` killed by a wrapper's timeout during the review batch lost the
        cold reader's and the contract review's answers although both had come back
        and been paid for. Settled one at a time on this thread, a kill costs only
        the calls still in flight.
        """
        mark_provider_accepted(root, claim["attempt"], str(result["session_id"]))
        _refuse_empty_answer(role, task_id, result)
        value = _parse_contract_json(str(result["text"]))
        if key == "cold-reader":
            _validate_cold_reader_result(value)
        usable, set_aside = _validate_findings(value, technical=role == "technical-editor")
        if set_aside:
            print(
                f"[{role}] {len(set_aside)} finding(s) set aside as unreadable, "
                f"{len(usable)} kept: {'; '.join(str(row['why']) for row in set_aside)}",
                file=sys.stderr,
            )
        if key == "cold-reader":
            # The reader's report is evidence like a finding, and the engine owes
            # the same disposition path: what it says nobody does or cannot define
            # is added beside the model's findings, not kept apart from them.
            usable.extend(_cold_reader_engine_findings(root, value))
        # The review is acted on through what survived, and what did not is
        # carried beside it rather than dropped on the floor.
        value["findings"] = usable
        value["set_aside"] = set_aside
        # Asked of the half that is given the material to answer it. The canon
        # half reads blocks and reports what contradicts them; the consequences a
        # chapter creates are read off the prose and the contract, which is the
        # other half's question.
        if key == "technical-contract" and not isinstance(value.get("consequences"), list):
            raise BookForgeError("Technical review has no independent consequence extraction")
        parsed[key] = value
        receipts_by_key[key] = _materialize_review_result(root, task_id, claim, envelope, result, value)
        unsettled.pop(task_id, None)

    # Every claim this pass holds, dropped as each one is promoted. Whatever is left
    # when the pass raises is settled before the exception leaves: an answer that
    # came back and could not be used is a *failed* attempt, and a sibling's claim
    # whose call raised is not an unknown outcome either. Left unsettled, both become
    # `outcome_unknown` and halt the run for a person, which is right only when the
    # engine does not know what happened. Here it does. One unusable review does not
    # discard the others: they are promoted as they return and reused on the retry.
    failures: list[BookForgeError] = []
    with ThreadPoolExecutor(max_workers=len(REVIEW_CALLS)) as executor:
        futures = {
            executor.submit(
                _ask_past_empty, runner, role, envelope, attempt_dir, *_role_ladder(root, role),
                fallback=_role_fallback(root, role),
            ): (key, role, task_id, envelope, claim)
            for key, role, task_id, envelope, claim, attempt_dir in jobs
        }
        for future in as_completed(futures):
            try:
                settle(*futures[future], future.result())
            except BookForgeError as unusable:
                failures.append(unusable)
    if failures:
        # Nothing here may raise on the way out: the caller must see the failure
        # that actually happened, not one invented by the cleanup.
        abandon(str(failures[0]))
        raise failures[0]
    receipts = [receipts_by_key[key] for key, *_ in REVIEW_CALLS if key in receipts_by_key]
    return (
        parsed["cold-reader"],
        _merge_technical_halves(parsed["technical-editor"], parsed["technical-contract"]),
        receipts,
    )


def _merge_technical_halves(canon: dict[str, object], contract: dict[str, object]) -> dict[str, object]:
    """The two calls of the technical editor, as the one review the caller reads.

    `verified` is the conjunction and cannot be anything else: each half is the only
    one that looked at its own half of the question, so a chapter is cleared when
    both clear it. The findings concatenate — they are renumbered `T-0001` upward by
    position before they reach the reviser, so the halves cannot collide on an id
    the dispositions are keyed by.
    """
    return {
        **canon,
        "findings": list(canon.get("findings") or []) + list(contract.get("findings") or []),
        "set_aside": list(canon.get("set_aside") or []) + list(contract.get("set_aside") or []),
        "consequences": list(contract.get("consequences") or []),
        "verified": bool(canon.get("verified")) and bool(contract.get("verified")),
    }


# What one chapter review may return. The same lever the translation critic's bound
# came from, and the same evidence: across twelve calls the unbounded question
# answered 0 of 4 and stopped at exactly 32000 reasoning tokens every time, the
# bounded one answered 4 of 4, and halving the text changed nothing. The technical
# editor spent its ceiling on two chapters running before this existed, and unlike
# the critic it gates the chapter rather than advising it.
REVIEW_MAX_FINDINGS = 6
# What the monolingual reader may return. Small for the same reason the critic's is:
# an answer bounded in the question is an answer that arrives.
LOCALE_READER_MAX_FINDINGS = 6
# How much of a chapter one monolingual call is asked to hold. Measured on
# landfall's CH-0001, 45 paragraphs read in one call: the reader had a bound of six
# and reported three, so the bound was never what stopped it — attention over a long
# text was. Raising the bound is the move that was already measured and lost, the
# unbounded question having returned nothing at all in four attempts out of four.
# Slicing turns the same allowance onto a quarter of the text instead.
LOCALE_SLICE_PARAGRAPHS = 12
# How many times one slice is asked before the passage is kept unrevised. Two, not
# three: the failure this covers is a malformed answer, which a second ask clears or
# does not, and a third would spend a call per slice on a chapter-wide problem.
LOCALE_SLICE_ASKS = 2
# The revision check answers one clause per moved pair and usually an empty list,
# so it is the smallest ask in the engine. It is deliberately not the critic's 9000:
# a bound that invites an essay gets one, and this question has no essay in it.
REVISION_CHECK_MAX_OUTPUT = 2000


def _paragraph_slices(text: str, size: int = LOCALE_SLICE_PARAGRAPHS) -> list[tuple[int, int, str]]:
    """The chapter in consecutive runs of paragraphs, as (first, last, text).

    Paragraph-wise and joined back with the separator it was split on, so a slice
    nobody changes reassembles into the byte-identical chapter — the reviser's gate
    compares against the source and a reassembly that drifts would fail every time
    for a reason that has nothing to do with the writing.
    """
    paragraphs = text.split("\n\n")
    if len(paragraphs) <= size:
        return [(1, len(paragraphs), text)]
    return [
        (start + 1, min(start + size, len(paragraphs)), "\n\n".join(paragraphs[start:start + size]))
        for start in range(0, len(paragraphs), size)
    ]


def _locale_reader_capsule(  # noqa: PLR0913 - a slice needs to know which one it is
    chapter_id: str, translated: str, style: str,
    *, passage: str | None = None, first: int = 0, last: int = 0, of: int = 0, whole: str = "",
) -> dict[str, object]:
    """What the reader is given, and — the point of the role — what it is denied.

    The critic reads the source and the translation side by side, and that is why it
    passed `vai a contare il tuo gesso` for `go count your chalk`: with the English in
    front of you the calque is legible, and you supply the sense the Italian does not
    carry. The defect exists only for a reader who does not have the original, and no
    role in this engine was that reader. Nine broken constructions shipped in two
    pages of landfall's first Italian chapter, past a locale style that forbids
    exactly them and a critic that had read it.

    So: no `source_markdown`, because seeing the source makes a calque parse. And no
    glossary, because a term that is unreadable in the target language has to be
    reported as unreadable rather than excused as agreed — the glossary is the
    critic's authority and this role exists to be outside it.
    """
    capsule: dict[str, object] = {
        "chapter": chapter_id,
        "translated_markdown": translated if passage is None else passage,
        "locale_style": style,
        "answer_bound": f"Report at most {LOCALE_READER_MAX_FINDINGS} stumbles, worst first.",
        # Which of the two questions this call is being asked, because they have
        # different scopes. Whether a sentence reads as the language is answered by
        # the sentence; whether the text ever says what a thing is, is a claim about
        # the whole chapter, and a slice cannot support it. landfall CH-0003 closes
        # on «la gabbia ticchettava ancora, bevendo», and the reader of paragraphs
        # 49-51 could not tell what the cage was — the chapter says so in paragraph
        # 21. The finding reached the repair, which explained the closing image.
        "asked": ["stumbles", "unidentified"] if bool(whole) else ["stumbles"],
    }
    if passage is not None and of > 1:
        capsule["passage"] = f"paragraphs {first} to {last} of {of}"
        if whole:
            # Only the first slice carries it. A reader shown eleven paragraphs
            # cannot say what the chapter is about, and it is also the only call in
            # a position to say that a name is never explained anywhere.
            capsule["whole_chapter_for_the_summary"] = whole
        else:
            capsule["names_are_not_your_question"] = (
                "You are reading part of a chapter. A thing you cannot place may well be "
                "given elsewhere in it, so do not report unidentified names from here."
            )
    return capsule


def _locale_reader_findings(value: object, *, names_asked: bool = True) -> list[dict[str, object]]:
    """Its stumbles, in the shape the repair already takes.

    Marked `origin: reader` so the two sources can be counted apart: a defect only
    the monolingual reader finds is the measure of whether this role earns its call.

    `names_asked` is false for every call that was shown part of a chapter. A name
    such a reader could not place is not evidence — the chapter may name the thing
    in a paragraph it was never given — and the finding does not stop at being
    useless: it routes to the repair that holds the source, which supplies what is
    missing. On landfall CH-0003 that turned `the cage ticked on, drinking` into
    «la gabbia ticchettava ancora, e le zecche dentro bevevano», explaining an image
    the English withholds and the chapter had already given thirty paragraphs back.
    Dropped here as well as asked for in the prompt, because a prompt is a request.
    """
    rows = value.get("stumbles") if isinstance(value, dict) else None
    findings: list[dict[str, object]] = []
    for index, row in enumerate(rows if isinstance(rows, list) else [], start=1):
        if not isinstance(row, dict):
            continue
        quoted = str(row.get("sentence") or "").strip()
        if not quoted:
            # A stumble that quotes nothing cannot be repaired and cannot be checked.
            continue
        severity = str(row.get("severity") or "warning")
        natural = row.get("natural")
        if natural is False and severity == "note":
            # The floor, and the reason this role stopped earning its call. The old
            # scale graded by what happened to the reader, and `note` meant "wrong
            # but it did not stop you" — which is the definition of a calque, and
            # `note` is the one grade the repair filter drops. landfall's CH-0001
            # came back with R-04 `note`, «l'aria della palude le sedeva sul petto»,
            # a construction Italian does not build; it was written to the review
            # file and never repaired. The prompt now grades by defect rather than
            # by reading speed, and this floor holds when a reader grades the old
            # way anyway.
            severity = "warning"
        findings.append({
            "id": f"R-{index:02d}",
            "severity": severity,
            "kind": "readability",
            "origin": "reader",
            # Recorded so the review file says why a smooth sentence was raised.
            "natural": natural if isinstance(natural, bool) else None,
            "source": "",
            "translated": quoted,
            "rule": "reads as the target language",
            "issue": str(row.get("why") or ""),
            "fix": "",
        })
    # Names the reader could not place. A different defect from a stumble and a
    # different repair: no monolingual writer can supply what the Italian never said,
    # so these travel to the call that holds the source. `the Fen Sow` reached Italian
    # as `la Scrofa`, an ordinary word for a female pig, and the first person to read
    # the chapter asked what it was — the English had carried `she`, `her pilot` and
    # `a barge`, and none of that survives into a language that drops the possessive.
    names = value.get("unidentified") if isinstance(value, dict) and names_asked else None
    for index, row in enumerate(names if isinstance(names, list) else [], start=1):
        if not isinstance(row, dict):
            continue
        name = str(row.get("name") or "").strip()
        quoted = str(row.get("sentence") or "").strip()
        if not name:
            continue
        findings.append({
            "id": f"N-{index:02d}",
            "severity": "warning",
            "kind": "unidentified",
            "origin": "reader",
            "source": "",
            "translated": quoted or name,
            # Carried apart from the prose so the glossary can be asked about it.
            # A term the glossary fixes is a question for the author, and only the
            # name tells the two cases apart.
            "term": name,
            "rule": "the text says what a thing is",
            "issue": f"a reader could not tell what {name!r} is: {str(row.get('took_it_for') or '')[:160]}",
            "fix": "",
        })
    return findings


# What one style advisor may return. Measured on CH-0008, the first stage a run
# could not retry its way out of: the reviser was handed 45 findings, 30 of them
# from the four style advisors, and had to disposition 21 — fifteen of those from
# the chorus. It answered with 6155 output tokens and missed three, three times
# running. The gate is right to be strict, so the demand is what has to come down,
# and four advisors at this bound still outnumber the two roles that gate the
# chapter, which is what a chorus is for.
STYLE_MAX_FINDINGS = 4
# How many times a chapter reviewer is asked again when it spends its reasoning
# ceiling and writes nothing. Measured over 18 calls of the technical editor on one
# book: 15 answered, and ATT-0260 and ATT-0262 came back differently on the
# identical envelope — for this role the failure is variance and a second ask is
# worth making. That is the opposite of the translation critic, which returned
# nothing on 4 identical asks out of 4 and therefore keeps its single ask.
#
# The stage above also retries, but each of its attempts costs a fresh call of
# every unfinished role. Re-asking here costs one call.
REVIEW_CEILING_REASKS = 3
# How many times one claim of the reviser or the changed-span verifier is asked
# before an answer that is not contract JSON blocks its task. Two: the pilot's
# malformed revision (ATT-0027) answered on the second ask of the identical
# envelope, and the reviser is the most expensive call of a chapter, so a model
# that cannot write the contract twice in a row is left to recovery and a person.
MALFORMED_ANSWER_ASKS = 2


# Every effort any catalogue model offers, lowest first. A model's own ladder is a
# subset of it, and a step down is taken on that subset.
EFFORT_ORDER = ("low", "medium", "high", "xhigh", "max")
ROLE_DEFAULT_EFFORT = {"locale-reader": "medium"}


def _one_rung_lower(variant: str | None, ladder: list[str] | None = None) -> str | None:
    """The effort one step below `variant` on the model's ladder, or None at its bottom."""
    rungs = [step for step in EFFORT_ORDER if ladder is None or step in ladder]
    if variant not in rungs or rungs.index(variant) == 0:
        return None
    return rungs[rungs.index(variant) - 1]


def _role_ladder(root: Path, role: str) -> tuple[str | None, list[str] | None]:
    """The effort a role's agent is pinned at, and the steps its model offers.

    (None, None) when the engine cannot read the pin, which leaves every re-ask at
    the agent's own effort, as before.
    """
    try:
        model, variant = _role_pin(_project_config(root), role)
    except Exception:
        return None, None
    ladder = (CHORUS_MODEL_CONFIGS.get(model) or {}).get("variants")
    return variant, (list(ladder) if ladder else None)


def _lower_effort(runner, current: str | None, ladder: list[str] | None) -> str | None:
    """One rung below `current` when the runner can be asked at it, else None.

    A runner that cannot take an effort would be asked the same question at the
    same effort, which spends the same reasoning to the same empty answer.
    """
    if not _accepts_variant(runner):
        return None
    return _one_rung_lower(current, ladder)


# Asked once when every rung of a role's own model spent its ceiling (M64): another
# family, already in every project's runtime as the translation critic and a style
# reviewer, and one that answered Landfall's canon review where DeepSeek did not.
FALLBACK_PIN = ("openrouter/google/gemini-3.8-flash", "high")


def _role_fallback(root: Path, role: str) -> dict[str, str] | None:
    """The model a role is asked on once more after every rung spent its ceiling.

    `roles.<role>.fallback` in book-forge.yaml names one (`{"model", "variant"}`)
    or turns it off (`false`). Otherwise it is `FALLBACK_PIN`, unless the role
    already runs on it or the project's runtime has no agent able to call it.
    """
    try:
        config = _project_config(root)
        pinned, _ = _role_pin(config, role)
        override = _role_overrides(config).get(role) or {}
        if "fallback" in override:
            named = override["fallback"]
            if not named:
                return None
            model = _resolve_catalogue_model(str(named["model"])) if not str(named["model"]).startswith("openrouter/") else str(named["model"])
            cfg = CHORUS_MODEL_CONFIGS.get(model) or {}
            variant = str(named.get("variant") or cfg.get("default_effort") or DEFAULT_EFFORT)
        else:
            model, variant = FALLBACK_PIN
        if model == pinned or model not in _runtime_models(config):
            return None
    except Exception:
        return None
    return {"model": model, "variant": variant, "from": pinned}


def _accepts_model(runner) -> bool:
    try:
        params = inspect.signature(runner).parameters
    except (TypeError, ValueError):
        return False
    return "model" in params or any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values())


def _call_at(runner, role: str, envelope: dict[str, object], attempt_dir: Path,
             variant: str | None, pinned: str | None) -> dict[str, object]:
    """One call at `variant`: the pinned effort, unless an empty answer stepped it down.

    The receipt carries the pin it stepped from, so the pin check accepts the
    answer and a reader of the receipt can tell the step from a stale agent.
    """
    if variant and pinned and variant != pinned and _accepts_variant(runner):
        result = runner(role, envelope, attempt_dir, variant=variant)
        result["variant"] = variant
        result["stepped_from"] = pinned
        return result
    return runner(role, envelope, attempt_dir)


def _accepts_variant(runner) -> bool:
    try:
        params = inspect.signature(runner).parameters
    except (TypeError, ValueError):
        return False
    return "variant" in params or any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values())


def _ask_past_empty(
    runner, role: str, envelope: dict[str, object], attempt_dir: Path,
    variant: str | None = None, ladder: list[str] | None = None, asks: int = REVIEW_CEILING_REASKS,
    only_lower: bool = False, fallback: dict[str, str] | None = None,
) -> dict[str, object]:
    """One answer, re-asked while it spends its ceiling and says nothing.

    Bounded, and only for this failure: a malformed answer has its own remedy in
    the caller, and silence has the backoff. This is the third class — the model
    answered, was charged, and left no room to write — and for the reviewers and
    the verifier it is variance, so the same question asked again is a question
    that gets answered.
    """
    last = None
    current = variant
    for attempt in range(1, asks + 1):
        result = _call_at(runner, role, envelope, attempt_dir, current, variant)
        try:
            _refuse_empty_answer(role, role, result)
            return result
        except ReasoningCeilingSpent as spent:
            last = spent
            if attempt < asks:
                # The same ask at the same effort spends the same reasoning to the
                # same ceiling (M59, DeepSeek V4.1 Flash 1017). One rung lower leaves
                # room to write. With no rung left, a role that was never re-asked
                # stops, and the verifier is asked again as it was (M53).
                lower = _lower_effort(runner, current, ladder)
                if lower is None and only_lower:
                    break
                current = lower or current
                print(
                    f"[{role}] spent its ceiling with nothing written; asking again "
                    f"{attempt + 1}/{asks}" + (f" at {current}" if current != variant else ""),
                    file=sys.stderr,
                )
    if fallback and _accepts_model(runner):
        # Every rung of the pinned model thought until it had no room to write. The
        # same question on another model is the one ask left that can be answered
        # (M64); it is asked once, and its own empty answer stops the role.
        print(
            f"[{role}] spent its ceiling on every ask; asking once on {fallback['model']} at {fallback['variant']}",
            file=sys.stderr,
        )
        result = runner(role, envelope, attempt_dir, model=fallback["model"], variant=fallback["variant"])
        result["variant"] = fallback["variant"]
        result["fell_back_from"] = fallback["from"]
        _refuse_empty_answer(role, role, result)
        return result
    raise last  # type: ignore[misc]


# What one disposition costs the reviser: the finding id, the action taken, the
# evidence for it, what was lost and what it supersedes. Measured on CH-0013, whose
# three answers were cut at 5251, 5771 and 6069 output tokens against a budget of
# 4000: about 2700 tokens of rewritten chapter and the rest bookkeeping, over some
# twenty findings.
REVISER_TOKENS_PER_DISPOSITION = 160


def _reviser_budget(contract: dict[str, object], findings: list[object]) -> int:
    """Room for the chapter *and* the dispositions it is being asked to write.

    The budget used to be `target_words * 2`, which sizes the answer as if it were
    only the rewritten prose. It is the prose plus one disposition per finding, and
    a budget blind to that half produces a truncation the gate then refuses — three
    paid calls on CH-0013 that could not have fitted.

    Still capped by the role's declared ceiling: a budget that grows without limit
    is how a role stops answering at all, which this engine has measured on four
    roles now.
    """
    prose = max(1000, int(contract.get("target_words") or 0) * 2)
    return min(ROLE_BUDGETS["reviser"][1], prose + len(findings) * REVISER_TOKENS_PER_DISPOSITION)


# How many times the translator is asked for a chapter before it is set aside. One
# first pass and two repairs, each carrying what the gate refused.
TRANSLATION_ATTEMPTS = 3
# How many times the provider is asked before an attempt is given up, counted apart
# from `TRANSLATION_ATTEMPTS`. Those three are repairs: each one carries what was
# wrong with the last answer and asks again. A provider that never answered has
# produced nothing to repair, so spending a repair on it would leave the content
# gate with fewer chances for a reason that has nothing to do with the content.
TRANSLATOR_PROVIDER_ASKS = 3


class TranslationRefused(BookForgeError):
    """A chapter the locale's own rules will not accept, after every repair.

    Kept apart from the errors that mean the engine is broken, because this one
    means the engine worked: a rule was written, the gate held it, and the chapter
    is the thing at fault. It is recorded and skipped so the chapters behind it are
    still translated — CH-0005 carried `i suoi occhi` twice and took thirteen
    chapters down with it before this existed.
    """


REPETITION_MIN_WORDS = 4
REPETITION_STOPWORDS = frozenset(
    "the a an and or but of to in on at for with from by as is was were be been it its "
    "he she they him her them his their that this these those not no so if then than "
    "had has have do did does said says say what who which when where how".split()
)


# A word capitalised where no sentence just began: a name, which recurs by right.
PROPER_NOUN_PATTERN = re.compile(r"(?<![.!?…]\s)(?<!^)(?<![\"«—-])\b([A-Z][^\W\d_]{2,})", re.UNICODE | re.MULTILINE)


def _repetition_findings(prose: str) -> list[dict[str, object]]:
    """Count what four paid reviewers did not mention once.

    Measured on two chapters of a finished book: one word five times, one phrase three
    times, and the same image twice within twelve lines. Repetition is the cheapest
    defect to find and it survived every model that read the chapter, so it is found
    by counting instead of by asking.
    """
    body = "\n".join(line for line in prose.splitlines() if not line.startswith("#"))
    words = re.findall(r"[^\W\d_]+(?:'[^\W\d_]+)?", body.lower(), re.UNICODE)
    seen: dict[str, int] = {}
    for size in (REPETITION_MIN_WORDS, REPETITION_MIN_WORDS + 1):
        for start in range(len(words) - size + 1):
            window = words[start : start + size]
            if all(word in REPETITION_STOPWORDS for word in window):
                continue
            if sum(1 for word in window if word not in REPETITION_STOPWORDS) < 2:
                continue
            phrase = " ".join(window)
            seen[phrase] = seen.get(phrase, 0) + 1
    repeated = sorted(((phrase, count) for phrase, count in seen.items() if count > 1), key=lambda row: (-row[1], row[0]))
    covered: list[str] = []
    findings = []
    for phrase, count in repeated:
        if any(phrase in longer for longer in covered):
            continue
        covered.append(phrase)
        findings.append(
            {
                "id": f"R-{len(findings) + 1:04d}",
                "dimension": "style",
                "severity": "note",
                "evidence": phrase,
                "issue": f"the phrase appears {count} times in this chapter",
                "fix_required": False,
                "review": "repetition",
            }
        )
        if len(findings) >= 6:
            break
    # A single distinctive word carried through a chapter is the commoner tic and the
    # phrase window cannot see it: one chapter used the same verb five times.
    # A name recurring is not a tic, so proper nouns are left alone: they are the words
    # that appear capitalised where a sentence did not just begin.
    proper = {match.group(1).lower() for match in PROPER_NOUN_PATTERN.finditer(body)}
    counts: dict[str, int] = {}
    for word in words:
        if len(word) >= 6 and word not in REPETITION_STOPWORDS and word not in proper:
            counts[word] = counts.get(word, 0) + 1
    for word, count in sorted(((w, c) for w, c in counts.items() if c >= 5), key=lambda row: (-row[1], row[0]))[:4]:
        if any(word in row["evidence"] for row in findings):
            continue
        # A note, never a warning: the reviser owes a disposition for warnings, and a
        # recurring word is worth seeing without being worth an obligation.
        findings.append(
            {
                "id": f"R-{len(findings) + 1:04d}",
                "dimension": "style",
                "severity": "note",
                "evidence": word,
                "issue": f"the word appears {count} times in this chapter",
                "fix_required": False,
                "review": "repetition",
            }
        )
    return findings


# Local repetition for the sequence-checker (M101): a content word three times within
# eighty words. Measured on one chapter, the first thresholds (120 words, and
# three-word phrases within 500) raised 33 candidates, most of them deliberate
# parallels and objects the scene keeps handling; these raised 8. They are counted
# here and judged by the checker, which reports one only when it reads as careless.
SEQUENCE_REPETITION_WINDOW = 80
SEQUENCE_REPETITION_TIMES = 3
SEQUENCE_REPETITION_MIN_LETTERS = 5
SEQUENCE_REPETITION_STOPWORDS = REPETITION_STOPWORDS | frozenset(
    "i me my we us our you your there here would could about into over after before just only like "
    "other through again still every".split()
)
# A phrase of two or three words, both ends content words, twice anywhere in the
# chapter. Measured on the same chapter: two restatements the editor found and no
# checker run reported were phrases far apart ("bass case", "storage unit").
SEQUENCE_PHRASE_TIMES = 2
SEQUENCE_PHRASE_MIN_LETTERS = 4
SEQUENCE_PHRASE_STOPWORDS = SEQUENCE_REPETITION_STOPWORDS | frozenset({"first", "time", "back"})


def _repetition_candidates(prose: str) -> list[dict[str, object]]:
    """Content words three times within a short span, and phrases repeated, with their sentences.

    Not findings: nobody owes them a disposition. They go into the
    sequence-checker's capsule. A word is reported once, with the sentences of its
    first such span; a phrase (`phrase` in place of `word`) with the sentences of
    every occurrence. A phrase never crosses punctuation, and a two-word phrase
    inside a repeated three-word one is left to it.
    """
    body = "\n".join(line for line in prose.splitlines() if not line.startswith("#"))
    proper = {match.group(1).lower() for match in PROPER_NOUN_PATTERN.finditer(body)}
    tokens = list(re.finditer(r"[^\W\d_]+(?:'[^\W\d_]+)?", body))
    spans = [(match.group(0).lower(), match.start()) for match in tokens]
    sentences = [(match.start(), match.end()) for match in re.finditer(r"[^.!?\n]+[.!?]?\"?", body)]

    def sentence_of(offset: int) -> str:
        return next((body[start:end].strip() for start, end in sentences if start <= offset < end), "")

    def quotes_of(hits: list[int]) -> list[str]:
        quotes: list[str] = []
        for hit in hits:
            sentence = sentence_of(spans[hit][1])
            if sentence and sentence not in quotes:
                quotes.append(sentence)
        return quotes

    positions: dict[str, list[int]] = {}
    for index, (word, _) in enumerate(spans):
        if len(word) >= SEQUENCE_REPETITION_MIN_LETTERS and word not in SEQUENCE_REPETITION_STOPWORDS and word not in proper:
            positions.setdefault(word, []).append(index)
    times = SEQUENCE_REPETITION_TIMES
    found: list[dict[str, object]] = []
    for word, hits in positions.items():
        for first in range(len(hits) - times + 1):
            if hits[first + times - 1] - hits[first] > SEQUENCE_REPETITION_WINDOW:
                continue
            found.append({"word": word, "sentences": quotes_of(hits[first : first + times])})
            break

    def content(word: str) -> bool:
        # A name's possessive is the name.
        bare = re.sub(r"'s$", "", word)
        return len(word) >= SEQUENCE_PHRASE_MIN_LETTERS and word not in SEQUENCE_PHRASE_STOPWORDS and bare not in proper

    # Words joined by a space only: a phrase does not run across a comma, a dash or
    # the end of a sentence.
    joined = [re.fullmatch(r"[^\S\n]+", body[tokens[index].end() : tokens[index + 1].start()]) is not None for index in range(len(tokens) - 1)]
    phrases: dict[int, dict[str, list[int]]] = {2: {}, 3: {}}
    for size in (2, 3):
        for index in range(len(spans) - size + 1):
            words = [spans[index + offset][0] for offset in range(size)]
            if content(words[0]) and content(words[-1]) and all(joined[index : index + size - 1]):
                phrases[size].setdefault(" ".join(words), []).append(index)
    repeated = {size: {phrase: hits for phrase, hits in rows.items() if len(hits) >= SEQUENCE_PHRASE_TIMES} for size, rows in phrases.items()}
    inside = {part for phrase in repeated[3] for part in (" ".join(phrase.split()[:2]), " ".join(phrase.split()[1:]))}
    chosen = [(hits[0], phrase, hits) for phrase, hits in repeated[3].items()]
    chosen += [(hits[0], phrase, hits) for phrase, hits in repeated[2].items() if phrase not in inside]
    for _, phrase, hits in sorted(chosen):
        found.append({"phrase": phrase, "sentences": quotes_of(hits)})
    return found


def _spelling_table() -> dict[str, str]:
    """British forms whose American form is never another word, and that form."""
    table: dict[str, str] = {}
    for british, american, endings in (
        ("defence", "defense", ("", "s", "less")),
        ("offence", "offense", ("", "s")),
        ("licence", "license", ("", "s")),
        ("colour", "color", ("", "s", "ed", "ing", "ful", "fully", "less")),
        ("favour", "favor", ("", "s", "ed", "ing", "ite", "ites", "able", "ably")),
        ("honour", "honor", ("", "s", "ed", "ing", "able", "ably")),
        ("labour", "labor", ("", "s", "ed", "ing", "er", "ers")),
        ("neighbour", "neighbor", ("", "s", "ing", "hood", "hoods", "ly")),
        ("behaviour", "behavior", ("", "s", "al")),
        ("harbour", "harbor", ("", "s", "ed", "ing")),
        ("humour", "humor", ("", "s", "ed", "less")),
        ("rumour", "rumor", ("", "s", "ed")),
        ("flavour", "flavor", ("", "s", "ed", "ing", "ful", "less")),
        ("armour", "armor", ("", "s", "ed")),
        ("endeavour", "endeavor", ("", "s", "ed", "ing")),
        ("realis", "realiz", ("e", "es", "ed", "ing", "ation")),
        ("recognis", "recogniz", ("e", "es", "ed", "ing", "able", "ably")),
        ("apologis", "apologiz", ("e", "es", "ed", "ing")),
        ("organis", "organiz", ("e", "es", "ed", "ing", "er", "ers", "ation", "ations")),
        ("grey", "gray", ("", "s", "ed", "ing", "er", "est", "ish", "ness")),
        ("theatre", "theater", ("", "s")),
        ("metre", "meter", ("", "s")),
        ("fibre", "fiber", ("", "s")),
        ("sombre", "somber", ("",)),
        ("cheque", "check", ("", "s")),
        ("tyre", "tire", ("", "s")),
        ("kerb", "curb", ("", "s", "side")),
        ("catalogue", "catalog", ("", "s")),
        ("programme", "program", ("", "s")),
        ("manoeuvre", "maneuver", ("", "s")),
        ("plough", "plow", ("", "s", "ed", "ing")),
        ("moustache", "mustache", ("", "s")),
        ("sceptic", "skeptic", ("", "s", "al", "ally", "ism")),
    ):
        for ending in endings:
            table[british + ending] = american + ending
    table.update({
        "centre": "center", "centres": "centers", "centred": "centered", "centring": "centering",
        "travelled": "traveled", "travelling": "traveling", "traveller": "traveler", "travellers": "travelers",
        "catalogued": "cataloged", "cataloguing": "cataloging",
        "manoeuvred": "maneuvered", "manoeuvring": "maneuvering",
        "jewellery": "jewelry", "pyjamas": "pajamas", "aluminium": "aluminum",
    })
    return table


# In a book whose style asks for American spelling, the British forms of this list
# found in the chapter go to the sequence check as candidates, each with its
# American form (M106): two drafts in six on one bench spelled "defence". Only
# words whose British form is never another word, so every one is a fix.
BRITISH_TO_AMERICAN = _spelling_table()


def _asks_american_spelling(config: dict[str, object]) -> bool:
    return any("american spelling" in directive.casefold() for directive in _style_directives(config))


def _spelling_candidates(prose: str) -> list[dict[str, object]]:
    """The British forms in `prose`, each with its American form and its sentences.

    Not findings, like `_repetition_candidates`. Dialogue is spelled like narration.
    A capitalised form inside a sentence is a name (Lady Grey, the Centre) and one in
    capitals a sign; neither is a candidate. Headings are not read.
    """
    found: dict[str, dict[str, object]] = {}
    for sentence, narration in _prose_sentences(prose):
        for match in re.finditer(r"[A-Za-z]+", sentence):
            word = match.group(0)
            american = BRITISH_TO_AMERICAN.get(word.lower())
            if american is None:
                continue
            if word[0].isupper():
                if len(word) > 1 and word.isupper():
                    continue
                before = sentence[: match.start()].rstrip(" \t\n*_(‘'")
                speech = narration[match.start() : match.start() + 1] == DIALOGUE_MASK
                if before and before[-1] not in ".!?…:" and not (speech and before[-1] in "“\""):
                    continue
                american = american[0].upper() + american[1:]
            row = found.setdefault(word, {"word": word, "american": american, "sentences": []})
            if sentence not in row["sentences"]:  # type: ignore[operator]
                row["sentences"].append(sentence)  # type: ignore[union-attr]
    return list(found.values())


# The em dash in narration (M107): the human editor marked a chapter with 9 in
# 2,198 words, against 1 in another, and the writer's rule of one per 1,000 words
# is advice a draft may ignore. Past that allowance, every sentence of narration
# that holds one goes to the sequence check, which keeps at most the allowance and
# replaces the others' dashes. A spaced `--` is a dash; dialogue keeps its dashes.
SEQUENCE_DASH_WORDS = 1000
DASH_PATTERN = re.compile(r"—|(?<=\s)--(?=\s)")


def _dash_allowance(prose: str) -> int:
    """One per SEQUENCE_DASH_WORDS words of the chapter, rounded down, and at least one."""
    return max(1, len(re.findall(r"\b[\w’'-]+\b", prose, re.UNICODE)) // SEQUENCE_DASH_WORDS)


def _dashed_sentences(prose: str) -> list[str]:
    """The sentences whose narration holds a dash, as written; a sentence with two is one."""
    return [sentence for sentence, narration in _prose_sentences(prose) if DASH_PATTERN.search(narration)]


def _dash_candidates(prose: str) -> tuple[list[str], int]:
    """The narration sentences holding a dash when there are more than the allowance, and the allowance.

    Within the allowance, no sentence is a candidate.
    """
    allowance = _dash_allowance(prose)
    dashed = _dashed_sentences(prose)
    return (dashed if len(dashed) > allowance else []), allowance


# A book spelled American sets the em dash closed (M108): a reviser on one book wrote
# `word — aside — word` into a chapter already at its allowance. Closed up only between words
# (a letter or digit, with an apostrophe, a bracket or italic marks beside it), so a
# dash beside a quotation mark, which opens or closes a line that breaks off, and one
# that opens a paragraph stay as written; headings are the contract's title and are
# not touched. Only U+2014: an en dash in a range is another mark.
SPACED_EM_DASH = re.compile(r"(?<=[\w’'*)])[ \t\u00a0\u2009\u200a\u202f]*—[ \t\u00a0\u2009\u200a\u202f]*(?=[\w‘(*])")


def _close_spaced_dashes(prose: str) -> str:
    return "\n".join(
        line if line.lstrip().startswith("#") else SPACED_EM_DASH.sub("—", line)
        for line in prose.split("\n")
    )


# The chapter prose a step promotes: a draft and the manuscript chapter. Not the
# translations, which follow their own locale's typography.
CHAPTER_PROSE_PATH = re.compile(r"books/[^/]+/(?:work/CH-[^/]+/draft|manuscript/chapters/CH-[^/]+)\.md")


def _house_dashes(root: Path, prose: str) -> str:
    """`prose` as the book sets its em dashes: closed up when it is spelled American."""
    return _close_spaced_dashes(prose) if _asks_american_spelling(_project_config(root)) else prose


STYLE_BLOCKING_KINDS = frozenset({"no-want", "term-overload"})


def _validate_style_review_result(value: dict[str, object]) -> None:
    """A style finding may be blocking for two named shapes, and only these.

    `no-want` is a chapter in which nobody wants anything and nothing is in the
    way. `term-overload` is a chapter that opens more invented terms without
    making them concrete than `review.max_undefined_terms` allows. Every other
    style finding is advisory, so `warning` and `note` need no `kind`.
    """
    findings = value.get("findings")
    if not isinstance(findings, list):
        raise BookForgeError("Style review output has no findings list")
    for finding in findings:
        if not isinstance(finding, dict):
            raise BookForgeError("Style review finding is not an object")
        if finding.get("severity") != "blocking":
            continue
        kind = finding.get("kind")
        if kind not in STYLE_BLOCKING_KINDS:
            raise BookForgeError(
                f"Blocking style finding {finding.get('id')} needs kind "
                f"{' or '.join(sorted(STYLE_BLOCKING_KINDS))}; got {kind!r}"
            )


def _call_style_review(root, book_id, chapter_id, contract, draft, runner):
    """Chorus style review on chapters: tag-aware, advisory except for the two kinds that may block. On by default, opt-out via chorus.style_review: false. Supports per-tag rules with rewrite."""
    try:
        config = _read_json(root / "book-forge.yaml")
    except Exception:
        config = {}
    if not _style_review_enabled(config):
        return []
    # Resolve tag-aware models/rules (e.g., spicy -> grok with rewrite)
    chapter_tags = [str(t).lower() for t in contract.get("tags", []) if isinstance(t, str)]
    rules = _style_review_rules(config)
    matched_rule = None
    for rule in rules:
        rule_tags = [str(t).lower() for t in rule.get("tags", []) if isinstance(t, str)]
        if any(t in chapter_tags for t in rule_tags):
            matched_rule = rule
            break
    if matched_rule:
        style_models = [str(matched_rule.get("reviewer"))] if matched_rule.get("reviewer") else _style_review_models(config)
        # prompt override handled via style_model param; allow_rewrite checked later
    else:
        style_models = _style_review_models(config)
    # Drop stale STYLE tasks for models no longer in the ensemble (never-started only).
    current_slugs = {model.split("/")[-1].replace(".", "-") for model in style_models}
    plan = _load_plan(root)
    for task in [t for t in plan["tasks"] if t["id"].startswith(f"STYLE-{book_id}-{chapter_id}-") and t["state"] == "pending" and t["id"].rsplit("-", 1)[-1] not in current_slugs]:
        plan["tasks"].remove(task)
    _save_plan(root, plan)
    capsule = {
        "book": book_id, "chapter": chapter_id, "contract": contract, "prose": draft, "mode": "style",
        # The last unbounded producer of findings in the chapter pipeline, and the
        # one that was overflowing the reviser downstream of it.
        "answer_bound": f"Report at most {STYLE_MAX_FINDINGS} findings, most severe first.",
    }
    tells = prose_tells(draft, config)
    if tells["hits"]:
        capsule["prose_tells"] = tells["hits"]
    limits = style_limit_findings(tells.get("counts", {}), tells["hits"], config)
    if limits:
        capsule["style_limits"] = limits
    findings = []

    def _normalize(f, slug):
        f = dict(f)
        f["dimension"] = "style"
        # Every reviewer numbers its own findings from 01, so without the reviewer's
        # name four of them share one identifier: the reviser is asked to disposition
        # four different requests that answer to `S-01`, and three vanish whatever it
        # does. The name of who raised it makes each finding its own.
        f["id"] = f"S-{slug}-{f.get('id', '000')}"
        f["reviewer"] = slug
        return f

    for model in style_models:
        role = _chorus_advisor_name(model)
        slug = model.split("/")[-1].replace(".", "-")
        task_id = f"STYLE-{book_id}-{chapter_id}-{slug}"
        out_path = root / f"books/{book_id}/reviews/{chapter_id}/style-{slug}.json"
        try:
            plan = _load_plan(root)
            task = next((row for row in plan["tasks"] if row["id"] == task_id), None)
            if out_path.is_file() and task and task["state"] == "succeeded":
                value = _read_json(out_path)
                _validate_style_review_result(value)
                findings.extend(_normalize(f, slug) for f in value.get("findings", []))
                continue
            if not task:
                add_task(root, task_id, role, deps=[], priority=65, outputs=[f"books/{book_id}/reviews/{chapter_id}/style-{slug}.json"])
        except Exception:
            pass
        envelope = build_envelope(root, role=role, task_capsule={**capsule, "style_model": model}, imports=list(contract.get("imports", [])), state={}, tools=[], max_output_tokens=2000, prompt_role="style-review")
        try:
            claim = claim_task(root, task_id, request_hash=str(envelope["hash"]))
            attempt_dir = Path(claim["capsule"]).parent
            _write_bytes_atomic(attempt_dir / "envelope.json", envelope["bytes"])
            result = runner(role, envelope, attempt_dir)
            mark_provider_accepted(root, claim["attempt"], str(result["session_id"]))
            value = _parse_contract_json(str(result["text"]))
            _validate_style_review_result(value)
            findings.extend(_normalize(f, slug) for f in value.get("findings", []))
            try:
                _materialize_review_result(root, task_id, claim, envelope, result, value)
            except Exception:
                pass
        except Exception:
            # Advisory style review must not leave running attempts that block parallel reviews
            try:
                plan = _load_plan(root)
                attempt = next((a for a in plan["attempts"] if a["id"] == claim["attempt"]), None) if 'claim' in locals() else None
                if attempt and attempt.get("state") == "running":
                    attempt["state"] = "failed"
                    task = next((t for t in plan["tasks"] if t["id"] == task_id), None)
                    if task:
                        task["state"] = "failed"
                    _save_plan(root, plan)
            except Exception:
                pass
            continue
    return [f for f in findings if f.get("severity") in ("note", "warning", "blocking")]

def _revision_measure(contract: dict[str, object], baseline_prose: str | None) -> dict[str, object]:
    """The contract a revision's prose is measured against: its own, or the prose it was handed."""
    if baseline_prose is None:
        return contract
    baseline_words = len(re.findall(r"\b[\w’'-]+\b", baseline_prose, re.UNICODE))
    return {**contract, "target_words": max(1, int(baseline_words / 1.05))}


def _validate_revision(
    contract: dict[str, object],
    value: dict[str, object],
    findings: list[dict[str, object]],
    technical_consequences: list[dict[str, object]],
    *,
    baseline_prose: str | None = None,
) -> dict[str, object]:
    # A style pass is required to propose only replacements shorter than what they
    # replace, so measuring it against the contract's target forbids it from removing
    # anything once a chapter is already under target — which is when it has most to
    # remove. It is measured against the prose it was handed instead; a reviser that
    # throws half the chapter away is still caught.
    validated = validate_writer_output(_revision_measure(contract, baseline_prose), json.dumps(value))
    dispositions = value.get("dispositions")
    if not isinstance(dispositions, list):
        raise BookForgeError("Revision has no finding dispositions")
    by_finding = {str(row.get("finding")): row for row in dispositions if isinstance(row, dict)}
    # A note is an observation, not a request for a change — one of them read
    # "both plants are seeded cleanly with no contradiction". Owing a formal
    # action/evidence/loss record for praise crowded out the actual revision.
    owed = {str(finding["id"]) for finding in findings if finding.get("severity") in {"blocking", "warning"}}
    known = {str(finding["id"]) for finding in findings}
    if not owed <= set(by_finding):
        missing = ", ".join(sorted(owed - set(by_finding)))
        raise BookForgeError(f"Revision must disposition every blocking and warning finding exactly once; missing {missing}")
    if not set(by_finding) <= known:
        stray = ", ".join(sorted(set(by_finding) - known))
        raise BookForgeError(f"Revision dispositions a finding that was not raised: {stray}")
    for finding in findings:
        disposition = by_finding.get(str(finding["id"]))
        if disposition is None:
            continue
        required = {"action", "evidence", "loss"}
        if not required <= disposition.keys():
            raise BookForgeError(f"Incomplete disposition for {finding['id']}")
        disposition.setdefault("supersedes", [])
        # Preserve supersedes via get with default for validated copy (JSON round-trip)
        validated_dispositions = validated.get("dispositions") if isinstance(validated.get("dispositions"), list) else []
        validated_by = {str(row.get("finding")): row for row in validated_dispositions if isinstance(row, dict)}
        validated_row = validated_by.get(str(finding["id"]))
        if isinstance(validated_row, dict):
            validated_row.setdefault("supersedes", disposition.get("supersedes", []))
        if (
            finding.get("severity") == "blocking"
            and finding.get("dimension") in {"clarity", "pacing"}
            and disposition["action"] != "repaired"
        ):
            raise BookForgeError(
                f"Blocking {finding['dimension']} finding {finding['id']} cannot be "
                f"{disposition['action']}; only 'repaired' is accepted"
            )
        if finding.get("objective") and finding["severity"] == "blocking" and disposition["action"] != "repaired":
            raise BookForgeError(f"Objective blocker {finding['id']} cannot be dismissed")
    revised_rows = value.get("consequences", [])
    if not isinstance(revised_rows, list) or not all(isinstance(row, dict) for row in revised_rows):
        raise BookForgeError("Revision consequences must be a list of objects with fact/scope/entities")
    revised_facts = {str(row.get("fact")) for row in revised_rows}
    required_facts = {str(row.get("fact")) for row in technical_consequences}
    if not required_facts <= revised_facts:
        raise BookForgeError("Revision omitted an independently extracted shared consequence")
    if not isinstance(value.get("reader_state"), str) or not value["reader_state"].strip():
        raise BookForgeError("Revision has no compact reader state")
    return validated


def _verify_revision(
    root: Path,
    verify_id: str,
    envelope: dict[str, object],
    runner,
    *,
    reviser_attempt: str,
    rejected_path: Path | None = None,
) -> dict[str, object]:
    """Ask the changed-span verifier, and settle both claims whatever happens.

    The revision it reads is staged under the reviser's attempt, which sits in
    `promotion_pending` until this returns. On the pilot the verifier spent 33,499
    reasoning tokens and wrote nothing (ATT-0019); the parse raised outside any
    handler, VERIFY stayed `running`, the reviser's attempt stayed
    `promotion_pending`, and `claim_task` refused REVISE from then on — only a
    chapter reset reached it. Every way out of here now releases both: VERIFY to
    `pending`, the revision to a failed attempt whose task `run --next` claims
    again. An empty answer is re-asked on the same claim, as the reviewers' are;
    an unreadable one on a fresh claim, up to MALFORMED_ANSWER_ASKS.
    """
    verify_claim: dict[str, object] | None = None

    def release_both(reason: str) -> None:
        # Nothing here may raise on the way out: the caller must see the failure
        # that actually happened, not one invented by the cleanup.
        plan = _load_plan(root)
        states = {str(row["id"]): str(row["state"]) for row in plan["attempts"]}
        if verify_claim is not None and states.get(str(verify_claim["attempt"])) in {"running", "promotion_pending"}:
            _set_attempt_failure(root, str(verify_claim["attempt"]), block=False, reason=reason)
        if states.get(reviser_attempt) in {"running", "promotion_pending"}:
            _set_attempt_failure(root, reviser_attempt, block=False, reason=f"Revision not verified: {reason}")

    try:
        for ask_number in range(1, MALFORMED_ANSWER_ASKS + 1):
            verify_claim = claim_task(root, verify_id, request_hash=str(envelope["hash"]))
            verify_dir = Path(verify_claim["capsule"]).parent
            _write_bytes_atomic(verify_dir / "envelope.json", envelope["bytes"])
            result = _ask_past_empty(runner, "technical-editor", envelope, verify_dir,
                                     *_role_ladder(root, "technical-editor"),
                                     fallback=_role_fallback(root, "technical-editor"))
            mark_provider_accepted(root, verify_claim["attempt"], str(result["session_id"]))
            try:
                verification = _parse_contract_json(str(result["text"]))
            except MalformedAnswer as exc:
                if ask_number == MALFORMED_ANSWER_ASKS:
                    raise
                _set_attempt_failure(root, str(verify_claim["attempt"]), block=False, reason=str(exc))
                verify_claim = None
                print(
                    f"[technical-editor] {verify_id}: the verification was not contract JSON ({exc}); asking again "
                    f"{ask_number + 1}/{MALFORMED_ANSWER_ASKS}",
                    file=sys.stderr,
                )
                continue
            break
        # Gate: only blocking findings fail promotion; warning/note are advisory.
        blocking_findings = [f for f in (verification.get("findings") or []) if isinstance(f, dict) and f.get("severity") == "blocking"]
        if verification.get("verified") is not True or blocking_findings:
            if rejected_path is not None:
                # Not VERIFY's declared output, which is written only on a pass: an
                # undeclared working file the retried reviser is handed, so it is not
                # asked for the same revision the verifier just refused.
                _write_json(rejected_path, {
                    "schema": 1,
                    "attempt": str(verify_claim["attempt"]),
                    "revision_attempt": reviser_attempt,
                    "verified": verification.get("verified"),
                    "findings": [f for f in (verification.get("findings") or []) if isinstance(f, dict)],
                })
            raise BookForgeError("Independent semantic verification failed; chapter remains unpromoted")
        # Materialized on success too, for traceability.
        receipt = _materialize_review_result(root, verify_id, verify_claim, envelope, result, verification)
        if rejected_path is not None and rejected_path.is_file():
            rejected_path.unlink()
            _note_written(rejected_path)
        return receipt
    except BaseException as failure:
        try:
            release_both(str(failure) or type(failure).__name__)
        except Exception:  # noqa: BLE001 - the original failure is the one to report
            pass
        raise


# --- sequence check (M101) ----------------------------------------------------
#
# Nothing read a chapter after the reviser. A human editor's notes on one closed
# chapter listed 25 defects of order, staging, timeline, plausibility, attribution
# and local repetition that the cold reader, both halves of the technical editor and
# three style reviewers had passed; 3 of them were added by the reviser, whose
# patches are checked against their finding and never against the rest of the
# chapter. The check reads the chapter the reviser returned, answers in exact-text
# edits, and the engine applies each edit only when its text occurs once.
SEQUENCE_ROUNDS = 3
SEQUENCE_MAX_FINDINGS = 15
# The single read's prompt, `assets/prompts/sequence-checker.md`.
SEQUENCE_PROMPT = "sequence-checker"
# The reader lens, `assets/prompts/sequence-lens-reader.md`: where a first-time
# reader would stop and the text does not answer, which also catches what admits a
# consistent reading and so passes a check for what cannot be true. Benched on one
# chapter with 25 defects an editor found and a hold-out chapter with 12 seeded
# ones, one read at most 30 findings found 9.5/25 and 7.5/12, two reads merged
# 13/25 and 8/12, and the three earlier per-family lenses together 8.5/25 and
# 5.5/12. A bound of 10 cut the subtler stops.
SEQUENCE_READER_PROMPT = "sequence-lens-reader"
SEQUENCE_READER_MAX_FINDINGS = 30
# The reads of a round, each (label, prompt, answer bound) and a call on the
# sequence-checker's agent and pin. Round 1 reads the chapter twice through the
# reader lens and merges the two; later rounds verify the edited text through the
# single read. The label names the read's task when a round has several.
SEQUENCE_FIRST_READS: tuple[tuple[str, str, int], ...] = (
    ("reader-a", SEQUENCE_READER_PROMPT, SEQUENCE_READER_MAX_FINDINGS),
    ("reader-b", SEQUENCE_READER_PROMPT, SEQUENCE_READER_MAX_FINDINGS),
)
SEQUENCE_LATER_READS: tuple[tuple[str, str, int], ...] = (("checker", SEQUENCE_PROMPT, SEQUENCE_MAX_FINDINGS),)
# The engine's invariant: never more than two subagents at once.
SEQUENCE_READ_WORKERS = 2
SEQUENCE_FINDING_FIELDS = ("id", "kind", "evidence", "issue", "edit")
# The kinds no span edit can fix (M115): several pieces of a character's past packed
# into one paragraph, and an argument that grants the other side no true point. They
# carry no edit; once the chapter is promoted, each paragraph goes to the passage
# reviser with this note, and the technical editor rules the rewrite as it rules an
# editor's note.
SEQUENCE_NOTE_KINDS = {
    "exposition": (
        "Several pieces of a character's past arrive in this paragraph at once: {issue} Keep the piece the scene "
        "needs and take the others out of this paragraph, unless a beat of the contract asks for one here."
    ),
    "argument": (
        "The argument grants the other side no true point: {issue} Give that side its strongest true point, and let "
        "the side the scene favours concede what is true in it; the paragraph's dialogue may change for this."
    ),
}


def _sequence_reads(number: int) -> tuple[tuple[str, str, int], ...]:
    return SEQUENCE_FIRST_READS if number == 1 else SEQUENCE_LATER_READS


def _sequence_call_budget() -> int:
    """The most calls one check makes: every read of round 1, then the later rounds."""
    return len(SEQUENCE_FIRST_READS) + (SEQUENCE_ROUNDS - 1) * len(SEQUENCE_LATER_READS)


def _sequence_task_id(book_id: str, chapter_id: str, number: int, label: str) -> str:
    base = f"SEQ-{book_id}-{chapter_id}-{number}"
    return f"{base}-{label}" if len(_sequence_reads(number)) > 1 else base


def _sequence_rejected_path(root: Path, book_id: str, chapter_id: str) -> Path:
    return root / "books" / book_id / "work" / chapter_id / "sequence-rejected.json"


def _quoted(text: object) -> str:
    """A quote compared as a reader sees it: whitespace runs are one space."""
    return " ".join(str(text or "").split())


def _sequence_findings(
    value: dict[str, object], bound: int = SEQUENCE_MAX_FINDINGS,
) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    """The findings of one read the engine can act on, and the ones it cannot.

    The house rule of `_validate_findings`: a finding without a usable shape is set
    aside and recorded, the others are used, and an answer where nothing survives is
    a failure. Past the answer bound is set aside too.
    """
    rows = value.get("findings")
    if not isinstance(rows, list):
        raise MalformedAnswer("sequence-checker answer has no `findings` list")
    usable: list[dict[str, object]] = []
    set_aside: list[dict[str, object]] = []
    seen: set[str] = set()
    for position, row in enumerate(rows, start=1):
        if not isinstance(row, dict):
            set_aside.append({"position": position, "why": "the finding is not an object", "finding": row})
            continue
        noted = row.get("kind") in SEQUENCE_NOTE_KINDS
        missing = [field for field in SEQUENCE_FINDING_FIELDS if field not in row and not (noted and field == "edit")]
        edit = row.get("edit")
        if not missing and not noted and not (isinstance(edit, dict) and isinstance(edit.get("find"), str) and isinstance(edit.get("replace"), str)):
            missing.append("edit.find and edit.replace")
        if missing:
            set_aside.append({"position": position, "id": row.get("id"), "why": f"missing {', '.join(missing)}", "finding": row})
            continue
        if str(row["id"]) in seen:
            set_aside.append({"position": position, "id": row.get("id"), "why": "duplicate id", "finding": row})
            continue
        if len(usable) >= bound:
            set_aside.append({"position": position, "id": row.get("id"), "why": f"past the answer bound of {bound}", "finding": row})
            continue
        seen.add(str(row["id"]))
        usable.append({
            "id": str(row["id"]),
            "kind": str(row["kind"]),
            "evidence": str(row["evidence"]),
            "conflicts_with": str(row.get("conflicts_with") or ""),
            "issue": str(row["issue"]),
            # An edit beside a kind no edit can fix is never applied, so it is not kept.
            **({} if noted else {"edit": {"find": edit["find"], "replace": edit["replace"]}}),  # type: ignore[index]
        })
    if rows and not usable:
        raise MalformedAnswer("sequence-checker answer has findings and none of them can be acted on")
    return usable, set_aside


def _sequence_edit_refusal(text: str, edit: dict[str, str], *, start: str | None = None) -> str | None:
    """Why an edit cannot be applied to `text` as it stands, or None when it can.

    `start` is the text the round's readers were given. An edit's text must occur
    exactly once there too, so an edit never lands on words an earlier edit of the
    same round put in, nor on a copy an earlier edit made of them.
    """
    find, replace = edit["find"], edit["replace"]
    if not find.strip():
        return "the edit's find text is empty"
    if start is not None:
        read = start.count(find)
        if read == 0:
            return "the edit's find text is not in the chapter as read"
        if read > 1:
            return f"the edit's find text occurs {read} times in the chapter as read"
    count = text.count(find)
    if count == 0:
        return "the edit's find text is not in the chapter" + (" any more: an earlier edit changed it" if start is not None else "")
    if count > 1:
        return f"the edit's find text occurs {count} times in the chapter" + (" after an earlier edit" if start is not None else "")
    if replace == find:
        return "the edit changes nothing"
    if len(replace) > CONTINUITY_EDIT_GROWTH * len(find) + 200:
        return "the replacement is too long for the text it replaces"
    return None


def _prose_gate_problem(contract: dict[str, object], prose: str) -> str | None:
    """What the gate on a reviser's prose (`validate_writer_output`) refuses in `prose`, or None.

    Placeholders, a withheld fact's words, an invented title and the word-count
    bounds of `contract`, which the caller measures as the reviser's prose was.
    """
    beats = contract.get("beats") if isinstance(contract.get("beats"), list) else []
    try:
        validate_writer_output(contract, json.dumps({"prose_markdown": prose, "beat_map": [{} for _ in beats], "consequences": []}))  # type: ignore[union-attr]
    except BookForgeError as refused:
        return str(refused)
    return None


def _sequence_round(
    root: Path, book_id: str, chapter_id: str, number: int, capsule: dict[str, object], runner, *, check: str,
) -> list[tuple[str, str, str, dict[str, object], list[dict[str, object]], list[dict[str, object]]]]:
    """One round: every read of the same prose, two at a time, each through the plan.

    No claim outlives its call: an answer is promoted with an execution receipt
    and no outputs (the record is the reviser's output), so the call is billed to
    the chapter like the reviews, under `check` for its budget; a failure fails its
    attempt without blocking. An answer that is not contract JSON is asked again
    once on a fresh claim. Returns, in read order, (label, prompt, task id, result,
    findings, set aside).
    """
    role = "sequence-checker"
    reads = _sequence_reads(number)
    labels = [label for label, _, _ in reads]
    prompts = {label: prompt for label, prompt, _ in reads}
    bounds = {label: bound for label, _, bound in reads}
    task_ids = {label: _sequence_task_id(book_id, chapter_id, number, label) for label in labels}
    ladder = _role_ladder(root, role)
    fallback = _role_fallback(root, role)
    envelopes: dict[str, dict[str, object]] = {}
    for label in labels:
        task_id = task_ids[label]
        plan = _load_plan(root)
        if not any(task["id"] == task_id for task in plan["tasks"]):
            add_task(root, task_id, role, priority=85, outputs=[])
        else:
            _reopen_task(root, task_id)
        envelopes[label] = build_envelope(
            root, role=role, prompt_role=prompts[label],
            task_capsule={**capsule, "answer_bound": f"Report at most {bounds[label]} findings."},
            imports=[], state={}, tools=[], max_output_tokens=ROLE_BUDGETS[role][1],
        )
    answered: dict[str, tuple[dict[str, object], list[dict[str, object]], list[dict[str, object]]]] = {}
    asks = {label: 0 for label in labels}
    queue = list(labels)
    failures: list[BaseException] = []
    while queue and not failures:
        batch, queue = queue[:SEQUENCE_READ_WORKERS], queue[SEQUENCE_READ_WORKERS:]
        claims: dict[str, dict[str, object]] = {}
        try:
            for label in batch:
                claims[label] = claim_task(root, task_ids[label], request_hash=str(envelopes[label]["hash"]))
                _write_bytes_atomic(Path(claims[label]["capsule"]).parent / "envelope.json", envelopes[label]["bytes"])
                asks[label] += 1

            def ask(label: str) -> dict[str, object]:
                return _ask_past_empty(runner, role, envelopes[label], Path(claims[label]["capsule"]).parent, *ladder, fallback=fallback)

            outcomes: dict[str, object] = {}
            if len(batch) == 1:
                try:
                    outcomes[batch[0]] = ask(batch[0])
                except Exception as failed:  # noqa: BLE001 - settled below with its claim
                    outcomes[batch[0]] = failed
            else:
                with ThreadPoolExecutor(max_workers=SEQUENCE_READ_WORKERS) as executor:
                    futures = {executor.submit(ask, label): label for label in batch}
                    for future in as_completed(futures):
                        try:
                            outcomes[futures[future]] = future.result()
                        except Exception as failed:  # noqa: BLE001 - settled below with its claim
                            outcomes[futures[future]] = failed
            for label in batch:
                claim = claims[label]
                outcome = outcomes[label]
                try:
                    if isinstance(outcome, BaseException):
                        raise outcome
                    mark_provider_accepted(root, claim["attempt"], str(outcome.get("session_id") or ""))
                    findings, set_aside = _sequence_findings(_parse_contract_json(str(outcome["text"])), bounds[label])
                    manifest = stage_outputs(root, claim["attempt"], {})
                    record_execution(
                        root, claim["attempt"], claim["fence"],
                        output_hash=_sha256_bytes(_json_bytes(manifest)),
                        telemetry={**_provider_telemetry(outcome, envelopes[label]), "sequence_check": check},
                    )
                    promote_task(root, claim["attempt"], claim["fence"])
                except MalformedAnswer as exc:
                    _set_attempt_failure(root, claim["attempt"], block=False, reason=str(exc)[:200])
                    claims.pop(label)
                    if asks[label] < MALFORMED_ANSWER_ASKS:
                        print(
                            f"[sequence-checker] {chapter_id} round {number} ({task_ids[label]}): the answer was not contract JSON "
                            f"({exc}); asking again {asks[label] + 1}/{MALFORMED_ANSWER_ASKS}",
                            file=sys.stderr,
                        )
                        queue.insert(0, label)
                    else:
                        failures.append(exc)
                    continue
                except BaseException as failed:
                    _set_attempt_failure(root, claim["attempt"], block=False, reason=str(failed)[:200])
                    claims.pop(label)
                    failures.append(failed)
                    continue
                claims.pop(label)
                answered[label] = (outcome, findings, set_aside)  # type: ignore[assignment]
        except BaseException as failed:
            # Whatever is still held is settled before the failure leaves.
            for claim in claims.values():
                try:
                    _set_attempt_failure(root, claim["attempt"], block=False, reason=str(failed)[:200] or type(failed).__name__)
                except Exception:  # noqa: BLE001 - the original failure is the one to report
                    pass
            raise
    if failures:
        raise failures[0]
    return [(label, prompts[label], task_ids[label], *answered[label]) for label in labels]


def _sequence_consumer(
    find: str, working: str, history: list[tuple[str, str]], written: list[tuple[str, int, int]],
) -> str | None:
    """The applied edit of this round that already changed the passage `find` quotes, or None.

    `find` occurred once in the text the round read. It is consumed when it no
    longer occurs, which only an applied edit can have done (`history`: each
    applied edit's id and the text after it), or when its one occurrence overlaps
    words an edit of the round wrote (`written`: each applied edit's id and the
    span of its replacement in `working`), where applying it would edit that edit.
    A copy an earlier edit made, so that it occurs twice, is not consumed: that
    finding stays unresolved.
    """
    count = working.count(find)
    if count == 0:
        consumer, present = None, True
        for owner, after in history:
            now = find in after
            if present and not now:
                consumer = owner
            present = now
        return consumer
    if count > 1:
        return None
    at = working.find(find)
    end = at + len(find)
    return next((owner for owner, lo, hi in written if at < hi and lo < end), None)


def _sequence_check(
    root: Path, book_id: str, chapter_id: str, contract: dict[str, object], prose: str, runner, *, parent_task: str,
    gate_contract: dict[str, object] | None = None,
    settled: list[dict[str, object]] | None = None,
    check: str | None = None,
    on_round=None,
) -> tuple[str, dict[str, object]]:
    """Read `prose` for what cannot happen as written, apply the edits, and read again.

    Up to SEQUENCE_ROUNDS rounds, stopping at one that applies nothing and leaves
    nothing unresolved, since the next would read the same text. Each edit is
    applied, in order, only when its text occurs exactly once in the text the round
    read and in the working text, changes something and stays small; one that does
    not apply leaves its finding unresolved, and the next round is handed it to
    re-issue. An edit whose passage an earlier edit of the same round already
    changed is superseded by that edit: two reads of one prompt often report the
    same passage, and it is neither applied nor left open. An edit whose result fails the reviser's prose gate (`gate_contract`,
    measured as the reviser's prose was) is reverted and set aside, and blocks
    nothing. A finding that quotes what a `settled` row quotes was put to the
    reviser, who did not accept it: it is set aside. An edit whose text overlaps one of
    the chapter's kept sentences (M114) is skipped, set aside and listed under the
    round's `kept`. An `exposition` or `argument` finding is never applied as an edit
    (M115): it is listed under the round's `notes`, and the record's `notes` carry
    them as passage notes on their paragraphs, for `_revise_sequence_notes`. Each round after the first is
    handed `edited`, the edits the round before applied with the text each replaced,
    and checks them first: an edit can invent a fact, leave its defect in place or
    remove what a later sentence needs, and a finding on it takes the same path as
    any other. A superseded finding goes with its consumer's entry, under `also`. What is left unresolved after the last round is `open`. `on_round(round_record, text)` is called after each
    round. Returns the edited prose and the record written to
    `reviews/<ch>/sequence.json`.
    """
    gate = gate_contract if gate_contract is not None else contract
    settled_rows = [row for row in (settled or []) if isinstance(row, dict)]
    settled_quotes = {_quoted(row.get("evidence")) for row in settled_rows if _quoted(row.get("evidence"))}
    check = check or f"{parent_task}@{time.time_ns()}"
    told: dict[str, object] = {
        "title": contract.get("title", ""),
        "pov": contract.get("pov", ""),
        "beats": contract.get("beats", []),
    }
    if isinstance(contract.get("withheld"), list) and contract["withheld"]:
        # The reveal restrictions the reviser is given: an edit must not tell what
        # this chapter withholds, and one that uses a withheld row's words is reverted.
        told["withheld"] = contract["withheld"]
    working = prose
    problem = _prose_gate_problem(gate, working)
    american = _asks_american_spelling(_project_config(root))
    keep = _kept_sentences(root, book_id, chapter_id, prose)
    rounds: list[dict[str, object]] = []
    unresolved: list[dict[str, object]] = []
    # The edits the round before applied, which the next round checks first.
    edited: list[dict[str, object]] = []
    # The findings that go to the passage reviser, with the paragraph each was read in.
    noted: list[dict[str, object]] = []
    for number in range(1, SEQUENCE_ROUNDS + 1):
        several = len(_sequence_reads(number)) > 1
        capsule: dict[str, object] = {
            "chapter": chapter_id,
            "contract": told,
            "prose": working,
            "repetition_candidates": _repetition_candidates(working),
            "edited": edited,
        }
        spelling = _spelling_candidates(working) if american else []
        if spelling:
            capsule["spelling_candidates"] = spelling
        dashes, allowance = _dash_candidates(working)
        if dashes:
            capsule["dash_candidates"] = dashes
            capsule["dash_allowance"] = allowance
        if settled_rows:
            capsule["settled"] = settled_rows
        if number > 1:
            capsule["unresolved"] = unresolved
        reads = _sequence_round(root, book_id, chapter_id, number, capsule, runner, check=check)
        findings: list[dict[str, object]] = []
        set_aside: list[dict[str, object]] = []
        calls: list[dict[str, object]] = []
        for label, prompt, task_id, result, read_findings, read_set_aside in reads:
            for finding in read_findings:
                row = {**finding, "id": f"{label}-{finding['id']}", "read": label} if several else finding
                if _quoted(row["evidence"]) in settled_quotes:
                    set_aside.append({"id": row["id"], "why": "settled: the reviser did not accept it, and the text it quotes is unchanged", "finding": row})
                    continue
                findings.append(row)
            set_aside.extend({**row, "read": label} if several else row for row in read_set_aside)
            calls.append({"read": label, "prompt": prompt, "task": task_id, "model": result.get("model"), "variant": result.get("variant"), "cost": result.get("cost")})
        start = working
        applied: list[str] = []
        changed: list[dict[str, object]] = []
        superseded: list[dict[str, str]] = []
        still: list[dict[str, object]] = []
        skipped: list[str] = []
        noted_ids: list[str] = []
        # What each applied edit left, and the span each wrote, to tell which edit
        # already changed a passage a later finding of the round quotes.
        history: list[tuple[str, str]] = []
        written: list[tuple[str, int, int]] = []
        for finding in findings:
            if finding["kind"] in SEQUENCE_NOTE_KINDS:
                paragraph = _note_paragraph(start, str(finding["evidence"]))
                if paragraph is None:
                    set_aside.append({"id": finding["id"], "why": "its quote is not in one paragraph of the chapter as read", "finding": finding})
                else:
                    noted.append({**finding, "paragraph": paragraph})
                    noted_ids.append(str(finding["id"]))
                continue
            edit = finding["edit"]  # type: ignore[assignment]
            find, replace = str(edit["find"]), str(edit["replace"])  # type: ignore[index]
            if find.strip() and start.count(find) == 1:
                consumer = _sequence_consumer(find, working, history, written)
                if consumer is not None:
                    superseded.append({"id": str(finding["id"]), "by": consumer})
                    # Handed to the next round with the edit that consumed it: the
                    # two may name different defects, or its edit may be the better one.
                    entry = next(row for row in changed if row["id"] == consumer)
                    entry.setdefault("also", []).append(  # type: ignore[union-attr]
                        {"id": str(finding["id"]), "finding": str(finding["issue"]), "edit": {"find": find, "replace": replace}}
                    )
                    continue
            why = _sequence_edit_refusal(working, edit, start=start)  # type: ignore[arg-type]
            if why is not None:
                still.append({**finding, "why": why})
                continue
            held = _kept_overlap(working, find, keep)
            if held is not None:
                set_aside.append({"id": finding["id"], "why": f"the edit touches a kept sentence: \"{_quoted(held)}\"", "finding": finding})
                skipped.append(str(finding["id"]))
                print(f"[sequence-checker] {chapter_id}: {finding['id']} is skipped, its edit touches a kept sentence: \"{_quoted(held)[:80]}\"", file=sys.stderr)
                continue
            at = working.find(find)
            candidate = working[:at] + replace + working[at + len(find):]
            refused = _prose_gate_problem(gate, candidate)
            worse = refused is not None and refused != problem
            if worse and str(refused).startswith(SELF_CORRECTION_REFUSAL):
                # A chapter written before the refusal may hold several: an edit that
                # removes one changes the refusal's wording and adds nothing. The check
                # runs last, so every other gate passed.
                worse = len(_self_corrections(candidate)) > len(_self_corrections(working))
            if worse:
                set_aside.append({"id": finding["id"], "why": f"the edit was reverted: {refused}", "finding": finding})
                continue
            shift = len(replace) - len(find)
            written = [(owner, lo + shift, hi + shift) if lo >= at + len(find) else (owner, lo, hi) for owner, lo, hi in written]
            written.append((str(finding["id"]), at, at + len(replace)))
            working, problem = candidate, refused
            history.append((str(finding["id"]), working))
            applied.append(str(finding["id"]))
            changed.append({"id": str(finding["id"]), "finding": str(finding["issue"]), "before": find, "after": replace})
        costs = [float(call["cost"]) for call in calls if isinstance(call.get("cost"), (int, float))]
        rounds.append({
            "round": number,
            "findings": findings,
            "applied": applied,
            "edited": changed,
            "superseded": superseded,
            "unresolved": [str(row["id"]) for row in still],
            "set_aside": set_aside,
            **({"kept": skipped} if skipped else {}),
            **({"notes": noted_ids} if noted_ids else {}),
            "model": calls[0]["model"] if calls else None,
            "variant": calls[0]["variant"] if calls else None,
            "cost": round(sum(costs), 6) if costs else None,
            "calls": calls,
        })
        unresolved = still
        edited = changed
        print(
            f"[sequence-checker] {chapter_id} round {number}: {len(findings)} finding(s), "
            f"{len(applied)} applied, {len(still)} unresolved"
            + (f", {len(superseded)} superseded" if superseded else "")
            + (f", {len(noted_ids)} for the reviser" if noted_ids else "")
            + (f", {len(set_aside)} set aside" if set_aside else ""),
            file=sys.stderr,
        )
        if on_round is not None:
            on_round(rounds[-1], working)
        if not applied and not still:
            break
    record: dict[str, object] = {"schema": 1, "chapter": chapter_id, "after": parent_task, "check": check, "rounds": rounds, "open": unresolved}
    if settled_rows:
        record["settled"] = settled_rows
    notes = _sequence_notes(noted, working)
    if notes:
        record["notes"] = notes
    return working, record


def _note_paragraph(text: str, quote: str) -> int | None:
    """The first body paragraph of `text` that holds `quote`, whitespace aside."""
    parts = _split_paragraphs(text)
    needle = _quoted(quote)
    return next((number for number in _body_paragraphs(parts) if needle and needle in _quoted(parts[number - 1])), None)


def _sequence_notes(findings: list[dict[str, object]], text: str) -> list[dict[str, object]]:
    """The check's `exposition` and `argument` findings as passage notes, one per paragraph of `text` (M115).

    A finding is placed by its quote in the text the check leaves, or in the paragraph
    it was read in when a later edit changed the quoted words. A kind already noted on
    a paragraph, as when both reads of round 1 report it, is not asked twice.
    """
    body = set(_body_paragraphs(_split_paragraphs(text)))
    by_paragraph: dict[int, dict[str, object]] = {}
    asked: set[tuple[int, str]] = set()
    for finding in findings:
        number = _note_paragraph(text, str(finding["evidence"])) or int(finding["paragraph"])  # type: ignore[arg-type]
        kind = str(finding["kind"])
        if number not in body or (number, kind) in asked:
            continue
        asked.add((number, kind))
        issue = str(finding["issue"]).strip()
        line = SEQUENCE_NOTE_KINDS[kind].format(issue=issue if issue.endswith((".", "!", "?")) else f"{issue}.")
        if number in by_paragraph:
            by_paragraph[number]["note"] = f"{by_paragraph[number]['note']} {line}"
        else:
            by_paragraph[number] = {"id": str(finding["id"]), "note": line, "paragraphs": [number]}
    return [by_paragraph[number] for number in sorted(by_paragraph)]


# How much of a paragraph an author's note wrote must still stand, word for word and
# in order (difflib's ratio over the words), for the paragraph to be that note's. A
# span edit of the line read changes a few words and keeps the link; an unrelated
# paragraph shares a fraction of this.
AUTHOR_PARAGRAPH_LIKENESS = 0.6


def _author_notes(root: Path, book_id: str, chapter_id: str) -> list[tuple[dict[str, object], list[str]]]:
    """The author's notes that revised the chapter, each with the paragraph texts it wrote.

    The notes in the chapter's feedback file with origin `author` that changed a
    paragraph. A note records the text it wrote under `revised`; one recorded before
    that field existed takes it from its revision in `passages.json`, by attempt, and
    one whose revision is not there either has none and is matched by its anchor."""
    path = _feedback_path(root, book_id, chapter_id)
    if not path.is_file():
        return []
    notes = [
        row for row in _read_json(path).get("notes") or []
        if isinstance(row, dict) and row.get("origin") == "author" and row.get("status") == "applied"
    ]
    revisions: dict[str, dict[str, object]] | None = None
    found: list[tuple[dict[str, object], list[str]]] = []
    for note in notes:
        texts = [str(text) for text in note.get("revised") or [] if str(text).strip()]
        if not texts:
            if revisions is None:
                passages = root / "books" / book_id / "reviews" / chapter_id / "passages.json"
                rows = (_read_json(passages).get("revisions") or []) if passages.is_file() else []
                revisions = {str(row.get("attempt")): row for row in rows if isinstance(row, dict)}
            changed = {str(number) for number in note.get("changed") or []}
            texts = [
                str(change.get("after") or "") for change in (revisions.get(str(note.get("attempt"))) or {}).get("changes") or []
                if isinstance(change, dict) and change.get("ok") and str(change.get("n")) in changed and str(change.get("after") or "").strip()
            ]
        found.append((note, texts))
    return found


def _author_note_on(paragraph: str, authored: list[tuple[dict[str, object], list[str]]]) -> dict[str, object] | None:
    """The latest author's note that wrote `paragraph`, matched by its text, or None."""
    words = _quoted(paragraph).split()
    for note, texts in reversed(authored):
        for text in texts:
            wrote = _quoted(text).split()
            if wrote == words or difflib.SequenceMatcher(a=wrote, b=words, autojunk=False).ratio() >= AUTHOR_PARAGRAPH_LIKENESS:
                return note
        anchor = _quoted(note.get("anchor"))
        if not texts and anchor and anchor in _quoted(paragraph):
            return note
    return None


def _outranked_by_author(
    root: Path, book_id: str, chapter_id: str, notes: list[dict[str, object]],
) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    """The line read's passage notes to send, and those set aside because an author's note revised their paragraph.

    An author's note asked that a childhood memory stay whole as its paragraph's
    centre; an `exposition` note on the same paragraph then had the passage reviser
    cut it. What the author decided for a paragraph outranks what the line read
    asks of it, so a note on such a paragraph is not sent, and stderr names the
    author's note. The paragraph is found by its text in the chapter as it stands,
    since numbers shift with later edits."""
    authored = _author_notes(root, book_id, chapter_id)
    source = root / "books" / book_id / "manuscript" / "chapters" / f"{chapter_id}.md"
    if not authored or not source.is_file():
        return notes, []
    parts = _split_paragraphs(source.read_text(encoding="utf-8"))
    send: list[dict[str, object]] = []
    set_aside: list[dict[str, object]] = []
    for row in notes:
        numbers = [int(number) for number in row.get("paragraphs") or [] if 1 <= int(number) <= len(parts)]
        held = next(((number, note) for number in numbers for note in [_author_note_on(parts[number - 1], authored)] if note), None)
        if held is None:
            send.append(row)
            continue
        number, note = held
        author = {key: note.get(key) for key in ("id", "attempt", "note")}
        set_aside.append({
            "id": row.get("id"), "paragraphs": numbers, "note": row.get("note"), "author_note": author,
            "why": f"the author's note {author['id']} revised paragraph {number}, and an author's note outranks the line read",
        })
        print(
            f"[reviser] {chapter_id}: the line read's note {row.get('id')} on paragraph {number} is set aside: "
            f"the author's note {author['id']} revised that paragraph (\"{_quoted(author['note'])[:100]}\")",
            file=sys.stderr,
        )
    return send, set_aside


def _revise_sequence_notes(
    root: Path, book_id: str, chapter_id: str, record: dict[str, object], runner,
) -> dict[str, object] | None:
    """Send a promoted chapter's `exposition` and `argument` findings to the passage reviser (M115).

    A span edit cannot move a character's past or give the other side its point, so
    each paragraph is rewritten as an editor's note rewrites it (`revise_passages`),
    and ruled the same way. A revision that fails is reported and leaves the chapter
    as the check left it. When the chapter is the last one closed, the tail the next
    chapter is drafted from is taken again from the revised text.

    A note on a paragraph an author's note revised is set aside (M120): it goes
    under `set_aside` in the record, and in `sequence.json` when the record is the
    one stored there, and in the returned report.
    """
    notes = [row for row in record.get("notes") or [] if isinstance(row, dict)]
    if not notes:
        return None
    notes, set_aside = _outranked_by_author(root, book_id, chapter_id, notes)
    if set_aside:
        record["set_aside"] = set_aside
        stored = root / "books" / book_id / "reviews" / chapter_id / "sequence.json"
        if stored.is_file() and _read_json(stored).get("check") == record.get("check"):
            _write_json(stored, record)
    aside = {"set_aside": set_aside} if set_aside else {}
    if not notes:
        return {"state": "unchanged", "book": book_id, "chapter": chapter_id, "calls": 0, "changed": [], **aside}
    try:
        report = revise_passages(root, book_id, chapter_id, notes, runner, origin="sequence")
    except BookForgeError as failed:
        print(f"[reviser] {chapter_id}: the line read's notes were not revised: {str(failed)[:160]}", file=sys.stderr)
        return {"state": "failed", "why": str(failed)[:300], **aside}
    report = {**report, **aside}
    state_path = root / "books" / book_id / "state.yaml"
    state = _read_json(state_path)
    closed = [str(item) for item in state.get("closed_chapters", [])]
    if report["changed"] and closed and closed[-1] == chapter_id:
        manuscript = root / "books" / book_id / "manuscript" / "chapters" / f"{chapter_id}.md"
        state["previous_chapter_tail"] = manuscript.read_text(encoding="utf-8").rstrip()[-2000:]
        _write_json(state_path, state)
    return report


def _sequence_settled(findings: list[dict[str, object]], dispositions: object) -> list[dict[str, object]]:
    """The sequence findings a reviser was owed and did not repair, with its reason.

    A reviser that rejects a finding the check could not repair has settled it: the
    next read is told so, and the engine drops the finding if it is raised again on
    the same text. Without this, a chapter could fail three attempts in a row on a
    finding the reviser rightly rejected.
    """
    by_finding = {str(row.get("finding")): row for row in (dispositions if isinstance(dispositions, list) else []) if isinstance(row, dict)}
    rows: list[dict[str, object]] = []
    for finding in findings:
        if finding.get("review") != "sequence":
            continue
        disposition = by_finding.get(str(finding.get("id")))
        if disposition is None or str(disposition.get("action")) == "repaired":
            continue
        rows.append({
            "evidence": str(finding.get("evidence") or ""),
            "issue": str(finding.get("issue") or ""),
            "action": str(disposition.get("action") or ""),
            "reason": str(disposition.get("evidence") or ""),
        })
    return rows


def _sequence_settled_before(root: Path, book_id: str, chapter_id: str) -> list[dict[str, object]]:
    """What earlier revisions of this chapter settled, while its checks keep failing."""
    path = _sequence_rejected_path(root, book_id, chapter_id)
    if not path.is_file():
        return []
    return [row for row in (_read_json(path).get("settled") or []) if isinstance(row, dict)]


def _sequence_passed(root: Path, book_id: str, chapter_id: str, settled: list[dict[str, object]]) -> None:
    """A passing check answers what an earlier one left open, and keeps what was settled.

    The settled rows go only when the chapter is promoted: a revision whose check
    passes can still be refused after it (by the verifier), and the check of the
    revision that follows must still know what the reviser dismissed.
    """
    path = _sequence_rejected_path(root, book_id, chapter_id)
    if not settled:
        path.unlink(missing_ok=True)
        _note_written(path)
        return
    _write_json(path, {"schema": 1, "chapter": chapter_id, "findings": [], "settled": settled})


def _merge_settled(*groups: list[dict[str, object]]) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    seen: set[str] = set()
    for group in groups:
        for row in group:
            quote = _quoted(row.get("evidence"))
            if quote and quote not in seen:
                seen.add(quote)
                rows.append(row)
    return rows


def _sequence_gate(
    root: Path, book_id: str, chapter_id: str, contract: dict[str, object], prose: str, runner,
    *, reviser_task: str, reviser_attempt: str,
    gate_contract: dict[str, object] | None = None, settled: list[dict[str, object]] | None = None,
) -> tuple[str, dict[str, object]]:
    """The sequence check between a revision and its promotion, settling the revision on every way out.

    The revision's claim is `running` while the check reads it, marked as held for
    the check, so a process killed here is recovered without a person
    (`recover_run`). Findings left open after the last round go to
    `work/<ch>/sequence-rejected.json`, with what the revisions so far settled; the
    revision fails without blocking so the next run claims it again with those
    findings owed a disposition, and the chapter is not promoted. A check that
    passes leaves nothing owed and keeps only the settled rows, which go when the
    chapter is promoted. Any other failure of the check fails the revision the
    same way: a claim left `running` here is the outage `_verify_revision` describes.
    """
    path = _sequence_rejected_path(root, book_id, chapter_id)
    try:
        _hold_answer(root, reviser_attempt, "sequence check")
        settled_rows = _merge_settled(_sequence_settled_before(root, book_id, chapter_id), list(settled or []))
        checked, record = _sequence_check(
            root, book_id, chapter_id, contract, prose, runner, parent_task=reviser_task,
            gate_contract=gate_contract, settled=settled_rows, check=reviser_attempt,
        )
        if record["open"]:
            _write_json(path, {
                "schema": 1,
                "chapter": chapter_id,
                "task": reviser_task,
                "revision_attempt": reviser_attempt,
                "findings": record["open"],
                "settled": settled_rows,
                "rounds": record["rounds"],
            })
            raise BookForgeError(f"Sequence check left {len(record['open'])} findings open; chapter remains unpromoted")
        _sequence_passed(root, book_id, chapter_id, settled_rows)
        return checked, record
    except BaseException as failure:
        try:
            plan = _load_plan(root)
            states = {str(row["id"]): str(row["state"]) for row in plan["attempts"]}
            if states.get(reviser_attempt) in {"running", "promotion_pending"}:
                _set_attempt_failure(
                    root, reviser_attempt, block=False,
                    reason=f"Revision not promoted: {str(failure) or type(failure).__name__}"[:300],
                )
        except Exception:  # noqa: BLE001 - the original failure is the one to report
            pass
        raise


def _sequence_rejected_findings(root: Path, book_id: str, chapter_id: str) -> list[dict[str, object]]:
    """What the last sequence check left open, as warnings the next reviser owes a disposition."""
    path = _sequence_rejected_path(root, book_id, chapter_id)
    if not path.is_file():
        return []
    rows = [row for row in (_read_json(path).get("findings") or []) if isinstance(row, dict)]
    return [
        {
            "id": f"Q-{position:04d}",
            "dimension": "sequence",
            "severity": "warning",
            "fix_required": True,
            "review": "sequence",
            "evidence": str(row.get("evidence") or ""),
            "issue": str(row.get("issue") or ""),
        }
        for position, row in enumerate(rows, start=1)
    ]


def review_and_close_chapter(
    project: Path | str,
    book_id: str,
    chapter_id: str,
    *,
    provider=None,
) -> dict[str, object]:
    root = _project_root(project)
    runner = provider or run_opencode_role
    contract = _read_json(root / "books" / book_id / "chapters" / f"{chapter_id}.json")
    draft_path = root / "books" / book_id / "work" / chapter_id / "draft.md"
    if not draft_path.is_file():
        raise BookForgeError("No promoted draft is available for review")
    draft = draft_path.read_text(encoding="utf-8")
    writer_consequences = _read_json(root / "books" / book_id / "work" / chapter_id / "consequences.json")
    _ensure_review_tasks(root, book_id, chapter_id)
    style_findings = _call_style_review(root, book_id, chapter_id, contract, draft, runner)
    style_findings = style_findings + _repetition_findings(draft)
    cold, technical, receipts = _call_parallel_reviews(root, book_id, chapter_id, contract, draft, writer_consequences, runner)
    technical_findings = []
    for position, finding in enumerate(technical["findings"], start=1):
        renamed = dict(finding)
        renamed["id"] = f"T-{position:04d}"
        renamed["review"] = "technical"
        technical_findings.append(renamed)
    findings = list(style_findings) + list(cold["findings"]) + technical_findings
    # Feedback loop: if previous verification exists (retry after failed verify), inject its blocking/warning findings so reviser sees them
    try:
        prev_verif_path = root / f"books/{book_id}/reviews/{chapter_id}/verification.json"
        if prev_verif_path.is_file():
            prev_verif = _read_json(prev_verif_path)
            prev_findings = prev_verif.get("findings") or []
            # Only inject findings that verifier still reports (avoid stale)
            findings.extend([f for f in prev_findings if f.get("severity") in ("blocking", "warning")])
    except Exception:
        pass
    # What the last sequence check could not repair, owed a disposition like any warning.
    findings.extend(_sequence_rejected_findings(root, book_id, chapter_id))
    reviser_id = f"REVISE-{book_id}-{chapter_id}"
    rejected_path = root / "books" / book_id / "work" / chapter_id / "verification-rejected.json"
    rejected = _read_json(rejected_path) if rejected_path.is_file() else None
    malformed = ""
    for ask_number in range(1, MALFORMED_ANSWER_ASKS + 1):
        capsule = {"book": book_id, "chapter": chapter_id, "contract": contract, "draft": draft, "findings": findings, "technical_consequences": technical["consequences"]}
        if rejected:
            # What the last verifier refused, beside the findings rather than among
            # them: it is context for the repair, not a finding owed a disposition.
            capsule["rejected_verification"] = {"attempt": rejected.get("attempt"), "findings": rejected.get("findings", [])}
        if malformed:
            capsule["repair"] = {"attempt": ask_number, "validation_error": malformed}
        envelope = build_envelope(
            root,
            role="reviser",
            task_capsule=capsule,
            imports=list(contract.get("imports", [])),
            state=_read_json(root / "books" / book_id / "state.yaml"),
            tools=[],
            max_output_tokens=_reviser_budget(contract, findings),
        )
        claim = claim_task(root, reviser_id, request_hash=str(envelope["hash"]))
        attempt_dir = Path(claim["capsule"]).parent
        _write_bytes_atomic(attempt_dir / "envelope.json", envelope["bytes"])
        try:
            result = runner("reviser", envelope, attempt_dir)
        except ProviderProducedNothing as refused:
            # A claim left running is one this process cannot claim again, so the
            # run could not ask the refused revision again inside the command (M110).
            _set_attempt_failure(root, claim["attempt"], block=False, reason=str(refused))
            raise
        mark_provider_accepted(root, claim["attempt"], str(result["session_id"]))
        try:
            value = _parse_contract_json(str(result["text"]))
        except MalformedAnswer as exc:
            # Each ask on its own claim, so the unreadable answer keeps its attempt,
            # its provider events and its cost, and the one that answers is the one
            # promoted. Blocking stays the terminal state, after the bound.
            last_ask = ask_number == MALFORMED_ANSWER_ASKS
            _set_attempt_failure(root, claim["attempt"], block=last_ask, reason=str(exc))
            if last_ask:
                raise
            malformed = str(exc)
            print(
                f"[reviser] {chapter_id}: the answer was not contract JSON ({exc}); asking again "
                f"{ask_number + 1}/{MALFORMED_ANSWER_ASKS}",
                file=sys.stderr,
            )
            continue
        if rejected and isinstance(value.get("dispositions"), list):
            # A rejected verification finding is context for the repair, not one of
            # the findings owed a disposition: a reviser that answers it anyway must
            # not block on its own context.
            rejected_ids = {str(finding.get("id")) for finding in rejected.get("findings", []) if isinstance(finding, dict)}
            raised_ids = {str(finding["id"]) for finding in findings}
            stray_ids = rejected_ids - raised_ids
            value["dispositions"] = [
                row for row in value["dispositions"]
                if not (isinstance(row, dict) and str(row.get("finding")) in stray_ids)
            ]
        try:
            validated = _validate_revision(contract, value, findings, list(technical["consequences"]))
        except BookForgeError as exc:
            _set_attempt_failure(root, claim["attempt"], block=True, reason=str(exc))
            raise
        break
    # Read after the reviser and before anything is derived from its prose: the
    # manuscript, the tail the next chapter is drafted from, all carry the checked text.
    checked_prose, sequence_record = _sequence_gate(
        root, book_id, chapter_id, contract, str(validated["prose_markdown"]), runner,
        reviser_task=reviser_id, reviser_attempt=str(claim["attempt"]),
        gate_contract=contract, settled=_sequence_settled(findings, value.get("dispositions")),
    )
    validated["prose_markdown"] = checked_prose
    state_path = root / "books" / book_id / "state.yaml"
    state = _read_json(state_path)
    if chapter_id in state.get("closed_chapters", []):
        raise BookForgeError("Chapter is already closed")
    state.setdefault("closed_chapters", []).append(chapter_id)
    state.setdefault("consequences", []).extend(value["consequences"])
    state["previous_chapter_tail"] = str(validated["prose_markdown"])[-2000:]
    stored_dispositions = []
    for disposition in value["dispositions"]:
        row = dict(disposition)
        review = next((finding.get("review") for finding in findings if str(finding["id"]) == str(row.get("finding"))), None)
        if review == "technical":
            row["finding"] = f"F-{int(str(row.get('finding')).removeprefix('T-')):04d}"
        stored_dispositions.append(row)
    # Persistent synthetic for next cold-reader (fresh reader = only this + previous synthetic)
    synthetic_content = f"# Synthetic Previous — {chapter_id}\n\n{value['reader_state'].strip()}\n"
    # Keep last 2 chapters' synthetic chain - append to a cumulative file
    outputs = {
        f"books/{book_id}/manuscript/chapters/{chapter_id}.md": _with_contract_heading(str(validated["prose_markdown"]), contract).rstrip() + "\n",
        f"books/{book_id}/state.yaml": _json_bytes(state),
        f"books/{book_id}/reader-state.md": f"# Reader State\n\n{value['reader_state'].strip()}\n",
        f"books/{book_id}/reviews/{chapter_id}/dispositions.json": _json_bytes({"schema": 1, "chapter": chapter_id, "dispositions": stored_dispositions}),
        f"books/{book_id}/reviews/{chapter_id}/previous-synthetic.md": synthetic_content,
        f"books/{book_id}/coldread-state/{chapter_id}.md": synthetic_content,
        f"books/{book_id}/reviews/{chapter_id}/sequence.json": _json_bytes(sequence_record),
    }
    manifest = stage_outputs(root, claim["attempt"], outputs)
    revision_receipt = record_execution(
        root,
        claim["attempt"],
        claim["fence"],
        output_hash=_sha256_bytes(_json_bytes(manifest)),
        telemetry=_provider_telemetry(result, envelope),
    )
    receipts.append(revision_receipt)
    objective_blockers = [finding for finding in findings if finding.get("objective") and finding["severity"] == "blocking"]
    calls = 3 + sum(len(row["calls"]) for row in sequence_record["rounds"])
    if objective_blockers:
        verify_id = f"VERIFY-{book_id}-{chapter_id}"
        plan = _load_plan(root)
        if not any(task["id"] == verify_id for task in plan["tasks"]):
            add_task(
                root,
                verify_id,
                "technical-editor",
                deps=[f"REVIEW-COLD-{book_id}-{chapter_id}", f"REVIEW-TECH-{book_id}-{chapter_id}"],
                priority=75,
                outputs=[f"books/{book_id}/reviews/{chapter_id}/verification.json"],
            )
        verification_envelope = build_envelope(
            root,
            role="technical-editor",
            task_capsule={"mode": "changed-span-verification", "blockers": objective_blockers, "revised_prose": validated["prose_markdown"], "dispositions": value["dispositions"]},
            imports=list(contract.get("imports", [])),
            state={},
            tools=[],
            max_output_tokens=1500,
        )
        receipts.append(_verify_revision(
            root, verify_id, verification_envelope, runner,
            reviser_attempt=str(claim["attempt"]), rejected_path=rejected_path,
        ))
        calls += 1
    promote_task(root, claim["attempt"], claim["fence"])
    if rejected_path.is_file():
        rejected_path.unlink()
    _sequence_rejected_path(root, book_id, chapter_id).unlink(missing_ok=True)
    _note_written(rejected_path)
    _note_written(_sequence_rejected_path(root, book_id, chapter_id))
    machine_state = _read_json(root / ".book-forge" / "state.json")
    machine_state["source_locked"] = True
    machine_state["source_language"] = _read_json(root / "book-forge.yaml")["source_language"]
    _write_json(root / ".book-forge" / "state.json", machine_state)
    _ensure_artifact(root, *_source_chapter_artifact(root, book_id, chapter_id))
    passages = _revise_sequence_notes(root, book_id, chapter_id, sequence_record, runner)
    calls += int((passages or {}).get("calls") or 0)
    _auto_ledger(root, book_id, provider, f"closing {chapter_id}")
    return {
        "state": "closed", "book": book_id, "chapter": chapter_id, "calls": calls, "receipts": receipts,
        **({"passages": passages} if passages else {}),
    }


def produce_pivotal_chapter(
    project: Path | str,
    book_id: str,
    chapter_id: str,
    *,
    provider=None,
) -> dict[str, object]:
    root = _project_root(project)
    runner = provider or run_opencode_role
    contract = _read_json(root / "books" / book_id / "chapters" / f"{chapter_id}.json")
    if contract.get("pivotal") not in {"opener", "midpoint", "climax", "finale", "user-selected"}:
        raise BookForgeError("Chapter is not explicitly pivotal")
    task_specs = []
    disk_candidates = {}
    for label, brief in (
        ("A", "Favor intimate restraint, subtext, and a precise interior turn."),
        ("B", "Favor external pressure, irreversible action, and dramatic contrast."),
    ):
        task_id = f"PIVOT-{label}-{book_id}-{chapter_id}"
        output_prefix = f"books/{book_id}/work/{chapter_id}/variants/{label}"
        plan = _load_plan(root)
        existing = next((task for task in plan["tasks"] if task["id"] == task_id), None)
        if existing is None:
            add_task(
                root,
                task_id,
                "writer",
                priority=45,
                outputs=[f"{output_prefix}/draft.md", f"{output_prefix}/beat-map.json", f"{output_prefix}/consequences.json"],
            )
        variant_outputs = ("draft.md", "beat-map.json", "consequences.json")
        if (
            existing is not None
            and existing["state"] == "succeeded"
            and all((root / output_prefix / name).is_file() for name in variant_outputs)
        ):
            disk_candidates[label] = {
                "prose_markdown": (root / output_prefix / "draft.md").read_text(encoding="utf-8").rstrip(),
                "beat_map": _read_json(root / output_prefix / "beat-map.json")["beats"],
                "consequences": _read_json(root / output_prefix / "consequences.json")["consequences"],
            }
            continue
        capsule = {**contract, "variant_brief": brief, "anonymous": True}
        envelope = build_envelope(
            root,
            role="writer",
            task_capsule=capsule,
            imports=list(contract.get("imports", [])),
            state={"book_state": _read_json(root / "books" / book_id / "state.yaml")},
            tools=[],
            max_output_tokens=min(6000, max(1000, int(contract["target_words"]) * 2)),
        )
        claim = claim_task(root, task_id, request_hash=str(envelope["hash"]))
        task_specs.append((label, task_id, output_prefix, envelope, claim, Path(claim["capsule"]).parent))
    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = {
            executor.submit(runner, "writer", envelope, attempt_dir): (label, task_id, output_prefix, envelope, claim)
            for label, task_id, output_prefix, envelope, claim, attempt_dir in task_specs
        }
        fresh_results = {}
        for future, metadata in futures.items():
            fresh_results[metadata[0]] = (*metadata, future.result())
    candidates = {}
    source_labels = {}
    for label in ("A", "B"):
        if label in disk_candidates:
            value = disk_candidates[label]
        else:
            label, task_id, output_prefix, envelope, claim, result = fresh_results[label]
            mark_provider_accepted(root, claim["attempt"], str(result["session_id"]))
            value = validate_writer_output(contract, str(result["text"]))
            outputs = {
                f"{output_prefix}/draft.md": str(value["prose_markdown"]).rstrip() + "\n",
                f"{output_prefix}/beat-map.json": _json_bytes({"schema": 1, "beats": value["beat_map"]}),
                f"{output_prefix}/consequences.json": _json_bytes({"schema": 1, "consequences": value["consequences"]}),
            }
            manifest = stage_outputs(root, claim["attempt"], outputs)
            record_execution(
                root,
                claim["attempt"],
                claim["fence"],
                output_hash=_sha256_bytes(_json_bytes(manifest)),
                telemetry=_provider_telemetry(result, envelope),
            )
            promote_task(root, claim["attempt"], claim["fence"])
        anonymous = f"candidate-{_sha256_bytes(str(value['prose_markdown']).encode())[:10]}"
        if anonymous in candidates:
            anonymous += f"-{label.lower()}"
        candidates[anonymous] = value
        source_labels[anonymous] = label
    judge_id = f"JUDGE-{book_id}-{chapter_id}"
    judgement_path = f"books/{book_id}/reviews/{chapter_id}/judgement.json"
    plan = _load_plan(root)
    if not any(task["id"] == judge_id for task in plan["tasks"]):
        add_task(
            root,
            judge_id,
            "judge",
            deps=[f"PIVOT-A-{book_id}-{chapter_id}", f"PIVOT-B-{book_id}-{chapter_id}"],
            priority=50,
            outputs=[judgement_path],
        )
    judge_envelope = build_envelope(
        root,
        role="judge",
        task_capsule={
            "contract": contract,
            "candidates": {label: {"prose_markdown": value["prose_markdown"], "beat_map": value["beat_map"]} for label, value in sorted(candidates.items())},
        },
        imports=list(contract.get("imports", [])),
        state={},
        tools=[],
        max_output_tokens=6000,
    )
    for attempt_number in (1, 2):
        if attempt_number > 1:
            _reopen_task(root, judge_id)
        judge_claim = None
        try:
            judge_claim = claim_task(root, judge_id, request_hash=str(judge_envelope["hash"]))
            judge_result = runner("judge", judge_envelope, Path(judge_claim["capsule"]).parent)
            mark_provider_accepted(root, judge_claim["attempt"], str(judge_result["session_id"]))
            decision = _parse_contract_json(str(judge_result["text"]))
            ranking = decision.get("ranking")
            if not isinstance(ranking, list) or len(ranking) != 2 or set(ranking) != set(candidates):
                raise BookForgeError("Blind judge did not rank every anonymous candidate exactly once")
            if not isinstance(decision.get("evidence"), list):
                raise BookForgeError("Blind judge supplied no rank evidence")
            break
        except Exception as error:  # noqa: BLE001 - one judge answer failing is data, not a stop
            if judge_claim is not None:
                try:
                    _set_attempt_failure(root, judge_claim["attempt"], block=False, reason=str(error)[:200])
                except BookForgeError:
                    pass
            if attempt_number == 1:
                print(
                    f"[judge] {chapter_id} failed, asking again: {str(error)[:200]}",
                    file=sys.stderr,
                )
                continue
            raise
    winner_label = str(ranking[0])
    winner = candidates[winner_label]
    decision_record = {
        "schema": 1,
        "chapter": chapter_id,
        "anonymous_candidates": sorted(candidates),
        "ranking": ranking,
        "evidence": decision["evidence"],
        "winner": winner_label,
        "anchors": [],
    }
    manifest = stage_outputs(root, judge_claim["attempt"], {judgement_path: _json_bytes(decision_record)})
    record_execution(
        root,
        judge_claim["attempt"],
        judge_claim["fence"],
        output_hash=_sha256_bytes(_json_bytes(manifest)),
        telemetry=_provider_telemetry(judge_result, judge_envelope),
    )
    promote_task(root, judge_claim["attempt"], judge_claim["fence"])
    draft_id = f"DRAFT-{book_id}-{chapter_id}"
    regular_outputs = [
        f"books/{book_id}/work/{chapter_id}/draft.md",
        f"books/{book_id}/work/{chapter_id}/beat-map.json",
        f"books/{book_id}/work/{chapter_id}/consequences.json",
    ]
    plan = _load_plan(root)
    if not any(task["id"] == draft_id for task in plan["tasks"]):
        add_task(root, draft_id, "writer", deps=[judge_id], priority=55, outputs=regular_outputs)
    _execute_materialized_task(
        root,
        draft_id,
        {
            regular_outputs[0]: str(winner["prose_markdown"]).rstrip() + "\n",
            regular_outputs[1]: _json_bytes({"schema": 1, "chapter": chapter_id, "beats": winner["beat_map"]}),
            regular_outputs[2]: _json_bytes({"schema": 1, "chapter": chapter_id, "consequences": winner["consequences"]}),
        },
    )
    closure = review_and_close_chapter(root, book_id, chapter_id, provider=runner)
    return {"state": closure["state"], "book": book_id, "chapter": chapter_id, "calls": len(task_specs) + 1 + int(closure["calls"]), "winner": winner_label}


def add_translation(project: Path | str, book_id: str, locale: str) -> dict[str, object]:
    root = _project_root(project)
    book = next((item for item in list_books(root) if item["id"] == book_id), None)
    if not book:
        raise BookForgeError(f"Unknown book: {book_id}")
    canonical = _canonical_locale(locale)
    source = _canonical_locale(str(_read_json(root / "book-forge.yaml")["source_language"]))
    if canonical == source:
        raise BookForgeError("Translation locale duplicates the authoritative source language")
    translations = root / "books" / book_id / "translations"
    target = translations / canonical
    config_path = target / "locale.yaml"
    if target.exists():
        if not config_path.is_file():
            raise BookForgeError(f"Translation path collision: {target}")
        config = _read_json(config_path)
        if config.get("locale") != canonical or config.get("book") != book_id:
            raise BookForgeError(f"Translation workspace identity collision: {target}")
        return {**config, "created": False}
    locale_id = f"LOC-{hashlib.sha256(f'{book_id}:{canonical}'.encode()).hexdigest()[:8].upper()}"
    translations.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=f".{canonical}-", dir=translations))
    try:
        config = {
            "schema": 1,
            "id": locale_id,
            "book": book_id,
            "source_language": source,
            "locale": canonical,
            "status": "empty",
        }
        _write_json(stage / "locale.yaml", config)
        _write_json(
            stage / "metadata.yaml",
            {"schema": 1, "locale": canonical, "title": book["title"], "subtitle": "", "contributors": []},
        )
        _write_json(
            stage / "state.yaml",
            {"schema": 1, "locale": canonical, "completed_chapters": [], "current": True, "boundary_hashes": {}},
        )
        (stage / "style.md").write_text(
            f"---\nid: {locale_id}-STYLE\n---\n\n# Locale Style\n\n<!-- bf:block style -->\n"
            "Define register, dialogue punctuation, narrative tense, and voice-preservation decisions here.\n",
            encoding="utf-8",
        )
        (stage / "glossary.md").write_text(
            f"---\nid: {locale_id}-GLOSS\n---\n\n# Locale Glossary\n\n<!-- bf:block terms -->\n"
            "Record names, honorifics, register, character dialogue voices, and do-not-translate terms here.\n\n"
            "One row is `- **source / alternative** → rendering — the note`. The rendering is checked "
            "against every translation, so keep it to the words that must appear and put everything else "
            "in the note after the em dash: anything following a `;` is not checked, and a rendering longer "
            f"than {GLOSSARY_MAX_TARGET_WORDS} words is skipped and named. When the rendering depends on "
            f"something the checker cannot see, write `{GLOSSARY_CONDITIONAL_ARROW}` in place of the arrow "
            "and the row is left to the translator.\n",
            encoding="utf-8",
        )
        (stage / "chapters").mkdir()
        os.replace(stage, target)
        _note_written(target)
    finally:
        if stage.exists():
            shutil.rmtree(stage)
    return {**config, "created": True}


LOCALE_STYLE_STUB = "Define register, dialogue punctuation, narrative tense, and voice-preservation decisions here."


def _require_locale_style(root: Path, book_id: str, locale: str) -> None:
    """A translation does not start before someone has decided how the book speaks.

    Left unedited, the translator improvises: one book came back mixing the formal
    and familiar registers inside sentences that also used the formal address, with
    a masculine adjective on a female character and English title case on a heading.
    """
    path = root / "books" / book_id / "translations" / locale / "style.md"
    if not path.is_file() or LOCALE_STYLE_STUB in path.read_text(encoding="utf-8"):
        raise BookForgeError(
            f"Locale style is still the generated stub: {path.relative_to(root)}. "
            "Decide the register, how dialogue is punctuated, and which voices are preserved, "
            "before any prose is translated"
        )


TITLE_CASE_LOCALES_EXEMPT = ("en",)


def _heading_case_problem(translated: str, locale: str) -> str | None:
    """English title case on a heading in a language that does not use it."""
    if locale.split("-")[0].lower() in TITLE_CASE_LOCALES_EXEMPT:
        return None
    for line in translated.splitlines():
        if not line.startswith("#"):
            continue
        words = [w for w in re.findall(r"[^\W\d_]+", line[1:], re.UNICODE) if len(w) > 3]
        if len(words) >= 3 and all(w[:1].isupper() for w in words):
            return f"heading uses English title case: {line.strip()!r}"
    return None


# What a locale can say to a machine. The engine carries the mechanism; the rules
# are the project's, in `translations/<locale>/checks.yaml`, because a skill that
# hardcodes one language's tense law is a skill nobody else can install.
LOCALE_CHECKS_STUB = "Record the target language's machine-checkable rules here."


def _locale_checks(locale_root: Path) -> dict[str, object]:
    """The locale's machine-checkable rules, or nothing if it declares none."""
    path = locale_root / "checks.yaml"
    if not path.is_file():
        return {}
    try:
        value = _read_json(path)
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _forbidden_form_problems(translated: str, checks: dict[str, object]) -> list[str]:
    r"""Forms the locale forbids outright.

    Exact, free, and never wrong about what it found: the pattern either matches
    the delivered text or it does not. Landfall's `stette` sat in three chapters
    that every other gate passed, because no gate read the target language.

    A pattern ignores case unless its row says `case_sensitive: true`. Ignoring it
    is the default because the rules written so far depend on it — `stette` has to
    catch the `Stette` that opens a sentence — and the Ground Truth pilot showed
    what it costs: `\b(in|a|da|di)\s+(il|lo|…)\b` matched "A lo" in "Settore 7-A lo
    accolse", a correct sentence. The refusal therefore quotes the whole match, the
    text around it and the pattern with its case rule, so both the translator and
    the person who wrote the rule can see which one is wrong.
    """
    problems = []
    for row in checks.get("forbidden", []) if isinstance(checks.get("forbidden"), list) else []:
        if not isinstance(row, dict):
            continue
        pattern = str(row.get("pattern") or "").strip()
        if not pattern:
            continue
        case_sensitive = row.get("case_sensitive") is True
        flags = re.UNICODE if case_sensitive else re.IGNORECASE | re.UNICODE
        try:
            found = [hit for hit in re.finditer(pattern, translated, flags) if hit.group(0)]
        except re.error:
            problems.append(f"locale checks: {pattern} is not a usable pattern")
            continue
        if found:
            quoted = [
                f"«{hit.group(0)}» in «{_sentence_around(translated, *hit.span(), limit=120)}»"
                for hit in found[:3]
            ]
            more = f" and {len(found) - 3} more" if len(found) > 3 else ""
            reason = str(row.get("reason") or "forbidden by the locale checks")
            rule = "case-sensitive" if case_sensitive else "case-insensitive"
            problems.append(f"forbidden form {'; '.join(quoted)}{more} (pattern {pattern}, {rule}): {reason}")
    return problems


def _glossary_terms(glossary: str, *, with_notes: bool = False) -> list[tuple]:
    """The glossary's rows as (source alternatives, target alternatives).

    With `with_notes`, each row carries its note as a third element. The note is
    where a row says what its rendering does not cover and what it forbids, and it
    has to come out of the same parse as the terms — a second walk over the file
    with its own row filter drifts from this one the first time either changes.
    """
    rows = []
    unmatchable: list[str] = []
    for line in glossary.splitlines():
        if not line.startswith("- **") or "** → " not in line:
            if not (line.startswith("- **") and f"** {GLOSSARY_CONDITIONAL_ARROW} " in line):
                continue
            # A row that declares its rendering conditional is read by the
            # translator and left alone by the matcher. It is not a parse failure.
            continue
        source_part, rest = line[4:].split("**", 1)
        target_part = rest.split("→", 1)[1].split(" — ", 1)[0]
        # Everything after the first `;` is the row talking to the translator, not
        # the rendering. It used to be required verbatim, markdown and all, so a row
        # that explained itself could never be satisfied by any translation.
        target_part = target_part.split(";", 1)[0]
        def _clean(piece: str) -> str:
            # A gloss in brackets belongs to neither side of the row. Stripping it
            # from the source only left `i ripetitori a specchio (via degli specchi)`
            # being looked for with its own explanation attached.
            return re.sub(r"\*+", "", re.sub(r"\([^)]*\)", "", piece)).strip()

        # A source side carrying the row's note separator has its braces in the
        # wrong place, and which half is the term cannot be told apart from which
        # half is the note: `**wind / foggia — the boatman's rig**` made `wind` a
        # glossary term and flagged every chapter containing one of the commonest
        # words in English. A row nobody can read is a row nobody checks against.
        if "—" in source_part:
            continue
        # Cleaned before it is split, not after. A gloss naming what the row applies
        # to may contain the separator — `on a chain (log/ledger)` was cut in half
        # and left `ledger)` standing as a term, which the check then hunted for in
        # every chapter and never found, because nobody had written it.
        note = rest.split(" — ", 1)[1] if " — " in rest else ""
        sources = [_clean(piece) for piece in _clean(source_part).split("/")]
        targets = [_clean(piece) for piece in re.split(r"[/,]", _clean(target_part))]
        sources = [value for value in sources if len(value) >= 4]
        targets = [value for value in targets if len(value) >= 4]
        if sources and targets:
            # Longest first, so a row offering both `fen-gate` and `the gate` is
            # judged on the specific alternative when the chapter contains it.
            ordered = sorted(sources, key=len, reverse=True)
            rows.append((ordered, targets, note) if with_notes else (ordered, targets))
    return rows


def _glossary_kept_rows(glossary: str) -> list[tuple[str, str]]:
    """Rows that keep a word rather than render it, as (term, note).

    A row whose source and target are the same word is a decision to leave that word
    in the source language, and it is the one kind of row the compliance check cannot
    test: `misread → misread` is satisfied by any translation that does nothing, so
    the rendering is self-satisfying and the decision is never revisited. landfall
    carried two — `revert`, said by a machine in a language nobody in the book speaks,
    and `misread`, an ordinary English word doing official work — and only the first
    deserved it. A reader met both as foreign words and could not tell them apart.
    """
    kept: list[tuple[str, str]] = []
    for sources, targets, note in _glossary_terms(glossary, with_notes=True):
        lowered = {value.casefold() for value in targets}
        for term in sources:
            if term.casefold() in lowered:
                kept.append((term, note))
                break
    return kept


def _glossary_fixed_terms(glossary: str) -> dict[str, str]:
    """Every term the glossary fixes, either side of the arrow, to its row's note.

    Both sides, because a name a reader cannot place is a settled question whether
    the glossary kept the word (`keelback`) or chose a rendering for it
    (`lantern-ticks → zecche-lanterna`). In both cases the answer is recorded and
    neither the rewriter nor the source-holding repair can supply it.
    """
    fixed: dict[str, str] = {}
    for sources, targets, note in _glossary_terms(glossary, with_notes=True):
        for term in list(sources) + list(targets):
            fixed.setdefault(term, note)
    return fixed


def _settled_term(name: str, glossary: str) -> tuple[str, str] | None:
    """The glossary row that already answers this name, if one does.

    Matched with `_term_pattern`, the same matcher the compliance check uses, and
    not by equality. The reader names a thing as the text names it — `i keelback`,
    `un Silenzioso` — while the glossary holds `keelback` and `i Silenziosi`, so
    equality found neither. The pattern drops the leading article and leaves the
    ending open, which is what carries `i Silenziosi` onto `un Silenzioso`.

    The bound this accepts: a short term matching inside a longer name. Names come
    back as a word or three and `_glossary_terms` already drops anything under four
    characters, so the room for a wrong match is small; a name that is a whole
    clause is not what this role returns.
    """
    for term, note in _glossary_fixed_terms(glossary).items():
        if re.search(_term_pattern(term, drop_leading_article=True), name, _flags(term)):
            return term, note
    return None


def _mark_author_questions(
    findings: list[dict[str, object]], glossary: str
) -> list[dict[str, object]]:
    """Flag the names a reader could not place that the glossary has already settled.

    These are not defects the loop can close. The rewriter cannot say what the
    translation never said, and the repair that holds the source cannot either —
    the English does not explain a `keelback` any more than the Italian does. What
    the pass can do is put the question where the person who owns the book will see
    it, once, instead of asking a model to fix it on every pass and counting the
    failure against the chapter.
    """
    for row in findings:
        if str(row.get("kind")) != "unidentified":
            continue
        name = str(row.get("term") or "").strip()
        settled = _settled_term(name, glossary) if name else None
        if settled:
            row["author_question"] = True
            row["glossary_term"], row["glossary_note"] = settled
    return findings


# Italian and its neighbours inflect, so a rendering is looked for by its content
# words with the ending left open: `gesso di marea` must also match `gessi di marea`.
# What separates an inflected form from a different word: one letter of ending.
INFLECTION_TAIL = r"\w?"
# A rendering longer than this cannot be matched literally: a translator will vary
# a phrase that long and be right to. Landfall carried fourteen such rows and each
# one reported a correct chapter. They are skipped and named rather than enforced.
GLOSSARY_MAX_TARGET_WORDS = 6
# The row's own way of saying its rendering depends on something the matcher cannot
# see — `ledger →? a una catena` applies to chained logs and not to the shore ledger
# under the harbour counter. On the arrow rather than in the note, because the note
# is prose and prose drifts: a marker a person can reword is a marker that breaks.
GLOSSARY_CONDITIONAL_ARROW = "→?"
# A row may name renderings it forbids: `✗ il Muro`, in the note, one per mark. It
# is a marker rather than prose for the same reason the conditional arrow is —
# landfall's row for the tidal bore said **Never «il Muro»** in words, and nothing
# read it, so a second row two thirds down the file fixed the watch formula as
# «Il Muro è libero» and a review would have put back exactly what the first row
# existed to remove. A rule a maintainer can rephrase is a rule that breaks.
GLOSSARY_FORBIDDEN_MARK = "✗"
_GLOSSARY_FORBIDDEN_RE = re.compile(
    GLOSSARY_FORBIDDEN_MARK + r"\s*(?:«([^»]+)»|“([^”]+)”|`([^`]+)`|\"([^\"]+)\"|([^,;.—]+))"
)
_GLOSSARY_UNMATCHABLE_REPORTED: set[str] = set()
_GLOSSARY_FUNCTION_WORDS = {"il", "lo", "la", "i", "gli", "le", "un", "una", "di", "del", "della", "dei", "delle", "da", "a", "e", "the", "of", "l'"}


def _flags(term: str) -> int:
    """Case sensitivity for a glossary term, decided by the term.

    A capitalised term is a name, and English tells `the Wall` from `wall` by the
    capital alone. Folding the case there turns every ordinary wall into a missing
    proper noun. Module level because the forbidden-rendering check needs the same
    rule, and a copy of it would drift.
    """
    capitalised = any(word[:1].isupper() for word in re.findall(r"[\w']+", term)[1:] or re.findall(r"[\w']+", term))
    return re.UNICODE if capitalised else re.IGNORECASE | re.UNICODE


def _term_pattern(term: str, *, drop_leading_article: bool = False) -> str:
    r"""A term as its content words, joined loosely and left open at the end.

    `tide-chalk` must match the hyphen the source writes and the space another
    text writes, and `gesso di marea` must also match `gessi di marea`, so a word
    long enough to inflect gives up its last letter.

    The leading article is dropped rather than required: the row says `il registro
    di riva` and the chapter says `del registro di riva`, and requiring the row's
    own article reported a term as missing while it sat in the sentence. A
    four-letter word inflects too when the term has more than one content word —
    `mano della palude` must recognise `mani della palude` — and stays literal on
    its own, where `man\w*` would match half the dictionary.

    The article is dropped from the rendering being looked for and never from the
    term being looked up. English uses it to tell a proper noun from a common one:
    `the Wall` is the returning tide and `wall` is a wall, and dropping the article
    on that side reported the row against six ordinary walls.

    `drop_leading_article` is set on the locale's side and nowhere else, so it also
    says which language this is, and the four-letter rule follows it. Giving up the
    last letter of a short word is how `mano della palude` recognises `mani della
    palude`; done to English it turned the row `By then` into the pattern `by the`,
    and the check reported it eleven times across a book that writes `by then` in
    three chapters. English inflects by adding, which the open tail already covers.
    """
    words = re.findall(r"[\w']+", term, re.UNICODE)
    content = [word for word in words if word.casefold() not in _GLOSSARY_FUNCTION_WORDS]
    while drop_leading_article and words and words[0].casefold() in _GLOSSARY_FUNCTION_WORDS:
        words = words[1:]
    pieces = []
    for word in words:
        if word.casefold() in _GLOSSARY_FUNCTION_WORDS:
            pieces.append(re.escape(word))
        elif len(word) >= 5 or (drop_leading_article and len(word) >= 4 and len(content) > 1):
            # One letter, not any number of them. Inflection changes an ending;
            # derivation replaces it, and an open tail read `watch-lieutenancy`
            # as the term `watch-lieutenant` and called a correct rendering of
            # the office a missing rendering of the person.
            pieces.append(re.escape(word[:-1]) + INFLECTION_TAIL)
        else:
            pieces.append(re.escape(word) + INFLECTION_TAIL)
    # Anchored at both ends. The tail was bounded and the head was not, so a short
    # term matched inside a longer word: `wake` was found in `awake` and the row was
    # reported against a chapter that never used it. Twelve of landfall's rows have
    # a source term of five characters or fewer and every one of them was free to do
    # this.
    return r"\b" + r"[\s\-\u2010-\u2015]+".join(pieces) + r"\b" if pieces else ""


def _glossary_compliance(source: str, translated: str, glossary: str) -> list[str]:
    """Terms the source uses whose agreed rendering never reaches the translation.

    Advisory, not a gate: the match tolerates inflection and can therefore be
    wrong, and a heuristic inside a blocking check is how a book deadlocks. It is
    exact enough to be worth a repair call and not to be trusted with a refusal.
    """
    findings = []
    for sources, targets in _glossary_terms(glossary):
        matchable = [value for value in targets if len(value.split()) <= GLOSSARY_MAX_TARGET_WORDS]
        if not matchable:
            # Reported, not enforced. A rendering this long is a sentence the
            # translator is meant to read, and requiring it literally reported
            # fourteen of landfall's rows against chapters that were correct.
            row = f"{sources[0]} → {targets[0]}"
            if row not in _GLOSSARY_UNMATCHABLE_REPORTED:
                _GLOSSARY_UNMATCHABLE_REPORTED.add(row)
                print(
                    f"[glossary] {row!r} is longer than {GLOSSARY_MAX_TARGET_WORDS} words and is not checked; "
                    f"shorten it or mark the row {GLOSSARY_CONDITIONAL_ARROW}",
                    file=sys.stderr,
                )
            continue
        targets = matchable
        used = next(
            (value for value in sources if re.search(_term_pattern(value), source, _flags(value))),
            None,
        )
        if not used:
            continue
        if any(
            re.search(_term_pattern(value, drop_leading_article=True), translated, _flags(value))
            for value in targets
        ):
            continue
        findings.append(f"glossary: the source uses {used!r} and the translation never renders it as {targets[0]!r}")
    # The other half of a row: what it says must never be used. Until now the
    # glossary could only report a rendering that was missing, never one that was
    # present and banned — so «il Muro» survived in five chapters of a book whose
    # glossary had forbidden it in bold, and only a person reading the Italian
    # found it. Gated on the source using the row's term, so an ordinary word that
    # happens to match somewhere else in the chapter is not a finding.
    for sources, rendering in _glossary_forbidden(glossary):
        if not any(re.search(_term_pattern(value), source, _flags(value)) for value in sources):
            continue
        if re.search(_term_pattern(rendering, drop_leading_article=True), translated, _flags(rendering)):
            findings.append(
                f"glossary: the row for {sources[0]!r} forbids {rendering!r} and the translation uses it"
            )
    return findings


def _glossary_forbidden(glossary: str) -> list[tuple[list[str], str]]:
    """Rows that name a rendering they forbid, as (the row's source terms, the rendering).

    Read off the note, which is where a maintainer writes the reason, and marked so
    it is found: the row that mattered had its prohibition in bold English prose and
    every check in this engine walked past it.
    """
    forbidden: list[tuple[list[str], str]] = []
    for sources, _targets, note in _glossary_terms(glossary, with_notes=True):
        for match in _GLOSSARY_FORBIDDEN_RE.finditer(note):
            rendering = next((group for group in match.groups() if group), "").strip(" *«»`\"")
            if len(rendering) >= 3:
                forbidden.append((sources, rendering))
    return forbidden


def _glossary_self_contradictions(glossary: str) -> list[str]:
    """Rows of one glossary that disagree with each other. No model, no call.

    landfall carried two: `the Wall → il Cavallone`, whose note forbids «il Muro»
    and records why two readers lost half a chapter to it, and `Wall's clear →
    «Il Muro è libero»`, marked *fissa ad ogni ricorrenza*. Nothing read a glossary
    against itself, so the review meant to take «il Muro» out of five chapters
    would have written it back in through the watch formula.
    """
    rows = _glossary_terms(glossary)
    forbidden = _glossary_forbidden(glossary)
    problems = []
    for sources, rendering in forbidden:
        pattern = _term_pattern(rendering, drop_leading_article=True)
        for other_sources, other_targets in rows:
            if other_sources == sources:
                continue
            for target in other_targets:
                if re.search(pattern, target, _flags(rendering)):
                    problems.append(
                        f"glossary: the row for {sources[0]!r} forbids {rendering!r} and the row for "
                        f"{other_sources[0]!r} renders it {target!r}"
                    )
    return sorted(set(problems))


# A locale writes 5,8 where the source writes 5.8. Comparing the literal strings
# made a correctly localized number look like a changed one, and since the repair
# attempt carries the failure reason, the loop taught the translator to keep the
# source's separator — which is how an Italian edition ends up writing 0.2%.
# Normalizing keeps 131 and 1.31 distinct, and order and count still hold.
_NUMBER_RE = re.compile(r"(?<!\w)\d+(?:[.,]\d+)?")
NUMBER_MISMATCHES_NAMED = 3

# M83: an English source writes «7,714» where a Ukrainian edition writes «7714» or
# «7 714» and a German one «7.714». The old reading turned the source's comma into a
# decimal point and refused every correct rendering. In the source a comma followed
# by exactly one group of three digits is a thousands separator (so «7,71» is still
# a decimal); in the translation a dot, a space, a no-break space or a narrow no-break
# space between groups of three digits is one, and a comma stays a decimal point.
# A gap only joins two groups when the second group is exactly three digits and is
# not followed by another digit, so "7 and 714" stays two numbers.
_SOURCE_GROUPED_NUMBER_RE = re.compile(r"(?<!\w)(?:\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:[.,]\d+)?)")
_TRANSLATION_GROUPED_NUMBER_RE = re.compile(
    r"(?<!\w)(?:\d{1,3}(?:[. \u00a0\u202f]\d{3}(?!\d))+(?:,\d+)?|\d+(?:[.,]\d+)?)"
)


def _grouped_source_numbers(text: str) -> list[str]:
    """The source's numbers with thousands-separator commas dropped and decimal commas dotted."""
    numbers = []
    for match in _SOURCE_GROUPED_NUMBER_RE.finditer(text):
        chunk = re.sub(r",(?=\d{3}(?!\d))", "", match.group(0))
        numbers.append(chunk.replace(",", "."))
    return numbers


def _grouped_translation_numbers(text: str) -> list[str]:
    """The translation's numbers with group separators dropped and decimal commas dotted."""
    numbers = []
    for match in _TRANSLATION_GROUPED_NUMBER_RE.finditer(text):
        chunk = re.sub(r"[. \u00a0\u202f](?=\d{3}(?!\d))", "", match.group(0))
        numbers.append(chunk.replace(",", "."))
    return numbers


def _sentence_around(text: str, start: int, end: int, *, limit: int = 160) -> str:
    """The sentence holding text[start:end], on one line and cut to `limit` characters."""
    left = max(text.rfind(mark, 0, start) for mark in (". ", "! ", "? ", "\n", "\u2026 "))
    left = 0 if left < 0 else left + 1
    rights = [index for index in (text.find(mark, end) for mark in (". ", "! ", "? ", "\n")) if index >= 0]
    right = min(rights) + 1 if rights else len(text)
    sentence = " ".join(text[left:right].split())
    if len(sentence) > limit:
        middle = " ".join(text[start:end].split())
        at = sentence.find(middle)
        begin = max(0, min(at - limit // 2, len(sentence) - limit)) if at >= 0 else 0
        sentence = ("…" if begin else "") + sentence[begin:begin + limit] + ("…" if begin + limit < len(sentence) else "")
    return sentence


def _number_mismatch(source: str, translated: str) -> str | None:
    """The numbers the translation does not carry as the source does, named with their sentences.

    "numbers differ from source" alone was the whole repair reason, and on the Ground
    Truth pilot the translator wrote `7-F` for the source's `Seven-F` on every one of
    three asks, because nothing said which number. The retry is given this string as
    its reason, so it names the number on each side and the sentence it sits in.
    """
    source_hits = list(_NUMBER_RE.finditer(source))
    target_hits = list(_NUMBER_RE.finditer(translated))
    source_numbers = [hit.group(0).replace(",", ".") for hit in source_hits]
    target_numbers = [hit.group(0).replace(",", ".") for hit in target_hits]
    equal = source_numbers == target_numbers
    if not equal:
        equal = _grouped_source_numbers(source) == _grouped_translation_numbers(translated)
    if equal:
        return None
    named: list[str] = []
    matcher = difflib.SequenceMatcher(a=source_numbers, b=target_numbers, autojunk=False)
    for tag, first_source, last_source, first_target, last_target in matcher.get_opcodes():
        if tag == "equal":
            continue
        for offset in range(max(last_source - first_source, last_target - first_target)):
            here_source = source_hits[first_source + offset] if first_source + offset < last_source else None
            here_target = target_hits[first_target + offset] if first_target + offset < last_target else None
            if here_source and here_target:
                named.append(
                    f"the source's {here_source.group(0)} in «{_sentence_around(source, *here_source.span())}» "
                    f"is {here_target.group(0)} in «{_sentence_around(translated, *here_target.span())}»"
                )
            elif here_source:
                named.append(
                    f"the source's {here_source.group(0)} in «{_sentence_around(source, *here_source.span())}» "
                    "is missing from the translation"
                )
            elif here_target:
                named.append(
                    f"the translation adds {here_target.group(0)} in «{_sentence_around(translated, *here_target.span())}», "
                    "which the source does not write as a number"
                )
    more = len(named) - NUMBER_MISMATCHES_NAMED
    listed = "; ".join(named[:NUMBER_MISMATCHES_NAMED]) + (f"; and {more} more" if more > 0 else "")
    return (
        f"numbers differ from source ({len(source_numbers)} in the source, {len(target_numbers)} in the "
        f"translation): {listed}. Numbers must match the source in value and order; write a number the "
        "source spells out in words as words"
    )


# Scripts whose letters never make a translation foreign on their own: Latin and
# Cyrillic trade whole words freely (names, glossary terms kept in the other
# alphabet) and Greek sits beside both in quotations. Anything else — CJK, kana,
# hangul, Arabic, Hebrew, Thai, Devanagari — is foreign unless the source itself
# already uses that script.
BASE_SCRIPTS = {"LATIN", "CYRILLIC", "GREEK"}


def _letter_script(ch: str) -> str:
    """The first word of the character's Unicode name, standing in for its script."""
    try:
        return unicodedata.name(ch).split()[0]
    except ValueError:
        return ""


def _foreign_script_problem(source: str, translated: str) -> str | None:
    """The letters of a foreign script the translation carries, named with their sentence.

    A Ukrainian chapter came back with three CJK ideographs inside one word
    (`к原作者кладав`), passed every gate, and then broke the PDF export's font
    check. The reason quotes the characters and the sentence around them so the
    repair ask can fix the word instead of searching the chapter. Latin-only
    words in a Cyrillic text and the reverse are fine — names and glossary terms
    live there — but a single word mixing both alphabets letter by letter
    (`кaладав` with a Latin a) is a homoglyph glitch and is flagged too, unless
    the source itself writes that word.
    """
    source_scripts = {_letter_script(ch) for ch in source if ch.isalpha()}
    hits: list[str] = []

    def _sentence_span(text: str, index: int) -> tuple[int, int]:
        # The bounds _sentence_around reads, so every foreign letter in one
        # sentence shares a single quoted sentence instead of one per character.
        left = max(text.rfind(mark, 0, index) for mark in (". ", "! ", "? ", "\n", "\u2026 "))
        left = 0 if left < 0 else left + 1
        rights = [at for at in (text.find(mark, index + 1) for mark in (". ", "! ", "? ", "\n")) if at >= 0]
        return left, min(rights) + 1 if rights else len(text)

    grouped: dict[tuple[int, int], list[tuple[int, str]]] = {}
    for index, ch in enumerate(translated):
        if not ch.isalpha():
            continue
        script = _letter_script(ch)
        if not script or script in BASE_SCRIPTS or script in source_scripts:
            continue
        grouped.setdefault(_sentence_span(translated, index), []).append((index, ch))
    for _, found in grouped.items():
        span_start = min(index for index, _ in found)
        span_end = max(index for index, _ in found) + 1
        named = ", ".join(dict.fromkeys(ch for _, ch in found))
        hits.append(f"{named} in «{_sentence_around(translated, span_start, span_end)}»")
    for match in re.finditer(WORD_RE, translated, re.UNICODE):
        word = match.group(0)
        if word in source:
            continue
        # A hyphen or apostrophe compound whose parts each sit in one alphabet
        # (`міні-PC`) is fine; only a single part holding both alphabets
        # (`кaладав` with a Latin a) is a homoglyph glitch.
        for part in "".join(ch if ch.isalpha() else " " for ch in word).split():
            scripts = {_letter_script(ch) for ch in part}
            if "LATIN" in scripts and "CYRILLIC" in scripts:
                hits.append(f"{word} mixes Latin and Cyrillic in «{_sentence_around(translated, *match.span())}»")
                break
    if not hits:
        return None
    more = len(hits) - 3
    listed = "; ".join(hits[:3]) + (f"; and {more} more" if more > 0 else "")
    return (
        f"letters of a script the source does not use: {listed}. Write the chapter in the scripts the "
        "source itself uses; keep a name or glossary term in the other alphabet as a whole word, never "
        "as letters mixed into a translated word"
    )


_PRINT_FONT_CHARSET: set[int] | None = None
_PRINT_FONT_CHARSET_READ = False


def _print_font_codepoints() -> set[int] | None:
    """The code points the regular print font can draw, read once from fc-query.

    `fc-query -f '%{charset}'` prints space-separated hex ranges (`20a0-20bf`) and
    single code points (`38c`). The font is pinned for the PDF export, so a
    character outside this set cannot be drawn there; when the tool or the font
    is missing the whole check is skipped rather than refusing every chapter.
    """
    global _PRINT_FONT_CHARSET, _PRINT_FONT_CHARSET_READ
    if _PRINT_FONT_CHARSET_READ:
        return _PRINT_FONT_CHARSET
    _PRINT_FONT_CHARSET_READ = True
    font = PDF_FONT_PATHS["regular"]
    if not font.is_file():
        return None
    try:
        result = subprocess.run(
            ["fc-query", "-f", "%{charset}", str(font)],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0 or not result.stdout.strip():
        return None
    points: set[int] = set()
    for token in result.stdout.split():
        first, _, last = token.partition("-")
        try:
            start = int(first, 16)
            end = int(last, 16) if last else start
        except ValueError:
            return None
        points.update(range(start, end + 1))
    _PRINT_FONT_CHARSET = points
    return points


def _unprintable_problem(source: str, translated: str) -> str | None:
    """The characters the print font cannot draw, named with their sentence.

    An Italian chapter came back with the Japanese corner brackets `「」` as
    dialogue marks and another with U+2212 MINUS SIGN. Both passed every gate,
    and the PDF export then failed its font check hours later. A character the
    source itself carries is left alone: it was already in the book before the
    translation. The reason names each character with its code point and quotes
    the sentence around it, so the repair ask can replace the mark instead of
    searching the chapter.
    """
    charset = _print_font_codepoints()
    if charset is None:
        return None
    source_chars = set(source)
    hits: list[str] = []

    def _sentence_span(text: str, index: int) -> tuple[int, int]:
        # The bounds _sentence_around reads, so every unprintable character in
        # one sentence shares a single quoted sentence instead of one per char.
        left = max(text.rfind(mark, 0, index) for mark in (". ", "! ", "? ", "\n", "\u2026 "))
        left = 0 if left < 0 else left + 1
        rights = [at for at in (text.find(mark, index + 1) for mark in (". ", "! ", "? ", "\n")) if at >= 0]
        return left, min(rights) + 1 if rights else len(text)

    grouped: dict[tuple[int, int], list[tuple[int, str]]] = {}
    for index, ch in enumerate(translated):
        if ch.isspace() or ch in source_chars or ord(ch) in charset:
            continue
        grouped.setdefault(_sentence_span(translated, index), []).append((index, ch))
    for _, found in grouped.items():
        span_start = min(index for index, _ in found)
        span_end = max(index for index, _ in found) + 1
        named = ", ".join(f"{ch} (U+{ord(ch):04X})" for ch in dict.fromkeys(ch for _, ch in found))
        hits.append(f"{named} in «{_sentence_around(translated, span_start, span_end)}»")
    if not hits:
        return None
    more = len(hits) - 3
    listed = "; ".join(hits[:3]) + (f"; and {more} more" if more > 0 else "")
    return (
        f"characters the print font has no glyph for: {listed}. Write the chapter with characters "
        "the print font can draw; replace a quotation mark or symbol with the one the locale's "
        "printed books use"
    )


def _translation_validation(source: str, value: dict[str, object], checks: dict[str, object] | None = None) -> list[str]:
    translated = value.get("translated_markdown")
    problems = []
    if not isinstance(translated, str) or not translated.strip():
        return ["missing translated_markdown"]
    if not isinstance(value.get("glossary_updates"), list):
        problems.append("missing glossary_updates")
    if not isinstance(value.get("boundary"), str) or not value["boundary"].strip():
        problems.append("missing translated boundary")
    heading = _heading_case_problem(translated, str(value.get("_locale") or ""))
    if heading:
        problems.append(heading)
    problems.extend(_forbidden_form_problems(translated, checks or {}))
    numbers = _number_mismatch(source, translated)
    if numbers:
        problems.append(numbers)
    scripts = _foreign_script_problem(source, translated)
    if scripts:
        problems.append(scripts)
    unprintable = _unprintable_problem(source, translated)
    if unprintable:
        problems.append(unprintable)
    source_headings = len(re.findall(r"(?m)^#{1,6}\s", source))
    translated_headings = len(re.findall(r"(?m)^#{1,6}\s", translated))
    if source_headings != translated_headings or source.count("\n***\n") != translated.count("\n***\n"):
        problems.append("scene or heading structure differs")
    source_words = re.findall(r"\b[\w’'-]+\b", source, re.UNICODE)
    translated_words = re.findall(r"\b[\w’'-]+\b", translated, re.UNICODE)
    ratio = len(translated_words) / max(1, len(source_words))
    if not 0.45 <= ratio <= 2.2:
        problems.append("probable omission or expansion")
    if len(source_words) >= 10:
        sequences = [" ".join(source_words[index:index + 10]).lower() for index in range(len(source_words) - 9)]
        normalized_translation = " ".join(translated_words).lower()
        if any(sequence in normalized_translation for sequence in sequences):
            problems.append("probable source-language leakage")
    return problems


# What a glossary row is for: a name or a coinage whose rendering must not vary
# across the book. Landfall's grew to 216 rows and holds `By then → A quel punto`,
# `gleams → brilla` and a whole sentence recorded because one chapter got its tense
# wrong once. The cost is not disk: the glossary is read into every translator,
# critic, reviser and repair call for the rest of the book, and it is the authority
# the critic cites, so an ordinary word promoted to a fixed rendering turns a
# defensible synonym elsewhere into a finding.
GLOSSARY_MAX_SOURCE_WORDS = 4
# One definition of "a word" for every count in this file.
WORD_RE = r"[\w\u2019'-]+"


def _is_glossary_term(row: dict[str, object]) -> bool:
    """Whether a returned update belongs in the book's glossary or in the chapter's record.

    The translator says which it meant in `kind`, because it knows and no rule here
    can read its mind — the same move as the reader's `natural` and the row's `✗`.
    The lengths are the backstop for an answer that omits the field or gets it wrong,
    and they are properties of the row rather than a list of words: a source side
    longer than a term is a sentence, and a target side longer than the matcher can
    verify is a row that could never be checked anyway.
    """
    kind = str(row.get("kind") or "").strip().casefold()
    if kind in {"note", "chapter", "correction"}:
        return False

    def _shortest(text: str) -> int:
        # Counted the way the matcher reads the row, not on the raw string. A term
        # is long on the page because it carries a gloss and its alternatives —
        # `the Wall (the tidal bore) / tide-wall / bore` is one name written three
        # ways, and counting that raw refused sixty-one of landfall's rows, most of
        # them the book's own coinages. The shortest alternative is the term.
        pieces = [
            re.findall(WORD_RE, re.sub(r"\*+", "", re.sub(r"\([^)]*\)", "", piece)), re.UNICODE)
            for piece in re.split(r"[/;,]", text)
        ]
        counts = [len(piece) for piece in pieces if piece]
        return min(counts) if counts else 0

    source = _shortest(str(row.get("source") or ""))
    target = _shortest(str(row.get("translation") or ""))
    if not source or not target:
        return False
    return source <= GLOSSARY_MAX_SOURCE_WORDS and target <= GLOSSARY_MAX_TARGET_WORDS


def _append_glossary(glossary: str, updates: list[dict[str, object]]) -> str:
    existing = set()
    for line in glossary.splitlines():
        if line.startswith("- **") and "** → " in line:
            existing.add(line.split("**", 2)[1].casefold())
    lines = [glossary.rstrip()]
    for row in updates:
        if not isinstance(row, dict) or not {"source", "translation", "note"} <= row.keys():
            raise BookForgeError("Glossary update is missing source, translation, or note")
        if not _is_glossary_term(row):
            continue
        source = str(row["source"])
        if source.casefold() not in existing:
            lines.append(f"- **{source}** → {row['translation']} — {row['note']}")
            existing.add(source.casefold())
    return "\n".join(lines).rstrip() + "\n"


def _record_chapter_notes(
    locale_root: Path, chapter_id: str, updates: list[dict[str, object]]
) -> list[dict[str, object]]:
    """What the translator learned doing this chapter, kept where it belongs.

    Not discarded — a one-time correction is worth having next to the chapter it
    came from. It just does not become a rule every later chapter pays to read.
    """
    kept = [row for row in updates if isinstance(row, dict) and not _is_glossary_term(row)]
    path = locale_root / "notes" / f"{chapter_id}.json"
    if kept:
        path.parent.mkdir(parents=True, exist_ok=True)
        _write_json(path, {"schema": 1, "chapter": chapter_id, "notes": kept})
        print(
            f"[glossary] {chapter_id}: {len(kept)} update(s) recorded against the chapter rather than "
            "promoted to the book's glossary",
            file=sys.stderr,
        )
    return kept


def _ensure_locale_artifacts(root: Path, book_id: str, locale: str) -> None:
    registry = _artifact_registry(root)
    locale_root = root / "books" / book_id / "translations" / locale
    specs = [
        (f"LOCALE-STYLE-{book_id}-{locale}", "locale-style", locale_root / "style.md"),
        (f"LOCALE-GLOSSARY-{book_id}-{locale}", "locale-glossary", locale_root / "glossary.md"),
        (f"LOCALE-METADATA-{book_id}-{locale}", "locale-metadata", locale_root / "metadata.yaml"),
    ]
    for artifact_id, kind, path in specs:
        if artifact_id not in registry["artifacts"]:
            register_artifact(root, artifact_id, kind, path=path, authored=True)
            registry = _artifact_registry(root)



def _translation_review_enabled(config: dict[str, object]) -> bool:
    section = config.get("translation")
    if isinstance(section, dict) and "review" in section:
        return bool(section["review"])
    return True



# What a failure needs. An unusable answer is a question that was heard and
# answered badly, so it is asked again at once, carrying what was wrong with the
# last answer. Silence is a window, and tonight the windows were minutes long:
# two writer calls quiet for 900s each while the identical envelope answered in
# 340, and a critic that produced no text twice in a row and read the same
# chapter fine on the next command. Asking again inside the window spends a call
# to be told the same nothing and burns the retry before the window closes.
SILENCE_RETRY_DELAYS = {1: 60.0, 2: 180.0}
# Three asks: a dead provider costs four minutes of waiting, not a night.
CRITIC_ATTEMPTS = 3
# How many findings one critic call may return. Not a preference — measured.
# Twelve calls on the chapter this role failed most, four repetitions of three
# arms, every call at `medium` on the same model: the question as it was asked
# answered 0 of 4 and stopped at exactly 32000 reasoning tokens every time; the
# same question with this bound lowered to four answered 4 of 4; half the chapter
# at twelve answered 3 of 4 and the failure was at 31999, on half the text. So it
# is the size of the answer demanded that decides whether the model reaches the
# ceiling, and not the size of the text it is given — which is why the chapter is
# still read whole. Raising this buys more findings per call and, past some point
# this measurement does not locate, buys none at all.
CRITIC_MAX_FINDINGS = 4

# A sentence the translation explained, proposed by measurement rather than found
# by reading. The critic knows the rule — its prompt states it twice — and lost to
# its own ceiling: on landfall CH-0003 the pass returned exactly four findings,
# every one a real meaning error, and the closing line came back with the cage's
# occupants named where the English leaves them unnamed. An addition that is true
# ranks below four assertions that are wrong, and correctly so, which is why this
# arrives as a machine finding instead of competing for a slot.
#
# What to count was measured on that line, `Behind her, down the dark, the cage
# ticked on, drinking.`, against the rendering that carries the addition and the
# one that does not:
#
#   statistic                     with it   without it   candidates/chapter
#   every word                     1.40x       1.40x     indistinguishable
#   words of four letters or more  1.50x       1.17x     2 to 4
#   an Italian function-word list  1.50x       1.33x     0 to 3
#   the chapter's 25 commonest     2.03x       1.87x     no separation
#
# Raw word counts cannot see it: the addition costs three words and the clean
# rendering spends three on function words. Length is the proxy for a content
# word that no locale has to configure — a function word is short in the
# languages this engine has been run on — and it separated the pair widest.
EXPANSION_MIN_WORD_LETTERS = 4
# Below this a ratio is noise: a six-word sentence rendered in nine is a rhythm,
# not an explanation.
EXPANSION_MIN_CONTENT_WORDS = 6
# Above the chapter's own median, because how much longer the target runs is a
# property of this language pair and this book rather than a constant.
EXPANSION_RATIO_MULTIPLE = 1.45
# Their own bound, which is the point of the entry: three candidates the critic
# rules in a clause each, and the four findings stay for defects of meaning.
EXPANSION_MAX_CANDIDATES = 3
# A median off ten pairs is not a baseline. A chapter this short proposes nothing.
EXPANSION_MIN_PAIRS = 20


def _is_silence(exc: BaseException) -> bool:
    """Whether the provider gave nothing, as opposed to something unusable."""
    if isinstance(exc, ReasoningCeilingSpent):
        # It answered and it billed. Waiting out a window that never opened would
        # add four minutes to a failure that is the same every time.
        return False
    if isinstance(exc, (ProviderProducedNothing, ProviderOutcomeUnknown)):
        return True
    text = str(exc)
    return "produced no result" in text or "no observable text" in text


def _refuse_empty_answer(role: str, subject: str, result: dict[str, object]) -> None:
    """Raise when a paid-for call came back with nothing written in it.

    Told apart from a malformed answer by the counters the provider returns: text
    that is empty while reasoning tokens were spent is a model that thought until
    it had no room left to speak, and asking it again spends the same amount to be
    told the same nothing.
    """
    if str(result.get("text") or "").strip():
        return
    tokens = result.get("tokens") if isinstance(result.get("tokens"), dict) else {}
    reasoning = int(tokens.get("reasoning") or 0)
    output = int(tokens.get("output") or 0)
    if not reasoning:
        return
    raise ReasoningCeilingSpent(
        f"{role} answered {subject} with {output} output token(s) after spending {reasoning} on reasoning: "
        "the ceiling went on thinking and left no room to write"
    )


def _wait_before_retry(role: str, subject: str, failed_attempt: int, exc: BaseException, runner=None) -> float:
    """Sleep before asking again, but only when the last answer was silence.

    Returns what it waited, so a caller can report it. The claim of the failed
    attempt is settled before this is called, never across it, so a run killed
    during the wait leaves nothing half-held.

    Only a real provider is waited for. A substituted runner has no window to
    wait out — it answered the way it was told to — and making the engine sleep
    for one turned a two-minute suite into a timeout.
    """
    if runner is not None and runner is not run_opencode_role:
        return 0.0
    if not _is_silence(exc):
        return 0.0
    delay = SILENCE_RETRY_DELAYS.get(failed_attempt, 0.0)
    if delay <= 0:
        return 0.0
    print(
        f"[{role}] {subject}: the provider answered nothing; waiting {int(delay)}s before asking again",
        file=sys.stderr,
    )
    time.sleep(delay)
    return delay


def _cited_findings(findings: object) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    """Split what the critic returned into what can be acted on and what cannot.

    A finding that quotes no source and no translation names nothing the repair
    could substitute, so it is set aside and recorded rather than argued with —
    the same treatment the canon auditor gives evidence that resolves to nothing.
    """
    kept, aside = [], []
    for row in findings if isinstance(findings, list) else []:
        if not isinstance(row, dict):
            continue
        quoted = str(row.get("translated") or "").strip()
        rule = str(row.get("rule") or "").strip()
        (kept if quoted and rule else aside).append(row)
    return kept, aside




# How many times a chapter may be read back before the route stops on its own.
REVIEW_PASS_CAP = 4
ACTIONABLE_SEVERITIES = frozenset({"blocking", "warning"})


def _finding_fingerprint(finding: dict[str, object]) -> str:
    """What makes two findings the same finding across two passes.

    The kind and the span it quotes, with spacing and case flattened: a critic
    that reports the same defect twice will not word its `issue` identically, and
    the quoted span is the part it cannot paraphrase without pointing elsewhere.
    """
    quoted = re.sub(r"\s+", " ", str(finding.get("translated") or finding.get("issue") or "")).strip().casefold()
    return f"{finding.get('kind') or '?'}:{_sha256_bytes(quoted.encode())[:16]}"


def _actionable(findings: list[dict[str, object]]) -> list[dict[str, object]]:
    return [row for row in findings if str(row.get("severity")) in ACTIONABLE_SEVERITIES]


def _pass_state_path(root: Path, book_id: str, locale: str, chapter_id: str) -> Path:
    """Where a pass leaves what the next pass needs to compare against.

    Beside the review rather than inside it: the review is a promoted artifact
    with a hash on its receipt, and the outcome of the repair is only known after
    that receipt is written.
    """
    return root / "books" / book_id / "translations" / locale / "reviews" / f"{chapter_id}.state.json"


def _previous_pass(root: Path, book_id: str, locale: str, chapter_id: str) -> dict[str, object]:
    try:
        return _read_json(_pass_state_path(root, book_id, locale, chapter_id))
    except (OSError, ValueError):
        return {}


def _record_pass_state(
    root: Path, book_id: str, locale: str, chapter_id: str, convergence: dict[str, object], repaired: bool, text: str
) -> None:
    """What this pass leaves for the next one, and what it must not take away.

    A pass whose critic never answered knows nothing about the chapter, so it
    writes down that it did not read it and leaves the previous reading's
    fingerprints and count where they are. Overwriting them with the empty set a
    failed pass produces would tell the next pass that a chapter it has never
    seen read has nothing in it — which is how `unread` came to be recorded as
    `clean` in the first place.
    """
    record = {
        "schema": 1,
        "chapter": chapter_id,
        "state": convergence["state"],
        "reason": convergence["reason"],
        "actionable": convergence["actionable"],
        "fingerprints": convergence["fingerprints"],
        "repaired": bool(repaired),
        "text_sha256": _sha256_bytes(text.encode()),
        "verdict_inconsistent": convergence["verdict_inconsistent"],
        "not_landed": convergence["not_landed"],
    }
    if not convergence.get("read", True):
        previous = _previous_pass(root, book_id, locale, chapter_id)
        record["asks"] = int(convergence.get("asks", 0))
        # Which failure it was, in the file that survives the run: the review
        # artifact is only written by a pass that succeeded, so a pass that failed
        # outright has nowhere else to say what happened to it.
        record["unread_because"] = str(convergence.get("unread_because") or "")
        record["actionable"] = previous.get("actionable", convergence["actionable"])
        record["fingerprints"] = previous.get("fingerprints", convergence["fingerprints"])
        # Whose reading those fingerprints came from, so the carry-over is legible
        # on disk rather than looking like this pass produced them.
        record["carried_from"] = str(previous.get("state") or "no earlier pass")
    _write_json(_pass_state_path(root, book_id, locale, chapter_id), record)


def _convergence(
    previous: dict[str, object],
    findings: list[dict[str, object]],
    verdict: str,
    repaired_before: bool,
    *,
    asks: int = 0,
) -> dict[str, object]:
    """What this pass learned by being compared with the one before it.

    A route that always finds something needs a way to tell a chapter that is
    finished from one that still has defects, or the decision of when to stop
    reading falls to whoever is watching — by feel, which is the judgement this
    engine exists to remove. CH-0001 was read four times and returned 17 findings,
    then 6, then 12, and nobody could say whether that was three improvements or
    three inventions.
    """
    # Questions for the author are held out of the set that decides. No pass can
    # close them — the glossary settled the rendering and the text still does not say
    # what the thing is — so counting them means a chapter carrying three of them can
    # never read as finished however well the models work. landfall CH-0003 carried
    # `keelback` twice and `zecche-lanterna` once, both fixed terms.
    deciding = [row for row in _actionable(findings) if not row.get("author_question")]
    questions = [row for row in _actionable(findings) if row.get("author_question")]
    fingerprints = {_finding_fingerprint(row) for row in deciding}
    before = {str(value) for value in previous.get("fingerprints", [])}
    before_count = int(previous.get("actionable", -1))
    count = len(fingerprints)
    repeated = sorted(fingerprints & before)
    # A reading that did not happen and a reading that found nothing both arrive
    # here with an empty finding set, and they are opposite outcomes: one says the
    # chapter is finished, the other says the pass failed. Two consecutive reviews
    # of landfall's CH-0001 failed all three asks apiece and were recorded as
    # `clean`, reason `nothing left to act on` — on a chapter nobody had read.
    read = str(verdict).casefold() != "unread"
    state = "more-to-do"
    reason = f"{count} finding(s) to act on"
    if not read:
        state = "unread"
        reason = (
            f"the critic was not read in {asks} ask(s)" if asks else "the critic has not been asked yet"
        )
    elif not count:
        state, reason = "clean", "nothing left to act on"
        if questions:
            reason = (
                f"nothing left to act on; {len(questions)} name(s) await the author: "
                + ", ".join(sorted({str(row.get("term") or row.get("translated")) for row in questions}))
            )
    elif repeated:
        # Which findings came back, not how many there are. The totals are not
        # comparable across passes: a pass that rewrites more of the chapter hands
        # the reader more new prose and it finds more in it, so counting made a
        # better pass look like a worse one. landfall CH-0003 fixed all seven
        # findings of the pass before, repeated none, produced eleven new ones on
        # the 34 paragraphs it had rewritten, and was recorded as no-progress.
        state = "no-progress"
        reason = (
            f"{len(repeated)} of {count} finding(s) came back after the repair said it applied them"
            if repaired_before
            else f"{len(repeated)} of {count} finding(s) are the same as the pass before"
        )
    # A repair that said it applied a finding, and the same finding coming back,
    # is worse than a repair that refused: the refusal was at least recorded.
    not_landed = sorted(repeated) if repaired_before else []
    inconsistent = bool(
        str(verdict).casefold() == "faithful"
        and any(str(row.get("severity")) == "blocking" or str(row.get("kind")) == "meaning" for row in findings)
    )
    return {
        "state": state,
        "reason": reason,
        "read": read,
        "asks": asks,
        "actionable": count,
        "repeated": len(repeated),
        "new": len(fingerprints - before),
        "gone": len(before - fingerprints),
        "not_landed": not_landed if read else [],
        "verdict_inconsistent": inconsistent,
        "fingerprints": sorted(fingerprints),
        # Held out of every count above. Recorded so the pass reports them once,
        # to the person who can answer them.
        "questions": [
            {"term": str(row.get("term") or ""), "issue": str(row.get("issue") or "")}
            for row in questions
        ],
    }


def _ask_locale_reader(  # noqa: PLR0913 - the reader takes what it is denied as well as what it is given
    root: Path, book_id: str, locale: str, chapter_id: str, translated: str, style: str, runner,
    unread_reason: list[str] | None = None, task_id: str | None = None,
) -> list[dict[str, object]]:
    """The chapter read by someone who cannot see where it came from.

    Advisory and never a stop: a reader that fails leaves the critic's findings
    standing, because a chapter with no second opinion is worse read, not unread.
    `unread_reason` collects why it could not read, so the review can record the
    difference between a reader that found nothing and a reader nobody asked.
    """
    if unread_reason is None:
        unread_reason = []
    slices = _paragraph_slices(translated)
    found: list[dict[str, object]] = []
    for index, (first, last, passage) in enumerate(slices):
        found.extend(
            _read_one_slice(
                root, book_id, locale, chapter_id, translated, style, runner, unread_reason,
                passage=passage, first=first, last=last, of=len(slices),
                whole=translated if index == 0 else "", task_id=task_id,
            )
        )
    # Renumbered across the chapter: each call counts its own from one, and two
    # slices both reporting `R-01` collide in the review file and in the fingerprints
    # the convergence check compares between passes.
    for number, row in enumerate(found, start=1):
        row["id"] = f"R-{number:02d}"
    return found


def _read_one_slice(  # noqa: PLR0913 - one call over one run of paragraphs
    root: Path, book_id: str, locale: str, chapter_id: str, translated: str, style: str, runner,
    unread_reason: list[str],
    *, passage: str, first: int, last: int, of: int, whole: str, task_id: str | None = None,
) -> list[dict[str, object]]:
    task_id = task_id or f"LOCREAD-{book_id}-{chapter_id}-{locale}"
    plan = _load_plan(root)
    if not any(task["id"] == task_id for task in plan["tasks"]):
        add_task(root, task_id, "locale-reader", priority=80, outputs=[])
    else:
        _reopen_task(root, task_id)
    claim = None
    try:
        envelope = build_envelope(
            root,
            role="locale-reader",
            task_capsule=_locale_reader_capsule(
                chapter_id, translated, style,
                passage=passage, first=first, last=last, of=of, whole=whole,
            ),
            imports=[],
            state={},
            tools=[],
            max_output_tokens=ROLE_BUDGETS["locale-reader"][1],
        )
        claim = claim_task(root, task_id, request_hash=str(envelope["hash"]))
        attempt_dir = Path(claim["capsule"]).parent
        # One re-ask, one rung lower, on an answer that spent its ceiling and wrote
        # nothing: three of four reads of Ground Truth CH-0001 ended that way (M59).
        result = _ask_past_empty(runner, "locale-reader", envelope, attempt_dir,
                                 *_role_ladder(root, "locale-reader"), asks=2, only_lower=True)
        mark_provider_accepted(root, claim["attempt"], str(result.get("session_id") or ""))
        value = _parse_contract_json(str(result["text"]))
        findings = _locale_reader_findings(value, names_asked=bool(whole))
        if not value.get("followed", True) and whole:
            # A reader who cannot say what the chapter is about has found the largest
            # defect in it, and it lives in no single sentence.
            print(
                f"[locale-reader] {chapter_id}: could not follow the chapter — {str(value.get('summary') or '')[:120]}",
                file=sys.stderr,
            )
        if findings:
            print(
                f"[locale-reader] {chapter_id}: {len(findings)} stumble(s) a reader without the source hit",
                file=sys.stderr,
            )
        _release_claim(root, claim["attempt"], note="advisory pass complete", result=result, envelope=envelope)
        return findings
    except Exception as unread:
        # Broad on purpose. This pass advises and nothing downstream needs it, so it
        # must not be able to stop a translation by any route — not a refused answer,
        # not a provider that has never heard of the role. Everything else in this
        # engine that fails advisory-only is settled with `block=False` and the run
        # goes on; this one cannot even raise.
        if claim is not None:
            try:
                _set_attempt_failure(root, claim["attempt"], block=False, reason=str(unread)[:200])
            except BookForgeError:
                pass
        print(f"[locale-reader] {chapter_id} was not read: {str(unread)[:160]}", file=sys.stderr)
        # "Nobody was asked" and "the reader found nothing" are opposite answers, and
        # an empty list says the second. The reason travels so the review record can
        # say which one it was.
        unread_reason.append(str(unread)[:200])
        return []


def _locale_reviser_capsule(  # noqa: PLR0913 - a slice needs to know which one it is
    chapter_id: str, translated: str, style: str, glossary: str, findings: list[dict[str, object]],
    *, first: int = 0, last: int = 0, of: int = 0,
) -> dict[str, object]:
    """What the reviser writes with, and what it is denied.

    No `source_markdown`, and the chapter is handed over as `chapter_markdown` — a
    text in a language, not the output of a translation. The denial is the same one
    the reader gets and it is measured rather than tasteful: post-edited text is
    simpler, more normalised and carries more source-language interference than
    text written from scratch (Toral, *Post-editese: an Exacerbated Translationese*,
    five language directions), and the literary follow-up finds post-edited features
    sitting closer to the machine output than to human translation. A calque parses
    when the original is on the page, which is why the repair that had the source
    kept producing them.

    The glossary is *not* denied, and that is the difference from the reader. The
    reader is refused it so an unreadable term is reported rather than excused as
    agreed; the reviser writes, and a rewrite that renames the book's fixed terms
    trades one defect for a worse one. It arrives framed as a list of names.
    """
    capsule: dict[str, object] = {
        "chapter": chapter_id,
        "chapter_markdown": translated,
        "locale_style": style,
        "glossary": glossary,
        "findings": [
            {
                "sentence": str(row.get("translated") or ""),
                "why": str(row.get("issue") or ""),
            }
            for row in findings
            if str(row.get("translated") or "").strip()
        ],
    }
    if of > 1:
        capsule["passage"] = f"paragraphs {first} to {last} of {of}"
    return capsule


def _bilingual_repair_findings(findings: list[dict[str, object]]) -> list[dict[str, object]]:
    """What the repair-with-the-source is allowed to be asked to fix.

    A finding the monolingual reader raised as `warning` says the sentence is not
    how the language builds this. Handing it to the call that has the source open is
    what produced the defect in the first place, so it goes to the reviser and stops
    here. Its `blocking` findings do travel: a sentence whose sense a reader could
    not recover is a meaning failure, and the source is the only thing that settles
    what it was supposed to say.
    """
    return [
        row
        for row in findings
        if str(row.get("severity")) in {"blocking", "warning"}
        # A name the glossary already settled. The English does not explain a
        # `keelback` either, so this path cannot answer it and asking spends a call
        # to be told again on the next pass. It goes to the author instead.
        and not row.get("author_question")
        and (
            row.get("origin") != "reader"
            or str(row.get("severity")) == "blocking"
            # A name whose nature the translation never gives. The rewriter cannot
            # fix it — the answer is not in the Italian — and the source is where it
            # is, which makes this the one reader finding that belongs on this path.
            or str(row.get("kind")) == "unidentified"
        )
    ]


def _rewrites_that_did_not_land(named: list[dict[str, object]], text: str) -> list[str]:
    """The sentences a reader named that the rewrite aimed at them left standing.

    The repair has had this since convergence learned to tell a repeated finding
    from a new one: a finding that comes back after the call said it applied it is
    recorded as not landed, because a call that claims and does nothing is worse
    than one that refuses — the refusal is at least on the record. The rewriter had
    no equivalent. Its second pass is handed the reader's own sentences as evidence
    that the first pass failed, and whether those sentences changed was never
    checked, so a writer that returned the passage untouched was counted as having
    revised it and the pass reported whatever the next read happened to find.

    Checked against the text, which is stronger than what the critic can do: the
    reader quoted the sentence out of this chapter, so after a rewrite it is either
    still there word for word or it is not, and no second opinion is needed to say
    which. Whitespace is flattened first because a rewrite may re-wrap a paragraph
    it did not otherwise touch.
    """
    flat = re.sub(r"\s+", " ", text)
    standing = []
    for row in named:
        quoted = re.sub(r"\s+", " ", str(row.get("translated") or "")).strip()
        if quoted and quoted in flat:
            standing.append(quoted)
    return standing


def _read_revise_and_review(  # noqa: PLR0913 - three stages over one chapter
    root: Path,
    book_id: str,
    locale: str,
    chapter_id: str,
    contract: dict[str, object],
    source: str,
    value: dict[str, object],
    *,
    runner,
) -> tuple[dict[str, object], dict[str, object]]:
    """Write it in its own language, then read it, then check it against the source.

    The order is the correction. The reader used to run first and feed the rewriter,
    which made a bounded sample of a pervasive defect into the work list: on landfall's
    CH-0001 it named fifteen sentences, the rewriter did five, and the book's opening
    sentence was in neither set. Now the rewrite is unconditional and the reader is the
    acceptance test — a much easier question than finding everything, and one it
    answers well. A passage it still calls unnatural is written again, once, with what
    it said as evidence that the pass failed rather than as a list to work.

    Bilingual last, because the critic's competence is meaning and it reads a calque as
    legible whenever the source explains it.
    """
    locale_root = root / "books" / book_id / "translations" / locale
    style = (locale_root / "style.md").read_text(encoding="utf-8")
    glossary = (locale_root / "glossary.md").read_text(encoding="utf-8")
    carried = value
    rewritten = _rewrite_in_locale(root, book_id, locale, chapter_id, contract, source, carried, runner=runner)
    if rewritten is not None:
        carried = rewritten
    unread: list[str] = []
    language = _mark_author_questions(_ask_locale_reader(
        root, book_id, locale, chapter_id, str(carried["translated_markdown"]), style, runner, unread
    ), glossary)
    failing = [
        row for row in language
        if str(row.get("severity")) in {"blocking", "warning"} and str(row.get("kind")) != "unidentified"
    ]
    not_landed: list[str] = []
    if failing:
        print(
            f"[locale-reader] {chapter_id}: {len(failing)} passage-level defect(s) survived the rewrite; "
            "writing those passages again",
            file=sys.stderr,
        )
        again = _rewrite_in_locale(
            root, book_id, locale, chapter_id, contract, source, carried, runner=runner, evidence=failing
        )
        if again is not None:
            carried = again
            # Only when the rewrite came back and was kept, which is the same
            # condition the repair's not-landed is counted under: a pass that
            # refused is already reported as a refusal, and counting it twice
            # would say the writer claimed something it never claimed.
            not_landed = _rewrites_that_did_not_land(failing, str(carried["translated_markdown"]))
            if not_landed:
                print(
                    f"[locale-reviser] {chapter_id}: {len(not_landed)} of {len(failing)} sentence(s) the "
                    f"reader named came back unchanged — {not_landed[0][:100]}",
                    file=sys.stderr,
                )
            unread = []
            language = _mark_author_questions(_ask_locale_reader(
                root, book_id, locale, chapter_id, str(carried["translated_markdown"]), style, runner, unread
            ), glossary)
    asked = [row for row in language if row.get("author_question")]
    if asked:
        print(
            f"[locale-reader] {chapter_id}: {len(asked)} name(s) the glossary settled that a reader still "
            "could not place, left for the author: "
            + ", ".join(sorted({str(row.get('term')) for row in asked})),
            file=sys.stderr,
        )
    review = _review_translation(
        root, book_id, locale, chapter_id, contract, source, str(carried["translated_markdown"]),
        runner=runner, language_findings=language, reader_unread=unread[0] if unread else "",
        rewrites_not_landed=not_landed,
    )
    return carried, review


def _revision_moved_meaning(
    root: Path, book_id: str, locale: str, chapter_id: str, source: str, changed: list[dict[str, object]], *, runner
) -> list[dict[str, object]]:
    """The bilingual half of the gate: what the monolingual rewrite is not allowed to do.

    Runs on the critic's pin and its own prompt, so it costs the role's model and
    not its instruction — the question here is narrower than a review and a critic
    asked its usual question would answer with its usual findings. The capsule
    carries the source and the rewritten pairs only, so it stays small whatever the
    chapter costs.

    Fails closed by returning the pairs that moved. A check that cannot be reached
    is not silence: `unreadable` comes back as a refusal, because the alternative is
    shipping an unverified rewrite, and the whole reason the rewrite is done blind is
    that nobody downstream can see what it did.
    """
    pairs = [
        {"before": str(row.get("before") or ""), "after": str(row.get("after") or "")}
        for row in changed
        if isinstance(row, dict) and str(row.get("before") or "").strip() and str(row.get("after") or "").strip()
    ]
    if not pairs:
        return []
    task_id = f"LOCREVCHK-{book_id}-{chapter_id}-{locale}"
    plan = _load_plan(root)
    if not any(task["id"] == task_id for task in plan["tasks"]):
        add_task(root, task_id, "translation-critic", priority=83, outputs=[])
    else:
        _reopen_task(root, task_id)
    claim = None
    try:
        envelope = build_envelope(
            root,
            role="translation-critic",
            task_capsule={"chapter": chapter_id, "source_markdown": source, "changed": pairs},
            imports=[],
            state={},
            tools=[],
            max_output_tokens=REVISION_CHECK_MAX_OUTPUT,
            prompt_role="revision-check",
        )
        # Asked again when the provider does not answer, before the closed door
        # below. Failing closed is right for an answer this check cannot trust, and
        # an answer that never arrived is not one: it costs every rewrite in the
        # passage, and a momentary refusal is not worth a passage.
        result = None
        for provider_ask in range(1, TRANSLATOR_PROVIDER_ASKS + 1):
            try:
                claim = claim_task(root, task_id, request_hash=str(envelope["hash"]))
                result = runner("translation-critic", envelope, Path(claim["capsule"]).parent)
                break
            except ProviderLimitReached:
                raise
            except BookForgeError as unanswered:
                if claim is not None:
                    try:
                        _set_attempt_failure(
                            root, claim["attempt"], block=False, reason=str(unanswered)[:200]
                        )
                    except BookForgeError:
                        pass
                    claim = None
                if provider_ask == TRANSLATOR_PROVIDER_ASKS:
                    raise
                _wait_before_retry("revision-check", chapter_id, provider_ask, unanswered, runner)
        mark_provider_accepted(root, claim["attempt"], str(result.get("session_id") or ""))
        _refuse_empty_answer("translation-critic", chapter_id, result)
        answer = _parse_contract_json(str(result["text"]))
        rows = answer.get("moved") if isinstance(answer.get("moved"), list) else []
        # The pairs, not a verdict on the passage. Reverting the whole rewrite for one
        # moved fact is what discarded `Torv si trattenne un respiro ancora` → `Torv
        # trattenne un altro respiro` on landfall's CH-0001: Italian against
        # not-Italian, thrown out because three other sentences in the chapter moved.
        moved = [
            {
                "before": str(row.get("before") or ""),
                "after": str(row.get("after") or ""),
                "what_moved": str(row.get("what_moved") or "").strip()[:160],
            }
            for row in rows
            if isinstance(row, dict) and str(row.get("after") or "").strip()
        ]
        _release_claim(root, claim["attempt"], note="revision checked", result=result, envelope=envelope)
        return moved
    except Exception as unread:
        if claim is not None:
            try:
                _set_attempt_failure(root, claim["attempt"], block=False, reason=str(unread)[:200])
            except BookForgeError:
                pass
        # Fails closed, and says so as a pair nothing can match, so every rewrite in
        # the passage is reverted when the check itself could not be reached.
        return [{"before": "", "after": "", "what_moved": f"unchecked: {str(unread)[:120]}"}]


def _revise_one_slice(  # noqa: PLR0913 - one rewrite over one run of paragraphs
    root: Path, book_id: str, locale: str, chapter_id: str, contract: dict[str, object],
    passage: str, style: str, glossary: str, findings: list[dict[str, object]],
    *, first: int, last: int, of: int, runner, model: str = "",
) -> tuple[str, list[dict[str, object]], bool]:
    """One passage rewritten, or handed back exactly as it came.

    `model` names a catalogue pin to write with instead of the project's
    `locale-reviser` role; the chain uses it to put a second writer over the first.

    A slice that comes back with a different number of paragraphs is dropped and the
    original kept: the chapter is rebuilt by joining these pieces, so a slice that
    quietly merges two paragraphs or loses one moves the whole book's structure, and
    the whole-chapter gate downstream would report it as a defect of the writing.

    The third element says whether the passage was actually rewritten. A slice kept
    because the answer was unusable is indistinguishable in the text from one the
    writer had nothing to change, and the caller has to report the difference.

    Asked twice before giving up. Landfall CH-0003 lost paragraphs 25-36 to a single
    truncated JSON answer — the failure a second ask exists for, and the one the
    engine already gives a length truncation in `_run_with_length_retry` and a
    bake-off candidate in `_bakeoff_translation`.
    """
    role = _reviser_candidate_name(model) if model else "locale-reviser"
    task_id = f"LOCREV-{book_id}-{chapter_id}-{locale}"
    plan = _load_plan(root)
    if not any(task["id"] == task_id for task in plan["tasks"]):
        add_task(root, task_id, role, priority=83,
                 chapter_order=int(contract.get("order", 0)))
    else:
        _reopen_task(root, task_id)
    pinned, ladder = _role_ladder(root, role)
    effort = pinned
    for ask in range(1, LOCALE_SLICE_ASKS + 1):
        claim = None
        try:
            envelope = build_envelope(
                root,
                role=role,
                prompt_role="locale-reviser",
                task_capsule=_locale_reviser_capsule(
                    chapter_id, passage, style, glossary, findings, first=first, last=last, of=of,
                ),
                imports=[],
                state={},
                tools=[],
                max_output_tokens=ROLE_BUDGETS["locale-reviser"][1],
            )
            claim = claim_task(root, task_id, request_hash=str(envelope["hash"]))
            result = _call_at(runner, role, envelope, Path(claim["capsule"]).parent, effort, pinned)
            mark_provider_accepted(root, claim["attempt"], str(result.get("session_id") or ""))
            _refuse_empty_answer("locale-reviser", chapter_id, result)
            answer = _parse_contract_json(str(result["text"]))
            revised = answer.get("revised_markdown")
            if not isinstance(revised, str) or not revised.strip():
                raise BookForgeError("the reviser returned no passage")
            if len(revised.split("\n\n")) != len(passage.split("\n\n")):
                raise BookForgeError(
                    f"paragraphs {first}-{last} came back as {len(revised.split(chr(10) + chr(10)))} "
                    f"of {len(passage.split(chr(10) + chr(10)))}"
                )
            rewrites = answer.get("changed") if isinstance(answer.get("changed"), list) else []
            _release_claim(root, claim["attempt"], note="passage revised", result=result, envelope=envelope)
            return revised, [row for row in rewrites if isinstance(row, dict)], True
        except ProviderLimitReached:
            # Not this slice's failure and not survivable by asking again: every
            # remaining slice would be kept unrevised and counted as such, which
            # reads as a chapter the writer had little to change.
            raise
        except Exception as unrevised:
            if claim is not None:
                try:
                    _set_attempt_failure(root, claim["attempt"], block=False, reason=str(unrevised)[:200])
                except BookForgeError:
                    pass
            if ask < LOCALE_SLICE_ASKS:
                if isinstance(unrevised, ReasoningCeilingSpent):
                    effort = _lower_effort(runner, effort, ladder) or effort
                print(
                    f"[locale-reviser] {chapter_id} paragraphs {first}-{last} unusable on ask "
                    f"{ask}/{LOCALE_SLICE_ASKS}, asking again"
                    + (f" at {effort}" if effort != pinned else "") + f": {str(unrevised)[:120]}",
                    file=sys.stderr,
                )
                continue
            print(
                f"[locale-reviser] {chapter_id} paragraphs {first}-{last} kept as they were after "
                f"{LOCALE_SLICE_ASKS} ask(s): {str(unrevised)[:120]}",
                file=sys.stderr,
            )
    return passage, [], False


def _rewrite_in_locale(  # noqa: PLR0913 - a stage takes the chapter, its rules and what failed before
    root: Path,
    book_id: str,
    locale: str,
    chapter_id: str,
    contract: dict[str, object],
    source: str,
    value: dict[str, object],
    *,
    runner,
    evidence: list[dict[str, object]] | None = None,
) -> dict[str, object] | None:
    """Every passage of the chapter written again in its own language, gated on the facts.

    **Unconditional, and that is the whole design.** It used to rewrite the sentences a
    reader had named, which made it an editor: on landfall's CH-0001 the reader named
    fifteen and it rewrote five, and the book's first sentence — «Binta si morse il
    gesso di marea in pezzettini», a reflexive Italian uses for parts of the body and a
    resultative Italian does not build — was never named, so the role built for exactly
    that defect never saw it. Translationese is pervasive and smooth; a bounded reader
    returns a sample of it and a sample is not a work list. Handed a passage and no
    list, this role is a writer rather than an editor.

    `evidence` is a second pass: passages the reader still called unnatural, with what
    it said. It travels as proof the pass failed, not as the work — every sentence in
    those passages is in scope again.

    **The gate is surgical.** Each rewritten sentence is judged on its own and only the
    pairs that moved a fact are put back; the rest of the rewrite stands. Rejecting the
    passage whole is what discarded `Torv si trattenne un respiro ancora` → `Torv
    trattenne un altro respiro` because three other sentences in the chapter moved.
    """
    locale_root = root / "books" / book_id / "translations" / locale
    style = (locale_root / "style.md").read_text(encoding="utf-8")
    glossary = (locale_root / "glossary.md").read_text(encoding="utf-8")
    translated = str(value["translated_markdown"])
    record_path = f"books/{book_id}/translations/{locale}/revisions/{chapter_id}.json"
    # A chain, because no single model covers the defect. Measured over nine models on
    # the same 500 words: gemini-3.8-flash fixed about fifteen of eighteen and missed
    # `come up gold`; gpt-5.6-terra wrote the best prose of any of them, was the only
    # one to fix that, and left an agreement error a schoolchild would not make. Their
    # blind spots do not overlap, so the second writer works on what the first left and
    # each pass is gated on meaning separately.
    chain = _rewriter_chain(root)
    carried = value
    for step, model in enumerate(chain, start=1):
        carried = _rewrite_once(
            root, book_id, locale, chapter_id, contract, source, carried,
            runner=runner, evidence=evidence, model=model, style=style, glossary=glossary,
            record_path=record_path, step=step, of_chain=len(chain),
        ) or carried
    return carried if str(carried["translated_markdown"]).strip() != translated.strip() else None


def _rewriter_chain(root: Path) -> list[str]:
    """The writers the monolingual pass runs, in order.

    `translation.rewriters` in book-forge.yaml, or the project's `locale-reviser` pin
    when it says nothing — one writer stays the default, because a chain is a cost and
    a project should opt into it.
    """
    config = _project_config(root)
    declared = ((config.get("translation") or {}) if isinstance(config.get("translation"), dict) else {}).get("rewriters")
    if isinstance(declared, list) and declared:
        return [_resolve_catalogue_model(str(name).strip()) for name in declared if str(name).strip()]
    return [""]


def _rewrite_once(  # noqa: PLR0913 - one writer over one chapter, gated
    root: Path, book_id: str, locale: str, chapter_id: str, contract: dict[str, object],
    source: str, value: dict[str, object], *, runner, evidence, model: str,
    style: str, glossary: str, record_path: str, step: int, of_chain: int,
) -> dict[str, object] | None:
    locale_root = root / "books" / book_id / "translations" / locale
    translated = str(value["translated_markdown"])
    try:
        slices = _paragraph_slices(translated)
        wanted = None
        if evidence is not None:
            # Second pass: only the passages the reader is still unhappy with.
            wanted = {
                index for index, (_first, _last, passage) in enumerate(slices)
                for row in evidence
                if str(row.get("translated") or "").strip()[:80] in passage
            }
        pieces: list[str] = []
        changed: list[dict[str, object]] = []
        asked = 0
        unrevised: list[str] = []
        for index, (first, last, passage) in enumerate(slices):
            if wanted is not None and index not in wanted:
                pieces.append(passage)
                continue
            mine = [
                row for row in (evidence or [])
                if str(row.get("translated") or "").strip() and str(row["translated"]).strip()[:80] in passage
            ]
            asked += 1
            piece, rewrites, revised_here = _revise_one_slice(
                root, book_id, locale, chapter_id, contract, passage, style, glossary, mine,
                first=first, last=last, of=len(slices), runner=runner, model=model,
            )
            if not revised_here:
                unrevised.append(f"{first}-{last}")
            pieces.append(piece)
            changed.extend(rewrites)
        revised = "\n\n".join(pieces)
        reverted: list[dict[str, object]] = []
        if revised.strip() != translated.strip():
            for pair in _revision_moved_meaning(
                root, book_id, locale, chapter_id, source, list(changed), runner=runner
            ):
                after, before = str(pair.get("after") or ""), str(pair.get("before") or "")
                if after and after in revised:
                    revised = revised.replace(after, before, 1)
                    reverted.append(pair)
                elif not after:
                    # The check could not be reached: nothing in this passage stands.
                    revised = translated
                    reverted.append(pair)
                    break
        candidate = {**value, "translated_markdown": revised}
        rejected = _translation_validation(source, {**candidate, "_locale": locale}, _locale_checks(locale_root))
        before_rows = set(_glossary_compliance(source, translated, glossary))
        rejected.extend(sorted(set(_glossary_compliance(source, revised, glossary)) - before_rows))
        applied = bool(revised.strip() != translated.strip()) and not rejected
        record_id = f"LOCREVREC{step}-{book_id}-{chapter_id}-{locale}"
        if not any(row["id"] == record_id for row in _load_plan(root)["tasks"]):
            add_task(root, record_id, "locale-reviser", priority=83,
                     chapter_order=int(contract.get("order", 0)))
        else:
            _reopen_task(root, record_id)
        _execute_materialized_task(root, record_id, {record_path.replace(".json", f".{step}.json") if of_chain > 1 else record_path: _json_bytes({
            "schema": 1,
            "chapter": chapter_id,
            "slices": len(slices),
            "pass": "targeted" if evidence is not None else "whole-chapter",
            "writer": model or "the project's locale-reviser pin",
            "step": f"{step} of {of_chain}",
            "applied": applied,
            "rewritten": len(changed),
            # What the pass did not reach. Without it the record's counts describe
            # only the slices that answered, and a chapter revised in five sixths
            # reads exactly like one revised whole.
            "asked": asked,
            "unrevised": unrevised,
            "reverted": reverted,
            "changed": changed,
            # Empty when the rewrite was taken. A reason here is the validation speaking.
            "rejected": rejected,
        })})
        if reverted:
            print(
                f"[locale-reviser] {chapter_id}: {len(reverted)} of {len(changed)} rewrite(s) put back for "
                f"moving a fact — {str(reverted[0].get('what_moved'))[:120]}",
                file=sys.stderr,
            )
        if rejected:
            print(
                f"[locale-reviser] {chapter_id}: the rewrite was refused and the translation kept — "
                f"{'; '.join(rejected)[:200]}",
                file=sys.stderr,
            )
            return None
        if not applied:
            return None
        held = (
            f", and paragraphs {', '.join(unrevised)} were kept unrevised" if unrevised else ""
        )
        print(
            f"[locale-reviser] {chapter_id}: {len(changed) - len(reverted)} sentence(s) written as the "
            f"target language over {asked - len(unrevised)} of {asked} passage(s){held}",
            file=sys.stderr,
        )
        return candidate
    except Exception as unrevised:
        # Advisory in its failure the way the reader is: a chapter that could not be
        # rewritten is a chapter that reads worse, not one that stops the run.
        print(f"[locale-reviser] {chapter_id} was not rewritten: {str(unrevised)[:160]}", file=sys.stderr)
        return None


_SENTENCE_BREAK = re.compile(r'(?<=[.!?\u2026])["\u00bb\u201d\'\)\]]*\s+')


def _measurable_paragraphs(markdown: str) -> list[str]:
    """A chapter's prose, one paragraph to an entry, headings left out."""
    kept = []
    for block in markdown.split("\n\n"):
        block = block.strip()
        if block and not block.startswith("#"):
            kept.append(re.sub(r"\s+", " ", block))
    return kept


def _aligned_sentences(source: str, translated: str) -> list[tuple[str, str]]:
    """Sentence pairs whose alignment is certain, and no others.

    The pairing above the sentence is given: the translation validation refuses a
    chapter whose paragraph count does not match its source, so paragraph N is
    paragraph N. Below it, a paragraph the two languages cut into a different
    number of sentences is dropped whole rather than guessed at. A translator that
    joins two English sentences into one is making a rendering choice, and an
    alignment invented across it would measure the choice instead of the content.
    """
    source_paragraphs = _measurable_paragraphs(source)
    target_paragraphs = _measurable_paragraphs(translated)
    if len(source_paragraphs) != len(target_paragraphs):
        return []
    pairs: list[tuple[str, str]] = []
    for one, other in zip(source_paragraphs, target_paragraphs):
        cut_one = [piece.strip() for piece in _SENTENCE_BREAK.split(one) if piece.strip()]
        cut_other = [piece.strip() for piece in _SENTENCE_BREAK.split(other) if piece.strip()]
        if len(cut_one) == len(cut_other):
            pairs.extend(zip(cut_one, cut_other))
    return pairs


def _content_words(sentence: str) -> int:
    return sum(
        1
        for word in re.findall(r"[^\W\d_]+", sentence, re.UNICODE)
        if len(word) >= EXPANSION_MIN_WORD_LETTERS
    )


def _expansion_candidates(source: str, translated: str) -> list[dict[str, object]]:
    """Sentences the translation may have explained, proposed with the pair quoted.

    Explicitation — saying what the source leaves unsaid — is the one defect class
    the rest of this chain structurally cannot see. The monolingual rewriter has no
    source, so an added clause is simply what the target says; the monolingual
    reader has none either, and an explained image reads *better* to it; the
    revision check asks whether a fact moved, and nothing moved, because what was
    added is true. Only the two calls holding both texts can see it, and the
    critic's four slots go to meaning errors before they go to this.

    So the candidates are counted rather than read. A finding here asserts nothing
    beyond arithmetic: this sentence is far longer than this chapter's own sentences
    usually are. The critic rules each one, and a wrong candidate costs a clause.
    """
    measured: list[tuple[float, str, str]] = []
    for one, other in _aligned_sentences(source, translated):
        held = _content_words(one)
        if held >= EXPANSION_MIN_CONTENT_WORDS:
            measured.append((_content_words(other) / held, one, other))
    if len(measured) < EXPANSION_MIN_PAIRS:
        return []
    median = statistics.median(ratio for ratio, _, _ in measured)
    if median <= 0:
        return []
    over = sorted(
        (row for row in measured if row[0] >= median * EXPANSION_RATIO_MULTIPLE),
        key=lambda row: row[0],
        reverse=True,
    )[:EXPANSION_MAX_CANDIDATES]
    return [
        {
            "id": f"X-{index:02d}",
            "severity": "warning",
            "kind": "addition",
            "rule": "the translation says more than the source",
            "issue": (
                f"this sentence carries {ratio / median:.2f} times the words this chapter's translation "
                "usually spends on a sentence of its source. If it names, explains or completes something "
                "the source leaves unsaid, the addition is the finding; if the target language simply "
                "needs the words, the check is mistaken"
            ),
            "source": one,
            "translated": other,
            "fix": "",
        }
        for index, (ratio, one, other) in enumerate(over, start=1)
    ]


def _score_machine_findings(
    machine: list[dict[str, object]], verdicts: object
) -> tuple[list[dict[str, object]], list[dict[str, object]], dict[str, int]]:
    """Split the mechanical findings by what the reader they feed made of them.

    The checks are cheap and sometimes wrong, and nothing here knew how often.
    On landfall's three Italian chapters the glossary check raised twelve and was
    right about five, and that number was counted by hand — so the next time it
    drifted, the person who found out would have been whoever read the book.

    The critic has both texts open and the cited rule in front of it, which the
    check did not, so its verdict is the cheapest true measurement available:
    it is already producing an answer, and this is a few tokens more of it.
    Silence is not a refutation — an unanswered finding holds.
    """
    ruling = {}
    for row in verdicts if isinstance(verdicts, list) else []:
        if isinstance(row, dict) and str(row.get("id") or "").strip():
            ruling[str(row["id"]).strip()] = row
    held, mistaken = [], []
    for finding in machine:
        row = ruling.get(str(finding.get("id")))
        if row and str(row.get("verdict") or "").strip().casefold() == "mistaken":
            mistaken.append({**finding, "verdict": "mistaken", "why": str(row.get("why") or "")})
        else:
            held.append(finding)
    return held, mistaken, {
        "raised": len(machine),
        "held": len(held),
        "mistaken": len(mistaken),
    }


def _review_translation(  # noqa: PLR0913 - the bilingual pass takes what the monolingual one already found
    root: Path,
    book_id: str,
    locale: str,
    chapter_id: str,
    contract: dict[str, object],
    source: str,
    translated: str,
    *,
    runner,
    language_findings: list[dict[str, object]] | None = None,
    reader_unread: str = "",
    rewrites_not_landed: list[str] | None = None,
) -> dict[str, object]:
    """Read the translation back against the source, and repair what is cited.

    The prose has a review stack and a translation had one call and nobody reading
    it. Half of this needs no model: the glossary is machine-readable, so a term
    the source uses and the translation never renders is an exact finding. The
    other half is judgement — a calque is grammatical, breaks no listed rule, and
    is still wrong — and that is what the critic is for.

    Advisory throughout. A critic that cannot be reached, an answer that will not
    parse, a repair that comes back worse: each is recorded beside the chapter and
    the translation that already validated is kept. Nothing here stops a run and
    nothing asks a person.
    """
    locale_root = root / "books" / book_id / "translations" / locale
    glossary = (locale_root / "glossary.md").read_text(encoding="utf-8")
    style = (locale_root / "style.md").read_text(encoding="utf-8")
    # Said once per pass and not as a finding: a repair cannot fix it, because the
    # defect is in the glossary and not in the chapter. It is reported here because
    # this is where the glossary is read, and a contradiction silently decides which
    # of two rows a translator obeys.
    contradictions = _glossary_self_contradictions(glossary)
    for problem in contradictions:
        print(f"[glossary] {problem}", file=sys.stderr)
    findings: list[dict[str, object]] = [
        {
            "id": f"G-{index:02d}",
            "severity": "warning",
            "kind": "glossary",
            "rule": "the locale glossary",
            "issue": problem,
            "source": "",
            "translated": "",
            "fix": "",
        }
        for index, problem in enumerate(_glossary_compliance(source, translated, glossary), start=1)
    ]
    # The locale's own rules run here too, not only while a chapter is translated.
    # A rule written after a translation exists is exactly the rule that chapter
    # never met: landfall's review repaired forty-eight findings and left an
    # un-contracted preposition standing, because `checks.yaml` was never opened.
    findings.extend(
        {
            "id": f"L-{index:02d}",
            "severity": "warning",
            "kind": "style",
            "rule": "the locale checks",
            "issue": problem,
            "source": "",
            "translated": "",
            "fix": "",
        }
        for index, problem in enumerate(_forbidden_form_problems(translated, _locale_checks(locale_root)), start=1)
    )
    # A letter of a foreign script is as plain a machine finding as a forbidden form:
    # the translation step now refuses it, and a translation written before that
    # rule existed meets it here.
    foreign_script = _foreign_script_problem(source, translated)
    if foreign_script:
        findings.append({
            "id": "L-script",
            "severity": "warning",
            "kind": "style",
            "rule": "the translation's script",
            "issue": foreign_script,
            "source": "",
            "translated": "",
            "fix": "",
        })
    # A character the print font cannot draw is the same kind of machine finding:
    # the translation step refuses it now, and a translation written before that
    # rule existed meets it here.
    unprintable = _unprintable_problem(source, translated)
    if unprintable:
        findings.append({
            "id": "L-glyph",
            "severity": "warning",
            "kind": "style",
            "rule": "the translation's glyphs",
            "issue": unprintable,
            "source": "",
            "translated": "",
            "fix": "",
        })
    # Counted rather than read, because reading it is what fails: the two
    # monolingual roles cannot see an addition at all and the critic's four slots
    # are spent on meaning before they reach one.
    findings.extend(_expansion_candidates(source, translated))
    set_aside: list[dict[str, object]] = []
    verdict = "unread"
    machine_score = {"raised": len(findings), "held": len(findings), "mistaken": 0}
    # Read once, before the asks: every convergence below is measured against the
    # last pass that actually read this chapter, and a pass that fails must not be
    # the one that decides what the next pass compares with.
    previous = _previous_pass(root, book_id, locale, chapter_id)
    convergence = _convergence(previous, findings, verdict, False)
    task_id = f"TRANSCRIT-{book_id}-{chapter_id}-{locale}"
    review_path = f"books/{book_id}/translations/{locale}/reviews/{chapter_id}.json"
    plan = _load_plan(root)
    if not any(task["id"] == task_id for task in plan["tasks"]):
        add_task(
            root,
            task_id,
            "translation-critic",
            priority=82,
            chapter_order=int(contract.get("order", 0)),
            outputs=[review_path],
        )
    else:
        # A review is repeatable by nature: a locale rule written after a chapter
        # was translated is exactly the rule that chapter never met. Without this
        # a chapter can be read back once in its life, and the second pass finds
        # its own task already succeeded.
        _reopen_task(root, task_id)
    # The critic's output is the most structured this engine asks for, which makes
    # it the most likely to come back malformed, and it was the only role with no
    # second ask. Two of landfall's three chapters went unread for want of one.
    unreadable = ""
    critic_pin, critic_ladder = _role_ladder(root, "translation-critic")
    critic_effort = critic_pin
    for attempt_number in range(1, CRITIC_ATTEMPTS + 1):
        claim = None
        try:
            capsule = {
                "book": book_id,
                "chapter": chapter_id,
                "target_locale": locale,
                "source_markdown": source,
                "translated_markdown": translated,
                "locale_style": style,
                "glossary": glossary,
                # Labelled as the machine's, not mixed into the critic's own, so it
                # judges them instead of inheriting them.
                "machine_findings": [
                    {
                        "id": row["id"],
                        "rule": row["rule"],
                        "issue": row["issue"],
                        # Quoted for the checks that have a pair to show. A
                        # glossary row names a term and the critic can find it;
                        # an expansion candidate is two sentences, and without
                        # them the id says nothing rulable.
                        **({"source": row["source"]} if row.get("source") else {}),
                        **({"translated": row["translated"]} if row.get("translated") else {}),
                    }
                    for row in findings
                ],
                # In the question rather than only in the prompt, so the bound the
                # engine enforces and the bound the model is told are one value.
                "answer_bound": f"Report at most {CRITIC_MAX_FINDINGS} findings, most severe first.",
                # The other half of the bound, and the reason the expansion check
                # exists at all: an addition that is true loses every time it has
                # to compete with an assertion that is wrong, so it is not asked
                # to. Ruling the machine findings is answered as well as the
                # findings, never instead of them.
                "machine_findings_bound": (
                    "Rule every machine finding. They are answered in addition to your findings and do not "
                    f"count against the {CRITIC_MAX_FINDINGS}."
                ),
            }
            if unreadable:
                capsule["retry"] = {
                    "attempt": attempt_number,
                    "why_the_last_answer_was_unusable": unreadable,
                    "instruction": "Return one JSON object and nothing else. No prose before or after it.",
                }
            envelope = build_envelope(
                root,
                role="translation-critic",
                task_capsule=capsule,
                imports=[],
                state={},
                tools=[],
                max_output_tokens=9000,
            )
            claim = claim_task(root, task_id, request_hash=str(envelope["hash"]))
            attempt_dir = Path(claim["capsule"]).parent
            result = _call_at(runner, "translation-critic", envelope, attempt_dir, critic_effort, critic_pin)
            mark_provider_accepted(root, claim["attempt"], str(result.get("session_id") or ""))
            _refuse_empty_answer("translation-critic", chapter_id, result)
            value = _parse_contract_json(str(result["text"]))
            held, mistaken, machine_score = _score_machine_findings(findings, value.get("machine_findings"))
            if mistaken:
                print(
                    f"[translation-critic] {chapter_id}: {len(mistaken)} of {machine_score['raised']} machine "
                    f"finding(s) called mistaken and dropped before the repair",
                    file=sys.stderr,
                )
            if machine_score["raised"] >= 4 and machine_score["held"] * 2 < machine_score["raised"]:
                print(
                    f"[translation-critic] {chapter_id}: the mechanical checks were right "
                    f"{machine_score['held']} time(s) out of {machine_score['raised']} — a check that is mostly "
                    "wrong is a defect in the check",
                    file=sys.stderr,
                )
            findings = held
            cited, aside = _cited_findings(value.get("findings"))
            findings.extend(cited)
            set_aside.extend(aside)
            # The reader ran before this pass, not inside it: its findings are what
            # the monolingual reviser was given, and they are carried here so the
            # review file still records the whole read-back in one place. Routing
            # them to the repair as well would send a sentence that is bad *as
            # Italian* to the one call that has the English open, which is the
            # condition that produces the defect.
            findings.extend(language_findings or [])
            verdict = str(value.get("verdict") or "repairable")
            convergence = _convergence(previous, findings, verdict, bool(previous.get("repaired")))
            if convergence["verdict_inconsistent"]:
                print(
                    f"[translation-critic] {chapter_id}: the verdict says faithful beside findings that change "
                    "meaning; the findings stand and the verdict is recorded as inconsistent",
                    file=sys.stderr,
                )
            if convergence["not_landed"]:
                print(
                    f"[translation-critic] {chapter_id}: {len(convergence['not_landed'])} finding(s) came back "
                    "after a repair that claimed to apply them",
                    file=sys.stderr,
                )
            manifest = stage_outputs(root, claim["attempt"], {review_path: _json_bytes(
                {
                    "schema": 1, "chapter": chapter_id, "verdict": verdict, "findings": findings,
                    "set_aside": set_aside, "machine_findings": machine_score, "mistaken": mistaken,
                    "convergence": convergence,
                    # Empty when the reader read the chapter, whatever it found. A
                    # reason here means nobody read it, which no count of findings
                    # can tell you apart from a clean pass.
                    "locale_reader_unread": reader_unread,
                    # Sentences the reader named that the rewrite given them left
                    # word for word. Recorded rather than counted as revised, the
                    # way a repair that claimed a finding and did not apply it is.
                    "rewrites_not_landed": list(rewrites_not_landed or []),
                    # Not a finding and not repairable: two rows of the glossary
                    # disagree and a person has to decide which one is the book's.
                    "glossary_contradictions": contradictions,
                }
            )})
            record_execution(
                root,
                claim["attempt"],
                claim["fence"],
                output_hash=_sha256_bytes(_json_bytes(manifest)),
                telemetry=_provider_telemetry(result, envelope),
            )
            promote_task(root, claim["attempt"], claim["fence"])
            break
        except BookForgeError as exc:
            unreadable = str(exc)
            if claim is not None:
                # `block=False`, always. This pass advises; a reading that fails is
                # a chapter without advice, and it must not be a run that stops for
                # every chapter after it. Landfall lost two that way.
                _set_attempt_failure(root, claim["attempt"], block=False, reason=unreadable)
            # An identical envelope that exhausted the ceiling exhausts it again, so
            # the remaining asks are not spent. Two of every three calls on this
            # failure bought nothing before this line existed.
            spent = isinstance(exc, ReasoningCeilingSpent)
            lower = _lower_effort(runner, critic_effort, critic_ladder) if spent else None
            if lower and attempt_number < CRITIC_ATTEMPTS:
                # One rung lower leaves the model room to write, which the same
                # effort does not (M59); no wait, the provider answered.
                critic_effort = lower
                print(
                    f"[translation-critic] {chapter_id} spent its ceiling with nothing written; "
                    f"asking again at {lower}",
                    file=sys.stderr,
                )
                continue
            if spent or attempt_number == CRITIC_ATTEMPTS:
                print(
                    f"[translation-critic] {chapter_id} was not read, asked {attempt_number} time(s): {unreadable}",
                    file=sys.stderr,
                )
                set_aside.append({
                    "id": "C-exhausted" if spent else "C-unread",
                    "severity": "note",
                    "kind": "critic",
                    "issue": unreadable,
                })
                convergence = _convergence(previous, findings, "unread", False, asks=attempt_number)
                convergence["unread_because"] = unreadable
                break
            _wait_before_retry("translation-critic", chapter_id, attempt_number, exc, runner)
    if set_aside:
        print(
            f"[translation-critic] {chapter_id}: {len(set_aside)} finding(s) set aside, cited nothing that resolves",
            file=sys.stderr,
        )
    return {
        "findings": findings,
        "set_aside": set_aside,
        "verdict": verdict,
        "machine": machine_score,
        "convergence": convergence,
    }




def _record_unapplied(root: Path, book_id: str, locale: str, chapter_id: str, findings: list[dict[str, object]]) -> None:
    """What the repair could not apply, beside the chapter rather than in a log line.

    A finding the pipeline raised and could not act on is the one thing a person
    might still want to see, and a line on stderr is gone the moment the terminal
    scrolls.
    """
    _write_json(
        root / "books" / book_id / "translations" / locale / "reviews" / f"{chapter_id}.unapplied.json",
        {"schema": 1, "chapter": chapter_id, "unapplied": findings},
    )


def _repair_translation(
    root: Path,
    book_id: str,
    locale: str,
    chapter_id: str,
    contract: dict[str, object],
    source: str,
    value: dict[str, object],
    findings: list[dict[str, object]],
    *,
    runner,
) -> dict[str, object] | None:
    """One repair call carrying the cited findings, or None if it did not improve.

    The repair is held to the same gate the translation was: if what comes back
    does not validate, the translation that did is kept. A review that makes a
    chapter worse is a review that costs a call, not a chapter.
    """
    locale_root = root / "books" / book_id / "translations" / locale
    task_id = f"TRANSFIX-{book_id}-{chapter_id}-{locale}"
    plan = _load_plan(root)
    if not any(task["id"] == task_id for task in plan["tasks"]):
        add_task(root, task_id, "translator", priority=84, chapter_order=int(contract.get("order", 0)))
    else:
        _reopen_task(root, task_id)
    # Everything else here that produces text is told what was wrong with it and
    # asked again. The repair was the one call that was judged and never answered:
    # landfall's CH-0003 came back carrying a forbidden form, was rightly refused,
    # and took thirteen findings — ten of them meaning — down with it.
    refused = ""
    for attempt_number in range(1, CRITIC_ATTEMPTS + 1):
        capsule = {
            "book": book_id,
            "chapter": chapter_id,
            "source_language": _read_json(root / "book-forge.yaml")["source_language"],
            "target_locale": locale,
            "source_markdown": source,
            "contract": contract,
            "locale_style": (locale_root / "style.md").read_text(encoding="utf-8"),
            "glossary": (locale_root / "glossary.md").read_text(encoding="utf-8"),
            "metadata": _read_json(locale_root / "metadata.yaml"),
            "repair": {
                "reason": "a critic read this translation against its source",
                "previous_output": str(value["translated_markdown"]),
                "findings": findings,
                "instruction": (
                    "Apply every finding whose fix you accept and leave the rest of the chapter untouched. "
                    "Return the whole chapter, not a diff. A finding of kind `unidentified` names something "
                    "a reader of the translation alone could not place: the source says what it is and the "
                    "translation does not, so name the thing where it first appears — the vessel, the trade, "
                    "the office — and leave the rest of the sentence as it stands. Do not gloss it twice and "
                    "do not explain it; one word in the right place is the whole repair. A finding of kind "
                    "`addition` is the opposite: the translation says something the source does not, so take "
                    "that out and leave the sentence otherwise as it stands. Losing the addition is the whole "
                    "repair, and a sentence rebuilt around the gap costs more than the addition did."
                ),
            },
        }
        if refused:
            capsule["repair"]["refused"] = {
                "attempt": attempt_number,
                "why_the_last_repair_was_rejected": refused,
                "instruction": "Apply the findings without introducing what was rejected.",
            }
        claim = None
        try:
            envelope = build_envelope(
                root,
                role="translator",
                task_capsule=capsule,
                imports=list(contract.get("imports", [])),
                state={},
                tools=[],
                max_output_tokens=min(6000, max(1000, int(contract.get("target_words", 2000)) * 2)),
            )
            claim = claim_task(root, task_id, request_hash=str(envelope["hash"]))
            attempt_dir = Path(claim["capsule"]).parent
            result = runner("translator", envelope, attempt_dir)
            mark_provider_accepted(root, claim["attempt"], str(result.get("session_id") or ""))
            repaired = _parse_contract_json(str(result["text"]))
            problems = _translation_validation(source, {**repaired, "_locale": locale}, _locale_checks(locale_root))
            if problems:
                raise BookForgeError("; ".join(problems))
        except BookForgeError as exc:
            refused = str(exc)
            if claim is not None:
                _set_attempt_failure(root, claim["attempt"], block=False, reason=refused)
            if attempt_number == CRITIC_ATTEMPTS:
                print(
                    f"[translation-critic] {chapter_id}: the repair was refused every time and the accepted "
                    f"translation kept: {refused}",
                    file=sys.stderr,
                )
                return None
            _wait_before_retry("translation-critic", f"{chapter_id} repair", attempt_number, exc, runner)
            continue
        _release_claim(root, claim["attempt"], note="repair merged into the translation", result=result, envelope=envelope)
        return repaired
    return None


def _previous_translated_chapter(root: Path, book_id: str, chapter_id: str, completed: list) -> str | None:
    """The latest completed chapter that comes *before* this one in the book.

    It was the last chapter completed, full stop — history rather than structure.
    Reset the first chapter and the second is the last one completed, so
    re-translating the first made its task depend on the second while the second
    still depended on the first, and the frontier's depth walk recursed until
    Python stopped it. Reading the order instead keeps the skip that a refused
    chapter needs — the next chapter leans on the latest one that did land — while
    a dependency can only ever point backwards.
    """
    order: dict[str, int] = {}
    outline = root / "books" / book_id / "outline.yaml"
    if outline.is_file():
        for row in _read_json(outline).get("chapters", []):
            if isinstance(row, dict) and row.get("id") is not None:
                order[str(row["id"])] = int(row.get("order", 0))
    def position(chapter: str) -> tuple[int, str]:
        # The id is the fallback ordering: `CH-%04d` sorts the way the book reads,
        # so a chapter the outline has lost still lands in the right place.
        return (order.get(chapter, 0), chapter)

    here = position(chapter_id)
    earlier = [str(item) for item in completed if position(str(item)) < here]
    return max(earlier, key=position) if earlier else None


def _translate_one(
    root: Path,
    book_id: str,
    locale: str,
    chapter_id: str,
    *,
    provider=None,
) -> dict[str, object]:
    runner = provider or run_opencode_role
    locale_root = root / "books" / book_id / "translations" / locale
    source_path = root / "books" / book_id / "manuscript" / "chapters" / f"{chapter_id}.md"
    contract = _read_json(root / "books" / book_id / "chapters" / f"{chapter_id}.json")
    source = source_path.read_text(encoding="utf-8")
    state_path = locale_root / "state.yaml"
    state = _read_json(state_path)
    previous = state.get("boundary", "")
    previous_chapter = _previous_translated_chapter(root, book_id, chapter_id, state.get("completed_chapters", []))
    previous_id = f"TRANSLATION-{book_id}-{previous_chapter}-{locale}" if previous_chapter else None
    task_id = f"TRANSLATE-{book_id}-{chapter_id}-{locale}"
    plan = _load_plan(root)
    if not any(task["id"] == task_id for task in plan["tasks"]):
        deps = [previous_id.replace("TRANSLATION-", "TRANSLATE-", 1)] if previous_id else []
        add_task(
            root,
            task_id,
            "translator",
            deps=deps,
            priority=80,
            chapter_order=int(contract["order"]),
            outputs=[
                f"books/{book_id}/translations/{locale}/chapters/{chapter_id}.md",
                f"books/{book_id}/translations/{locale}/state.yaml",
                f"books/{book_id}/translations/{locale}/glossary.md",
            ],
        )
    last_error = ""
    calls = 0
    must_review = bool(contract.get("pivotal"))
    # Two repairs, not one. Every other role that produces text and is judged gets
    # told what was wrong and asked again — the review's repair does, and that
    # second ask has landed twice in production on exactly these locale rules,
    # `stette` and `dovette`. The translator faces the same gate and had one.
    for attempt_number in (1, 2, TRANSLATION_ATTEMPTS):
        capsule = {
            "book": book_id,
            "chapter": chapter_id,
            "source_language": _read_json(root / "book-forge.yaml")["source_language"],
            "target_locale": locale,
            "source_markdown": source,
            "contract": contract,
            "locale_style": (locale_root / "style.md").read_text(encoding="utf-8"),
            "glossary": (locale_root / "glossary.md").read_text(encoding="utf-8"),
            "metadata": _read_json(locale_root / "metadata.yaml"),
        }
        if last_error or (must_review and attempt_number == 2):
            capsule["repair"] = {"reason": last_error or "pivotal translation independent self-review", "previous_output": previous_output}

        def _translator_envelope(task_capsule: dict[str, object]) -> dict[str, object]:
            return build_envelope(
                root,
                role="translator",
                task_capsule=task_capsule,
                imports=list(contract.get("imports", [])),
                state={"previous_boundary": previous},
                tools=[],
                max_output_tokens=min(6000, max(1000, int(contract.get("target_words", 2000)) * 2)),
            )

        try:
            envelope = _translator_envelope(capsule)
        except ContextOverflowError:
            # The repair attempt carries the whole previous translation on top of a
            # capsule that already holds the full source, so it is the retry — the
            # thing that exists to rescue a failed translation — that cannot be
            # built. Drop it and say so; an overflow without it is a real one.
            repair = capsule.get("repair")
            if not isinstance(repair, dict) or "previous_output" not in repair:
                raise
            capsule = {**capsule, "repair": {"reason": repair["reason"], "previous_output_omitted": True}}
            envelope = _translator_envelope(capsule)
        # Asking is inside a handler of its own. The block below retries what the
        # model said — malformed JSON, a failed validation — and the call that decides
        # whether it said anything used to sit above it, so `ProviderOutcomeUnknown`,
        # the class this engine defines for *ask again*, ended the route on its first
        # occurrence. Retranslating landfall CH-0003 died twice on `temporarily
        # rate-limited upstream`, a condition that had lifted by the time either model
        # was probed, and the engine's answer to it was a person with a shell loop.
        claim = None
        result = None
        for provider_ask in range(1, TRANSLATOR_PROVIDER_ASKS + 1):
            try:
                claim = claim_task(root, task_id, request_hash=str(envelope["hash"]))
                attempt_dir = Path(claim["capsule"]).parent
                result = runner("translator", envelope, attempt_dir)
                break
            except ProviderLimitReached:
                # A spending cap does not lift by asking again, and telling it apart
                # from a momentary refusal is what makes widening this retry safe.
                raise
            except BookForgeError as unanswered:
                if claim is not None:
                    try:
                        _set_attempt_failure(
                            root, claim["attempt"], block=False, reason=str(unanswered)[:200]
                        )
                    except BookForgeError:
                        pass
                    claim = None
                if provider_ask == TRANSLATOR_PROVIDER_ASKS:
                    raise
                _wait_before_retry("translator", chapter_id, provider_ask, unanswered, runner)
        calls += 1
        mark_provider_accepted(root, claim["attempt"], str(result["session_id"]))
        _write_bytes_atomic(attempt_dir / "raw-output.txt", str(result["text"]).encode())
        try:
            value = _parse_contract_json(str(result["text"]))
            problems = _translation_validation(source, {**value, "_locale": locale}, _locale_checks(locale_root))
            if problems:
                raise BookForgeError("; ".join(problems))
        except BookForgeError as exc:
            last_error = str(exc)
            final = attempt_number == TRANSLATION_ATTEMPTS
            # `block=False` even on the last attempt: the chapter is set aside and
            # recorded, and a blocked run would stop the chapters behind it — which
            # is the defect this whole entry is about. Publication still refuses an
            # incomplete locale, so nothing ships past this quietly.
            _set_attempt_failure(root, claim["attempt"], block=False, reason=last_error)
            if final:
                raise TranslationRefused(
                    f"Translation refused after {TRANSLATION_ATTEMPTS - 1} repair(s): {last_error}"
                ) from exc
            previous_output = str(result["text"]) if "result" in dir() else ""
            _wait_before_retry("translator", chapter_id, attempt_number, exc, runner)
            continue
        if must_review and attempt_number == 1:
            previous_output = value
            _release_claim(root, claim["attempt"], note="pivotal-review-requested", result=result, envelope=envelope)
            continue
        if _translation_review_enabled(_read_json(root / "book-forge.yaml")):
            value, review = _read_revise_and_review(
                root, book_id, locale, chapter_id, contract, source, value, runner=runner
            )
            actionable = _bilingual_repair_findings(review["findings"])
            if actionable:
                repaired = _repair_translation(
                    root, book_id, locale, chapter_id, contract, source, value, actionable, runner=runner
                )
                if repaired is not None:
                    calls += 1
                    value = repaired
                else:
                    _record_unapplied(root, book_id, locale, chapter_id, actionable)
            calls += 1
        _record_chapter_notes(locale_root, chapter_id, list(value["glossary_updates"]))
        glossary = _append_glossary((locale_root / "glossary.md").read_text(encoding="utf-8"), list(value["glossary_updates"]))
        completed = list(state.get("completed_chapters", []))
        if chapter_id not in completed:
            completed.append(chapter_id)
        all_source = [path.stem for path in sorted((root / "books" / book_id / "manuscript" / "chapters").glob("CH-*.md"))]
        state.update(
            {
                "completed_chapters": completed,
                "boundary": value["boundary"],
                "boundary_hashes": {**state.get("boundary_hashes", {}), chapter_id: _sha256_bytes(str(value["boundary"]).encode())},
                "status": "current" if completed == all_source else "in_progress",
                "current": True,
            }
        )
        input_hashes = state.setdefault("input_hashes", {"source": {}, "canon": {}, "global": {}})
        input_hashes.setdefault("source", {})[chapter_id] = _file_hash(source_path)
        index = rebuild_indexes(root)
        input_hashes.setdefault("canon", {})[chapter_id] = {
            block_id: index["blocks"][block_id]["hash"] for block_id in contract.get("imports", [])
        }
        input_hashes["global"] = {
            "style": _file_hash(locale_root / "style.md"),
            "glossary": _sha256_bytes(glossary.encode()),
            "metadata": _file_hash(locale_root / "metadata.yaml"),
        }
        outputs = {
            f"books/{book_id}/translations/{locale}/chapters/{chapter_id}.md": str(value["translated_markdown"]).rstrip() + "\n",
            f"books/{book_id}/translations/{locale}/state.yaml": _json_bytes(state),
            f"books/{book_id}/translations/{locale}/glossary.md": glossary,
        }
        manifest = stage_outputs(root, claim["attempt"], outputs)
        receipt = record_execution(
            root,
            claim["attempt"],
            claim["fence"],
            output_hash=_sha256_bytes(_json_bytes(manifest)),
            telemetry=_provider_telemetry(result, envelope, attempt_number),
        )
        promote_task(root, claim["attempt"], claim["fence"])
        _register_then_reconcile(root, book_id, locale, completed)
        return {"chapter": chapter_id, "locale": locale, "calls": calls, "receipt": receipt}
    raise BookForgeError("Unreachable translation state")


def _register_then_reconcile(root: Path, book_id: str, locale: str, completed: list[str]) -> None:
    """Record the promoted chapter in the registry, then reconcile.

    Registration comes first and does not depend on reconcile: reconcile raises
    on any hand-edited artifact in the project, and when it ran first that error
    skipped the registration, leaving translated chapters out of the registry so
    a later source edit never marked them stale. The whole promoted chain is
    closed, not just this chapter: an earlier chapter translated before the
    registry existed would leave `previous` dangling."""
    try:
        _ensure_translation_artifacts(root, book_id, locale, completed)
    finally:
        reconcile_artifacts(root)


def _record_refusals(locale_root: Path, locale: str, refused: list[dict[str, object]], *, now: float | None = None) -> list[dict[str, object]]:
    """Rewrite the refusal record from what is on disk plus this run's refusals.

    It used to be written only at the moment a chapter was set aside, and never
    touched again when that chapter later landed. Landfall's still named CH-0007
    and CH-0010 while both were translated, so the one file a person opens after a
    refusal to see what needs redoing was naming chapters that did not. A chapter
    with a translated file on disk is not refused any more, whoever produced it;
    a chapter refused in this run replaces whatever it said before. The file is
    written even when the list is empty, so "nothing refused" is stated rather
    than inferred from an absence.
    """
    path = locale_root / "refused.json"
    previous: list[dict[str, object]] = []
    if path.is_file():
        try:
            recorded = _read_json(path).get("refused", [])
        except (OSError, ValueError):
            recorded = []
        previous = [row for row in recorded if isinstance(row, dict)]
    moment = time.time() if now is None else now
    fresh = {str(row["chapter"]): {**row, "when": row.get("when", moment)} for row in refused}
    kept = [
        row for row in previous
        if str(row.get("chapter") or "")
        and str(row.get("chapter")) not in fresh
        and not (locale_root / "chapters" / f"{row['chapter']}.md").is_file()
    ]
    rows = sorted([*kept, *fresh.values()], key=lambda row: str(row.get("chapter")))
    _write_json(path, {"schema": 1, "locale": locale, "refused": rows})
    return rows


def translate_next(
    project: Path | str,
    book_id: str,
    locale: str,
    *,
    provider=None,
    run_all: bool = False,
    accept_flags: bool = False,
) -> dict[str, object]:
    root = _project_root(project)
    canonical = _canonical_locale(locale)
    locale_root = root / "books" / book_id / "translations" / canonical
    _require_locale_style(root, book_id, canonical)
    if not (locale_root / "locale.yaml").is_file():
        raise BookForgeError("Translation workspace does not exist; run translate add explicitly")
    _ensure_locale_artifacts(root, book_id, canonical)
    # A source edited since its facts were read is read again before it is
    # translated, so a fix that opened a new contradiction is caught here.
    _auto_ledger(root, book_id, provider, "a source change before translating")
    results = []
    refused: list[dict[str, object]] = []
    while True:
        source_chapters = sorted((root / "books" / book_id / "manuscript" / "chapters").glob("CH-*.md"))
        next_source = next(
            (path for path in source_chapters
             if not (locale_root / "chapters" / path.name).is_file()
             and path.stem not in {str(row["chapter"]) for row in refused}),
            None,
        )
        if not next_source:
            break
        _refuse_flagged_chapter(root, book_id, next_source.stem, accept_flags=accept_flags)
        try:
            results.append(_translate_one(root, book_id, canonical, next_source.stem, provider=provider))
        except TranslationRefused as no:
            # The gate worked and the chapter is what is wrong. Record it and carry
            # on: a locale rule stops a chapter, never a book.
            refused.append({"chapter": next_source.stem, "why": str(no), "when": time.time()})
            print(f"[translator] {next_source.stem} set aside: {no}", file=sys.stderr)
            # Written inside the loop as well as at the end, so a run that dies
            # halfway still leaves the chapters it set aside on the record.
            _record_refusals(locale_root, canonical, refused)
            if not run_all:
                raise
        if not run_all:
            break
    # Every run rewrites it, including the one that refused nothing: a chapter that
    # landed since the last refusal has to leave the list, and the run that does
    # that is usually the run with nothing to report.
    standing = _record_refusals(locale_root, canonical, refused)
    if not results and not refused:
        return {"state": "current", "book": book_id, "locale": canonical, "calls": 0, "chapters": [], "refused": standing}
    if refused:
        print(
            f"[translator] {len(refused)} chapter(s) the locale would not accept: "
            f"{', '.join(str(row['chapter']) for row in refused)}",
            file=sys.stderr,
        )
    return {
        "state": _locale_run_state(locale_root, refused=bool(refused)),
        "book": book_id,
        "locale": canonical,
        "calls": sum(int(result["calls"]) for result in results),
        "chapters": [result["chapter"] for result in results],
        "refused": standing,
    }



def _locale_run_state(locale_root: Path, *, refused: bool) -> str:
    """What a run says about a locale when the state file has not been written yet.

    `status` is written by a chapter *completing*: `translate add` seeds a workspace
    with `schema`, `locale`, `completed_chapters`, `current` and `boundary_hashes`,
    and the key appears the first time something lands. So a locale whose every
    chapter was refused reached the end of a run having done the work correctly —
    the chapters were set aside, `refused.json` was written, the names were printed —
    and died on the line that reports it, with `KeyError: 'status'`.

    A locale that has completed nothing and refused something is `refused`, which is
    a different answer from having nothing to do, and neither is a missing key.
    """
    status = _read_json(locale_root / "state.yaml").get("status")
    if status:
        return str(status)
    return "refused" if refused else "empty"


EXPLICIT_STYLE_PRESETS = ("erotic-romance",)


def _refuse_shallow_reader(root: Path) -> None:
    """A project whose style preset writes explicit scenes does not read them back
    at an effort below the default: a reader at `low` passed two chapters of such
    scenes with a word-for-word calque in them."""
    config = _project_config(root)
    if _style_preset_name(config) not in EXPLICIT_STYLE_PRESETS:
        return
    effort, _ladder = _role_ladder(root, "locale-reader")
    floor = ROLE_DEFAULT_EFFORT["locale-reader"]
    if effort in EFFORT_ORDER and EFFORT_ORDER.index(effort) < EFFORT_ORDER.index(floor):
        raise BookForgeError(
            f"roles.locale-reader is pinned at {effort}, below the default {floor}, and style.preset "
            f"{_style_preset_name(config)} writes explicit scenes; raise the pin before reading translations back"
        )


def review_translation(
    project: Path | str,
    book_id: str,
    locale: str,
    *,
    provider=None,
    chapter_id: str | None = None,
    until_clean: bool = False,
) -> dict[str, object]:
    """Read an existing translation back against its source, and repair what is cited.

    The critic runs inside a translation, which leaves every chapter translated
    before it was written unreachable. This route reaches them: it reviews what is
    on disk, applies the repairs that validate, and reports what it found — the
    same pass, on work already done.
    """
    root = _project_root(project)
    runner = provider or run_opencode_role
    canonical = _canonical_locale(locale)
    locale_root = root / "books" / book_id / "translations" / canonical
    if not (locale_root / "locale.yaml").is_file():
        raise BookForgeError("Translation workspace does not exist; run translate add explicitly")
    _require_locale_style(root, book_id, canonical)
    _refuse_shallow_reader(root)
    chapters = sorted((locale_root / "chapters").glob("CH-*.md"))
    if chapter_id:
        chapters = [path for path in chapters if path.stem == chapter_id]
        if not chapters:
            raise BookForgeError(f"{chapter_id} is not translated into {canonical}")
    if not chapters:
        raise BookForgeError(f"Nothing is translated into {canonical} yet")
    reviewed = []
    for path in chapters:
        chapter = path.stem
        source_path = root / "books" / book_id / "manuscript" / "chapters" / f"{chapter}.md"
        if not source_path.is_file():
            continue
        contract = _read_json(root / "books" / book_id / "chapters" / f"{chapter}.json")
        source = source_path.read_text(encoding="utf-8")
        review = {}
        repaired = None
        ended = "cap"
        passes = 0
        # Sticky across the passes: a critic that contradicted itself once did so,
        # and the pass that followed cannot unsay it. Reporting only the last pass
        # hid it exactly where it mattered.
        inconsistent_seen = False
        not_landed_seen = 0
        # Sticky for the same reason: a rewrite that left a named sentence standing
        # did so, and a later pass rewriting something else does not unsay it.
        rewrites_not_landed_seen = 0
        for _pass in range(1, (REVIEW_PASS_CAP if until_clean else 1) + 1):
            passes += 1
            # Re-read: the pass before this one may have rewritten the chapter.
            translated = path.read_text(encoding="utf-8")
            # A chapter on disk has no translator answer beside it, so the value the
            # stages pass around is rebuilt from the text. Only `translated_markdown`
            # travels out of it; the other two keys exist because the validation the
            # revision is gated on asks for them.
            carried, review = _read_revise_and_review(
                root, book_id, canonical, chapter, contract, source,
                {"translated_markdown": translated, "glossary_updates": [], "boundary": "-"}, runner=runner,
            )
            revised = str(carried["translated_markdown"])
            revision_landed = revised.strip() != translated.strip()
            if revision_landed:
                # Its own id: `LOCREV` already owns the revision record as its
                # declared artifact, and materializing here would replace that
                # declaration with the chapter path and orphan what it promoted.
                apply_id = f"LOCREVAPPLY-{book_id}-{chapter}-{canonical}"
                if not any(row["id"] == apply_id for row in _load_plan(root)["tasks"]):
                    add_task(root, apply_id, "locale-reviser", priority=83,
                             chapter_order=int(contract.get("order", 0)))
                else:
                    _reopen_task(root, apply_id)
                _execute_materialized_task(
                    root,
                    apply_id,
                    {f"books/{book_id}/translations/{canonical}/chapters/{chapter}.md": revised.rstrip() + "\n"},
                )
                translated = revised
            actionable = _bilingual_repair_findings(review["findings"])
            repaired = None
            if actionable:
                repaired = _repair_translation(
                    root, book_id, canonical, chapter, contract, source,
                    {"translated_markdown": translated}, actionable, runner=runner,
                )
            if repaired is None and actionable:
                _record_unapplied(root, book_id, canonical, chapter, actionable)
            if repaired is not None:
                _execute_materialized_task(
                    root,
                    f"TRANSFIX-{book_id}-{chapter}-{canonical}",
                    {f"books/{book_id}/translations/{canonical}/chapters/{chapter}.md": str(repaired["translated_markdown"]).rstrip() + "\n"},
                )
            _record_pass_state(
                root, book_id, canonical, chapter, review["convergence"], repaired is not None or revision_landed, translated
            )
            inconsistent_seen = inconsistent_seen or bool(review["convergence"]["verdict_inconsistent"])
            not_landed_seen = max(not_landed_seen, len(review["convergence"]["not_landed"] or []))
            rewrites_not_landed_seen = max(
                rewrites_not_landed_seen, len(review.get("rewrites_not_landed") or [])
            )
            state = str(review["convergence"]["state"])
            if str(review["verdict"]) == "unread":
                ended = "unread"
                break
            if state in {"clean", "no-progress"}:
                ended = state
                break
            if repaired is None and not revision_landed:
                # Nothing was applied, so the next pass would read the same text and
                # ask the same question. A revision that landed is an application:
                # the next pass reads different text and the question is a new one.
                ended = "nothing-applied"
                break
        machine = review.get("machine") or {}
        convergence = review.get("convergence") or {}
        reviewed.append({
            "chapter": chapter,
            "verdict": review.get("verdict"),
            "machine_checks": machine,
            "findings": len(review.get("findings", [])),
            "by_kind": {kind: sum(1 for row in review.get("findings", []) if str(row.get("kind")) == kind) for kind in sorted({str(row.get("kind") or "?") for row in review.get("findings", [])})},
            "set_aside": len(review.get("set_aside", [])),
            "repaired": repaired is not None,
            "passes": passes,
            "ended": ended,
            "converged": ended == "clean",
            "why": convergence.get("reason"),
            "repeated": convergence.get("repeated"),
            "not_landed": not_landed_seen,
            "rewrites_not_landed": rewrites_not_landed_seen,
            "verdict_inconsistent": inconsistent_seen,
        })
    raised = sum(int((row.get("machine_checks") or {}).get("raised", 0)) for row in reviewed)
    held = sum(int((row.get("machine_checks") or {}).get("held", 0)) for row in reviewed)
    return {
        "book": book_id,
        "locale": canonical,
        "reviewed": reviewed,
        # How often the cheap checks were right, across the pass. Nothing measured
        # this before, so a check that drifted was found by whoever read the book.
        "machine_checks": {"raised": raised, "held": held, "mistaken": raised - held},
    }


def translation_impact(project: Path | str, book_id: str, locale: str) -> dict[str, object]:
    root = _project_root(project)
    canonical = _canonical_locale(locale)
    locale_root = root / "books" / book_id / "translations" / canonical
    state_path = locale_root / "state.yaml"
    state = _read_json(state_path)
    chapters = list(state.get("completed_chapters", []))
    stored = state.get("input_hashes", {})
    causes: dict[str, list[str]] = {chapter: [] for chapter in chapters}
    current_global = {
        "style": _file_hash(locale_root / "style.md"),
        "glossary": _file_hash(locale_root / "glossary.md"),
        "metadata": _file_hash(locale_root / "metadata.yaml"),
    }
    global_changes = [name for name, value in current_global.items() if stored.get("global", {}).get(name) != value]
    stale: set[str] = set()
    if global_changes:
        for chapter in chapters:
            stale.add(chapter)
            causes[chapter].extend(f"locale {name} hash changed" for name in global_changes)
    index = rebuild_indexes(root)
    for chapter in chapters:
        source = root / "books" / book_id / "manuscript" / "chapters" / f"{chapter}.md"
        if stored.get("source", {}).get(chapter) != _file_hash(source):
            stale.add(chapter)
            causes[chapter].append("source hash changed")
        contract = _read_json(root / "books" / book_id / "chapters" / f"{chapter}.json")
        for block_id in contract.get("imports", []):
            current = index["blocks"].get(block_id, {}).get("hash")
            if stored.get("canon", {}).get(chapter, {}).get(block_id) != current:
                stale.add(chapter)
                causes[chapter].append(f"canon import changed: {block_id}")
    boundary_audit: list[str] = []
    if stale and not global_changes:
        first = min(chapters.index(chapter) for chapter in stale)
        boundary_audit = [chapter for chapter in chapters[first + 1:] if chapter not in stale]
        for chapter in boundary_audit:
            causes[chapter].append(f"prior translated boundary may change after {chapters[first]}")
    state["current"] = not stale
    state["status"] = "current" if not stale else "stale"
    state["stale_prose"] = sorted(stale, key=chapters.index)
    state["boundary_audit"] = boundary_audit
    state["stale_causes"] = {chapter: values for chapter, values in causes.items() if values}
    _write_json(state_path, state)
    return {
        "book": book_id,
        "locale": canonical,
        "stale_prose": state["stale_prose"],
        "boundary_audit": boundary_audit,
        "causes": state["stale_causes"],
    }


def converge_translation_boundaries(
    project: Path | str,
    book_id: str,
    locale: str,
    *,
    changed_chapter: str,
    recomputed: dict[str, str],
) -> dict[str, object]:
    root = _project_root(project)
    canonical = _canonical_locale(locale)
    state_path = root / "books" / book_id / "translations" / canonical / "state.yaml"
    state = _read_json(state_path)
    chapters = list(state.get("completed_chapters", []))
    if changed_chapter not in chapters:
        raise BookForgeError(f"Unknown completed translated chapter: {changed_chapter}")
    stale = []
    boundary_audit = []
    index = chapters.index(changed_chapter)
    for position in range(index, len(chapters)):
        chapter = chapters[position]
        stale.append(chapter)
        if position == len(chapters) - 1:
            break
        if chapter not in recomputed:
            boundary_audit.append(chapters[position + 1])
            break
        supplied = recomputed[chapter]
        new_hash = supplied if re.fullmatch(r"[0-9a-f]{64}", supplied) else _sha256_bytes(supplied.encode())
        old_hash = state.get("boundary_hashes", {}).get(chapter)
        if new_hash == old_hash:
            break
    state["current"] = False
    state["status"] = "stale"
    state["stale_prose"] = stale
    state["boundary_audit"] = boundary_audit
    state["stale_causes"] = {
        chapter: ["direct input changed" if chapter == changed_chapter else f"prior boundary changed after {chapters[chapters.index(chapter) - 1]}"]
        for chapter in stale
    }
    _write_json(state_path, state)
    return {"book": book_id, "locale": canonical, "stale_prose": stale, "boundary_audit": boundary_audit, "causes": state["stale_causes"]}


def generate_audit_jobs(
    project: Path | str,
    *,
    book_id: str | None = None,
    relation_id: str | None = None,
    continuity_id: str | None = None,
    override: bool = False,
) -> list[dict[str, object]]:
    root = _project_root(project)
    books = {str(book["id"]): book for book in list_books(root)}
    relations_path = root / "universe" / "relations.yaml"
    relations = _read_json(relations_path).get("relations", [])
    jobs = []
    for relation in relations:
        endpoints = list(relation.get("endpoints", []))
        if relation_id and relation["id"] != relation_id:
            continue
        if book_id and book_id not in endpoints:
            continue
        if continuity_id and not any(books.get(endpoint, {}).get("continuity") == continuity_id for endpoint in endpoints):
            continue
        relation_hash = _sha256_bytes(_json_bytes(relation))
        jobs.append(
            {
                "id": f"JOB-{relation['id']}",
                "kind": "crossover-obligation" if relation["type"] == "crossover" else "relation-boundary",
                "books": endpoints,
                "relation": relation,
                "imports": [item["block"] for item in relation.get("imports", [])],
                "evidence": [{"location": f"universe/relations.yaml#{relation['id']}", "hash": relation_hash}],
            }
        )
    entity_books: dict[str, list[tuple[str, str, str]]] = {}
    for current_book in ([] if relation_id else books.values()):
        if book_id and current_book["id"] != book_id:
            continue
        if continuity_id and current_book["continuity"] != continuity_id:
            continue
        state_path = root / "books" / str(current_book["id"]) / "state.yaml"
        state = _read_json(state_path)
        for consequence in state.get("consequences", []):
            for entity in consequence.get("entities", []):
                entity_books.setdefault(str(entity), []).append((str(current_book["id"]), str(consequence.get("fact", "")), _file_hash(state_path) or ""))
    for entity, appearances in sorted(entity_books.items()):
        unique_books = []
        for appearance in appearances:
            if appearance[0] not in unique_books:
                unique_books.append(appearance[0])
        if len(unique_books) < 2:
            continue
        digest = hashlib.sha256(entity.encode()).hexdigest()[:8].upper()
        jobs.append(
            {
                "id": f"JOB-ENTITY-{digest}",
                "kind": "entity-transition",
                "entity": entity,
                "books": unique_books,
                "facts": [{"book": book, "fact": fact} for book, fact, _ in appearances],
                "imports": [],
                "evidence": [{"location": f"books/{book}/state.yaml", "hash": hash_value} for book, _, hash_value in appearances],
            }
        )
    events = _read_json(root / "universe" / "timeline" / "events.yaml").get("events", [])
    for event in ([] if relation_id else events):
        event_books = list(event.get("books", []))
        if len(event_books) > 1 and (not book_id or book_id in event_books):
            jobs.append(
                {
                    "id": f"JOB-TIMELINE-{event['id']}",
                    "kind": "timeline-overlap",
                    "books": event_books,
                    "event": event,
                    "imports": [],
                    "evidence": [{"location": f"universe/timeline/events.yaml#{event['id']}", "hash": _sha256_bytes(_json_bytes(event))}],
                }
            )
    return sorted(jobs, key=lambda job: str(job["id"]))


AUDIT_FINDING_FIELDS = ("id", "severity", "issue", "evidence", "repair_scope")


def _validate_audit_output(value: dict[str, object]) -> list[dict[str, object]]:
    """The findings the engine can use, with the rest set aside in `value`.

    A row it cannot use is not fatal. An audit of thirty-three completed passes
    died on a finding that had an id, a severity, an issue and evidence, lacked
    only `repair_scope`, and whose text said nothing was wrong — and the driver
    retried it twice more. The same shape arrived earlier as evidence that would
    not resolve and as a promise id the engine had handed out, each fixed where
    it bit. Set aside and recorded, the run reaches its verdict on the rows the
    engine could bind, and the ones it could not are written to `unverifiable`
    on the same record with the citations that did not resolve.

    A response that is not a findings list at all still raises. That is not a bad
    row; it is not an answer.
    """
    findings = value.get("findings")
    if not isinstance(findings, list):
        raise BookForgeError("Audit output has no findings list")
    usable: list[dict[str, object]] = []
    for finding in findings:
        if not isinstance(finding, dict):
            _set_aside(value, {"row": finding}, "the row is not an object")
            continue
        missing = [field for field in AUDIT_FINDING_FIELDS if field not in finding]
        if missing:
            _set_aside(value, finding, f"missing {', '.join(missing)}")
            continue
        if finding["severity"] not in {"blocking", "warning", "note"}:
            _set_aside(value, finding, f"severity {finding['severity']!r} is not one the engine knows")
            continue
        if not isinstance(finding["evidence"], list) or not finding["evidence"]:
            _set_aside(value, finding, "no evidence")
            continue
        bad = [
            evidence for evidence in finding["evidence"]
            if not isinstance(evidence, dict) or not evidence.get("location")
            or not re.fullmatch(r"[0-9a-f]{64}", str(evidence.get("hash", "")))
        ]
        if bad:
            _set_aside(value, finding, "evidence without a stable location and SHA-256")
            continue
        usable.append(finding)
    return usable


def _set_aside(value: dict[str, object], finding: object, why: str) -> None:
    """Keep a row the engine cannot use, and say why, so a person can read it."""
    rows = value.setdefault("unverifiable", [])
    if isinstance(rows, list):
        row = dict(finding) if isinstance(finding, dict) else {"row": finding}
        rows.append({**row, "set_aside": why})


_ENGAGEMENT_CLOCK = re.compile(
    r"\b(deadline|days?|nights?|hours?|minutes?|cycles?|weeks?|countdown|clock|vote|window|due|before dawn|until)\b",
    re.IGNORECASE,
)
_ENGAGEMENT_WANT = _BEAT_WANT


def _engagement_chapter_entries(root: Path, book_id: str) -> list[tuple[str, dict[str, object]]]:
    book_directory = root / "books" / book_id
    if not book_directory.is_dir():
        raise BookForgeError(f"Unknown book: {book_id}")
    entries: list[tuple[str, dict[str, object]]] = []
    for path in sorted((book_directory / "chapters").glob("CH-*.json")):
        row = _read_json(path)
        entries.append((str(row.get("id") or path.stem), row))

    def sort_key(entry: tuple[str, dict[str, object]]) -> tuple[int, int, str]:
        order = entry[1].get("order")
        if isinstance(order, int) and not isinstance(order, bool):
            return (0, order, entry[0])
        if isinstance(order, str) and order.isdigit():
            return (0, int(order), entry[0])
        return (1, 0, entry[0])

    return sorted(entries, key=sort_key)


def _engagement_turn_kind(row: dict[str, object]) -> str | None:
    turn = row.get("turn")
    if isinstance(turn, dict) and isinstance(turn.get("kind"), str):
        return str(turn["kind"])
    return None


def _engagement_beats_text(row: dict[str, object]) -> str:
    beats = row.get("beats")
    if not isinstance(beats, list):
        return ""
    return "\n".join(str(beat) for beat in beats)


def _engagement_opening_words(row: dict[str, object]) -> tuple[str, ...] | None:
    beats = row.get("beats")
    if not isinstance(beats, list) or not beats:
        return None
    words: list[str] = []
    for token in re.split(r"\s+", str(beats[0]).strip()):
        cleaned = re.sub(r"[^\w]", "", token.lower())
        if cleaned:
            words.append(cleaned)
        if len(words) == 3:
            break
    return tuple(words) if len(words) == 3 else None


def audit_engagement(project: Path | str, book_id: str) -> dict[str, object]:
    """Read a book's chapter contracts for pacing faults, with no model call.

    This pass only reads `books/BOOK-NNNN/chapters/CH-NNNN.json`; it creates no
    task, run or receipt and writes nothing under `.book-forge/`."""
    root = _project_root(project)
    entries = _engagement_chapter_entries(root, book_id)
    rows = [(chapter_id, row, _chapter_engagement_status(row)) for chapter_id, row in entries]
    positions = {chapter_id: index for index, (chapter_id, _row, _status) in enumerate(rows)}
    raw_findings: list[tuple[int, str, int, dict[str, object]]] = []
    sequence = 0

    def add(code: str, severity: str, chapter: str, message: str) -> None:
        nonlocal sequence
        sequence += 1
        raw_findings.append((
            positions[chapter],
            code,
            sequence,
            {"code": code, "severity": severity, "chapter": chapter, "message": message},
        ))

    for chapter_id, row, status in rows:
        if status == "invalid":
            for field_name in _chapter_engagement_missing_fields(row):
                add("engagement.missing-field", "blocking", chapter_id, f"{chapter_id} is missing {field_name}")
            if row.get("chapter_kind"):
                add(
                    "engagement.missing-field",
                    "blocking",
                    chapter_id,
                    f"{chapter_id} has chapter_kind {row.get('chapter_kind')!r} but no valid exempt_reason",
                )
        for problem in _beat_shape_problems(row.get("beats")):
            add("engagement.beat-shape", "blocking", chapter_id, f"{chapter_id}: {problem}")
        beats = row.get("beats")
        if isinstance(beats, list):
            long_beats = [beat for beat in beats if len(str(beat)) > _MAX_BEAT_CHARACTERS]
            if long_beats:
                add(
                    "engagement.long-beat",
                    "warning",
                    chapter_id,
                    f"{chapter_id} has {len(long_beats)} beat(s) longer than {_MAX_BEAT_CHARACTERS} characters",
                )
        terms_problems = _new_terms_problems(row.get("new_terms"))
        if terms_problems:
            add(
                "engagement.too-many-terms",
                "warning",
                chapter_id,
                f"{chapter_id}: " + "; ".join(terms_problems),
            )

    non_exempt = [(chapter_id, row) for chapter_id, row, status in rows if status != "exempt"]
    for index in range(2, len(non_exempt)):
        window = non_exempt[index - 2:index + 1]
        kinds = [_engagement_turn_kind(row) for _chapter_id, row in window]
        if kinds[0] is not None and kinds[0] == kinds[1] == kinds[2]:
            first_id, second_id, third_id = (chapter_id for chapter_id, _row in window)
            add(
                "engagement.turn-run",
                "blocking",
                third_id,
                f"{first_id}, {second_id} and {third_id} all turn on {kinds[0]}",
            )

    opening = non_exempt[:3]
    if len(opening) == 3 and not any(
        _ENGAGEMENT_CLOCK.search(
            "\n".join(
                [str(row.get(key)) for key in ("want", "obstacle") if isinstance(row.get(key), str)]
                + [_engagement_beats_text(row)]
            )
        )
        for _chapter_id, row in opening
    ):
        first_id = opening[0][0]
        add("engagement.no-clock", "warning", first_id, f"{first_id} opens without a clock in want, obstacle or beats")

    opening_groups: dict[tuple[str, ...], list[str]] = {}
    for chapter_id, row, _status in rows:
        words = _engagement_opening_words(row)
        if words is not None:
            opening_groups.setdefault(words, []).append(chapter_id)
    for words, chapter_ids in opening_groups.items():
        for chapter_id in chapter_ids[2:]:
            add(
                "engagement.repeated-opening",
                "warning",
                chapter_id,
                f"{chapter_id} opens with the same three words as earlier chapters: {' '.join(words)}",
            )

    for chapter_id, row, _status in rows:
        count = len(_ENGAGEMENT_WANT.findall(_engagement_beats_text(row)))
        if count > 1:
            add(
                "engagement.wants-in-beats",
                "warning",
                chapter_id,
                f"{chapter_id} uses want {count} times in its beats",
            )

    raw_findings.sort(key=lambda item: (item[0], item[1], item[2]))
    findings = [finding for _position, _code, _sequence, finding in raw_findings]
    summary = {"blocking": 0, "warning": 0, "ok": 0, "exempt": 0, "invalid": 0}
    for finding in findings:
        summary[str(finding["severity"])] += 1
    for _chapter_id, _row, status in rows:
        summary[status] += 1
    return {
        "book": book_id,
        "kind": "engagement",
        "chapters": [
            {"id": chapter_id, "status": status, "turn_kind": _engagement_turn_kind(row)}
            for chapter_id, row, status in rows
        ],
        "findings": findings,
        "summary": summary,
    }


def audit_continuity(
    project: Path | str,
    *,
    book_id: str | None = None,
    relation_id: str | None = None,
    continuity_id: str | None = None,
    max_jobs: int = 8,
    override: bool = False,
    provider=None,
) -> dict[str, object]:
    root = _project_root(project)
    if not 1 <= max_jobs <= 8:
        raise BookForgeError("Audit waves must contain between one and eight jobs")
    candidates = generate_audit_jobs(root, book_id=book_id, relation_id=relation_id, continuity_id=continuity_id, override=override)
    if len(candidates) > 20 and not override:
        raise BookForgeError(f"Audit has {len(candidates)} candidates; rerun with a manifest-recorded override")
    if override:
        _write_json(root / ".book-forge" / "audit-overrides.json", {"schema": 1, "candidate_count": len(candidates), "max_jobs": max_jobs, "scope": {"book": book_id, "relation": relation_id, "continuity": continuity_id}})
    runner = provider or run_opencode_role
    audit_id = f"AUD-{_sha256_bytes(_json_bytes([job['id'] for job in candidates]))[:10].upper()}"
    all_findings = []
    calls = 0
    jobs_run = []
    for job in candidates[:max_jobs]:
        task_id = f"AUDIT-{job['id']}"
        output_path = f"universe/audits/{audit_id}/{job['id']}.json"
        plan = _load_plan(root)
        if not any(task["id"] == task_id for task in plan["tasks"]):
            add_task(root, task_id, "canon-auditor", priority=90, outputs=[output_path])
        last_error = ""
        for attempt_number in (1, 2):
            capsule = {"job": job}
            if last_error:
                capsule["repair"] = last_error
            envelope = build_envelope(
                root,
                role="canon-auditor",
                task_capsule=capsule,
                imports=list(job.get("imports", [])),
                state={},
                tools=[],
                max_output_tokens=3000,
            )
            claim = claim_task(root, task_id, request_hash=str(envelope["hash"]))
            result = runner("canon-auditor", envelope, Path(claim["capsule"]).parent)
            calls += 1
            mark_provider_accepted(root, claim["attempt"], str(result["session_id"]))
            try:
                value = _parse_contract_json(str(result["text"]))
                findings = _validate_audit_output(value)
            except BookForgeError as exc:
                last_error = str(exc)
                _set_attempt_failure(root, claim["attempt"], block=attempt_number == 2, reason=last_error)
                if attempt_number == 2:
                    raise BookForgeError(f"Audit job {job['id']} blocked after repair: {last_error}") from exc
                continue
            record = {"schema": 1, "audit": audit_id, "job": job, "findings": findings}
            manifest = stage_outputs(root, claim["attempt"], {output_path: _json_bytes(record)})
            record_execution(
                root,
                claim["attempt"],
                claim["fence"],
                output_hash=_sha256_bytes(_json_bytes(manifest)),
                telemetry=_provider_telemetry(result, envelope, attempt_number),
            )
            promote_task(root, claim["attempt"], claim["fence"])
            all_findings.extend(findings)
            jobs_run.append(job["id"])
            for finding in findings:
                if finding["severity"] in {"blocking", "warning"}:
                    repair_id = f"REPAIR-{re.sub(r'[^A-Z0-9-]', '-', str(finding['id']).upper())}"
                    plan = _load_plan(root)
                    if not any(task["id"] == repair_id for task in plan["tasks"]):
                        add_task(root, repair_id, "reviser", deps=[task_id], priority=95, inputs=list(finding.get("repair_scope", [])))
            break
    return {"audit": audit_id, "candidate_count": len(candidates), "jobs": jobs_run, "calls": calls, "findings": all_findings}


def _normalize_text(value: str) -> str:
    return unicodedata.normalize("NFC", value.replace("\r\n", "\n").replace("\r", "\n")).rstrip() + "\n"


def assemble_edition(project: Path | str, book_id: str, language: str, draft: bool = False) -> dict[str, object]:
    root = _project_root(project)
    canonical = _canonical_locale(language)
    config = _read_json(root / "book-forge.yaml")
    source_language = _canonical_locale(str(config["source_language"]))
    book = next((item for item in list_books(root) if item["id"] == book_id), None)
    if not book:
        raise BookForgeError(f"Unknown book: {book_id}")
    contracts = sorted((root / "books" / book_id / "chapters").glob("CH-*.json"))
    expected = [path.stem for path in contracts]
    if not expected:
        raise BookForgeError("Publication refused: the book has no chapter contracts")
    translated = canonical != source_language
    metadata = None
    # Draft mode: export whatever chapters are currently available for review
    export_chapters: list[str] = expected
    if translated:
        locale_root = root / "books" / book_id / "translations" / canonical
        locale_config_path = locale_root / "locale.yaml"
        state_path = locale_root / "state.yaml"
        metadata_path = locale_root / "metadata.yaml"
        if not all(path.is_file() for path in (locale_config_path, state_path, metadata_path)):
            raise BookForgeError("Publication refused: requested translation workspace is missing or incomplete")
        locale_config = _read_json(locale_config_path)
        state = _read_json(state_path)
        metadata = _read_json(metadata_path)
        if (
            locale_config.get("book") != book_id
            or _canonical_locale(str(locale_config.get("locale", ""))) != canonical
            or _canonical_locale(str(metadata.get("locale", ""))) != canonical
            or _canonical_locale(str(state.get("locale", ""))) != canonical
        ):
            raise BookForgeError("Publication refused: locale workspace contains mixed identity or language metadata")
        if draft:
            completed = state.get("completed_chapters") or []
            if not isinstance(completed, list) or not completed:
                raise BookForgeError("Draft publication refused: no completed chapters available for review")
            # A chapter the book does not have must never publish. Its *position*,
            # though, is the outline's business and not the log's: `completed_chapters`
            # records when a chapter finished, and a chapter refused once and retried
            # finishes late — which is what setting a chapter aside and carrying on
            # was built to allow. Landfall's Italian read `… CH-0009, CH-0011,
            # CH-0007, CH-0010 …` and was refused for it, on a state the engine's own
            # retry produces routinely.
            if not all(ch in expected for ch in completed):
                raise BookForgeError("Draft publication refused: completed chapters contain unknown chapter")
            export_chapters = [str(ch) for ch in expected if ch in set(completed)]
            manuscript_root = locale_root / "chapters"
        else:
            if (
                state.get("status") != "current"
                or state.get("current") is not True
                or state.get("stale_prose")
                or state.get("boundary_audit")
                or state.get("completed_chapters") != expected
            ):
                raise BookForgeError("Publication refused: translation is stale, incomplete, or awaiting a boundary audit")
            manuscript_root = locale_root / "chapters"
    else:
        state = _read_json(root / "books" / book_id / "state.yaml")
        if draft:
            closed = state.get("closed_chapters") or []
            if not isinstance(closed, list) or not closed:
                raise BookForgeError("Draft publication refused: no closed chapters available for review (write at least one chapter)")
            # The same reading the translated branch above already takes: the log
            # records when a chapter closed, and a chapter rewritten after the book
            # moved on closes last. `reset --chapter` makes that ordinary rather than
            # rare — landfall's read `CH-0004 … CH-0017, CH-0001, CH-0002, CH-0003`
            # after the first three were redone. A chapter the book does not have is
            # still refused; where a chapter sits is the outline's business.
            if not all(ch in expected for ch in closed):
                raise BookForgeError("Draft publication refused: closed chapters contain unknown chapter")
            export_chapters = [str(ch) for ch in expected if ch in set(closed)]
            manuscript_root = root / "books" / book_id / "manuscript" / "chapters"
        else:
            if state.get("closed_chapters") != expected:
                raise BookForgeError("Publication refused: source chapters are incomplete, stale, or out of order")
            manuscript_root = root / "books" / book_id / "manuscript" / "chapters"
    present = [path.stem for path in sorted(manuscript_root.glob("CH-*.md"))]
    if draft:
        if export_chapters != present:
            raise BookForgeError(f"Draft publication refused: expected {export_chapters} but found {present} on disk")
    else:
        if expected != present:
            raise BookForgeError("Publication refused: edition chapters are missing, extra, or out of order")
    registry = _artifact_registry(root)
    if not translated and not draft and registry.get("artifacts"):
        try:
            stale = reconcile_artifacts(root)
        except BookForgeError as exc:
            raise BookForgeError(f"Publication refused by artifact currentness: {exc}") from exc
        source_ids = {f"SOURCE-{book_id}-{chapter}" for chapter in expected}
        if source_ids & set(stale):
            raise BookForgeError("Publication refused: source chapter artifact is stale")
    chapters = []
    input_hashes = {}
    # A chapter promoted before M108 may still carry spaced em dashes; the source
    # edition sets them as the book does. A translation keeps its locale's own.
    closed_dashes = not translated and _asks_american_spelling(config)
    for chapter_id in export_chapters:
        path = manuscript_root / f"{chapter_id}.md"
        text_value = _normalize_text(path.read_text(encoding="utf-8"))
        contract_path = root / "books" / book_id / "chapters" / f"{chapter_id}.json"
        contract = _read_json(contract_path) if contract_path.is_file() else {}
        # The number is the edition's, never the prose's: the format can change
        # without touching a manuscript, and a translation inherits it unretranslated.
        number = int(contract.get("order") or len(chapters) + 1)
        markdown = _close_spaced_dashes(text_value) if closed_dashes else text_value
        chapters.append({"id": chapter_id, "number": number, "title": next((line[2:].strip() for line in text_value.splitlines() if line.startswith("# ")), chapter_id), "markdown": markdown})
        input_hashes[str(path.relative_to(root))] = _sha256_bytes(text_value.encode())
    if translated:
        for name in ("locale.yaml", "metadata.yaml", "state.yaml", "style.md", "glossary.md"):
            path = locale_root / name
            input_hashes[str(path.relative_to(root))] = _file_hash(path)
        title = str(metadata.get("title", "")).strip()
        if not title:
            raise BookForgeError("Publication refused: localized title is missing")
    else:
        book_path = root / "books" / book_id / "book.yaml"
        input_hashes[f"books/{book_id}/book.yaml"] = _file_hash(book_path)
        title = str(book["title"])
    identity = str(uuid.uuid5(uuid.NAMESPACE_URL, f"book-forge:{config['universe']}:{book_id}:{canonical}:edition"))
    assembly = {
        "schema": 1,
        "universe": config["universe"],
        "book": book_id,
        "title": title,
        # The project's author, unless this book names one. A universe can hold books
        # by different hands — a collection, an anthology, a pseudonym for one of them
        # — and four editions have shipped from here with no author at all because
        # the project-level field was the only one and nobody had a reason to set it
        # for the whole universe.
        "author": str(book.get("author") or config.get("author") or ""),
        "language": canonical,
        "identifier": identity,
        "source_epoch": 946684800,
        "chapters": chapters,
        "input_hashes": dict(sorted(input_hashes.items())),
    }
    assembly["hash"] = _sha256_bytes(_json_bytes(assembly))
    return assembly


def _edition_dependencies(root: Path, assembly: dict[str, object]) -> list[str]:
    book_id = str(assembly["book"])
    language = str(assembly["language"])
    source_language = _canonical_locale(str(_read_json(root / "book-forge.yaml")["source_language"]))
    translated = language != source_language
    chapter_ids = [str(chapter["id"]) for chapter in assembly["chapters"]]
    # Go through the shared specs: registering here with only a path is what left
    # rows carrying no dependencies, which can never be invalidated.
    if translated:
        _ensure_translation_artifacts(root, book_id, language, chapter_ids)
    else:
        for chapter_id in chapter_ids:
            _ensure_artifact(root, *_source_chapter_artifact(root, book_id, chapter_id))
    dependencies = []
    for chapter_id in chapter_ids:
        if translated:
            dependencies.append(f"TRANSLATION-{book_id}-{chapter_id}-{language}")
        else:
            dependencies.append(f"SOURCE-{book_id}-{chapter_id}")
    return dependencies


def _edition_stem(assembly: dict[str, object]) -> str:
    """Name an edition after the book and its language, not after the id.

    `BOOK-0001.draft.pdf` says nothing to whoever opens or receives the file, and
    two languages differ only by a path segment."""
    folded = unicodedata.normalize("NFKD", str(assembly.get("title") or ""))
    ascii_only = "".join(ch for ch in folded if not unicodedata.combining(ch))
    slug = re.sub(r"[^A-Za-z0-9]+", "-", ascii_only).strip("-").lower()
    return f"{slug or str(assembly['book']).lower()}-{assembly['language']}"


# Emphasis as the manuscript writes it (M107): the editor's PDF printed an
# italic title with its asterisks. An opening mark is followed by something other
# than a space and a closing one preceded by it, so a lone `*` in prose opens
# nothing; the span holds no asterisk, so `***bold italic***` nests.
MARKUP_STRONG = re.compile(r"\*\*(?=\S)([^*]+?)(?<=\S)\*\*")
MARKUP_EMPHASIS = re.compile(r"\*(?=\S)([^*]+?)(?<=\S)\*")


def _inline_xhtml(text: str) -> str:
    """`text` escaped, with `**strong**` and `*emphasis*` set as tags."""
    escaped = html.escape(text)
    return MARKUP_EMPHASIS.sub(r"<em>\1</em>", MARKUP_STRONG.sub(r"<strong>\1</strong>", escaped))


def _markup_plain(text: str) -> str:
    """`text` without its emphasis marks, where a tag cannot go: a navigation label, a document title."""
    return MARKUP_EMPHASIS.sub(r"\1", MARKUP_STRONG.sub(r"\1", text))


def _markdown_xhtml(markdown: str) -> str:
    blocks = re.split(r"\n\s*\n", markdown.strip())
    rendered = []
    for block in blocks:
        stripped = block.strip()
        if stripped == "***":
            rendered.append('<p class="scene-break">* * *</p>')
        elif stripped.startswith("# "):
            rendered.append(f"<h1>{_inline_xhtml(stripped[2:].strip())}</h1>")
        elif stripped.startswith("## "):
            rendered.append(f"<h2>{_inline_xhtml(stripped[3:].strip())}</h2>")
        else:
            rendered.append(f"<p>{_inline_xhtml(' '.join(line.strip() for line in stripped.splitlines()))}</p>")
    return "\n".join(rendered)


def _chapter_number_html(chapter: dict[str, object]) -> str:
    """The chapter's number as an element of the edition, styled by the templates."""
    number = chapter.get("number")
    return f'<p class="chapter-number">{html.escape(str(number))}</p>' if number else ""


def _print_safe(text: str) -> str:
    # The regular print font (Noto Serif) has no glyph for U+2212 MINUS SIGN,
    # so the PDF export uses U+2013 EN DASH, which the font carries.
    return text.replace("−", "–")


def _xhtml_document(title: str, language: str, body: str, *, nav: bool = False) -> bytes:
    nav_namespace = ' xmlns:epub="http://www.idpf.org/2007/ops"' if nav else ""
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        f'<html xmlns="http://www.w3.org/1999/xhtml"{nav_namespace} xml:lang="{html.escape(language)}" lang="{html.escape(language)}">\n'
        f'<head><title>{html.escape(title)}</title><link rel="stylesheet" type="text/css" href="styles/epub.css"/></head>\n'
        f"<body>{body}</body></html>\n"
    ).encode()


def _epub_members(assembly: dict[str, object]) -> list[tuple[str, bytes]]:
    chapters = assembly["chapters"]
    chapter_items = []
    spine_items = []
    nav_items = []
    ncx_points: list[str] = []
    members: list[tuple[str, bytes]] = [
        ("mimetype", b"application/epub+zip"),
        (
            "META-INF/container.xml",
            b'<?xml version="1.0" encoding="utf-8"?>\n<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>\n',
        ),
    ]
    for index, chapter in enumerate(chapters, start=1):
        filename = f"chapter-{index:04d}.xhtml"
        chapter_items.append(f'<item id="chapter-{index:04d}" href="{filename}" media-type="application/xhtml+xml"/>')
        spine_items.append(f'<itemref idref="chapter-{index:04d}"/>')
        number = html.escape(str(chapter.get("number", "")))
        label = f'{number}. {html.escape(_markup_plain(str(chapter["title"])))}'
        nav_items.append(f'<li><a href="{filename}">{label}</a></li>')
        # EPUB 2 navigation as well: an EPUB 3 is valid with the XHTML nav alone, but
        # every Adobe RMSDK reader — Kobo, PocketBook, Nook, Sony, Digital Editions —
        # reads the NCX, and stalls without it.
        ncx_points.append(
            f'<navPoint id="navPoint-{index}" playOrder="{index}">'
            f'<navLabel><text>{label}</text></navLabel><content src="{filename}"/></navPoint>'
        )
        members.append((f"OEBPS/{filename}", _xhtml_document(_markup_plain(str(chapter["title"])), str(assembly["language"]), _chapter_number_html(chapter) + _markdown_xhtml(str(chapter["markdown"])))))
    modified = "2000-01-01T00:00:00Z"
    opf = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="book-id" xml:lang="{lang}">'
        '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
        '<dc:identifier id="book-id">urn:uuid:{identifier}</dc:identifier><dc:title>{title}</dc:title>'
        '<dc:language>{lang}</dc:language>{creator}'
        '<meta property="dcterms:modified">{modified}</meta></metadata>'
        '<manifest><item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>'
        '<item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>'
        '<item id="css" href="styles/epub.css" media-type="text/css"/>{items}</manifest>'
        '<spine toc="ncx">{spine}</spine></package>\n'
    ).format(
        lang=html.escape(str(assembly["language"])),
        identifier=assembly["identifier"],
        title=html.escape(str(assembly["title"])),
        creator=f'<dc:creator>{html.escape(str(assembly["author"]))}</dc:creator>' if str(assembly.get("author") or "").strip() else "",
        modified=modified,
        items="".join(chapter_items),
        spine="".join(spine_items),
    ).encode()
    nav_body = f'<nav epub:type="toc" id="toc"><h1>Contents</h1><ol>{"".join(nav_items)}</ol></nav>'
    css = (Path(__file__).resolve().parents[1] / "assets" / "publication" / "epub.css").read_bytes()
    members.extend(
        [
            ("OEBPS/content.opf", opf),
            (
                "OEBPS/toc.ncx",
                (
                    '<?xml version="1.0" encoding="utf-8"?>\n'
                    '<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1" xml:lang="{lang}">'
                    '<head><meta name="dtb:uid" content="urn:uuid:{identifier}"/><meta name="dtb:depth" content="1"/>'
                    '<meta name="dtb:totalPageCount" content="0"/><meta name="dtb:maxPageNumber" content="0"/></head>'
                    '<docTitle><text>{title}</text></docTitle><navMap>{points}</navMap></ncx>\n'
                ).format(
                    lang=html.escape(str(assembly["language"])),
                    identifier=assembly["identifier"],
                    title=html.escape(str(assembly["title"])),
                    points="".join(ncx_points),
                ).encode(),
            ),
            ("OEBPS/nav.xhtml", _xhtml_document("Contents", str(assembly["language"]), nav_body, nav=True)),
            ("OEBPS/styles/epub.css", css),
        ]
    )
    first = members[:2]
    rest = sorted(members[2:], key=lambda item: item[0])
    return first + rest


def _deterministic_zip(members: list[tuple[str, bytes]]) -> bytes:
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_STORED, strict_timestamps=True) as archive:
        for name, value in members:
            info = zipfile.ZipInfo(name, date_time=(2000, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_STORED
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            info.extra = b""
            info.comment = b""
            archive.writestr(info, value)
    return output.getvalue()


def validate_epub(path: Path | str, *, expected_chapters: int) -> dict[str, object]:
    target = Path(path)
    try:
        with zipfile.ZipFile(target) as archive:
            infos = archive.infolist()
            if not infos or infos[0].filename != "mimetype" or infos[0].compress_type != zipfile.ZIP_STORED:
                raise BookForgeError("EPUB mimetype must be the first stored member")
            if archive.read("mimetype") != b"application/epub+zip":
                raise BookForgeError("EPUB mimetype content is invalid")
            if any(info.date_time != (2000, 1, 1, 0, 0, 0) for info in infos):
                raise BookForgeError("EPUB contains nondeterministic member timestamps")
            names = {info.filename for info in infos}
            opf = ET.fromstring(archive.read("OEBPS/content.opf"))
            namespace = {"opf": "http://www.idpf.org/2007/opf"}
            chapter_items = []
            for item in opf.findall(".//opf:item", namespace):
                href = item.attrib["href"]
                member = f"OEBPS/{href}"
                if member not in names:
                    raise BookForgeError(f"EPUB manifest target is missing: {href}")
                if item.attrib.get("id", "").startswith("chapter-"):
                    chapter_items.append(member)
            if len(chapter_items) != expected_chapters:
                raise BookForgeError("EPUB chapter completeness check failed")
            # Both navigations, or the Adobe RMSDK readers stall on the package.
            ncx_ids = {
                item.attrib.get("id")
                for item in opf.findall(".//opf:item", namespace)
                if item.attrib.get("media-type") == "application/x-dtbncx+xml"
            }
            spine = opf.find(".//opf:spine", namespace)
            if not ncx_ids or spine is None or spine.attrib.get("toc") not in ncx_ids:
                raise BookForgeError("EPUB has no spine-referenced NCX navigation")
            ncx = ET.fromstring(archive.read("OEBPS/toc.ncx"))
            points = ncx.findall(".//{http://www.daisy.org/z3986/2005/ncx/}navPoint")
            if len(points) != expected_chapters:
                raise BookForgeError("EPUB NCX navigation is incomplete")
            for member in chapter_items + ["OEBPS/nav.xhtml"]:
                ET.fromstring(archive.read(member))
    except (zipfile.BadZipFile, KeyError, ET.ParseError) as exc:
        raise BookForgeError(f"Invalid EPUB structure: {exc}") from exc
    return {"valid": True, "chapters": expected_chapters, "sha256": _file_hash(target)}


def _skill_commit() -> str:
    install_manifest = Path(__file__).resolve().parents[1] / "INSTALL-MANIFEST.json"
    if install_manifest.is_file():
        source_commit = str(_read_json(install_manifest).get("source_commit", ""))
        if re.fullmatch(r"[0-9a-f]{40}", source_commit):
            return source_commit
    result = subprocess.run(
        ["git", "-C", str(Path(__file__).resolve().parents[1]), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        check=False,
    )
    return result.stdout.strip() or "uncommitted"


def export_epub(project: Path | str, book_id: str, language: str, draft: bool = False) -> dict[str, object]:
    root = _project_root(project)
    assembly = assemble_edition(root, book_id, language, draft=draft)
    members = _epub_members(assembly)
    epub_bytes = _deterministic_zip(members)
    output_dir = root / "dist" / book_id / str(assembly["language"])
    output_dir.mkdir(parents=True, exist_ok=True)
    suffix = ".draft" if draft else ""
    output_path = output_dir / f"{_edition_stem(assembly)}{suffix}.epub"
    _write_bytes_atomic(output_path, epub_bytes)
    validation = validate_epub(output_path, expected_chapters=len(assembly["chapters"]))
    manifest = {
        "schema": 1,
        "format": "epub",
        "book": book_id,
        "language": assembly["language"],
        "identifier": assembly["identifier"],
        "source_epoch": assembly["source_epoch"],
        "assembly_hash": assembly["hash"],
        "input_hashes": assembly["input_hashes"],
        "toolchain": {"builder": "book-forge-stdlib-epub-v1", "python": f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"},
        "skill_commit": _skill_commit(),
        "output_sha256": validation["sha256"],
        "draft": draft,
        "partial": draft,
    }
    manifest_path = output_dir / f"{_edition_stem(assembly)}{suffix}.epub.manifest.json"
    _write_json(manifest_path, manifest)
    if draft:
        # Draft exports are for review only, not registered as final edition artifacts
        return {"path": str(output_path), "manifest": str(manifest_path), "sha256": validation["sha256"], "chapters": len(assembly["chapters"]), "model_calls": 0, "draft": True}
    dependencies = _edition_dependencies(root, assembly)
    registry = _artifact_registry(root)
    edition_id = f"EDITION-{book_id}-{assembly['language']}-EPUB"
    if edition_id not in registry["artifacts"]:
        register_artifact(root, edition_id, "epub-edition", path=output_path, dependencies=dependencies)
        registry = _artifact_registry(root)
    manifest_id = f"{edition_id}-MANIFEST"
    if manifest_id not in registry["artifacts"]:
        register_artifact(root, manifest_id, "publication-manifest", path=manifest_path, dependencies=[edition_id])
    return {"path": str(output_path), "manifest": str(manifest_path), "sha256": validation["sha256"], "chapters": len(assembly["chapters"]), "model_calls": 0}


# The italic faces set `*emphasis*` (M107), the bold one where a heading holds it.
# Without them WeasyPrint names a face "Oblique" and draws it upright, so the
# emphasis would be lost with its asterisks.
PDF_FONT_HASHES = {
    "regular": "9d7583b7dc9e812afd32a14280c5cac3160012efe50c8d08938f4fea266ff67f",
    "bold": "0af0ff2be8f84910fb21ec5fe1b6b7395e3073250502a334baf6ca2f860c88fe",
    "italic": "bc25600aa27cd409e1e5b3d86340df3a329bb860fcfbe57a03a95070b229e1b0",
    "bold-italic": "78a6d685e5690b7dcda0f336b689193afc03b6bab5cf18fc1a9ecc3aa0600059",
}
PDF_FONT_PATHS = {
    "regular": Path("/usr/share/fonts/truetype/noto/NotoSerif-Regular.ttf"),
    "bold": Path("/usr/share/fonts/truetype/noto/NotoSerif-Bold.ttf"),
    "italic": Path("/usr/share/fonts/truetype/noto/NotoSerif-Italic.ttf"),
    "bold-italic": Path("/usr/share/fonts/truetype/noto/NotoSerif-BoldItalic.ttf"),
}


def _verify_pdf_fonts(font_paths: dict[str, Path]) -> dict[str, str]:
    observed = {}
    for style, expected in PDF_FONT_HASHES.items():
        if style not in font_paths:
            raise BookForgeError(f"Pinned Noto Serif {style} font is not given")
        path = Path(font_paths[style])
        if not path.is_file():
            raise BookForgeError(f"Pinned Noto Serif font is missing: {path}")
        value = _file_hash(path)
        if value != expected:
            raise BookForgeError(f"Pinned Noto Serif {style} hash drifted: expected {expected}, found {value}")
        observed[style] = str(value)
    return observed


def _pdf_text_key(value: str, *, packed: bool = False) -> str:
    """Read a PDF the way a reader does, not the way pdftotext cuts it.

    Extraction breaks a line wherever the renderer wrapped and keeps the font's
    ligatures, so a raw substring check fails for every title long enough to wrap
    and every title containing ff, fi or fl. NFKC resolves the ligatures."""
    folded = unicodedata.normalize("NFKC", value).replace("\u00ad", "")
    if packed:
        return re.sub(r"\s+", "", folded)
    return re.sub(r"\s+", " ", folded).strip()


def _missing_pdf_titles(text: str, expected_titles: list[str]) -> list[str]:
    spaced_text, packed_text = _pdf_text_key(text), _pdf_text_key(text, packed=True)
    missing = []
    for title in expected_titles:
        if _pdf_text_key(title) in spaced_text:
            continue
        # A wrap can swallow the space around the break; compare without spaces
        # before calling a rendered title absent.
        if _pdf_text_key(title, packed=True) in packed_text:
            continue
        missing.append(title)
    return missing


def validate_pdf(path: Path | str, *, expected_titles: list[str]) -> dict[str, object]:
    target = Path(path)
    if not target.read_bytes().startswith(b"%PDF-"):
        raise BookForgeError("PDF signature is invalid")
    info = subprocess.run(["pdfinfo", "-box", str(target)], capture_output=True, text=True, check=False)
    size_match = re.search(r"Page size:\s+([0-9.]+) x ([0-9.]+) pts", info.stdout)
    if info.returncode != 0 or not size_match or abs(float(size_match.group(1)) - 419.53) > 1 or abs(float(size_match.group(2)) - 595.28) > 1:
        raise BookForgeError("PDF is unreadable or does not use A5 geometry")
    fonts = subprocess.run(["pdffonts", str(target)], capture_output=True, text=True, check=False)
    if fonts.returncode != 0:
        raise BookForgeError("PDF font table is unreadable")
    rows = [line for line in fonts.stdout.splitlines()[2:] if line.strip()]
    if not rows or not all("Book-Forge-Serif" in row for row in rows):
        raise BookForgeError("PDF contains an unexpected font family")
    for row in rows:
        parts = row.split()
        if len(parts) < 8 or parts[-5] != "yes" or parts[-3] != "yes":
            raise BookForgeError("PDF fonts must be embedded with Unicode maps")
    text_result = subprocess.run(["pdftotext", str(target), "-"], capture_output=True, text=True, check=False)
    if text_result.returncode != 0:
        raise BookForgeError("PDF text extraction failed")
    missing = _missing_pdf_titles(text_result.stdout, expected_titles)
    if missing:
        raise BookForgeError(f"PDF text validation failed; titles not found: {', '.join(missing)}")
    return {"valid": True, "sha256": _file_hash(target), "pages": next((line.split(":", 1)[1].strip() for line in info.stdout.splitlines() if line.startswith("Pages:")), None)}


def export_pdf(
    project: Path | str,
    book_id: str,
    language: str,
    *,
    font_paths: dict[str, Path] | None = None,
    draft: bool = False,
) -> dict[str, object]:
    root = _project_root(project)
    assembly = assemble_edition(root, book_id, language, draft=draft)
    selected_fonts = PDF_FONT_PATHS if font_paths is None else {key: Path(value) for key, value in font_paths.items()}
    font_hashes = _verify_pdf_fonts(selected_fonts)
    publication_root = Path(__file__).resolve().parents[1] / "assets" / "publication"
    toolchain = publication_root / "python"
    lock_path = toolchain / "uv.lock"
    renderer_path = toolchain / "render_pdf.py"
    css_path = publication_root / "pdf.css"
    if not all(path.is_file() for path in (lock_path, renderer_path, css_path)):
        raise BookForgeError("Pinned PDF publication toolchain is incomplete")
    renderer_assembly = {
        "hash": assembly["hash"],
        "language": assembly["language"],
        "title_html": html.escape(str(assembly["title"]), quote=True),
        "author_html": html.escape(str(assembly["author"]), quote=True),
        "chapters": [
            {"id": chapter["id"], "title": chapter["title"], "xhtml": _print_safe(f'<section id="{chapter["id"]}">{_chapter_number_html(chapter)}{_markdown_xhtml(str(chapter["markdown"]))}</section>')}
            for chapter in assembly["chapters"]
        ],
    }
    machine_dir = root / ".book-forge" / "publication"
    machine_dir.mkdir(parents=True, exist_ok=True)
    assembly_path = machine_dir / f"{assembly['hash']}.pdf-assembly.json"
    _write_json(assembly_path, renderer_assembly)
    output_dir = root / "dist" / book_id / str(assembly["language"])
    output_dir.mkdir(parents=True, exist_ok=True)
    suffix = ".draft" if draft else ""
    output_path = output_dir / f"{_edition_stem(assembly)}{suffix}.pdf"
    temporary_path = output_dir / f".{_edition_stem(assembly)}{suffix}.pdf.rendering"
    environment = dict(os.environ)
    environment.update({"TZ": "UTC", "LC_ALL": "C.UTF-8", "PYTHONHASHSEED": "0", "SOURCE_DATE_EPOCH": str(assembly["source_epoch"]), "UV_PYTHON": "3.13.12"})
    result = subprocess.run(
        [
            "uv",
            "run",
            "--locked",
            "--project",
            str(toolchain),
            "python",
            str(renderer_path),
            str(assembly_path),
            str(temporary_path),
            str(selected_fonts["regular"]),
            str(selected_fonts["bold"]),
            str(selected_fonts["italic"]),
            str(selected_fonts["bold-italic"]),
            str(css_path),
        ],
        capture_output=True,
        text=True,
        env=environment,
        check=False,
    )
    if result.returncode != 0 or not temporary_path.is_file():
        if temporary_path.exists():
            temporary_path.unlink()
        raise BookForgeError(f"Pinned PDF renderer failed: {result.stderr.strip()}")
    os.replace(temporary_path, output_path)
    _note_written(output_path)
    validation = validate_pdf(output_path, expected_titles=[_markup_plain(str(chapter["title"])) for chapter in assembly["chapters"]])
    toolchain_hashes = {
        "uv_lock": _file_hash(lock_path),
        "renderer": _file_hash(renderer_path),
        "css": _file_hash(css_path),
        "fonts": font_hashes,
    }
    manifest = {
        "schema": 1,
        "format": "pdf",
        "book": book_id,
        "language": assembly["language"],
        "identifier": assembly["identifier"],
        "source_epoch": assembly["source_epoch"],
        "assembly_hash": assembly["hash"],
        "input_hashes": assembly["input_hashes"],
        "toolchain": {"renderer": "weasyprint==69.0", "python": "3.13.12", "hashes": toolchain_hashes},
        "skill_commit": _skill_commit(),
        "output_sha256": validation["sha256"],
        "draft": draft,
        "partial": draft,
    }
    manifest_path = output_dir / f"{_edition_stem(assembly)}{suffix}.pdf.manifest.json"
    _write_json(manifest_path, manifest)
    if draft:
        return {"path": str(output_path), "manifest": str(manifest_path), "sha256": validation["sha256"], "chapters": len(assembly["chapters"]), "model_calls": 0, "draft": True}
    dependencies = _edition_dependencies(root, assembly)
    registry = _artifact_registry(root)
    edition_id = f"EDITION-{book_id}-{assembly['language']}-PDF"
    if edition_id not in registry["artifacts"]:
        register_artifact(root, edition_id, "pdf-edition", path=output_path, dependencies=dependencies)
        registry = _artifact_registry(root)
    manifest_id = f"{edition_id}-MANIFEST"
    if manifest_id not in registry["artifacts"]:
        register_artifact(root, manifest_id, "publication-manifest", path=manifest_path, dependencies=[edition_id])
    return {"path": str(output_path), "manifest": str(manifest_path), "sha256": validation["sha256"], "chapters": len(assembly["chapters"]), "model_calls": 0}


RESET_KEPT = (
    "universe canon",
    "books/<book>/book.yaml",
    "books/<book>/book-brief.json",
    "books/<book>/continuity.yaml",
    "books/<book>/translations/<locale>/{glossary,style,metadata}",
)


def _chapter_workspace(book: Path, directory: str, chapter: str) -> list[Path]:
    """One chapter's entries under a per-chapter working directory.

    The three directories name a chapter differently — `reviews/CH-0004` is a
    directory, `coldread-state/CH-0004.md` a file — so match the name itself and
    anything suffixed onto it rather than assuming either shape.
    """
    root = book / directory
    if not root.is_dir():
        return []
    return sorted(path for path in root.glob(f"{chapter}*") if path.name == chapter or path.name.startswith(f"{chapter}."))


def _reset_paths(root: Path, book_id: str, scope: str, locale: str | None = None, chapter: str | None = None) -> list[Path]:
    """Every derived path a reset removes, in the order it removes them."""
    book = root / "books" / book_id
    targets: list[Path] = []
    if scope == "translation":
        # Only what this locale derived. The manuscript it was translated from is
        # an input here, and re-translating five minutes of work must never cost
        # the hundred minutes that wrote the prose.
        pattern = f"translations/{locale}/chapters/{chapter}.md" if chapter else f"translations/{locale}/chapters/*.md"
        targets.extend(sorted(book.glob(pattern)))
        editions = root / "dist" / book_id / str(locale)
        targets.extend(sorted(path for path in editions.glob("*") if path.exists()))
        return targets
    if chapter:
        # One chapter and what was derived from it, in every language. The editions
        # go too: each one contains this chapter, so each one is now stale — and an
        # edition is minutes to rebuild against the hours the other chapters cost.
        source = book / "manuscript" / "chapters" / f"{chapter}.md"
        if source.exists():
            targets.append(source)
        targets.extend(sorted(book.glob(f"translations/*/chapters/{chapter}.md")))
        for directory in ("reviews", "work", "coldread-state"):
            targets.extend(_chapter_workspace(book, directory, chapter))
        editions = root / "dist" / book_id
        targets.extend(sorted(path for path in editions.glob("*") if path.exists()))
        return targets
    targets.extend(sorted(book.glob("manuscript/chapters/*.md")))
    targets.extend(sorted(book.glob("translations/*/chapters/*.md")))
    for directory in ("reviews", "work", "coldread-state"):
        targets.extend(sorted(path for path in (book / directory).glob("*") if path.exists()))
    editions = root / "dist" / book_id
    targets.extend(sorted(path for path in editions.glob("*") if path.exists()))
    if scope == "design":
        targets.extend(sorted(book.glob("chapters/*.json")))
        audit = book / "design-audit.json"
        if audit.is_file():
            targets.append(audit)
    return targets


def _task_names_chapter(task_id: str, chapter: str) -> bool:
    """Whether a task id carries this chapter as one of its segments.

    Substring matching is what a five-digit chapter would break, so the chapter
    has to sit between two dashes or end the id: `DRAFT-BOOK-0001-CH-0004`,
    `STYLE-BOOK-0001-CH-0004-<model>`, `TRANSLATE-BOOK-0001-CH-0004-it`.
    """
    return f"-{chapter}-" in task_id or task_id.endswith(f"-{chapter}")


def _reset_task_ids(plan: dict[str, object], book_id: str, scope: str, locale: str | None = None, chapter: str | None = None) -> list[str]:
    dropped = []
    for task in plan["tasks"]:
        task_id = str(task["id"])
        if book_id not in task_id:
            continue
        if chapter and not _task_names_chapter(task_id, chapter):
            continue
        if scope == "translation":
            # `TRANSLATE-<book>-<chapter>-<locale>`: this locale's translations and
            # nothing else, so a book translated into three languages loses one.
            if task_id.startswith("TRANSLATE-") and task_id.endswith(f"-{locale}"):
                dropped.append(task_id)
            continue
        if scope == "prose" and task_id.startswith(("DESIGN-", "AUDIT-")):
            continue
        dropped.append(task_id)
    return sorted(dropped)


def _forget_chapter_in_locale(state_path: Path, chapter: str) -> None:
    """Remove one chapter from a locale's state without disturbing the others.

    `boundary` is the end-state the next chapter is translated against, and it
    belongs to whichever chapter was translated last. Removing a chapter from the
    middle leaves it correct; removing the last one leaves it describing prose the
    locale no longer has, so it is cleared and the next translation starts from
    nothing — the same position chapter one is always in.
    """
    state = _read_json(state_path)
    completed = [str(item) for item in state.get("completed_chapters", [])]
    if chapter not in completed:
        return
    was_last = completed[-1] == chapter
    state["completed_chapters"] = [item for item in completed if item != chapter]
    state["boundary_hashes"] = {key: value for key, value in state.get("boundary_hashes", {}).items() if key != chapter}
    hashes = state.get("input_hashes")
    if isinstance(hashes, dict):
        for section in ("source", "canon"):
            recorded = hashes.get(section)
            if isinstance(recorded, dict):
                recorded.pop(chapter, None)
    if was_last:
        state["boundary"] = ""
    state["status"] = "in_progress" if state["completed_chapters"] else "empty"
    state["current"] = True
    _write_json(state_path, state)


@_step(lambda arguments: " ".join(str(value) for value in ("reset", arguments["book_id"], arguments["scope"], arguments["chapter"], arguments["locale"]) if value))
def reset_book(project: Path | str, book_id: str, *, scope: str = "prose", confirm: bool = False, locale: str | None = None, chapter: str | None = None) -> dict[str, object]:
    """Return a book to its pre-writing state without leaving the control plane
    claiming work whose output is gone.

    A hand-deleted manuscript leaves the plan reporting every DRAFT task as
    succeeded, so the writer is never re-run and the restart silently does
    nothing. Six registries move together here: the files, the plan, the book
    state, each translation workspace, the artifact registry and its derived
    views. Canon, the brief, the continuity and the locale aids are input and
    are never touched.

    `chapter` narrows `prose` and `translation` to one chapter, so a rule added
    after the writing costs the chapter that broke it rather than the book.
    """
    if scope not in {"prose", "design", "translation"}:
        raise BookForgeError(f"Unknown reset scope: {scope} (prose, design, translation)")
    if not confirm:
        raise BookForgeError("reset removes written work; pass --yes to confirm")
    root = _project_root(project)
    book = root / "books" / book_id
    if not (book / "book.yaml").is_file():
        raise BookForgeError(f"Unknown book: {book_id}")
    if chapter:
        # A rule written after the prose is exactly the rule that prose never met,
        # so one chapter has to be redoable at the cost of one chapter. Design has
        # no per-chapter unit — the outline is written whole — and narrowing it
        # would delete a chapter's design while the outline still promises it.
        if scope == "design":
            raise BookForgeError("reset --chapter is not available with --scope design; the outline is written whole")
        known_chapters = [str(row.get("id")) for row in _read_json(book / "outline.yaml").get("chapters", [])]
        if chapter not in known_chapters:
            raise BookForgeError(f"Unknown chapter: {chapter}. This book has: {', '.join(known_chapters) or 'none'}")
    if scope == "translation":
        # Guessing the language would delete the wrong one, and a translation is
        # the one thing here that a person cannot tell apart by looking at the plan.
        known = sorted(path.parent.name for path in book.glob("translations/*/locale.yaml"))
        if not locale:
            raise BookForgeError(
                f"reset --scope translation needs --locale. This book has: {', '.join(known) or 'none'}"
            )
        locale = _canonical_locale(locale)
        if locale not in known:
            raise BookForgeError(f"Unknown translation locale: {locale}. This book has: {', '.join(known) or 'none'}")
    title = str(_read_json(book / "book.yaml").get("title", book_id))
    continuity = str(_read_json(book / "book.yaml").get("continuity", "CNT-0001"))

    removed = []
    for path in _reset_paths(root, book_id, scope, locale, chapter):
        if path.is_dir():
            shutil.rmtree(path)
        elif path.exists():
            path.unlink()
        _note_written(path)
        removed.append(str(path.relative_to(root)))

    plan = _load_plan(root)
    dropped = _reset_task_ids(plan, book_id, scope, locale, chapter)
    gone = set(dropped)
    plan["tasks"] = [task for task in plan["tasks"] if str(task["id"]) not in gone]
    plan["attempts"] = [row for row in plan.get("attempts", []) if str(row.get("task")) not in gone]
    for task in plan["tasks"]:
        # A surviving task pointing at a dropped one waits for something that will
        # never arrive, and the frontier's depth walk reads a task id that is no
        # longer in the plan.
        task["deps"] = [dep for dep in task.get("deps", []) if str(dep) not in gone]
    _save_plan(root, plan)
    _return_blocked_run_to_running(root, plan)

    locales = []
    if scope == "translation" and chapter:
        state_path = book / "translations" / str(locale) / "state.yaml"
        _forget_chapter_in_locale(state_path, chapter)
        locales.append(str(locale))
    elif scope == "translation":
        # The book's own state records which chapters are closed in the source
        # language, and this reset did not touch one of them.
        state_path = book / "translations" / str(locale) / "state.yaml"
        _write_json(state_path, {"schema": 1, "locale": locale, "completed_chapters": [], "current": True, "boundary_hashes": {}})
        locales.append(str(locale))
    elif chapter:
        state_path = book / "state.yaml"
        state = _read_json(state_path)
        closed = [str(item) for item in state.get("closed_chapters", [])]
        was_last = bool(closed) and closed[-1] == chapter
        state["closed_chapters"] = [item for item in closed if item != chapter]
        if was_last:
            # The tail is what the next chapter is written against, and it was this
            # chapter's. Recover it from the chapter that is now last rather than
            # leaving the writer two thousand characters of deleted prose.
            state["previous_chapter_tail"] = ""
            if state["closed_chapters"]:
                previous = book / "manuscript" / "chapters" / f"{state['closed_chapters'][-1]}.md"
                if previous.is_file():
                    state["previous_chapter_tail"] = previous.read_text(encoding="utf-8")[-2000:]
        # `consequences` is left whole on purpose: the rows carry no chapter, and
        # the sixteen chapters that stay are written against them.
        _write_json(state_path, state)
        for state_path in sorted(book.glob("translations/*/state.yaml")):
            _forget_chapter_in_locale(state_path, chapter)
            locales.append(state_path.parent.name)
    else:
        _write_json(book / "state.yaml", {"schema": SCHEMA_VERSION, "closed_chapters": []})
        for state_path in sorted(book.glob("translations/*/state.yaml")):
            name = state_path.parent.name
            _write_json(state_path, {"schema": 1, "locale": name, "completed_chapters": [], "current": True, "boundary_hashes": {}})
            locales.append(name)

    if scope == "design":
        _write_json(book / "outline.yaml", {"schema": SCHEMA_VERSION, "chapters": []})
        (book / "design.md").write_text(
            f"---\nid: {book_id}\ncontinuity: {continuity}\n---\n\n# {title}\n\n<!-- bf:block premise -->\n",
            encoding="utf-8",
        )
        (book / "reader-state.md").write_text("# Reader State\n", encoding="utf-8")
        _note_written(book / "design.md")
        _note_written(book / "reader-state.md")

    registry = _artifact_registry(root)
    artifacts = registry.get("artifacts", {})
    surviving = {}
    dropped_artifacts = []
    for artifact_id, artifact in artifacts.items():
        path = str(artifact.get("path", ""))
        owned = path.startswith(f"books/{book_id}/") or path.startswith(f"dist/{book_id}/")
        if owned and not (root / path).exists():
            dropped_artifacts.append(str(artifact_id))
            continue
        surviving[str(artifact_id)] = artifact
    for artifact in surviving.values():
        # The same requirement the plan's `deps` carry, on the registry. Chapter
        # two's translation depends on chapter one's — the "previous chapter" chain
        # again — so dropping one artifact left the other pointing at nothing, and
        # the next translation was written to disk and then refused registration.
        # Canon block ids live in this list too and are not artifacts: only an id
        # this reset actually dropped comes out.
        deps = artifact.get("dependencies")
        if isinstance(deps, list):
            artifact["dependencies"] = [dep for dep in deps if str(dep) not in set(dropped_artifacts)]
    registry["artifacts"] = surviving
    registry["edges"] = [
        edge for edge in registry.get("edges", [])
        if str(edge.get("to")) in surviving and str(edge.get("from")) not in set(dropped_artifacts)
    ]
    _write_json(root / ".book-forge" / "artifact-deps.json", registry)
    currentness = _read_json(root / ".book-forge" / "currentness.json")
    currentness["artifacts"] = {key: value for key, value in currentness.get("artifacts", {}).items() if key in surviving}
    _write_json(root / ".book-forge" / "currentness.json", currentness)
    _write_derived_dependency_views(root)
    render_plan(root)

    return {
        "book": book_id,
        "scope": scope,
        "chapter": chapter or "",
        "removed_paths": removed,
        "dropped_tasks": dropped,
        "dropped_artifacts": sorted(dropped_artifacts),
        "reset_locales": locales,
        "kept": list(RESET_KEPT),
    }


def render_plan(project: Path | str) -> str:
    root = _project_root(project)
    plan = _load_plan(root)
    plan_hash = str(_control(root)["plan_hash"])
    lines = ["# Universe Work Plan", "", f"<!-- book-forge-plan-hash: {plan_hash} -->", ""]
    for task in sorted(plan["tasks"], key=lambda row: str(row["id"])):
        marker = "x" if task["state"] == "succeeded" else " "
        lines.append(f"- [{marker}] {task['id']} · {task['role']} · {task['state']}")
    value = "\n".join(lines) + "\n"
    _write_bytes_atomic(root / "DEVPLAN.md", value.encode())
    return value


def repair_plan_view(project: Path | str, *, restore_canonical: bool = False) -> str:
    root = _project_root(project)
    if restore_canonical:
        shadow = root / ".book-forge" / "plan.shadow.json"
        value = shadow.read_bytes()
        control = _control(root)
        if _sha256_bytes(value) != control.get("plan_hash"):
            raise BookForgeError("Canonical shadow also differs; manual recovery is required")
        _write_bytes_atomic(root / ".book-forge" / "plan.json", value)
    return render_plan(root)


# Passage revision of a promoted chapter (M58) and the humanize pass (M63).
#
# A paragraph is a block between blank lines, the unit the translation already
# pairs by position. The model returns replacements by paragraph number and the
# engine splices them in, so a paragraph nobody named is byte-identical by
# construction, not by a check that could be wrong.

PASSAGE_TOKENS_PER_PARAGRAPH = 450
PASSAGE_MAX_PARAGRAPHS = 14
HUMANIZE_MAX_NOTES = 12
# The reader gets the whole chapter, numbered. The cold reader's own ceiling is
# sized for a synopsis and one chapter's findings, and Ground Truth's first
# chapter alone is about 5,000 tokens.
HUMANIZE_INPUT_BUDGET = 14000


def _split_paragraphs(text: str) -> list[str]:
    """Blocks between blank lines. Joining them with a blank line is the text again."""
    return text.split("\n\n")


def _replace_paragraph(old: str, new: str) -> str:
    """`new` in the place of `old`, keeping the newlines that surrounded it."""
    lead = old[: len(old) - len(old.lstrip("\n"))]
    trail = old[len(old.rstrip("\n")):]
    return lead + new.strip() + trail


def _numbered(parts: list[str]) -> list[dict[str, object]]:
    return [{"n": number, "text": part.strip()} for number, part in enumerate(parts, 1)]


def _body_paragraphs(parts: list[str]) -> list[int]:
    """Every paragraph that may change: not the heading, not an empty block."""
    return [
        number for number, part in enumerate(parts, 1)
        if part.strip() and not (number == 1 and part.lstrip().startswith("#"))
    ]


def _ensure_open_task(root: Path, task_id: str, role: str, **kwargs) -> None:
    plan = _load_plan(root)
    if any(task["id"] == task_id for task in plan["tasks"]):
        _reopen_task(root, task_id)
    else:
        add_task(root, task_id, role, **kwargs)


# Sentences an editor asked to keep as written (M114). They live beside the notes in
# `feedback/<ch>.json`, under `keep`, and every revision of the chapter reads them
# there. A sentence is matched word for word, runs of whitespace counting as one space.


def _feedback_path(root: Path, book_id: str, chapter_id: str) -> Path:
    return root / "books" / book_id / "feedback" / f"{chapter_id}.json"


def _kept_sentences(root: Path, book_id: str, chapter_id: str, text: str | None = None) -> list[str]:
    """The chapter's kept sentences; with `text`, only those it still holds.

    One the chapter no longer holds (it was reset and drafted again, or edited by
    hand) cannot be kept, and is named on stderr.
    """
    path = _feedback_path(root, book_id, chapter_id)
    if not path.is_file():
        return []
    rows = [str(row).strip() for row in _read_json(path).get("keep") or [] if str(row).strip()]
    if text is None:
        return rows
    held = [row for row in rows if any(_quoted(row) in _quoted(part) for part in _split_paragraphs(text))]
    for row in rows:
        if row not in held:
            print(f"[reviser] {chapter_id}: a kept sentence is no longer in the chapter: \"{_quoted(row)[:120]}\"", file=sys.stderr)
    return held


def keep_sentences(project: Path | str, book_id: str, chapter_id: str, sentences: list[str]) -> dict[str, object]:
    """Record sentences that every later revision of a promoted chapter keeps word for word.

    Each must stand inside one paragraph of the chapter. One that does not is refused
    with the sentence quoted, and nothing is recorded.
    """
    root = _project_root(project)
    source = root / "books" / book_id / "manuscript" / "chapters" / f"{chapter_id}.md"
    if not source.is_file():
        raise BookForgeError(f"{chapter_id} has no promoted prose to keep sentences of")
    rows = [str(row).strip() for row in sentences if str(row).strip()]
    parts = _split_paragraphs(source.read_text(encoding="utf-8"))
    missing = [row for row in rows if not any(_quoted(row) in _quoted(part) for part in parts)]
    if missing:
        raise BookForgeError(f"{chapter_id} does not contain {'these sentences' if len(missing) > 1 else 'this sentence'} to keep: {_quoted_sentences(missing)}")
    path = _feedback_path(root, book_id, chapter_id)
    feedback = _read_json(path) if path.is_file() else {"schema": 1, "chapter": chapter_id, "notes": []}
    keep = [str(row) for row in feedback.get("keep") or []]
    added = [row for row in rows if _quoted(row) not in {_quoted(item) for item in keep}]
    if added:
        feedback["keep"] = keep + added
        _write_json(path, feedback)
    return {"book": book_id, "chapter": chapter_id, "keep": keep + added, "added": added}


def _kept_overlap(text: str, span: str, keep: list[str]) -> str | None:
    """The kept sentence that `span`, where it stands in `text`, overlaps, or None."""
    flat, needle = _quoted(text), _quoted(span)
    if not needle:
        return None
    spans = [(match.start(), match.end()) for match in re.finditer(re.escape(needle), flat)]
    for sentence in keep:
        for match in re.finditer(re.escape(_quoted(sentence)), flat):
            if any(lo < match.end() and match.start() < hi for lo, hi in spans):
                return sentence
    return None


def _passage_keep_dropped(changes: list[dict[str, object]], keep: list[str]) -> dict[int, list[str]]:
    """Each rewritten paragraph that held a kept sentence and no longer holds it, with those sentences."""
    dropped: dict[int, list[str]] = {}
    for change in changes:
        before, after = _quoted(change["before"]), _quoted(change["after"])
        lost = [sentence for sentence in keep if _quoted(sentence) in before and _quoted(sentence) not in after]
        if lost:
            dropped[int(change["n"])] = lost
    return dropped


def _resolve_passage_notes(
    notes: list[dict[str, object]], parts: list[str]
) -> tuple[list[dict[str, object]], list[int]]:
    """Each note with the paragraphs it may change, and the union the reviser may touch.

    An anchor is found by its words, whitespace aside; a note with neither an
    anchor nor paragraphs leaves the reviser to name them, among all of the body.
    """
    body = _body_paragraphs(parts)
    rows: list[dict[str, object]] = []
    for index, note in enumerate(notes, 1):
        text = str(note.get("note") or "").strip()
        if not text:
            raise BookForgeError(f"Note {index} is empty")
        paragraphs = sorted({int(n) for n in (note.get("paragraphs") or [])})
        anchor = str(note.get("anchor") or "").strip()
        if anchor and not paragraphs:
            needle = " ".join(anchor.split())
            paragraphs = [n for n in body if needle in " ".join(parts[n - 1].split())]
            if not paragraphs:
                raise BookForgeError(f"The anchor is not in the chapter: {anchor[:80]}")
        outside = [n for n in paragraphs if n not in body]
        if outside:
            raise BookForgeError(f"Note {index} names paragraphs that cannot change: {outside}")
        rows.append({"id": str(note.get("id") or f"N-{index}"), "note": text, "anchor": anchor, "paragraphs": paragraphs})
    if not rows:
        raise BookForgeError("A passage revision needs at least one note")
    if all(row["paragraphs"] for row in rows):
        allowed = sorted({n for row in rows for n in row["paragraphs"]})
    else:
        allowed = body
    return rows, allowed


def _passage_changes(
    answer: dict[str, object], parts: list[str], allowed: list[int]
) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    """The replacements the engine will consider, and the ones it refused, with why."""
    changes: list[dict[str, object]] = []
    refused: list[dict[str, object]] = []
    seen: set[int] = set()
    for row in answer.get("paragraphs") or []:
        if not isinstance(row, dict):
            continue
        try:
            number = int(row.get("n"))
        except (TypeError, ValueError):
            refused.append({"n": None, "why": "no paragraph number"})
            continue
        text = str(row.get("text") or "").strip()
        if number not in allowed:
            refused.append({"n": number, "why": "outside the paragraphs the notes allow"})
            continue
        if number in seen:
            refused.append({"n": number, "why": "answered twice"})
            continue
        if not text or "\n\n" in text:
            refused.append({"n": number, "why": "empty, or more than one paragraph"})
            continue
        before = parts[number - 1].strip()
        if " ".join(text.split()) == " ".join(before.split()):
            continue
        seen.add(number)
        changes.append({
            "n": number,
            "before": before,
            "after": text,
            "context_before": parts[number - 2].strip() if number >= 2 else "",
            "context_after": parts[number].strip() if number < len(parts) else "",
        })
    return changes, refused


def _passage_dashes_over(
    parts: list[str], changes: list[dict[str, object]]
) -> tuple[int, dict[int, list[str]]]:
    """The dash allowance of the chapter as `changes` leave it, and each rewritten
    paragraph that adds a narration dash past it, with the dashed sentences it added.

    Counted as the sequence check counts (M107). The chapter's own dashes stand; the
    room left under the allowance goes to the earlier paragraph, and a paragraph that
    adds more than the room left is over as a whole.
    """
    revised = list(parts)
    for change in changes:
        revised[int(change["n"]) - 1] = _replace_paragraph(parts[int(change["n"]) - 1], str(change["after"]))
    text = "\n\n".join(revised)
    allowance = _dash_allowance(text)
    added: dict[int, tuple[int, list[str]]] = {}
    for change in changes:
        before = _dashed_sentences(str(change["before"]))
        after = _dashed_sentences(str(change["after"]))
        if len(after) > len(before):
            had = {" ".join(sentence.split()) for sentence in before}
            new = [sentence for sentence in after if " ".join(sentence.split()) not in had]
            added[int(change["n"])] = (len(after) - len(before), new or after)
    room = allowance - (len(_dashed_sentences(text)) - sum(count for count, _ in added.values()))
    over: dict[int, list[str]] = {}
    for number in sorted(added):
        count, sentences = added[number]
        if count <= room:
            room -= count
        else:
            over[number] = sentences
    return allowance, over


def _quoted_sentences(sentences: list[str]) -> str:
    return "; ".join(f'"{" ".join(sentence.split())}"' for sentence in sentences)


def _repair_passages(
    root: Path, book_id: str, chapter_id: str, contract: dict[str, object],
    parts: list[str], changes: list[dict[str, object]], keep: list[str], runner,
) -> tuple[dict[str, object] | None, dict[str, object] | None]:
    """Ask the reviser once to repair what its rewrite broke, and take its answer into
    `changes`: the sentences that take the chapter past its dash allowance (M108), to
    be rewritten without the dash, and the kept sentences it dropped (M114), to be put
    back word for word. A note revision runs no sequence check, so this is the one
    place either is counted; a paragraph still broken after it reverts in the caller.
    Returns what was asked about the dashes and about the kept sentences, each None
    when there was nothing to ask.
    """
    allowance, over = _passage_dashes_over(parts, changes)
    dropped = _passage_keep_dropped(changes, keep)
    if not over and not dropped:
        return None, None
    notes: list[dict[str, object]] = []
    sentences = [sentence for number in sorted(over) for sentence in over[number]]
    if over:
        notes.append({"id": "DASHES", "anchor": "", "paragraphs": sorted(over), "note": (
            f"In narration these sentences of your rewrite take the chapter past its allowance of {allowance} "
            f"em dash{'' if allowance == 1 else 'es'} (one per 1,000 words): {_quoted_sentences(sentences)}. "
            "Rewrite only these sentences, without the dash; a comma, a colon, parentheses or a full stop does "
            "the same work. Change no other word."
        )})
    lost = list(dict.fromkeys(sentence for number in sorted(dropped) for sentence in dropped[number]))
    if dropped:
        notes.append({"id": "KEEP", "anchor": "", "paragraphs": sorted(dropped), "note": (
            f"The editor asked that these sentences stay as written, and your rewrite dropped or changed them: "
            f"{_quoted_sentences(lost)}. Put each back word for word where it stood; the rest of your rewrite stays."
        )})
    wanted = sorted(set(over) | set(dropped))
    revised = list(parts)
    for change in changes:
        revised[int(change["n"]) - 1] = _replace_paragraph(parts[int(change["n"]) - 1], str(change["after"]))
    capsule = {
        "book": book_id, "chapter": chapter_id, "contract": contract, "paragraphs": _numbered(revised),
        "notes": notes, "allowed": wanted, **({"keep": keep} if keep else {}),
    }
    try:
        value = _ask_for_paragraphs(
            root, f"REVISE-PASSAGE-REPAIR-{book_id}-{chapter_id}", "reviser", "passage-reviser", capsule,
            min(ROLE_BUDGETS["reviser"][1], 800 + PASSAGE_TOKENS_PER_PARAGRAPH * len(wanted)), runner,
            chapter_order=int(contract.get("order", 0)),
        )
    except BookForgeError as exc:
        print(f"[reviser] {chapter_id}: the repair was not answered: {str(exc)[:160]}", file=sys.stderr)
        value = {}
    answers = _paragraph_answers(value, wanted)
    for change in changes:
        if int(change["n"]) in answers:
            change["after"] = answers[int(change["n"])]
    dashes = {"allowance": allowance, "sentences": sentences, "rewritten": sorted(set(answers) & set(over))} if over else None
    kept = {"sentences": lost, "rewritten": sorted(set(answers) & set(dropped))} if dropped else None
    return dashes, kept


def _check_passages(
    root: Path, book_id: str, chapter_id: str, contract: dict[str, object],
    rows: list[dict[str, object]], changes: list[dict[str, object]], runner,
) -> dict[int, tuple[bool, str]]:
    """A verdict per rewritten paragraph. A paragraph with no verdict is not kept."""
    task_id = f"CHECK-PASSAGE-{book_id}-{chapter_id}"
    _ensure_open_task(root, task_id, "technical-editor", priority=71, chapter_order=int(contract.get("order", 0)))
    claim = None
    try:
        envelope = build_envelope(
            root,
            role="technical-editor",
            prompt_role="passage-check",
            task_capsule={
                "book": book_id, "chapter": chapter_id, "contract": contract, "notes": rows,
                "changes": [
                    {key: change[key] for key in ("n", "before", "after", "context_before", "context_after")}
                    for change in changes
                ],
            },
            imports=[],
            state={},
            tools=[],
            max_output_tokens=min(ROLE_BUDGETS["technical-editor"][1], 400 + 150 * len(changes)),
        )
        claim = claim_task(root, task_id, request_hash=str(envelope["hash"]))
        attempt_dir = Path(claim["capsule"]).parent
        result = _ask_past_empty(
            runner, "technical-editor", envelope, attempt_dir, *_role_ladder(root, "technical-editor"),
            fallback=_role_fallback(root, "technical-editor"),
        )
        mark_provider_accepted(root, claim["attempt"], str(result.get("session_id") or ""))
        value = _parse_contract_json(str(result["text"]))
        _release_claim(root, claim["attempt"], note="passages ruled", result=result, envelope=envelope)
    except BookForgeError as exc:
        if claim is not None:
            try:
                _set_attempt_failure(root, claim["attempt"], block=False, reason=str(exc)[:200])
            except BookForgeError:
                pass
        print(f"[technical-editor] {chapter_id}: the passages were not checked, none is kept: {str(exc)[:160]}", file=sys.stderr)
        return {}
    verdicts: dict[int, tuple[bool, str]] = {}
    for row in value.get("verdicts") or []:
        if not isinstance(row, dict):
            continue
        try:
            verdicts[int(row.get("n"))] = (row.get("ok") is True, str(row.get("why") or "")[:300])
        except (TypeError, ValueError):
            continue
    return verdicts


def _ask_for_paragraphs(
    root: Path, task_id: str, role: str, prompt_role: str, capsule: dict[str, object],
    max_output_tokens: int, runner, *, chapter_order: int,
) -> dict[str, object]:
    """One advisory call under its own task, answered as contract JSON or raised."""
    _ensure_open_task(root, task_id, role, priority=84, chapter_order=chapter_order)
    claim = None
    try:
        envelope = build_envelope(
            root, role=role, prompt_role=prompt_role, task_capsule=capsule,
            imports=[], state={}, tools=[], max_output_tokens=max_output_tokens,
        )
        claim = claim_task(root, task_id, request_hash=str(envelope["hash"]))
        attempt_dir = Path(claim["capsule"]).parent
        result = _ask_past_empty(runner, role, envelope, attempt_dir, *_role_ladder(root, role), asks=2, only_lower=True)
        mark_provider_accepted(root, claim["attempt"], str(result.get("session_id") or ""))
        value = _parse_contract_json(str(result["text"]))
        _release_claim(root, claim["attempt"], note=f"{prompt_role} answered", result=result, envelope=envelope)
        return value
    except BookForgeError as exc:
        if claim is not None:
            try:
                _set_attempt_failure(root, claim["attempt"], block=False, reason=str(exc)[:200])
            except BookForgeError:
                pass
        raise


def _paragraph_answers(value: dict[str, object], wanted: list[int]) -> dict[int, str]:
    answers: dict[int, str] = {}
    for row in value.get("paragraphs") or []:
        if not isinstance(row, dict):
            continue
        try:
            number = int(row.get("n"))
        except (TypeError, ValueError):
            continue
        text = str(row.get("text") or "").strip()
        if number in wanted and text and "\n\n" not in text:
            answers[number] = text
    return answers


def _retranslate_passages(
    root: Path, book_id: str, locale: str, chapter_id: str, contract: dict[str, object],
    source_text: str, changed: list[int], runner,
) -> dict[str, object]:
    """Translate again only the paragraphs whose source changed, and keep the rest.

    The new paragraphs are checked against the new source by the translation
    critic, and a paragraph it finds wrong is translated once more with its note.
    The chapter is then promoted as current against the new source: the locale
    state and the artifact registry both record the source hash it was made from.
    """
    locale_root = root / "books" / book_id / "translations" / locale
    target_rel = f"books/{book_id}/translations/{locale}/chapters/{chapter_id}.md"
    state_rel = f"books/{book_id}/translations/{locale}/state.yaml"
    translated = (root / target_rel).read_text(encoding="utf-8")
    source_parts, target_parts = _split_paragraphs(source_text), _split_paragraphs(translated)
    if len(source_parts) != len(target_parts):
        return {
            "locale": locale, "state": "skipped",
            "why": f"{len(target_parts)} paragraphs against {len(source_parts)} in the source; the pairing does not hold",
        }
    order = int(contract.get("order", 0))
    neighbours = sorted({m for n in changed for m in (n - 1, n + 1)} - set(changed))
    capsule = {
        "book": book_id, "chapter": chapter_id,
        "source_language": _read_json(root / "book-forge.yaml").get("source_language", "en"),
        "target_locale": locale,
        "locale_style": (locale_root / "style.md").read_text(encoding="utf-8") if (locale_root / "style.md").is_file() else "",
        "glossary": (locale_root / "glossary.md").read_text(encoding="utf-8") if (locale_root / "glossary.md").is_file() else "",
        "paragraphs": [
            {"n": n, "source": source_parts[n - 1].strip(), "previous_translation": target_parts[n - 1].strip()}
            for n in changed
        ],
        "context": [{"n": m, "translation": target_parts[m - 1].strip()} for m in neighbours if 1 <= m <= len(target_parts)],
    }
    budget = min(ROLE_BUDGETS["translator"][1], 600 + 500 * len(changed))
    value = _ask_for_paragraphs(
        root, f"PASSAGE-TRANSLATE-{book_id}-{chapter_id}-{locale}", "translator", "passage-translator",
        capsule, budget, runner, chapter_order=order,
    )
    answers = _paragraph_answers(value, changed)
    flagged: dict[int, str] = {}
    if answers:
        check = _ask_for_paragraphs(
            root, f"PASSAGE-TRANSLATE-CHECK-{book_id}-{chapter_id}-{locale}", "translation-critic",
            "passage-translation-check",
            {
                "book": book_id, "chapter": chapter_id, "target_locale": locale, "glossary": capsule["glossary"],
                "pairs": [{"n": n, "source": source_parts[n - 1].strip(), "translation": text} for n, text in sorted(answers.items())],
            },
            min(ROLE_BUDGETS["translation-critic"][1], 400 + 120 * len(answers)), runner, chapter_order=order,
        )
        for row in check.get("wrong") or []:
            try:
                number = int(row.get("n"))
            except (TypeError, ValueError, AttributeError):
                continue
            if number in answers:
                flagged[number] = str(row.get("what") or "")[:300]
    if flagged:
        repair = _ask_for_paragraphs(
            root, f"PASSAGE-TRANSLATE-{book_id}-{chapter_id}-{locale}", "translator", "passage-translator",
            {**capsule, "paragraphs": [row for row in capsule["paragraphs"] if row["n"] in flagged],
             "repair": [{"n": n, "what": what} for n, what in sorted(flagged.items())]},
            min(ROLE_BUDGETS["translator"][1], 600 + 500 * len(flagged)), runner, chapter_order=order,
        )
        answers.update(_paragraph_answers(repair, sorted(flagged)))
    missing = [n for n in changed if n not in answers]
    new_parts = list(target_parts)
    for number, text in answers.items():
        new_parts[number - 1] = _replace_paragraph(target_parts[number - 1], text)
    state = _read_json(root / state_rel) if (root / state_rel).is_file() else {"schema": 1}
    source_hash = _file_hash(root / "books" / book_id / "manuscript" / "chapters" / f"{chapter_id}.md")
    if not missing:
        state.setdefault("input_hashes", {}).setdefault("source", {})[chapter_id] = source_hash
    apply_id = f"PASSAGE-APPLY-{book_id}-{chapter_id}-{locale}"
    _ensure_open_task(root, apply_id, "translator", priority=85, chapter_order=order)
    _execute_materialized_task(root, apply_id, {target_rel: "\n\n".join(new_parts), state_rel: _json_bytes(state)})
    if not missing:
        _mark_translation_current(root, book_id, chapter_id, locale)
    return {
        "locale": locale,
        "state": "partial" if missing else "retranslated",
        "retranslated": sorted(answers),
        "checked_wrong_then_repaired": sorted(flagged),
        "not_retranslated": missing,
    }


def _mark_translation_current(root: Path, book_id: str, chapter_id: str, locale: str) -> None:
    """Record that the translation was made from the source as it is now."""
    registry = _artifact_registry(root)
    artifacts = registry.get("artifacts") or {}
    source_id = f"SOURCE-{book_id}-{chapter_id}"
    translation_id = f"TRANSLATION-{book_id}-{chapter_id}-{locale}"
    row = artifacts.get(translation_id)
    if not isinstance(row, dict) or source_id not in artifacts:
        return
    row.setdefault("dependency_hashes", {})[source_id] = artifacts[source_id]["hash"]
    _write_json(root / ".book-forge" / "artifact-deps.json", registry)
    reconcile_artifacts(root)
    _write_derived_dependency_views(root)
    paths = [
        str(path.relative_to(root)) for path in (root / ".book-forge").glob("*.json")
        if path.name in {"artifact-deps.json", "currentness.json", "revdeps.json"}
    ]
    _scoped_git_commit(root, paths, f"current-{chapter_id}-{locale}",
                       message=f"book-forge: {locale} {chapter_id} current against its revised source")


def revise_passages(
    project: Path | str, book_id: str, chapter_id: str, notes: list[dict[str, object]],
    provider=None, *, origin: str = "author",
) -> dict[str, object]:
    """Rewrite only the paragraphs the notes point at, in a promoted chapter (M58).

    The reviser answers by paragraph number and the engine splices, so the rest
    of the chapter is byte-identical. The technical editor rules each rewritten
    paragraph and a paragraph it does not pass reverts. Sentences that take the
    narration past its dash allowance (M108), and the chapter's kept sentences a
    rewrite dropped (M114), go back to the reviser once, in one call, and a
    paragraph still past the allowance or still without its kept sentence reverts.
    Each translation of the chapter then translates again only the paragraphs whose
    source changed.
    """
    root = _project_root(project)
    runner = provider or run_opencode_role
    source_rel = f"books/{book_id}/manuscript/chapters/{chapter_id}.md"
    source_path = root / source_rel
    if not source_path.is_file():
        raise BookForgeError(f"{chapter_id} has no promoted prose to revise")
    contract = _read_json(root / "books" / book_id / "chapters" / f"{chapter_id}.json")
    before_text = source_path.read_text(encoding="utf-8")
    parts = _split_paragraphs(before_text)
    rows, allowed = _resolve_passage_notes(notes, parts)
    keep = _kept_sentences(root, book_id, chapter_id, before_text)
    order = int(contract.get("order", 0))
    task_id = f"REVISE-PASSAGE-{book_id}-{chapter_id}"
    _ensure_open_task(root, task_id, "reviser", priority=70, chapter_order=order)
    envelope = build_envelope(
        root,
        role="reviser",
        prompt_role="passage-reviser",
        task_capsule={
            "book": book_id, "chapter": chapter_id, "contract": contract,
            "paragraphs": _numbered(parts), "notes": rows, "allowed": allowed,
            **({"keep": keep} if keep else {}),
        },
        imports=[],
        state={},
        tools=[],
        max_output_tokens=min(
            ROLE_BUDGETS["reviser"][1],
            800 + PASSAGE_TOKENS_PER_PARAGRAPH * min(len(allowed), PASSAGE_MAX_PARAGRAPHS),
        ),
    )
    claim = claim_task(root, task_id, request_hash=str(envelope["hash"]))
    attempt_dir = Path(claim["capsule"]).parent
    _write_bytes_atomic(attempt_dir / "envelope.json", envelope["bytes"])
    try:
        result = _ask_past_empty(runner, "reviser", envelope, attempt_dir, *_role_ladder(root, "reviser"), asks=2, only_lower=True)
        mark_provider_accepted(root, claim["attempt"], str(result.get("session_id") or ""))
        answer = _parse_contract_json(str(result["text"]))
    except BookForgeError as exc:
        _set_attempt_failure(root, claim["attempt"], block=False, reason=str(exc)[:200])
        raise
    changes, refused = _passage_changes(answer, parts, allowed)
    # Before the technical editor, so that it rules on the text that would be kept.
    dashes, held = _repair_passages(root, book_id, chapter_id, contract, parts, changes, keep, runner) if changes else (None, None)
    verdicts = _check_passages(root, book_id, chapter_id, contract, rows, changes, runner) if changes else {}
    for change in changes:
        change["ok"], change["why"] = verdicts.get(int(change["n"]), (False, "no verdict"))
    allowance, over = _passage_dashes_over(parts, [change for change in changes if change["ok"]])
    for change in changes:
        if int(change["n"]) in over:
            change["ok"] = False
            change["why"] = (
                f"adds an em dash past the chapter's allowance of {allowance}: {_quoted_sentences(over[int(change['n'])])}"
            )
            print(f"[reviser] {chapter_id}: paragraph {change['n']} reverts, {change['why']}", file=sys.stderr)
    dropped = _passage_keep_dropped([change for change in changes if change["ok"]], keep)
    for change in changes:
        if int(change["n"]) in dropped:
            change["ok"] = False
            change["why"] = f"drops a kept sentence: {_quoted_sentences(dropped[int(change['n'])])}"
            print(f"[reviser] {chapter_id}: paragraph {change['n']} reverts, {change['why']}", file=sys.stderr)
    kept = [change for change in changes if change["ok"]]
    new_parts = list(parts)
    for change in kept:
        new_parts[int(change["n"]) - 1] = _replace_paragraph(parts[int(change["n"]) - 1], str(change["after"]))
    record_rel = f"books/{book_id}/reviews/{chapter_id}/passages.json"
    record = _read_json(root / record_rel) if (root / record_rel).is_file() else {"schema": 1, "chapter": chapter_id, "revisions": []}
    dispositions = [row for row in answer.get("dispositions") or [] if isinstance(row, dict)]
    record["revisions"].append({
        "origin": origin, "attempt": claim["attempt"], "notes": rows,
        "changes": changes, "refused": refused, "dispositions": dispositions,
        **({"dashes": dashes} if dashes else {}),
        **({"keep": held} if held else {}),
    })
    # The notes themselves, kept per chapter so that a later pass can read what
    # the author asked and what became of it. `revised` is the text of each changed
    # paragraph as the note left it: paragraph numbers shift with later edits, and a
    # line-read note on a paragraph an author's note wrote is set aside (M120).
    feedback_rel = f"books/{book_id}/feedback/{chapter_id}.json"
    feedback = _read_json(root / feedback_rel) if (root / feedback_rel).is_file() else {"schema": 1, "chapter": chapter_id, "notes": []}
    changed_numbers = {int(change["n"]) for change in kept}
    # A note that changed nothing is named in the answer with its reason (M122):
    # "revised" alone read as every note applied when the reviser had declined one.
    reasons = {str(row.get("note")): str(row.get("why") or "") for row in dispositions}
    not_applied: list[dict[str, str]] = []
    for row in rows:
        touched = sorted(changed_numbers & set(row["paragraphs"])) if row["paragraphs"] else sorted(changed_numbers)
        feedback["notes"].append({
            **row, "origin": origin, "scope": "chapter", "attempt": claim["attempt"],
            "status": "applied" if touched else "not applied", "changed": touched,
            "revised": [new_parts[number - 1].strip() for number in touched],
        })
        if not touched:
            reverted = [str(change["why"]) for change in changes if not change["ok"] and int(change["n"]) in set(row["paragraphs"])]
            why = (reverted[0] if reverted else reasons.get(str(row["id"]))) or "the reviser changed none of its paragraphs"
            not_applied.append({"note": str(row["id"]), "text": str(row["note"])[:120], "why": why[:300]})
            print(f"[reviser] {chapter_id}: note {row['id']} not applied: {why[:300]}", file=sys.stderr)
    receipt = _complete_model_task(
        root, task_id, claim,
        {source_rel: "\n\n".join(new_parts), record_rel: _json_bytes(record), feedback_rel: _json_bytes(feedback)},
        result, envelope,
    )
    locales: list[dict[str, object]] = []
    if kept:
        after_text = source_path.read_text(encoding="utf-8")
        for locale_root in sorted((root / "books" / book_id / "translations").glob("*")):
            if (locale_root / "chapters" / f"{chapter_id}.md").is_file():
                try:
                    locales.append(_retranslate_passages(
                        root, book_id, locale_root.name, chapter_id, contract, after_text, sorted(changed_numbers), runner,
                    ))
                except BookForgeError as exc:
                    locales.append({"locale": locale_root.name, "state": "failed", "why": str(exc)[:300]})
    return {
        "state": "revised" if kept else "unchanged",
        "book": book_id,
        "chapter": chapter_id,
        # The reviser, its one repair and the technical editor; translations report their own.
        "calls": 1 + int(dashes is not None or held is not None) + int(bool(changes)),
        "changed": sorted(changed_numbers),
        "reverted": [{"n": change["n"], "why": change["why"]} for change in changes if not change["ok"]],
        "refused": refused,
        "not_applied": not_applied,
        "locales": locales,
        "receipt": receipt["attempt"],
    }


def humanize_chapter(project: Path | str, book_id: str, chapter_id: str, provider=None) -> dict[str, object]:
    """Find the shapes of generated prose in a promoted chapter and revise those passages (M63).

    The reader is the cold reader, which did not write the chapter, given the
    scanner's hits and the catalogue in its prompt. Its notes name one paragraph
    each and go to `revise_passages`; a chapter with none is left as it is. A note
    whose quote overlaps a kept sentence (M114) is skipped and reported.
    """
    root = _project_root(project)
    runner = provider or run_opencode_role
    source_path = root / "books" / book_id / "manuscript" / "chapters" / f"{chapter_id}.md"
    if not source_path.is_file():
        raise BookForgeError(f"{chapter_id} has no promoted prose to humanize")
    contract = _read_json(root / "books" / book_id / "chapters" / f"{chapter_id}.json")
    text = source_path.read_text(encoding="utf-8")
    parts = _split_paragraphs(text)
    body = _body_paragraphs(parts)
    capsule: dict[str, object] = {
        "book": book_id, "chapter": chapter_id, "pov": contract.get("pov"), "title": contract.get("title"),
        "paragraphs": _numbered(parts),
        "answer_bound": f"Report at most {HUMANIZE_MAX_NOTES} notes, worst first.",
    }
    tells = prose_tells(text)["hits"]
    if tells:
        capsule["prose_tells"] = tells
    task_id = f"HUMANIZE-READ-{book_id}-{chapter_id}"
    _ensure_open_task(root, task_id, "cold-reader", priority=69, chapter_order=int(contract.get("order", 0)))
    claim = None
    try:
        envelope = build_envelope(
            root, role="cold-reader", prompt_role="humanize-reader", task_capsule=capsule,
            imports=[], state={}, tools=[], max_output_tokens=ROLE_BUDGETS["cold-reader"][1],
            input_budget=HUMANIZE_INPUT_BUDGET,
        )
        claim = claim_task(root, task_id, request_hash=str(envelope["hash"]))
        attempt_dir = Path(claim["capsule"]).parent
        result = _ask_past_empty(runner, "cold-reader", envelope, attempt_dir, *_role_ladder(root, "cold-reader"), asks=2, only_lower=True)
        mark_provider_accepted(root, claim["attempt"], str(result.get("session_id") or ""))
        value = _parse_contract_json(str(result["text"]))
        _release_claim(root, claim["attempt"], note="humanize read", result=result, envelope=envelope)
    except BookForgeError as exc:
        if claim is not None:
            try:
                _set_attempt_failure(root, claim["attempt"], block=False, reason=str(exc)[:200])
            except BookForgeError:
                pass
        raise
    keep = _kept_sentences(root, book_id, chapter_id, text)
    notes: list[dict[str, object]] = []
    skipped: list[dict[str, object]] = []
    by_paragraph: dict[int, dict[str, object]] = {}
    for row in (value.get("notes") or [])[:HUMANIZE_MAX_NOTES]:
        if not isinstance(row, dict):
            continue
        quote = str(row.get("quote") or "").strip()
        try:
            number = int(row.get("n"))
        except (TypeError, ValueError):
            number = 0
        if quote and (number not in body or " ".join(quote.split()) not in " ".join(parts[number - 1].split())):
            # The number is the model's and the quote is the text's: the quote wins.
            found = [n for n in body if " ".join(quote.split()) in " ".join(parts[n - 1].split())]
            number = found[0] if found else 0
        if number not in body:
            continue
        held = _kept_overlap(parts[number - 1], quote, keep) if quote else None
        if held is not None:
            skipped.append({"n": number, "quote": quote, "kept": held})
            print(f"[cold-reader] {chapter_id}: the note on paragraph {number} is skipped, it would rewrite a kept sentence: \"{_quoted(held)[:80]}\"", file=sys.stderr)
            continue
        line = f"Shape {row.get('shape', '?')}: {str(row.get('note') or '').strip()} (\"{quote}\")"
        if number in by_paragraph:
            by_paragraph[number]["note"] = f"{by_paragraph[number]['note']} {line}"
            continue
        by_paragraph[number] = {"id": f"H-{len(notes) + 1}", "note": line, "paragraphs": [number]}
        notes.append(by_paragraph[number])
    reported = {"skipped": skipped} if skipped else {}
    if not notes:
        return {"state": "unchanged" if skipped else "clean", "book": book_id, "chapter": chapter_id, "notes": 0, "changed": [], **reported}
    report = revise_passages(root, book_id, chapter_id, notes, runner, origin="humanize")
    return {**report, "notes": len(notes), **reported}


def _notes_file(path: Path | str) -> tuple[list[dict[str, object]], list[str]]:
    """A notes file: a JSON list of {note, anchor}, or an object with `notes` and `keep` (M114)."""
    value = json.loads(Path(path).read_text(encoding="utf-8"))
    notes, keep = (value.get("notes", []), value.get("keep", [])) if isinstance(value, dict) else (value, [])
    if not isinstance(notes, list) or not all(isinstance(row, dict) for row in notes):
        raise BookForgeError("--notes must name a JSON list of {note, anchor} objects, or an object with `notes` and `keep`")
    if not isinstance(keep, list) or not all(isinstance(row, str) for row in keep):
        raise BookForgeError("`keep` in the notes file must be a list of sentences")
    return notes, keep


def _cli_notes(args) -> list[dict[str, object]]:
    """The notes of `revise`: one from --note/--anchor, a list from --notes, or none beside --keep."""
    if args.notes:
        return _notes_file(args.notes)[0]
    if args.note:
        return [{"note": args.note, **({"anchor": args.anchor} if args.anchor else {})}]
    if getattr(args, "keep", None):
        return []
    raise BookForgeError("revise needs --note, --notes or --keep")


def _cli_keep(args) -> list[str]:
    """The sentences `revise` records as kept: the notes file's `keep`, and the list --keep names."""
    keep = list(_notes_file(args.notes)[1]) if args.notes else []
    if getattr(args, "keep", None):
        value = json.loads(Path(args.keep).read_text(encoding="utf-8"))
        rows = value.get("keep") if isinstance(value, dict) else value
        if not isinstance(rows, list) or not all(isinstance(row, str) for row in rows):
            raise BookForgeError("--keep must name a JSON list of sentences")
        keep.extend(rows)
    return keep


def humanize_book(project: Path | str, book_id: str, chapter_id: str | None = None, provider=None) -> dict[str, object]:
    root = _project_root(project)
    chapters_dir = root / "books" / book_id / "manuscript" / "chapters"
    chapters = [chapter_id] if chapter_id else [path.stem for path in sorted(chapters_dir.glob("CH-*.md"))]
    return {"book": book_id, "chapters": [humanize_chapter(root, book_id, chapter, provider) for chapter in chapters]}


# --- continuity ledger -------------------------------------------------------
#
# Slips between chapters (an interval of a month and a half in one chapter and two
# months in a later one, a blouse and a dress for the same night, "cones" and
# "pyramids" for the same heaps) were found by a read-through after the chapters
# were closed and translated before they were fixed. The ledger finds them when the
# chapter closes: one cheap call per chapter lists its checkable facts, keyed by the
# source hash so an unchanged chapter is never read twice, and one call per chapter
# compares that list with the earlier ones. A contradiction is an open flag with both
# quotes, and `translate` will not go past a chapter that has one unless told to.

LEDGER_MAX_FACTS = 60
FACT_CATEGORIES = ("elapsed_time", "clock_time", "clothing", "object_name", "place_name", "knowledge")


def _ledger_dir(root: Path, book_id: str) -> Path:
    return root / "books" / book_id / "work" / "continuity"


def _flags_path(root: Path, book_id: str) -> Path:
    return _ledger_dir(root, book_id) / "flags.json"


def _load_flags(root: Path, book_id: str) -> dict[str, object]:
    path = _flags_path(root, book_id)
    if not path.is_file():
        return {"schema": 1, "book": book_id, "flags": [], "checked": {}}
    value = _read_json(path)
    value.setdefault("flags", [])
    value.setdefault("checked", {})
    return value


def _squash(text: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", text)).strip().lower()


def _quote_in(quote: object, text: str) -> bool:
    return isinstance(quote, str) and bool(quote.strip()) and _squash(quote) in _squash(text)


def _valid_facts(value: dict[str, object], text: str) -> list[dict[str, str]]:
    """The facts whose quote the chapter really contains. A model that paraphrases
    gives a quote nobody can find, and a flag built on it cannot be checked."""
    rows = value.get("facts")
    if not isinstance(rows, list):
        raise MalformedAnswer("continuity extractor answer has no `facts` list")
    kept: list[dict[str, str]] = []
    for row in rows:
        if not isinstance(row, dict) or row.get("category") not in FACT_CATEGORIES:
            continue
        if not _quote_in(row.get("quote"), text):
            continue
        kept.append({key: str(row.get(key) or "").strip() for key in ("category", "subject", "fact", "quote")})
    return kept[:LEDGER_MAX_FACTS]


def _ledger_call(root: Path, task_id: str, role: str, capsule: dict[str, object], runner) -> dict[str, object]:
    """One ledger call through the plan: claimed, asked past an empty answer, parsed."""
    plan = _load_plan(root)
    if not any(task["id"] == task_id for task in plan["tasks"]):
        add_task(root, task_id, role, priority=85, outputs=[])
    else:
        _reopen_task(root, task_id)
    claim = None
    try:
        envelope = build_envelope(
            root, role=role, task_capsule=capsule, imports=[], state={}, tools=[],
            max_output_tokens=ROLE_BUDGETS[role][1],
        )
        claim = claim_task(root, task_id, request_hash=str(envelope["hash"]))
        attempt_dir = Path(claim["capsule"]).parent
        result = _ask_past_empty(runner, role, envelope, attempt_dir, *_role_ladder(root, role), asks=2, only_lower=True)
        mark_provider_accepted(root, claim["attempt"], str(result.get("session_id") or ""))
        value = _parse_contract_json(str(result["text"]))
        _release_claim(root, claim["attempt"], note="advisory pass complete", result=result, envelope=envelope)
        return value
    except Exception as failed:
        if claim is not None:
            try:
                _set_attempt_failure(root, claim["attempt"], block=False, reason=str(failed)[:200])
            except BookForgeError:
                pass
        raise


def _signature(earlier: str, later: str, earlier_quote: str, later_quote: str) -> str:
    return _sha256_bytes(_json_bytes([earlier, later, _squash(earlier_quote), _squash(later_quote)]))[:16]


def continuity_ledger(project: Path | str, book_id: str, *, provider=None) -> dict[str, object]:
    """Extract the facts of every closed chapter and flag what contradicts an earlier one."""
    root = _project_root(project)
    runner = provider or run_opencode_role
    if book_id not in {str(book["id"]) for book in list_books(root)}:
        raise BookForgeError(f"Unknown book: {book_id}")
    with _advance_lock(root, book_id):
        return _ledger_pass(root, book_id, runner)


CONTINUITY_REPAIR_ROUNDS = 2
CONTINUITY_EDIT_GROWTH = 3  # an edit may be this many times longer than the text it replaces, plus slack


def _validated_edits(flag: dict[str, object], texts: dict[str, str], value: dict[str, object]) -> list[dict[str, str]] | None:
    """The edits a reviser may apply for one flag, or None if any of them is not safe.

    The model is asked for exact-text edits so that the engine, not the model,
    decides whether one applies: the chapter must be one the flag names, the old
    text must occur once in it, and the replacement must stay small. One bad edit
    discards the flag's whole answer, since the others may depend on it.
    """
    rows = value.get("edits")
    if not isinstance(rows, list) or not rows or len(rows) > 4:
        return None
    allowed = {str(flag["chapter"]), str(flag["earlier_chapter"])}
    working = dict(texts)
    edits: list[dict[str, str]] = []
    for row in rows:
        if not isinstance(row, dict):
            return None
        chapter, old, new = str(row.get("chapter") or ""), row.get("old"), row.get("new")
        if chapter not in allowed or not isinstance(old, str) or not isinstance(new, str) or not old.strip() or old == new:
            return None
        if working[chapter].count(old) != 1 or len(new) > CONTINUITY_EDIT_GROWTH * len(old) + 200:
            return None
        working[chapter] = working[chapter].replace(old, new, 1)
        edits.append({"chapter": chapter, "old": old, "new": new, "why": str(row.get("why") or "").strip()[:300]})
    return edits


def _repair_continuity(root: Path, book_id: str, runner, *, rounds: int = CONTINUITY_REPAIR_ROUNDS) -> dict[str, object]:
    """Ask for the smallest edit that removes each open flag, apply it, and read again.

    The loop a person ran by hand: a flag, a fix in the English source, a fix in
    each translation, the ledger once more. The source is edited before anything is
    translated, so no translation has to be patched; a chapter that already has
    translations is adopted without `--keep-translations`, which marks them stale.
    Each edit is journalled with its old and new text. A flag whose answer is not
    safe, or touches a kept sentence (M114), stays open, and the gate on `translate`
    is what stops the book.
    """
    manuscript = root / "books" / book_id / "manuscript" / "chapters"
    journal = root / ".book-forge" / "continuity-repairs.jsonl"
    done: list[str] = []
    stale: set[str] = set()
    for number in range(1, rounds + 1):
        flags = [flag for flag in _open_flags(root, book_id)]
        if not flags:
            break
        touched: set[str] = set()
        edited = 0
        for flag in flags:
            pair = {str(flag["chapter"]), str(flag["earlier_chapter"])}
            if pair & touched:
                continue  # one of its chapters just changed: the next read decides whether it still stands
            texts = {name: (manuscript / f"{name}.md").read_text(encoding="utf-8") for name in pair if (manuscript / f"{name}.md").is_file()}
            if len(texts) != len(pair):
                continue
            try:
                value = _ledger_call(
                    root, f"LEDGERFIX-{book_id}-{flag['id']}-{number}", "continuity-reviser",
                    {"flag": {key: flag[key] for key in ("id", "reason", "quotes")}, "chapters": texts}, runner,
                )
            except Exception as failed:
                print(f"[continuity-reviser] {flag['id']} was not repaired: {str(failed)[:160]}", file=sys.stderr)
                continue
            edits = _validated_edits(flag, texts, value)
            if edits is None:
                print(f"[continuity-reviser] {flag['id']}: the answer named no edit that applies safely; the flag stays open", file=sys.stderr)
                continue
            held = next((
                (edit["chapter"], sentence) for edit in edits
                for sentence in [_kept_overlap(texts[edit["chapter"]], edit["old"], _kept_sentences(root, book_id, edit["chapter"]))]
                if sentence is not None
            ), None)
            if held is not None:
                print(f"[continuity-reviser] {flag['id']}: an edit touches a kept sentence of {held[0]}: \"{_quoted(held[1])[:80]}\"; the flag stays open", file=sys.stderr)
                continue
            for edit in edits:
                path = manuscript / f"{edit['chapter']}.md"
                path.write_text(path.read_text(encoding="utf-8").replace(edit["old"], edit["new"], 1), encoding="utf-8")
                _note_written(path)
                _append_journal(journal, [{"flag": flag["id"], "book": book_id, **edit, "when": time.time()}])
                touched.add(edit["chapter"])
                try:
                    outcome = adopt_artifact(root, f"SOURCE-{book_id}-{edit['chapter']}", reason=f"continuity repair {flag['id']}")
                    stale.update(str(item) for item in outcome.get("stale", []))
                except BookForgeError as failed:
                    print(f"[continuity-reviser] {edit['chapter']} edited, not adopted: {str(failed)[:160]}", file=sys.stderr)
                print(f"[continuity-reviser] {flag['id']}: {edit['chapter']}: {edit['old'][:60]!r} -> {edit['new'][:60]!r}", file=sys.stderr)
            done.append(str(flag["id"]))
            edited += 1
        if not edited:
            break
        _ledger_pass(root, book_id, runner)
    if stale:
        print(f"[continuity-reviser] translations now stale: {', '.join(sorted(stale))}", file=sys.stderr)
    return {"repaired": done, "open_flags": len(_open_flags(root, book_id)), "stale": sorted(stale)}


def repair_continuity(project: Path | str, book_id: str, *, provider=None) -> dict[str, object]:
    root = _project_root(project)
    if book_id not in {str(book["id"]) for book in list_books(root)}:
        raise BookForgeError(f"Unknown book: {book_id}")
    with _advance_lock(root, book_id):
        return _repair_continuity(root, book_id, provider or run_opencode_role)


def sequence_check_chapter(project: Path | str, book_id: str, chapter_id: str, *, provider=None) -> dict[str, object]:
    """Run the sequence check on a promoted chapter and adopt its edits (`revise --sequence`).

    The rounds are the ones a chapter runs before promotion, and an edit passes the
    same prose gate, measured against the chapter as it stands. The result is
    written as a continuity repair writes it: the manuscript is edited in place,
    each edit journalled with its old and new text in
    `.book-forge/sequence-repairs.jsonl`, the source chapter adopted, its
    translations made stale. Each round is written and journalled before the next
    is asked, so a failure in a later round keeps what the earlier ones applied. Its
    `exposition` and `argument` findings then go to the passage reviser as notes
    (M115). No reviser follows for the others, so what stays open after the last
    round is reported by name and the chapter keeps the edits made so far.
    """
    root = _project_root(project)
    runner = provider or run_opencode_role
    if book_id not in {str(book["id"]) for book in list_books(root)}:
        raise BookForgeError(f"Unknown book: {book_id}")
    path = root / "books" / book_id / "manuscript" / "chapters" / f"{chapter_id}.md"
    if not path.is_file():
        raise BookForgeError(f"{chapter_id} has no promoted prose to check")
    contract = _read_json(root / "books" / book_id / "chapters" / f"{chapter_id}.json")
    artifact_id = f"SOURCE-{book_id}-{chapter_id}"
    applied: list[str] = []
    stale: list[str] = []
    journal = root / ".book-forge" / "sequence-repairs.jsonl"

    def keep(row: dict[str, object], text: str) -> None:
        if not row["applied"]:
            return
        _write_bytes_atomic(path, _house_dashes(root, _with_contract_heading(text, contract)).encode("utf-8"))
        rows: list[dict[str, object]] = []
        for finding in row["findings"]:  # type: ignore[union-attr]
            if finding["id"] not in row["applied"]:  # type: ignore[operator]
                continue
            applied.append(f"{row['round']}:{finding['id']}")
            rows.append({
                "book": book_id, "chapter": chapter_id, "round": row["round"], "finding": finding["id"],
                "kind": finding["kind"], "issue": finding["issue"],
                "old": finding["edit"]["find"], "new": finding["edit"]["replace"], "when": time.time(),
            })
            print(
                f"[sequence-checker] {chapter_id}: {finding['edit']['find'][:60]!r} -> {finding['edit']['replace'][:60]!r}",
                file=sys.stderr,
            )
        _append_journal(journal, rows)

    with _advance_lock(root, book_id):
        before = path.read_text(encoding="utf-8")
        try:
            _checked, record = _sequence_check(
                root, book_id, chapter_id, contract, before, runner, parent_task=artifact_id,
                gate_contract=_revision_measure(contract, before),
                settled=_sequence_settled_before(root, book_id, chapter_id),
                check=f"{artifact_id}@{time.time_ns()}", on_round=keep,
            )
        finally:
            if applied:
                try:
                    outcome = adopt_artifact(root, artifact_id, reason="sequence check")
                    stale = sorted(str(item) for item in outcome.get("stale", []))
                except BookForgeError as failed:
                    print(f"[sequence-checker] {chapter_id} edited, not adopted: {str(failed)[:160]}", file=sys.stderr)
        if not record["open"]:
            # What a failed revision left open is answered by this check.
            _sequence_passed(root, book_id, chapter_id, list(record.get("settled") or []))  # type: ignore[arg-type]
        passages = _revise_sequence_notes(root, book_id, chapter_id, record, runner)
    open_findings = [
        {key: row.get(key) for key in ("id", "kind", "evidence", "issue", "why")}
        for row in record["open"]  # type: ignore[union-attr]
    ]
    for row in open_findings:
        print(f"[sequence-checker] {chapter_id}: {row['id']} stays open ({row['why']}): {row['issue']}", file=sys.stderr)
    if stale:
        print(f"[sequence-checker] translations now stale: {', '.join(stale)}", file=sys.stderr)
    skipped = [f"{row['round']}:{identifier}" for row in record["rounds"] for identifier in row.get("kept") or []]  # type: ignore[union-attr]
    return {
        "book": book_id, "chapter": chapter_id, "rounds": len(record["rounds"]),  # type: ignore[arg-type]
        "applied": applied, "open": open_findings, "skipped": skipped, "stale": stale, "passages": passages,
    }


def _auto_ledger(root: Path, book_id: str, provider, why: str) -> dict[str, object] | None:
    """Run the continuity ledger by itself, where a slip would otherwise travel on.

    It used to start only when a person typed `continuity ledger`, so a slip nobody
    went looking for was written into the next chapter and translated three times.
    Called with the lock already held (a chapter closing, a translation starting),
    never raises: a failed read is printed and the work goes on, because the ledger
    advises and the gate on `translate` is what stops. A substituted runner is left
    alone, as in the retry wait: tests and replays have their own calls to count.
    Switched off by `"continuity": {"auto": false}` in book-forge.yaml.
    """
    if provider is not None and provider is not run_opencode_role:
        return None
    try:
        settings = _read_json(root / "book-forge.yaml").get("continuity")
        if isinstance(settings, dict) and settings.get("auto") is False:
            return None
        report = _ledger_pass(root, book_id, provider or run_opencode_role)
    except Exception as failed:
        print(f"[continuity] ledger not run ({why}): {str(failed)[:160]}", file=sys.stderr)
        return None
    if report["open_flags"] and not (isinstance(settings, dict) and settings.get("repair") is False):
        try:
            outcome = _repair_continuity(root, book_id, provider or run_opencode_role)
            report = {**report, "repaired": outcome["repaired"], "open_flags": outcome["open_flags"]}
        except Exception as failed:
            print(f"[continuity] repair not run ({why}): {str(failed)[:160]}", file=sys.stderr)
    if report["open_flags"]:
        print(f"[continuity] {report['open_flags']} open flag(s) after {why}: see `continuity flags {book_id}`", file=sys.stderr)
    return report


def _ledger_pass(root: Path, book_id: str, runner) -> dict[str, object]:
    state = _read_json(root / "books" / book_id / "state.yaml")
    closed = sorted(str(value) for value in state.get("closed_chapters", []))
    if not closed:
        raise BookForgeError(f"{book_id} has no closed chapter to read")
    manuscript = root / "books" / book_id / "manuscript" / "chapters"
    texts: dict[str, str] = {}
    hashes: dict[str, str] = {}
    for chapter in closed:
        path = manuscript / f"{chapter}.md"
        if not path.is_file():
            raise BookForgeError(f"{chapter} is closed and has no manuscript file")
        texts[chapter] = path.read_text(encoding="utf-8")
        hashes[chapter] = _sha256_bytes(path.read_bytes())
    facts_dir = _ledger_dir(root, book_id) / "facts"
    facts: dict[str, list[dict[str, str]]] = {}
    extracted: list[str] = []
    reused: list[str] = []
    unread: list[dict[str, str]] = []
    for chapter in closed:
        stored = facts_dir / f"{chapter}.json"
        if stored.is_file() and _read_json(stored).get("source_hash") == hashes[chapter]:
            facts[chapter] = list(_read_json(stored)["facts"])
            reused.append(chapter)
            continue
        try:
            value = _ledger_call(
                root, f"LEDGER-{book_id}-{chapter}", "continuity-extractor",
                {"chapter": chapter, "chapter_markdown": texts[chapter]}, runner,
            )
            rows = _valid_facts(value, texts[chapter])
        except Exception as failed:
            print(f"[continuity-extractor] {chapter} was not read: {str(failed)[:160]}", file=sys.stderr)
            unread.append({"chapter": chapter, "why": str(failed)[:200]})
            continue
        facts_dir.mkdir(parents=True, exist_ok=True)
        _write_json(stored, {"schema": 1, "chapter": chapter, "source_hash": hashes[chapter], "facts": rows})
        facts[chapter] = rows
        extracted.append(chapter)
    ledger = _load_flags(root, book_id)
    checked: dict[str, str] = dict(ledger["checked"])  # type: ignore[arg-type]
    new_flags: list[str] = []
    compared: list[str] = []
    for index, chapter in enumerate(closed):
        earlier = {name: facts[name] for name in closed[:index] if facts.get(name)}
        if chapter not in facts:
            continue
        key = _sha256_bytes(_json_bytes([facts[chapter], earlier]))
        if checked.get(chapter) == key:
            continue
        if not earlier or not facts[chapter]:
            # Nothing to compare, and whatever this chapter was flagged for no longer stands.
            ledger["flags"] = [flag for flag in ledger["flags"] if not (flag["chapter"] == chapter and flag["state"] == "open")]  # type: ignore[union-attr]
            checked[chapter] = key
            continue
        try:
            value = _ledger_call(
                root, f"LEDGERCHECK-{book_id}-{chapter}", "continuity-checker",
                {"chapter": chapter, "chapter_facts": facts[chapter], "earlier_facts": earlier}, runner,
            )
            rows = value.get("contradictions")
            if not isinstance(rows, list):
                raise MalformedAnswer("continuity checker answer has no `contradictions` list")
        except Exception as failed:
            print(f"[continuity-checker] {chapter} was not compared: {str(failed)[:160]}", file=sys.stderr)
            unread.append({"chapter": chapter, "why": str(failed)[:200]})
            continue
        flags = [flag for flag in ledger["flags"] if not (flag["chapter"] == chapter and flag["state"] == "open")]  # type: ignore[union-attr]
        known = {flag["signature"] for flag in flags}
        number = max([int(str(flag["id"]).rsplit("-", 1)[1]) for flag in ledger["flags"]] + [0])  # type: ignore[union-attr]
        for row in rows:
            if not isinstance(row, dict):
                continue
            before = str(row.get("earlier_chapter") or "")
            earlier_quote, later_quote = row.get("earlier_quote"), row.get("later_quote")
            if before not in earlier or not _quote_in(earlier_quote, texts[before]) or not _quote_in(later_quote, texts[chapter]):
                print(f"[continuity-checker] {chapter}: a contradiction whose quotes the chapters do not contain was set aside", file=sys.stderr)
                continue
            signature = _signature(before, chapter, str(earlier_quote), str(later_quote))
            if signature in known:
                continue
            known.add(signature)
            number += 1
            flag_id = f"CF-{book_id}-{number:04d}"
            flags.append({
                "id": flag_id, "state": "open", "chapter": chapter, "earlier_chapter": before,
                "category": str(row.get("category") or ""),
                "quotes": [{"chapter": before, "quote": str(earlier_quote).strip()}, {"chapter": chapter, "quote": str(later_quote).strip()}],
                "reason": str(row.get("reason") or "").strip(), "signature": signature, "opened_at": time.time(),
            })
            new_flags.append(flag_id)
        ledger["flags"] = flags
        checked[chapter] = key
        compared.append(chapter)
    ledger["checked"] = checked
    _ledger_dir(root, book_id).mkdir(parents=True, exist_ok=True)
    _write_json(_flags_path(root, book_id), ledger)
    return {
        "book": book_id, "chapters": closed, "extracted": extracted, "reused": reused, "compared": compared,
        "new_flags": new_flags, "open_flags": len(_open_flags(root, book_id)), "unread": unread,
    }


def _open_flags(root: Path, book_id: str | None = None) -> list[dict[str, object]]:
    books = [book_id] if book_id else [str(book["id"]) for book in list_books(root)]
    found: list[dict[str, object]] = []
    for name in books:
        for flag in _load_flags(root, name)["flags"]:  # type: ignore[union-attr]
            if flag["state"] == "open":
                found.append({"book": name, **flag})
    return found


def continuity_flags(project: Path | str, book_id: str | None = None, *, include_resolved: bool = False) -> list[dict[str, object]]:
    root = _project_root(project)
    if book_id is None:
        books = [str(book["id"]) for book in list_books(root)]
    elif book_id in {str(book["id"]) for book in list_books(root)}:
        books = [book_id]
    else:
        raise BookForgeError(f"Unknown book: {book_id}")
    rows = []
    for name in books:
        for flag in _load_flags(root, name)["flags"]:  # type: ignore[union-attr]
            if include_resolved or flag["state"] == "open":
                rows.append({"book": name, **flag})
    return rows


def resolve_continuity_flag(project: Path | str, flag_id: str, reason: str) -> dict[str, object]:
    """Close a flag with the reason it was closed: the slip was fixed, or it is not one."""
    root = _project_root(project)
    if not reason or not reason.strip():
        raise BookForgeError("continuity resolve needs --reason TEXT")
    for book in list_books(root):
        ledger = _load_flags(root, str(book["id"]))
        for flag in ledger["flags"]:  # type: ignore[union-attr]
            if flag["id"] == flag_id:
                if flag["state"] != "open":
                    raise BookForgeError(f"{flag_id} is already resolved")
                flag["state"] = "resolved"
                flag["resolved"] = {"reason": reason.strip(), "when": time.time()}
                _write_json(_flags_path(root, str(book["id"])), ledger)
                return {"resolved": flag_id, "book": book["id"], "reason": reason.strip(), "open_flags": len(_open_flags(root, str(book["id"])))}
    raise BookForgeError(f"Unknown continuity flag: {flag_id}")


def _refuse_flagged_chapter(root: Path, book_id: str, chapter_id: str, *, accept_flags: bool) -> None:
    """Open flags on this chapter or an earlier one are what a translation would carry over."""
    held = [flag for flag in _open_flags(root, book_id) if str(flag["chapter"]) <= chapter_id]
    if not held:
        return
    listing = "; ".join(f"{flag['id']} ({flag['earlier_chapter']} against {flag['chapter']}: {flag['reason']})" for flag in held)
    if accept_flags:
        print(f"[translator] {chapter_id} goes ahead with {len(held)} open continuity flag(s) accepted: {listing}", file=sys.stderr)
        return
    raise BookForgeError(
        f"{chapter_id} is held back by {len(held)} open continuity flag(s): {listing}. "
        "Fix the manuscript and close each with `continuity resolve <flag-id> --reason TEXT`, "
        "or translate anyway with --accept-flags"
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="book-forge")
    parser.add_argument("--project", type=Path, default=Path.cwd())
    commands = parser.add_subparsers(dest="command", required=True)
    init = commands.add_parser("init")
    init.add_argument("--title")
    init.add_argument("--source-language", default="en")
    init.add_argument("--chorus-models", help="Comma-separated openrouter/... models; when omitted and TTY, prompts interactively")
    init.add_argument("--style", help="Prose style preset; when omitted and TTY, prompts interactively")
    init.add_argument("--openrouter-key-file", help="Path of the file that holds this project's OpenRouter key (written as {file:<path>}; never read by the engine)")
    init.add_argument("--openrouter-app-name", help="App name sent to OpenRouter as X-Title")
    reset = commands.add_parser("reset")
    reset.add_argument("--book", required=True)
    reset.add_argument("--scope", choices=("prose", "design", "translation"), default="prose")
    reset.add_argument("--locale", help="Required with --scope translation: the locale to redo")
    reset.add_argument("--chapter", help="Narrow prose or translation to one chapter, e.g. CH-0001")
    reset.add_argument("--yes", action="store_true", help="Required: reset removes written work")
    revise = commands.add_parser("revise", help="Rewrite only the passages a note points at, in a promoted chapter")
    revise.add_argument("--book", required=True)
    revise.add_argument("--chapter", required=True)
    revise.add_argument("--note", help="What to change; or use --notes")
    revise.add_argument("--anchor", help="Words of the passage the note is about")
    revise.add_argument("--notes", type=Path, help="JSON list of {note, anchor?} for several notes in one call, or {\"notes\": [...], \"keep\": [sentences]}")
    revise.add_argument("--keep", type=Path, help="JSON list of sentences every later revision of the chapter keeps word for word")
    revise.add_argument("--sequence", action="store_true", help="Read the chapter for order, staging, timeline and local repetition, and apply the checker's edits")
    humanize = commands.add_parser("humanize", help="Revise the passages of promoted chapters that read as generated prose")
    humanize.add_argument("--book", required=True)
    humanize.add_argument("--chapter", help="One chapter, e.g. CH-0001; every promoted chapter when omitted")
    continuity = commands.add_parser("continuity")
    continuity_commands = continuity.add_subparsers(dest="continuity_command", required=True)
    continuity_add = continuity_commands.add_parser("add")
    continuity_add.add_argument("name")
    continuity_add.add_argument("--kind", choices=("primary", "alternate"), default="alternate")
    continuity_add.add_argument("--fork-from")
    continuity_add.add_argument("--import", dest="imports", action="append", default=[])
    continuity_ledger_command = continuity_commands.add_parser("ledger", help="Extract each closed chapter's checkable facts and flag contradictions with earlier chapters")
    continuity_ledger_command.add_argument("book")
    continuity_repair_command = continuity_commands.add_parser("repair", help="Ask for the smallest edit that removes each open flag, apply it and read the book again")
    continuity_repair_command.add_argument("book")
    continuity_flags_command = continuity_commands.add_parser("flags", help="List the open continuity flags")
    continuity_flags_command.add_argument("book", nargs="?")
    continuity_flags_command.add_argument("--all", action="store_true", help="Include resolved flags")
    continuity_resolve = continuity_commands.add_parser("resolve", help="Close a continuity flag with a reason")
    continuity_resolve.add_argument("flag_id")
    continuity_resolve.add_argument("--reason", required=True)
    add_book_command = commands.add_parser("add-book")
    add_book_command.add_argument("title")
    add_book_command.add_argument("--continuity", default="CNT-0001")
    add_book_command.add_argument("--author", default="", help="Who wrote it; the project's author stands in when a book names none")
    relate = commands.add_parser("relate")
    relate.add_argument("books", nargs="+")
    relate.add_argument("--type", required=True)
    relate.add_argument("--import", dest="imports", action="append", default=[])
    relate.add_argument("--obligation", action="append", default=[])
    collection = commands.add_parser("collection")
    collection_commands = collection.add_subparsers(dest="collection_command", required=True)
    collection_add_command = collection_commands.add_parser("add")
    collection_add_command.add_argument("name")
    collection_add_command.add_argument("books", nargs="+")
    collection_order_command = collection_commands.add_parser("order")
    collection_order_command.add_argument("collection")
    collection_order_command.add_argument("books", nargs="+")
    collection_remove_command = collection_commands.add_parser("remove")
    collection_remove_command.add_argument("collection")
    runtime = commands.add_parser("runtime")
    runtime_commands = runtime.add_subparsers(dest="runtime_command", required=True)
    runtime_commands.add_parser("sync")
    _backfill_cache = runtime_commands.add_parser("backfill-cache")
    _backfill_cache.add_argument("--run", help="Only this run; default every run in the project")
    artifacts = commands.add_parser("artifacts")
    artifacts_commands = artifacts.add_subparsers(dest="artifacts_command", required=True)
    artifacts_backfill = artifacts_commands.add_parser("backfill")
    artifacts_backfill.add_argument("--book")
    artifacts_backfill.add_argument("--locale")
    migrate = commands.add_parser("migrate")
    migrate.add_argument("mode", choices=("check", "dry-run", "apply", "rollback"))
    pause = commands.add_parser("pause")
    pause.add_argument("--run")
    pause.add_argument("--emergency", action="store_true")
    resume = commands.add_parser("resume")
    resume.add_argument("--run")
    resume.add_argument("--resolve-unknown", action="append", default=[])
    resume.add_argument("--resolve-blocked", action="append", default=[])
    adopt = commands.add_parser("adopt", help="Accept a hand-edited source chapter as its current version")
    adopt.add_argument("artifact")
    adopt.add_argument("--reason", default="")
    adopt.add_argument("--keep-translations", action="store_true", help="Leave dependents current (wording-only fix)")
    status = commands.add_parser("status")
    status.add_argument("--book")
    status.add_argument("--run")
    status.add_argument("--locale")
    status.add_argument("--repair-view", action="store_true")
    design = commands.add_parser("design")
    design.add_argument("scope", choices=("universe", "book", "sync-outline", "reshape"))
    design.add_argument("--plan", type=Path, help="reshape: JSON file with the new ordered chapter list")
    design.add_argument("--book")
    design.add_argument("--brief", help="JSON string creating books/<book>/book-brief.json")
    design.add_argument("--no-chorus", action="store_true", help="Skip the default chorus ensemble")
    design.add_argument("--no-post-chorus", action="store_true", help="Skip post-design ensemble (keeps pre-design)")
    design.add_argument("--chorus-models", help="Comma-separated openrouter/... overrides for this chorus run")
    design.add_argument("--with-chorus-context", action="store_true", help="Inject latest chorus report into designer capsule")
    design.add_argument("--refresh", action="store_true", help="Universe only: re-run the design cycle against the current brief (pre-book only)")
    design.add_argument("--skip-brief", action="store_true", help="Bypass 00-BRIEF gate (or answer usa default)")
    run = commands.add_parser("run")
    run.add_argument("--book")
    run.add_argument("--task")
    run.add_argument("--next", action="store_true")
    translate = commands.add_parser("translate")
    translate.add_argument("action", choices=("add", "next", "run", "status", "review", "glossary", "sync"))
    translate.add_argument("--chapter", help="With review: read back one chapter instead of every translated one")
    translate.add_argument("--until-clean", action="store_true", help="With review: keep reading a chapter back until it converges, makes no progress, or hits the pass cap")
    translate.add_argument("--apply", action="store_true", help="With glossary: move rows that are not terms into the locale's notes; without it, report only")
    translate.add_argument("--retry-dead", action="store_true", help="With run|next: resolve as retry the tasks of this book and locale left unresolved by a process that is gone")
    translate.add_argument("--accept-flags", action="store_true", help="With run|next: translate chapters that have open continuity flags on them or on an earlier chapter")
    translate.add_argument("--confirm-carried", action="store_true", help="With sync: record that the listed source edits were applied to the translation by hand")
    translate.add_argument("--who", default="", help="With sync --confirm-carried: who applied them")
    translate.add_argument("book")
    translate.add_argument("locale")
    audit = commands.add_parser("audit")
    audit_scope = audit.add_mutually_exclusive_group()
    audit_scope.add_argument("--book")
    audit_scope.add_argument("--relation")
    audit_scope.add_argument("--continuity")
    audit.add_argument("--kind", choices=("continuity", "engagement"), default="continuity")
    audit.add_argument("--max-jobs", type=int, default=8)
    audit.add_argument("--override", action="store_true")
    chorus = commands.add_parser("chorus")
    chorus_commands = chorus.add_subparsers(dest="chorus_command", required=True)
    chorus_run = chorus_commands.add_parser("run")
    chorus_run.add_argument("--book")
    chorus_run.add_argument("--post-design", action="store_true", help="Re-read the last design product instead of the brief")
    chorus_run.add_argument("--chorus-models", help="Comma-separated openrouter/... overrides for this run")
    chorus_run.add_argument("--no-chorus", action="store_true", help="No-op (keeps CLI parity)")
    chorus_status = chorus_commands.add_parser("status")
    chorus_status.add_argument("--book")
    chorus_synth = chorus_commands.add_parser("synthesize")
    chorus_synth.add_argument("--book")
    chorus_synth.add_argument("--chorus-models", help="Comma-separated overrides for this synthesize run")
    chorus_apply = chorus_commands.add_parser("apply")
    chorus_apply.add_argument("--pick", help="Comma-separated finding IDs to apply")
    chorus_apply.add_argument("--book")

    advance = commands.add_parser("advance")
    advance.add_argument("--book", required=True)
    advance.add_argument("--locale", action="append", default=[], help="Translate into this locale; repeatable")
    advance.add_argument("--until", choices=ADVANCE_STAGES, default="export")
    bakeoff = commands.add_parser("bakeoff")
    bakeoff.add_argument("book")
    bakeoff.add_argument("chapter")
    bakeoff.add_argument("--models", required=True, help="Comma-separated models to draft this chapter with; nothing is promoted")
    bakeoff.add_argument("--locale", help="Compare translators instead of writers: each model translates this chapter into the locale and the monolingual reader scores it")
    bakeoff.add_argument("--rewriters", action="store_true", help="With --locale: compare the monolingual rewrite instead of the translation, over the chapter already on disk")
    bakeoff.add_argument("--passages", type=int, default=0, help="With --rewriters: how many passages of the chapter each candidate rewrites (0 = all)")
    export = commands.add_parser("export")
    export.add_argument("book")
    export.add_argument("--lang", required=True)
    export.add_argument("--format", choices=("epub", "pdf", "all"), default="all")
    export.add_argument("--draft", action="store_true", help="Allow partial export of available chapters for review (draft, not registered as final edition)")
    return parser


def _command_label(args: argparse.Namespace) -> str:
    """The command as its commit names it: its words and the book, chapter or locale it acts on."""
    words = [str(args.command)]
    for name in ("continuity_command", "collection_command", "runtime_command", "artifacts_command", "chorus_command", "action", "mode"):
        if getattr(args, name, None):
            words.append(str(getattr(args, name)))
    if args.command == "design":
        words.append(str(args.scope))
    for name in ("book", "chapter", "locale", "lang", "task", "artifact", "flag_id"):
        value = getattr(args, name, None)
        if isinstance(value, str) and value:
            words.append(value)
    if args.command == "reset":
        words.append(str(args.scope))
    return " ".join(words)


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return _run_command(args)
    except (BookForgeError, OSError, subprocess.SubprocessError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2


def _run_command(args: argparse.Namespace) -> int:
    # `init` commits the project it builds; every other command is one step (M111).
    with contextlib.nullcontext() if args.command == "init" else _engine_step(args.project, _command_label(args)):
        if args.command != "init":
            recover_transactions(args.project)
        if args.command == "init":
            title = args.title or args.project.name.replace("-", " ").title()
            cm = _parse_chorus_csv(args.chorus_models) if getattr(args, "chorus_models", None) is not None else None
            print(json.dumps(init_project(args.project, title, args.source_language, chorus_models=cm, style_preset=getattr(args, "style", None), openrouter_key_file=args.openrouter_key_file, openrouter_app_name=args.openrouter_app_name), sort_keys=True))
        elif args.command == "continuity" and args.continuity_command == "add":
            print(json.dumps(add_continuity(args.project, args.name, kind=args.kind, fork_from=args.fork_from, imports=args.imports), sort_keys=True))
        elif args.command == "continuity" and args.continuity_command == "ledger":
            print(json.dumps(continuity_ledger(args.project, args.book), sort_keys=True))
        elif args.command == "continuity" and args.continuity_command == "repair":
            print(json.dumps(repair_continuity(args.project, args.book), sort_keys=True))
        elif args.command == "continuity" and args.continuity_command == "flags":
            print(json.dumps({"flags": continuity_flags(args.project, args.book, include_resolved=args.all)}, sort_keys=True))
        elif args.command == "continuity" and args.continuity_command == "resolve":
            print(json.dumps(resolve_continuity_flag(args.project, args.flag_id, args.reason), sort_keys=True))
        elif args.command == "reset":
            print(json.dumps(reset_book(args.project, args.book, scope=args.scope, confirm=args.yes, locale=args.locale, chapter=args.chapter), sort_keys=True))
        elif args.command == "revise" and args.sequence:
            if args.note or args.notes or args.anchor:
                raise BookForgeError("revise --sequence takes no --note, --notes or --anchor")
            if args.keep:
                keep_sentences(args.project, args.book, args.chapter, _cli_keep(args))
            print(json.dumps(sequence_check_chapter(args.project, args.book, args.chapter), sort_keys=True))
        elif args.command == "revise":
            notes, keep = _cli_notes(args), _cli_keep(args)
            # Recorded first, so a sentence the chapter lacks is refused before any call.
            recorded = keep_sentences(args.project, args.book, args.chapter, keep) if keep else None
            if not notes and recorded is None:
                raise BookForgeError("revise needs a note or a sentence to keep")
            print(json.dumps(revise_passages(args.project, args.book, args.chapter, notes) if notes else recorded, sort_keys=True))
        elif args.command == "humanize":
            print(json.dumps(humanize_book(args.project, args.book, args.chapter), sort_keys=True))
        elif args.command == "add-book":
            print(json.dumps(add_book(args.project, args.title, continuity=args.continuity, author=args.author), sort_keys=True))
        elif args.command == "relate":
            print(json.dumps(add_relation(args.project, args.type, args.books, imports=args.imports, obligations=args.obligation), sort_keys=True))
        elif args.command == "collection" and args.collection_command == "add":
            print(json.dumps(collection_add(args.project, args.name, args.books), sort_keys=True))
        elif args.command == "collection" and args.collection_command == "order":
            print(json.dumps(collection_order(args.project, args.collection, args.books), sort_keys=True))
        elif args.command == "collection" and args.collection_command == "remove":
            collection_remove(args.project, args.collection)
            print(json.dumps({"removed": args.collection}, sort_keys=True))
        elif args.command == "runtime" and args.runtime_command == "sync":
            print(json.dumps(sync_runtime(args.project), sort_keys=True))
        elif args.command == "runtime" and args.runtime_command == "backfill-cache":
            print(json.dumps(backfill_call_cache(args.project, run=args.run), sort_keys=True))
        elif args.command == "artifacts" and args.artifacts_command == "backfill":
            print(json.dumps(backfill_artifacts(args.project, book=args.book, locale=args.locale), sort_keys=True))
        elif args.command == "migrate":
            print(json.dumps(migrate_project(args.project, args.mode), sort_keys=True))
        elif args.command == "pause":
            print(json.dumps(pause_run(args.project, run_id=args.run, emergency=args.emergency), sort_keys=True))
        elif args.command == "resume":
            resolutions = {}
            for value in args.resolve_unknown:
                if ":" not in value:
                    raise BookForgeError("--resolve-unknown must be TASK:retry or TASK:abandon")
                task, resolution = value.rsplit(":", 1)
                resolutions[task] = resolution
            blocked = {}
            for value in args.resolve_blocked:
                if ":" not in value:
                    raise BookForgeError("--resolve-blocked must be TASK:retry")
                task, resolution = value.rsplit(":", 1)
                blocked[task] = resolution
            print(json.dumps(resume_run(args.project, run_id=args.run, resolutions=resolutions, blocked_resolutions=blocked), sort_keys=True))
        elif args.command == "adopt":
            print(json.dumps(adopt_artifact(args.project, args.artifact, reason=args.reason, keep_dependents=args.keep_translations), sort_keys=True))
        elif args.command == "status":
            if args.repair_view:
                repair_plan_view(args.project)
            print(json.dumps(status_project(args.project, book_id=args.book, run_id=args.run, locale=args.locale), sort_keys=True))
        elif args.command == "design" and args.scope == "reshape":
            if not args.book or not args.plan:
                raise BookForgeError("design reshape requires --book and --plan")
            print(json.dumps(reshape_book_design(args.project, args.book, _read_json(args.plan)), sort_keys=True))
        elif args.command == "design" and args.scope == "sync-outline":
            if not args.book:
                raise BookForgeError("design sync-outline requires --book")
            print(json.dumps(design_sync_outline(args.project, args.book), sort_keys=True))
        elif args.command == "design" and args.scope == "universe":
            print(json.dumps(execute_universe_design(args.project, chorus_models=args.chorus_models, no_chorus=args.no_chorus, no_post_chorus=args.no_post_chorus, with_chorus_context=args.with_chorus_context, refresh=args.refresh, skip_brief=args.skip_brief), sort_keys=True))
        elif args.command == "design" and args.scope == "book":
            if not args.book:
                raise BookForgeError("design book requires --book")
            if args.brief:
                _write_book_brief(args.project, args.book, args.brief)
            print(json.dumps(execute_book_design(args.project, args.book, chorus_models=args.chorus_models, no_chorus=args.no_chorus, no_post_chorus=args.no_post_chorus, with_chorus_context=args.with_chorus_context, skip_brief=args.skip_brief), sort_keys=True))
        elif args.command == "chorus" and args.chorus_command == "run":
            # Standalone chorus without designer
            if args.no_chorus:
                print(json.dumps({"skipped": True, "reason": "--no-chorus"}, sort_keys=True))
            elif getattr(args, "post_design", False):
                root = _project_root(args.project)
                cfg = _read_json(root / "book-forge.yaml")
                models = _parse_chorus_models_arg(args.chorus_models, _chorus_models_from_config(cfg)) if args.chorus_models else _chorus_models_from_config(cfg)
                if args.book:
                    book_id = args.book
                    proposal = _book_proposal_from_artifacts(root, book_id)
                    imports = sorted({row["id"] for row in _book_canon_context(root, book_id, rebuild_indexes(root)) if row["id"] != "worldbuilding.md"})
                    print(json.dumps(run_chorus_post_design(args.project, {"scope": "book", "book": book_id, "imports": imports}, proposal, models), sort_keys=True))
                else:
                    proposal = _read_json(root / "universe" / "design.json")
                    print(json.dumps(run_chorus_post_design(args.project, {"scope": "universe", "imports": ["UNI-0001#kernel"]}, proposal, models), sort_keys=True))
            else:
                # Build envelope like designer would, then run chorus
                root = _project_root(args.project)
                cfg = _read_json(root / "book-forge.yaml")
                models = _parse_chorus_models_arg(args.chorus_models, _chorus_models_from_config(cfg)) if args.chorus_models else _chorus_models_from_config(cfg)
                if args.book:
                    book_id = args.book
                    # Need book context like execute_book_design
                    book = next(row for row in list_books(root) if row["id"] == book_id)
                    brief = _book_brief(root, book_id)
                    index = rebuild_indexes(root)
                    context = _book_canon_context(root, book_id, index)
                    imports = sorted({row["id"] for row in context if row["id"] != "worldbuilding.md"})
                    worldbuilding = next((row["content"] for row in context if row["id"] == "worldbuilding.md"), None)
                    envelope = build_envelope(root, role="designer", task_capsule={"scope": "book", "book": book, "brief": brief, "worldbuilding": worldbuilding}, imports=imports, state={}, tools=[], max_output_tokens=3000)
                    scope = {"scope": "book", "book": book_id, "brief": brief}
                else:
                    brief = _read_json(root / "universe" / "design-brief.json")
                    envelope = build_envelope(root, role="designer", task_capsule={"scope": "universe", "brief": brief}, imports=["UNI-0001#kernel"], state={}, tools=[], max_output_tokens=3000)
                    scope = {"scope": "universe", "brief": brief}
                print(json.dumps(run_chorus(args.project, scope, envelope, models), sort_keys=True))
        elif args.command == "chorus" and args.chorus_command == "status":
            print(json.dumps(chorus_status(args.project, book_id=args.book), sort_keys=True))
        elif args.command == "chorus" and args.chorus_command == "synthesize":
            print(json.dumps(chorus_synthesize(args.project, book_id=args.book, chorus_models=args.chorus_models), sort_keys=True))
        elif args.command == "chorus" and args.chorus_command == "apply":
            # Advisory-only: apply is manual; for now just report status.
            # Future: patch selected findings into worldbuilding/brief.
            if args.pick:
                picks = [s.strip() for s in args.pick.split(",") if s.strip()]
                print(json.dumps({"applied": picks, "scope": args.book or "universe", "note": "manual apply — edit canon/brief with synthesis patches"}, sort_keys=True))
            else:
                print(json.dumps(chorus_status(args.project, book_id=args.book), sort_keys=True))
        elif args.command == "run":
            print(json.dumps(run_next(args.project, book_id=args.book, task_id=args.task), sort_keys=True))
        elif args.command == "translate" and args.action == "add":
            print(json.dumps(add_translation(args.project, args.book, args.locale), sort_keys=True))
        elif args.command == "translate" and args.action == "review":
            print(json.dumps(review_translation(args.project, args.book, args.locale, chapter_id=args.chapter, until_clean=args.until_clean), sort_keys=True))
        elif args.command == "translate" and args.action == "glossary":
            print(json.dumps(prune_glossary(args.project, args.book, args.locale, apply=args.apply), sort_keys=True))
        elif args.command == "translate" and args.action == "sync":
            if args.confirm_carried:
                print(json.dumps({"confirmed": confirm_carried(args.project, args.book, args.locale, chapter_id=args.chapter, who=args.who)}, sort_keys=True))
            else:
                print(json.dumps({"pending": pending_carries(args.project, book_id=args.book, locale=args.locale)}, sort_keys=True, ensure_ascii=False))
        elif args.command == "translate" and args.action == "status":
            canonical = _canonical_locale(args.locale)
            print(json.dumps(_read_json(_project_root(args.project) / "books" / args.book / "translations" / canonical / "state.yaml"), sort_keys=True))
        elif args.command == "translate":
            print(json.dumps(run_translate_locked(args.project, args.book, args.locale, run_all=args.action == "run", retry_dead=args.retry_dead, accept_flags=args.accept_flags), sort_keys=True))
        elif args.command == "audit":
            if args.kind == "engagement":
                if not args.book:
                    raise BookForgeError("The engagement audit requires --book BOOK")
                print(json.dumps(audit_engagement(args.project, args.book), sort_keys=True))
            else:
                print(json.dumps(audit_continuity(args.project, book_id=args.book, relation_id=args.relation, continuity_id=args.continuity, max_jobs=args.max_jobs, override=args.override), sort_keys=True))
        elif args.command == "advance":
            print(json.dumps(advance_book(args.project, args.book, locales=args.locale, until=args.until), sort_keys=True))
        elif args.command == "bakeoff":
            chosen = [m.strip() for m in args.models.split(",") if m.strip()]
            if args.locale and args.rewriters:
                print(json.dumps(rewrite_bakeoff(args.project, args.book, args.chapter, args.locale, chosen, passages=args.passages), sort_keys=True))
            elif args.locale:
                print(json.dumps(translate_bakeoff(args.project, args.book, args.chapter, args.locale, chosen), sort_keys=True))
            else:
                print(json.dumps(draft_bakeoff(args.project, args.book, args.chapter, chosen), sort_keys=True))
        elif args.command == "export":
            results = {}
            if args.format in {"epub", "all"}:
                results["epub"] = export_epub(args.project, args.book, args.lang, draft=args.draft)
            if args.format in {"pdf", "all"}:
                results["pdf"] = export_pdf(args.project, args.book, args.lang, draft=args.draft)
            print(json.dumps(results, sort_keys=True))
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
