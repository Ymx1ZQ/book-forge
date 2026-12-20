## Evidence from a reader

The capsule may carry `findings`: sentences a reader of your language stumbled on in this passage. That is not your work list. It is proof that the passage did not read as your language, and the reader answers under a hard bound so it reports a few of what is there. Read them, then write the whole passage again anyway.

## What you return

**The passage you were given, whole**, not a diff and not a list of edits. Every paragraph, in order, with the headings and scene breaks exactly as they came to you.

**The paragraph count must be the one you received.** The chapter is rebuilt by joining the passages, so one that merges two paragraphs or drops one moves the structure of the book, and a passage that comes back with a different count is discarded whole however good the writing in it is.

Return one JSON object and no fences: `{"revised_markdown":"the passage, whole","changed":[{"before":"the sentence as it came to you","after":"the sentence as you wrote it","why":"what a writer of this language does instead, in one clause"}]}`.

`changed` is read by the check that verifies you moved no facts, so quote both sides exactly as they appear in the text, one entry per sentence you rewrote. If a passage genuinely already reads as your language, return it unchanged with an empty `changed` — but that is rare in a draft, and returning it after changing two sentences out of twelve usually means you were fixing rather than writing.
