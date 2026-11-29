# Export EPUB and PDF editions

Use this route only for `export`.

Run `export BOOK --lang TAG --format epub|pdf|all` for a final edition, or add `--draft` for a partial review export. Export makes no model calls.

- Final (`--draft` not set): accepts only a complete, current, single-language source or requested locale workspace and refuses missing chapters, stale prose, pending boundary audits, mixed locale metadata, or stale source artifacts. Writes `dist/<book>/<lang>/<book>.epub` and `<book>.pdf`, validates, writes manifest, and registers the edition in the artifact DAG.
- Draft (`--draft`): exports whatever chapters are currently closed/completed for review, even if the book is incomplete. Requires at least one closed/completed chapter and matching markdown files on disk, but does not require all chapters, currentness, or boundary audit. Writes `dist/<book>/<lang>/<book>.draft.epub` and `<book>.draft.pdf` with `manifest.draft=true`, does not register as a final edition artifact. Use for manual feedback, proofreading, or sharing work-in-progress.

EPUB is assembled with deterministic member order, timestamps, identifiers, navigation, metadata, and validation. PDF uses the pinned WeasyPrint lock and hash-verified Noto Serif fonts (regular, bold, italic, bold italic), then validates A5 geometry, text order, and embedded Unicode fonts. In both formats `*text*` is set in italics and `**text**` in bold, in paragraphs and headings, so no markup asterisk is printed; a lone `*` and the `***` scene break stay as they are, and a navigation label or document title, which cannot hold a tag, carries the words without the marks. In a book whose style directives ask for American spelling, the source edition closes up a spaced em dash between two words (`word — word` becomes `word—word`); a dash beside a quotation mark or opening a paragraph, an en dash, a heading and every translation stay as written. Both formats write an input/toolchain manifest and register edition dependencies in the artifact DAG (draft exports skip DAG registration).

Report output paths and SHA-256 values. If a font or renderer pin drifts, stop and report the prerequisite; never fall back to host fonts or an unpinned tool.
