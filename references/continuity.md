# Check continuity across closed chapters

Use this route for `continuity ledger`, `continuity flags` and `continuity resolve`.

Slips between chapters survive a chapter-by-chapter review: an interval of a month and a half in one chapter and two months in a later one, the same night in a blouse and in a dress, the same heaps called cones and then pyramids, gossip at four in the morning under a dawn sky. They are cheap to fix before the book is translated and costly after.

## `continuity ledger <book>`

Reads every closed chapter of the book and writes the contradictions it finds as open flags.

1. A `continuity-extractor` call per closed chapter lists its checkable facts: elapsed-time statements and intervals, clock times and time of day, clothing, the names used for recurring objects and places, and who knows what. Each fact carries a verbatim quote. A fact whose quote is not in the chapter is dropped. The list is stored in `books/<BOOK>/work/continuity/facts/<CHAPTER>.json` with the source hash of the chapter, and a chapter whose hash has not changed is not read again.
2. A `continuity-checker` call per chapter compares its facts with those of every earlier chapter. A contradiction becomes a flag only when both quotes are found in the chapters it names. A chapter is compared again only when its own facts or an earlier chapter's facts changed.

Flags are stored in `books/<BOOK>/work/continuity/flags.json`. A flag has an id (`CF-<BOOK>-0001`), the later chapter, the earlier chapter, both quotes, a category and a one-sentence reason. Both roles run at a low cost: the extractor at `low`, the checker at `medium`, through the pins in `roles.<role>` like any other role. A chapter that cannot be read or compared is listed under `unread` and the rest go on.

Run it after chapters close and again after any source fix. Flags that no longer hold when the chapter is read again are dropped; flags closed by hand stay closed.

## `continuity flags [<book>] [--all]`

Lists the open flags, or every flag with `--all`. `status` also shows the open flags of the book under `continuity_flags_open`.

## `continuity resolve <flag-id> --reason TEXT`

Closes a flag. The reason is required and stored: the slip was fixed in the manuscript, or it is not a slip (time passes between the chapters, a character is said to wear different clothes). Fix the manuscript first when it is a slip, then run `adopt` and the ledger again.

## The translation gate

`translate next` and `translate run` refuse a chapter while the book has an open flag on that chapter or on an earlier one. The refusal names the flags and the command that closes them and nothing is translated or paid for. `--accept-flags` translates anyway and prints the flags it let through.

## It runs by itself

The ledger starts without a command at two points: when a chapter closes, and before `translate` picks its next chapter. The second catches a source that was fixed by hand since its facts were read, so a fix that opened a new contradiction is flagged before it is translated. A pass reads again only the chapters whose text changed, one call each. Each chapter is compared with all the closed chapters before it, so an edited chapter is compared again, and so is every closed chapter after it: an edit to an early chapter costs a comparison call for each chapter that follows. A pass over an unchanged book costs nothing. A failure is printed and the work goes on; the gate on `translate` is what stops. To turn it off, set `"continuity": {"auto": false}` in `book-forge.yaml`; `continuity ledger <book>` still runs it by hand.

## It repairs what it finds

When a pass leaves a flag open, `continuity-reviser` is asked for the smallest edit that removes it, given the flag, its two quotes and the full text of both chapters. It answers in exact-text edits (`chapter`, `old`, `new`, `why`). The engine applies an edit only when the chapter is one the flag names, `old` occurs exactly once in it, `new` differs from `old` and stays short; one edit that fails discards the flag's whole answer and leaves the flag open. An applied edit is written to the manuscript, journalled in `.book-forge/continuity-repairs.jsonl` with the old and new text, and the source is adopted, which marks any translation of that chapter stale; `translate next` carries the changed paragraph into it. The ledger then reads the book again; the loop stops when no flag is open or a round edits nothing, at most `CONTINUITY_REPAIR_ROUNDS` (2) rounds. What remains open stops `translate`, and `continuity flags` lists it for a person.

A quote is cut by the extractor, sometimes mid-sentence, and the flag's reason is written from it. So each quote the reviser is given carries `sentence`, the whole sentence (or sentences, up to `CONTINUITY_SENTENCE_MAX` characters) it was cut from, when that is longer than the quote. The reviser is told to read each chapter from the sentence rather than from the reason. When it brings one side into line with the other, the edit adds nothing that neither chapter states. The flag's stored quotes and signature are unchanged.

The reviser reads two chapters, and a number it changes in one of them may be the one other chapters count from. So it is also given `elsewhere`: the ledger facts of other chapters that share a number and a content word with the flag's quotes. A fact counts only when its chapter is unchanged since the fact was read. It is told to change the side that disagrees with them, or to answer no edit. The engine then checks the answer itself. An edit that takes a number out of `old` holds the flag's whole answer when another chapter's fact states that number and shares a content word with `old`. Nothing is written. The flag stays open with a `held` record giving the number, the chapters that state it and the proposed edits. `continuity flags` shows the record, and the `translate` gate says why the repair was held. A held flag is not asked again. If either chapter changes, the flag is raised afresh and asked again. A person applies the proposed edit by hand or closes the flag with `continuity resolve`. Numbers are read from digits and from English number words. "one" and "first" standing alone are not read as numbers.

An edit to a chapter that already has translations leaves each of them pinned to the source text it was translated from. The repair returns them under `carry`, each with the numbers of the source paragraphs changed since that text, counted as `adopt` counts them under `not_carried`, and prints one line for each. `translate next` carries those paragraphs, or a person edits the translation and adopts it. The later translations of the same locale read stale too, because each follows the one before it. They are returned under `through` and printed as a count: their own sources did not change and their prose needs nothing. Once every chapter the book plans is closed, a safe answer is not written. Nothing more is drafted from the text by then, and every chapter has been reviewed, so a repair would rewrite reviewed prose and its translations. Each edit would also set the chapters after it to be compared again, and those comparisons raise new flags. The answer is held on the flag instead, as a number is held above: `continuity flags` shows the proposed edits, and the `translate` gate says the book is closed. A person applies the edit by hand or closes the flag with `continuity resolve`. The reviser is also told to read the lines after the passage it changes. A reply or an excuse that answers the old words must still answer the new ones, and no character may say aloud what the chapter keeps unsaid. When no edit meets that, it answers no edit. `continuity repair <book>` runs the loop on demand; `"continuity": {"repair": false}` in `book-forge.yaml` turns off the automatic run and keeps the flags.

