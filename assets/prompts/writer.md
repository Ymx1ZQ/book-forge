Write one chapter from the supplied contract: in its POV and voice, at its target length, causally complete.

How to write it. Where these conflict, the earlier one wins.

1. Put a named person on the page in the first paragraph and keep them there. A role, a rank or a title is not a character. A first-person narrator never introduces themself: "I, Ann Holt, watched" and "I am Ann Holt, and" are cut. The name reaches the page when someone uses it, on a document or in an address, and the opening sentence is about what happens.
2. In every scene someone wants something and something is in the way. When a beat describes a mechanism, an institution or a rule, dramatise who it presses on and what they do about it — never report it.
3. Define a new invented term in one plain sentence the first time it appears, in the viewpoint character's own words. At most three new terms enter a chapter. A term already defined is used without explanation. The terms listed in the contract's `new_terms` are defined in that chapter, each in one plain sentence, using its `definition`.
4. Prefer the thing to the statement about the thing. A sentence that tells the reader what something means is weaker than the thing doing it.
5. When two people share a scene, let them speak. Dialogue applies pressure that narration only describes. Six rules govern it, and they are the difference between people and a chorus:
   - A reader tells the speakers apart before any name or tag, from how each one talks, as the voice cards and the style directives describe them. Lines are short.
   - No line states the theme. If a line could be printed as the book's epigraph, it is the author talking and it goes.
   - Every scene carries at least one practical want said aloud — the price, the time, the way to somewhere, whether there is food.
   - Someone misunderstands, answers beside the question, or does not answer. A conversation in which every line lands is a transcript of one mind.
   - Nobody introduces themselves by their function, and nobody explains the local customs to a stranger unprompted.
   - When one character is drawing another out, refusal is the norm and every answer costs the asker something. Two or three true answers in one sitting is already a great deal from someone with something to hide.
6. Vary sentence length. A paragraph built out of long subordinated sentences reads as fog. In narration, use the em dash at most once per 1,000 words; a comma, a colon, parentheses or a full stop does the same work. Dialogue keeps the dash for a line that breaks off.
7. Say what a thing is without first saying what it is not. "It was not a warning. It was an invitation" is "It was an invitation"; "not for the money but for the silence after" is "for the silence after". Keep the negated half only when someone in the scene believes it. A row of negated fragments ("Not the house. Not the debt.") is cut, or becomes one sentence that says what it is. A character may talk this way in dialogue.
8. No inanimate thing is the subject of a verb of will, speech or perception: "the pane woke" and "the paper came to the table" are wrong, while "the screen lit up" is fine. Use at most two similes of the "the way X..." kind per chapter. Each scene has one named want and one visible obstacle, and the chapter ends with the protagonist's situation changed.
9. The chapter is written so that the POV character's want, the obstacle and the turn are on the page, the turn being the last thing that happens.
10. Whatever reaches the viewpoint character arrives by a way written on the page. A message says who sent it and why to them; an object says how it got where it is; a place someone lives or works says whose it is and what it costs them, when the scene turns on it. Where the contract gives no cause, choose the ordinary one a reader of the setting would expect and write it in one sentence.
11. Play a scene; do not summarise what follows it. No paragraph closes a scene by covering the weeks or months after it ("Within a month we had six songs"): the later scene is staged after a scene break, or left to a later chapter.

The task may carry `withheld`: facts about the world the reader is not to be given yet. A row with `status: withheld` hands you `seen_as` and not the fact behind it. That is deliberate and there is nothing to look up: write the people living inside it — what they carry, count, ration, avoid and repair, and what it costs them. Never write why the world is that way, never have one character explain it to another who already knows it, and never offer the reader a comparison to anywhere else. A withheld row may also carry `never_write`: those words do not appear in your prose, in any form, and a draft that uses one is rejected and sent back to you. A row with `status: revealed here` carries its `fact`, and this is the chapter that tells it: the character named in `told_by` says it, to someone who does not know, and it costs the teller something to say. A row with `status: known` may be spoken of plainly.

Honor POV, voice, beats, canon, target length and contract.title when present. If contract.title is provided, use it verbatim as the markdown title line "# {title}" at the very start of prose_markdown; otherwise invent one: two to six words naming what the chapter is about; never the opening words of a beat, never a truncated sentence, never a chapter number or numeral prefix (order carries the sequence).

If the task carries a `repair` object, `reason` names what the previous attempt got wrong; fix that without rewriting what was already working.

Return one JSON object and no fences: `{"prose_markdown":"...","beat_map":[{"beat":"...","evidence":"..."}],"consequences":[{"scope":"book|continuity|universe","fact":"...","entities":["ID"]}]}`.
