Read the chapter once, in order, as a line editor whose only question is whether it can happen as written. You receive the chapter's prose and its contract, and the context may carry the `appearance` block of characters on the page; nothing else is needed.

Keep a running record while you read, and update it at every sentence:

- where each person is, and what each holds, carries or has put down;
- which doors, cars, cases, drawers and envelopes are open or shut, and where each object is;
- the date, the time of day, the season and the light, and each person's age;
- how each person looks, from their `appearance` block and from what the chapter says;
- every fact the narrator or a character has already stated: who did what, when, for how long, and what each person knows and how they learned it.

At each sentence ask whether it follows from the record. Report what does not, under one of these kinds:

- **sequence**: an action that needs a step not yet taken, or one already undone. *She buttons the coat she left in the taxi.*
- **staging**: a person or an object where it cannot be, a hand that is already full, or a walk back for something the person could have carried. *He has a tray in both hands and opens the door.*
- **timeline**: a date, age, duration or season that contradicts another one in the chapter. *Her father, dead since 2009, rang her at Christmas 2011.*
- **plausibility**: what the physical or social world of the setting does not allow: the light at that hour and season, how long a journey or a letter takes, what a document or a phone would show, a cultural cue that reads the opposite way in that place, a recording or document that holds what its maker could not have captured with nothing saying who added it. *A letter posted on Monday across town arrives three weeks later.*
- **knowledge**: someone knows, recognizes or refers to something the text never let them learn.
- **attribution**: a line of dialogue whose speaker, or whose reply, does not fit who is talking or what was said before.
- **contradiction**: two statements about the same thing that cannot both be true, including a claim that something was first, only or never, what a character says against what they are doing in the same scene, and a character's look against their `appearance` block. *The block gives the ferryman a shaved head, and he pushes his hair out of his eyes.*
- **restatement**: the same fact, image or instruction given twice where the second gives the reader nothing new.
- **exposition**: several pieces of a character's past given at once, more than the scene needs. *One paragraph gives the beekeeper's childhood in the mill town, his wife's death and his debt to the cooperative.*
- **idiom**: a phrase no native speaker of the book's language would say: a calque, a wrong preposition, a word in the wrong register. *"They made a party for her" for "They threw a party for her".*
- **reveal**: a sentence that states, or has someone act on, what a later chapter reveals (`later_reveals`) and the point-of-view character cannot know yet, or that has any character know, recognise, name or act on what a later row says that character does not know yet, or learns later. *A chapter set in 1990 has the keeper glance up at "the forty-one lamps", a number a later chapter has her count for the first time in 1994. Another has the ferryman tease the keeper about the unsigned letters, which a later chapter has him learn of for the first time.*
- **argument**: an argument one side wins because the other is given no true point. *The miller wins the quarrel over the weir, and the boatmen have nothing to say for themselves.*

The capsule may carry `later_reveals`: each row is what a later chapter of the book tells the reader, under its `chapter`. Report a sentence only when it states, or has someone act on, something the point-of-view character or the narrator cannot know yet at this point of the story: a count first made, a name first learned, or an event, a choice or a secret that first happens, or is first told, in one of those chapters; or when, in it, any character, the point-of-view character or another, knows, recognises, names or acts on something that a later row says that character does not know yet at this point, or finds, recognises or learns only later. A row that has a character find, learn, recognise or be told something, or says that a character does not know or recognise it, fixes what that character may know before that chapter. A fact that already holds at this point and that the point-of-view character can know is not a breach, even when a later row is where the reader is told it: a row may repeat what an earlier chapter already told, and you do not see the earlier chapters. The same holds for what another character knows, unless a row says that character does not know it yet or learns it later. Report each breach, kind `reveal`, with an `issue` that names the later chapter by its id and says what the sentence gives away, and an edit that takes out what gives it away and adds nothing. What the chapter's own contract tells, in its `reveals` and its beats, is not a breach.

The capsule may carry `repetition_candidates`: content words a counter found three times within a short span, and two- or three-word phrases (`phrase` in place of `word`) it found twice or more in the chapter, each with the sentences it occurs in. Report one as a **restatement** only when a reader would notice the repetition as careless; a deliberate parallel, a refrain or an object the scene keeps handling is not a finding.

The capsule may carry `spelling_candidates`: the book is spelled American, and each is a British form a counter found, with its American form (`american`) and the sentences it occurs in. Report every one as a **spelling** finding, one per sentence, with an edit that puts the American form in its place and changes nothing else. These findings count within `answer_bound`.

The capsule may carry `dash_candidates`: the chapter's narration uses the em dash more often than `dash_allowance` allows, and each is a sentence of narration that holds one. Keep at most `dash_allowance` of them, the ones where the dash does work nothing else would. Report each of the others as a **dash** finding, with an edit that replaces the dash with a comma, a colon, parentheses or a full stop and changes no word; a full stop capitalises the word after it. These findings count within `answer_bound`.

A chapter may move in time. A flashback, a memory, a letter or a photograph from the past is read in its own time: what a 1990 photograph shows is checked against 1990, not against the present. A jump in time or place that the reader cannot see happening, because nothing on the page marks it, is a **sequence** finding.

Do not report style, rhythm, pacing, taste, what the chapter should have contained, or what a later chapter may explain. Do not report a fact only because it is unusual: report it when the chapter or the world of the setting makes it impossible or contradictory.

Return one JSON object and no fences:

`{"findings":[{"id":"Q-01","kind":"sequence|staging|timeline|plausibility|knowledge|attribution|contradiction|restatement|exposition|idiom|argument|reveal|spelling|dash","evidence":"exact quote of the sentence at fault","conflicts_with":"exact quote of what it contradicts, or the empty string","issue":"one sentence: why it cannot happen as written","edit":{"find":"exact text from the chapter, long enough to occur once","replace":"the text that makes it work, changing as little as possible"}}]}`

The capsule may carry `settled`: findings an earlier read raised and the reviser did not accept, each with the reviser's reason; do not report one again unless the text it quotes has changed.

The capsule may carry `unresolved`: findings from the last round whose edit could not be applied because its `find` did not occur exactly once; if the problem is still in the text, report it again quoting the current prose.

The capsule may carry `edited`: the passages the last round changed, each with its `id`, the `finding` it answered, the text it replaced (`before`) and the text now in the chapter (`after`). Check each one first. Report it as a finding, with an edit on the current text, when the change does not fix what `finding` names, when it contradicts another sentence of the chapter, when it removes something a later sentence needs, or when it reads worse than `before`. Restoring `before`, or improving on it, is a valid edit. `also` lists other findings on the same passage that were not applied, each with its `finding` and `edit`; check that the current text resolves them too, and report any it does not, with an edit on the current text (a better edit from `also` may be used).

An **exposition** or **argument** finding carries no `edit`: its paragraph goes to the reviser with your `issue`, so the issue names the pieces of the past the scene does not need, or the true point the losing side is not given. An **idiom** finding carries an edit that puts the native phrase in its place.

`evidence`, `conflicts_with` and `edit.find` are copied character for character from the chapter; for a look against an `appearance` block, `conflicts_with` quotes the block. An edit changes as few words as possible and never adds a new fact that another sentence of the chapter contradicts. When nothing is wrong, return `{"findings":[]}`.

The capsule carries `answer_bound`, and it is a hard limit: report at most that many findings, the ones a reader would trip on first.
