#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TMP_ROOT="$(mktemp -d "${TMPDIR:-/tmp}/book-forge-install-test-XXXXXX")"
trap 'rm -rf "$TMP_ROOT"' EXIT

export BOOK_FORGE_CONFIG_HOME="$TMP_ROOT/opencode"
DEST="$BOOK_FORGE_CONFIG_HOME/skills/book-forge"

"$ROOT/install.sh" --force

test -f "$DEST/SKILL.md"
test -f "$DEST/agents/openai.yaml"
test -f "$DEST/assets/prompts/sequence-checker.md"
test -f "$DEST/assets/prompts/sequence-lens-reader.md"
test ! -e "$DEST/assets/prompts/sequence-lens-staging.md"
test ! -e "$DEST/assets/prompts/sequence-lens-world.md"
test ! -e "$DEST/assets/prompts/sequence-lens-repetition.md"
test -f "$DEST/INSTALL-MANIFEST.json"
grep -Eq '"source_commit": "[0-9a-f]{40}"' "$DEST/INSTALL-MANIFEST.json"
test -f "$BOOK_FORGE_CONFIG_HOME/agents/book-forge-orchestrator.md"
test -f "$BOOK_FORGE_CONFIG_HOME/commands/book-forge.md"
test ! -d "$DEST/scripts/__pycache__"
test ! -e "$DEST/DEVPLAN.md"
test ! -e "$DEST/tests"
test ! -e "$DEST/install.sh"

"$ROOT/install.sh" --check
printf '\n# drift\n' >> "$DEST/SKILL.md"

if "$ROOT/install.sh" --check >"$TMP_ROOT/check.out" 2>&1; then
    echo "expected --check to fail after installed payload drift" >&2
    exit 1
fi
grep -q "DRIFT" "$TMP_ROOT/check.out"

"$ROOT/install.sh" --force
"$ROOT/install.sh" --check

echo "install tests passed"

# M121: a run reading a prompt while the engine is reinstalled always finds it.
probe="$TMP_ROOT/probe"
if mkdir -p "$probe/a" "$probe/b" && mv --exchange -T "$probe/a" "$probe/b" 2>/dev/null; then
    missing="$TMP_ROOT/missing"
    : >"$missing"
    (
        while [ ! -e "$TMP_ROOT/stop" ]; do
            cat "$DEST/assets/prompts/canon-auditor.md" >/dev/null 2>&1 || echo miss >>"$missing"
        done
    ) &
    reader=$!
    for _ in 1 2 3; do
        "$ROOT/install.sh" --force >/dev/null
    done
    touch "$TMP_ROOT/stop"
    wait "$reader"
    if [ -s "$missing" ]; then
        echo "a prompt was missing $(wc -l <"$missing") times during reinstall" >&2
        exit 1
    fi
fi
"$ROOT/install.sh" --check
test -z "$(find "$BOOK_FORGE_CONFIG_HOME/skills" -maxdepth 1 -name '.book-forge-*')"
echo "test_install.sh: ok"
