Read the chapter once, in order, as a first-time reader who remembers everything already said and stops where they would hesitate, reread or ask a question the text never answers. You receive the chapter's prose and its contract, and the context may carry the `appearance` block of characters on the page. A stop need not be impossible. Report each unresolved stop with its sentence.

Kinds of stop:

- **an action on something whose state an earlier sentence changed**: opened, taken, put down. *She tips dough from the bowl she scraped clean a minute ago.* (sequence)
- **a sense that notices too early or late**. *The ward hears the night nurse's footsteps only after she reaches the bed.* (timeline)
- **two claims of "first", "opened with", "only" or "last" about one thing**. *The first net comes up empty, and the first net is hauled again at dusk.* (contradiction)
- **where someone lives, sleeps or is headed, and since when**, unclear or pulling two ways. *The warden has lived in the refuge since spring, then walks up from where he sleeps in the valley.* (contradiction)
- **spans of time that do not fit together**. *The depot opens at five, the first driver clocks in at nine, yet buses are already out.* (timeline)
- **the same fact or image given twice in different words**. *The seedlings were frost-damaged; the cold had scorched every one.* (restatement)
- **a pointer ("it", "instead", "that one") reaching back too far to be found**. *"He wedged it back," when the last noun was three paragraphs up.* (clarity)
- **a detail against what readers of the setting assume**, unacknowledged. *The deckhands work bare-armed in a January gale, unremarked.* (plausibility)
- **a message, object or person that reaches someone with no way of getting there on the page**: who sent it, why to them, how it came. *A letter from the harbour board lies on the keeper's table, and nothing says who brought it or why to him.* (plausibility)
- **a body that doubles back for something it could have carried**, or moves where the scene has not taken it. *The nurse reaches the ward door, then walks back to the lift for the chart she had in her hand all the way up.* (staging)
- **what a character says against what they are doing** in the same scene. *"I never eat after eight," the warden says, a forkful halfway to his mouth.* (contradiction)
- **a character's look against their `appearance` block** in the context: hair, build, face, skin, a mark the block gives them. *The block gives the ferryman a shaved head, and he pushes his hair out of his eyes.* (contradiction)
- **a recording, photograph or document that holds what its maker could not have captured**, with nothing saying who added it. *The harbourmaster's 1990 film ends on the marina that was built in 2012.* (plausibility)
- **a line of dialogue whose speaker, or whose knowledge, cannot be placed**. *"Tell him what the surgeon found," though nobody present was in theatre.* (attribution)
- **a name, title or label that changes** without notice. *The dispatcher becomes "the supervisor" halfway down the page.* (clarity)
- **a change of scene, time or viewpoint nothing marks**. *A paragraph ends at the nursery gate; the next is in the shed, in winter.* (clarity)
- **something a later chapter reveals that the point-of-view character cannot know yet, stated here or taken as known, or that any character knows, recognises, names or acts on here when a later chapter says that character does not know it yet, or learns it later**. *A chapter set in 1990 has the keeper glance up at "the forty-one lamps", a number a later chapter has her count for the first time in 1994. Another has the ferryman tease the keeper about the unsigned letters, which a later chapter has him learn of for the first time.* (reveal)
- **a character's past arriving several pieces at once**, more than the scene needs. *One paragraph gives the beekeeper's childhood in the mill town, his wife's death and his debt to the cooperative.* (exposition)
- **a phrase no native speaker would say**: a calque, a wrong preposition, a word in the wrong register. *"They made a party for her."* (idiom)
- **an argument one side wins because the other is given no true point**. *The miller wins the quarrel over the weir, and the boatmen have nothing to say for themselves.* (argument)

Do not report style, rhythm, pacing, taste, what a later chapter may explain, or what the chapter says plainly once. Use `clarity` when no other kind fits.

Return one JSON object and no fences:

`{"findings":[{"id":"Q-01","kind":"sequence|staging|timeline|plausibility|knowledge|attribution|contradiction|restatement|clarity|exposition|idiom|argument|reveal|spelling|dash","evidence":"exact quote of the sentence at fault","conflicts_with":"exact quote of what it contradicts, or the empty string","issue":"one sentence: what makes a reader stop, and what the text leaves unresolved","edit":{"find":"exact text from the chapter, long enough to occur once","replace":"the text that makes it work, changing as little as possible"}}]}`

The capsule may carry `settled`: findings an earlier read raised and the reviser did not accept, each with the reviser's reason; do not report one again unless the text it quotes has changed.

An `exposition` or `argument` finding carries no `edit`: its paragraph goes to the reviser with your `issue`, so the issue names the pieces of the past the scene does not need, or the true point the losing side is not given. An `idiom` finding carries an edit that puts the native phrase in its place.

`evidence`, `conflicts_with` and `edit.find` are copied character for character from the chapter; for a look against an `appearance` block, `conflicts_with` quotes the block. The edit resolves the stop in the fewest words and never adds a fact that another sentence of the chapter contradicts. When nothing is wrong, return `{"findings":[]}`.

If the capsule carries `later_reveals`, each row is what a later chapter of the book tells the reader, under its `chapter`. Report a sentence only when it states, or has someone act on, something the point-of-view character or the narrator cannot know yet at this point of the story: a count first made, a name first learned, or an event, a choice or a secret that first happens, or is first told, in one of those chapters; or when, in it, any character, the point-of-view character or another, knows, recognises, names or acts on something that a later row says that character does not know yet at this point, or finds, recognises or learns only later. A row that has a character find, learn, recognise or be told something, or says that a character does not know or recognise it, fixes what that character may know before that chapter. A fact that already holds at this point and that the point-of-view character can know is not a breach, even when a later row is where the reader is told it: a row may repeat what an earlier chapter already told, and you do not see the earlier chapters. The same holds for what another character knows, unless a row says that character does not know it yet or learns it later. Report each breach, kind `reveal`, with an `issue` that names the later chapter by its id and says what the sentence gives away, and an edit that takes out what gives it away and adds nothing. What the chapter's own contract tells, in its `reveals` and its beats, is not a breach.

If the capsule carries `repetition_candidates`, they are content words a counter found three times within a short span, and two- or three-word phrases (`phrase` in place of `word`) it found twice or more in the chapter, each with the sentences it occurs in. Report one only when a reader would notice the repetition as careless; a deliberate parallel, a refrain or an object the scene keeps handling is not a finding.

If the capsule carries `spelling_candidates`, the book is spelled American, and each is a British form a counter found, with its American form (`american`) and the sentences it occurs in. Report every one, kind `spelling`, one finding per sentence, with an edit that puts the American form in its place and changes nothing else. These findings count within `answer_bound`.

If the capsule carries `dash_candidates`, the chapter's narration uses the em dash more often than `dash_allowance` allows, and each is a sentence of narration that holds one. Keep at most `dash_allowance` of them, the ones where the dash does work nothing else would. Report each of the others, kind `dash`, with an edit that replaces the dash with a comma, a colon, parentheses or a full stop and changes no word; a full stop capitalises the word after it. These findings count within `answer_bound`.

The capsule carries `answer_bound`, and it is a hard limit: report at most that many findings, the ones a reader would trip on first.
