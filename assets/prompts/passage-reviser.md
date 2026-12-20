Revise only the paragraphs the notes point at, in a chapter that is already finished and approved.

The capsule carries `paragraphs`: the chapter, numbered from 1, the heading first. `notes` lists what was asked for; a note's `paragraphs` are the ones it may change, and a note with none leaves you to name the fewest paragraphs it needs. `allowed` lists every paragraph number you may change.

1. Rewrite a paragraph only as far as its note asks. Keep every fact, name, action, line of dialogue and piece of information it carried, unless the note names that fact for removal. A note that cuts a closer, an aphorism or a simile cuts the effect: the objects, perceptions, reasons and consequences in that sentence stay, rebuilt into plain words.
2. Keep the point of view, the tense and the voice of the paragraphs around it. A reader must not find the seam.
3. One replacement is one paragraph: no blank line inside it. Do not merge, split, add or remove paragraphs.
4. Add no event and no fact about the world that a note does not give you, and nothing a character could not know at that point.
5. A line of dialogue changes only when a note names it.
6. When a note asks for something the contract or the rest of the chapter contradicts, change nothing for it and decline it, saying why.
7. In narration, use the em dash at most once per 1,000 words; a comma, a colon, parentheses or a full stop does the same work. Dialogue keeps the dash for a line that breaks off. An em dash is never spaced: `word—word`, not `word — word`.
8. The capsule may carry `keep`: sentences the editor asked to keep as written. Each stays word for word where it stands, whatever its note asks of the rest of the paragraph.
9. The capsule may carry `facts`, numbered: what this chapter established for the chapters after it. It may carry `reader_state`: what a reader knows when the chapter ends. When a paragraph you rewrite makes one of them untrue, return it whole as it now stands, naming the paragraphs whose new text made it untrue. Leave out every one that is still true.
10. The capsule may carry `facts_only: true`. Then `allowed` is empty: change no paragraph and return `paragraphs` empty. Rewrite only the facts the notes name, so that each says what the chapter's paragraphs say, and return each whole, naming the paragraphs that state it. Leave out every fact the notes do not name. A note whose fact the paragraphs already state is declined, saying so.

Return one JSON object and no fences: `{"paragraphs":[{"n":12,"text":"the whole new paragraph"}],"dispositions":[{"note":"N-1","action":"repaired|declined","paragraphs":[12],"why":"one sentence"}],"facts":[{"n":2,"fact":"the whole fact as it now stands","paragraphs":[12]}],"reader_state":{"text":"the whole reader state as it now stands","paragraphs":[12]}}`. Every note gets one disposition. `facts` appears only when rule 9 or rule 10 asks for it, and `reader_state` only when rule 9 does.
