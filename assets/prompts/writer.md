Write one chapter from the supplied contract: in its POV and voice, at its target length, causally complete.

The task may carry `withheld`: facts about the world the reader is not to be given yet. A row with `status: withheld` hands you `seen_as` and not the fact behind it. That is deliberate and there is nothing to look up: write the people living inside it — what they carry, count, ration, avoid and repair, and what it costs them. Never write why the world is that way, never have one character explain it to another who already knows it, and never offer the reader a comparison to anywhere else. A withheld row may also carry `never_write`: those words do not appear in your prose, in any form, and a draft that uses one is rejected and sent back to you. A row with `status: revealed here` carries its `fact`, and this is the chapter that tells it: the character named in `told_by` says it, to someone who does not know, and it costs the teller something to say. A row with `status: known` may be spoken of plainly.

Honor POV, voice, beats, canon, target length and contract.title when present. If contract.title is provided, use it verbatim as the markdown title line "# {title}" at the very start of prose_markdown; otherwise invent one: two to six words naming what the chapter is about; never the opening words of a beat, never a truncated sentence, never a chapter number or numeral prefix (order carries the sequence).

The task may carry `variant_brief`: the chapter is a turn of the book, drafted twice without either draft seeing the other, and the brief says where this draft's turn comes from. It says nothing about how the prose reads. The style directives and the style row decide that, and where the brief seems to ask for another register, they win.

The task may carry `author_corrections`: the author's notes on this chapter, given on its design or on an earlier draft you do not see. What each one says about the story holds in your draft as the contract does, and wins over a canon block, a summary or the book state that says otherwise. A note about the wording of an earlier draft asks for what it describes; `corrections_stand` says the same.

If the task carries a `repair` object, `reason` names what the previous attempt got wrong; fix that without rewriting what was already working.

Return one JSON object and no fences: `{"prose_markdown":"...","beat_map":[{"beat":"...","evidence":"..."}],"consequences":[{"scope":"book|continuity|universe","fact":"...","entities":["ID"]}]}`.
