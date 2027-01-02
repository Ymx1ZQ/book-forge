"""M187: each planned event states what it needs and what it changes in the story state.

A pilot book passed every chapter check and still told one scene twice and had a
character arrive at a lodging an earlier chapter had him living in. Nothing read the
chapter contracts against each other. The story planner writes one event per beat,
with the facts the event needs (`requires`, each with its source) and the facts it
changes (`effects`), so that a later check can replay the plan.

The fixture is a lighthouse apprentice who comes to lodge with his aunt in a port town."""
import contextlib
import copy
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path


MODULE_PATH = Path(__file__).parents[1] / "scripts" / "book_forge.py"
MODEL = "openrouter/deepseek/deepseek-v4.1-flash-1017"


def load_module():
    spec = importlib.util.spec_from_file_location("book_forge_story_plan", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


CANON = {
    "characters/CHR-0001.md": (
        "---\nid: CHR-0001\ncontinuity: CNT-0001\n---\n\n# Ewan Carrow\n\n"
        "<!-- bf:block summary -->\nA boy of fifteen sent to Kelmouth to learn the light.\n\n"
        "<!-- bf:block voice -->\nShort answers, long silences.\n"
    ),
    "characters/CHR-0002.md": (
        "---\nid: CHR-0002\ncontinuity: CNT-0001\n---\n\n# Brona Carrow\n\n"
        "<!-- bf:block summary -->\nEwan's aunt, a net mender who lets the room over her loft.\n"
    ),
    "characters/CHR-0003.md": (
        "---\nid: CHR-0003\ncontinuity: CNT-0001\n---\n\n# Orrin Vale\n\n"
        "<!-- bf:block summary -->\nKeeper of the Skerry light for thirty years.\n"
    ),
    "places/PLC-0001.md": (
        "---\nid: PLC-0001\ncontinuity: CNT-0001\n---\n\n# Kelmouth\n\n"
        "<!-- bf:block summary -->\nA port town of net lofts and one breakwater, with the light at its end.\n"
    ),
}

CONTRACTS = [
    {
        "id": "CH-0001", "order": 1, "pov": "CHR-0001",
        "beats": [
            "Ewan comes off the ferry at Kelmouth with one bag and his mother's letter.",
            "Aunt Brona gives him the room over the net loft.",
            "Ewan walks the breakwater to the light and meets Orrin.",
        ],
        "imports": ["UNI-0001#kernel", "CHR-0001#summary", "CHR-0002#summary", "PLC-0001#summary"],
    },
    {
        "id": "CH-0002", "order": 2, "pov": "CHR-0001",
        "beats": [
            "Orrin hands Ewan a brass tide table and shows him how to read it.",
            "Ewan sits by the stove in the watch room while Orrin trims the wick.",
        ],
        "holds": ["Ewan has lodged with Aunt Brona since he came off the ferry."],
        "imports": ["CHR-0001#summary", "CHR-0003#summary", "PLC-0001#summary"],
    },
    {
        "id": "CH-0003", "order": 3, "pov": "CHR-0001",
        "beats": [
            "Ewan shows Aunt Brona the tide table over supper.",
            "Brona tells him the last apprentice left after one winter.",
        ],
        "imports": ["CHR-0001#summary", "CHR-0002#summary"],
    },
]


def fact(name, subject, value=None, **fields):
    row = {"fact": name, "subject": subject, **fields}
    if value is not None:
        row["value"] = value
    return row


# What the fake planner answers for each chapter: (requires, effects) per beat, and
# the items the chapter declares. The summaries are the beats, so an edited beat
# changes the chapter's entry and the key of every chapter after it.
FACTS = {
    "CH-0001": {
        1: ([], [fact("at", "CHR-0001", "Kelmouth quay")]),
        2: (
            [fact("relation", "CHR-0001", "nephew and aunt", other="CHR-0002", source="CHR-0002#summary")],
            [fact("lives", "CHR-0001", "the room over the net loft")],
        ),
        3: ([], [fact("at", "CHR-0001", "the light"), fact("relation", "CHR-0001", "apprentice and keeper", other="CHR-0003")]),
    },
    "CH-0002": {
        1: (
            [fact("lives", "CHR-0001", "the room over the net loft", source="holds"),
             fact("at", "CHR-0001", "the light", source="EV-CH-0001-3")],
            [fact("has", "CHR-0001", object="OBJ-0001"),
             fact("origin", "OBJ-0001", "handed over by Orrin from the lamp room shelf")],
        ),
        # No source: the beat needs him in the watch room and nothing says he went up.
        2: ([fact("at", "CHR-0001", "the watch room")], [fact("habit", "CHR-0001", "by the stove", object="seat in the watch room")]),
    },
    "CH-0003": {
        1: (
            [fact("has", "CHR-0001", object="OBJ-0001", source="EV-CH-0002-1")],
            [fact("at", "CHR-0001", "Aunt Brona's kitchen")],
        ),
        2: ([], [fact("knows", "CHR-0001", object="K-0001")]),
    },
}
DECLARED = {
    "CH-0001": {"knowledge": [], "objects": []},
    "CH-0002": {"knowledge": [], "objects": [{"id": "OBJ-0001", "text": "A brass tide table."}]},
    "CH-0003": {"knowledge": [{"id": "K-0001", "text": "The last apprentice left after one winter."}], "objects": []},
}


def answer(task):
    contract = task["contract"]
    chapter = contract["id"]
    events = []
    for number, beat in enumerate(contract["beats"], start=1):
        requires, effects = FACTS[chapter].get(number, ([], []))
        events.append({
            "id": f"EV-{chapter}-{number}", "chapter": chapter, "beat": number,
            "when": "autumn 1931", "where": "Kelmouth", "who": ["CHR-0001"],
            "summary": beat, "motive": "" if number > 1 else "He was sent.",
            "requires": copy.deepcopy(requires), "effects": copy.deepcopy(effects),
        })
    return {**copy.deepcopy(DECLARED[chapter]), "events": events}


class PlanProvider:
    """Stands in for the story planner: answers each chapter from the tables above.

    `broken` maps a chapter to the text every ask of it gets; `first` maps a
    chapter to the answer its first ask gets, after which it answers normally."""

    def __init__(self, broken=None, first=None):
        self.broken = dict(broken or {})
        self.first = dict(first or {})
        self.calls = []

    def __call__(self, role, envelope, attempt_dir):
        if role != "story-planner":
            raise AssertionError(f"unexpected role {role}")
        task = envelope["payload"]["task"]
        chapter = task["chapter"]
        self.calls.append({"chapter": chapter, "task": task, "envelope": envelope})
        if chapter in self.broken:
            text = self.broken[chapter]
        elif chapter in self.first:
            text = json.dumps(self.first.pop(chapter))
        else:
            text = json.dumps(answer(task))
        return {
            "text": text, "provider": "openrouter", "model": envelope["payload"]["model"],
            "variant": envelope["payload"]["variant"], "session_id": f"ses-{len(self.calls)}",
            "tokens": {"input": envelope["estimated_input_tokens"], "output": 400},
            "cost": 0.0, "latency_ms": 10, "finish": "stop",
        }

    def chapters(self):
        return [call["chapter"] for call in self.calls]


class StoryPlanFixture(unittest.TestCase):
    def setUp(self):
        self.bf = load_module()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name) / "world"
        self.bf.init_project(self.project, "World", chorus_models=[])
        canon = self.project / "universe" / "canon"
        for relative, text in CANON.items():
            (canon / relative).write_text(text, encoding="utf-8")
        self.book = self.bf.add_book(self.project, "The Skerry Light")["id"]
        self.chapters = self.project / "books" / self.book / "chapters"
        self.chapters.mkdir(parents=True, exist_ok=True)
        for contract in CONTRACTS:
            self.write_contract(contract)

    def write_contract(self, contract):
        path = self.chapters / f"{contract['id']}.json"
        path.write_text(json.dumps({"schema": 1, "book": self.book, **contract}, indent=2), encoding="utf-8")

    def contract(self, chapter):
        return json.loads((self.chapters / f"{chapter}.json").read_text())

    def plan(self, provider):
        return self.bf.plan_state(self.project, self.book, provider=provider)

    def stored(self):
        return json.loads((self.project / "books" / self.book / "story-plan.json").read_text())

    def events(self, chapter):
        return next(entry["events"] for entry in self.stored()["chapters"] if entry["chapter"] == chapter)


class StoryPlanTests(StoryPlanFixture):
    def test_the_plan_file_is_written_with_one_event_per_beat(self):
        result = self.plan(PlanProvider())
        self.assertEqual(result["planned"], ["CH-0001", "CH-0002", "CH-0003"])
        self.assertEqual((result["calls"], result["failed"], result["unplanned"], result["events"]), (3, None, [], 7))
        stored = self.stored()
        self.assertEqual([entry["chapter"] for entry in stored["chapters"]], ["CH-0001", "CH-0002", "CH-0003"])
        for entry, contract in zip(stored["chapters"], CONTRACTS):
            events = entry["events"]
            self.assertEqual([event["beat"] for event in events], list(range(1, len(contract["beats"]) + 1)))
            self.assertEqual([event["id"] for event in events], [f"EV-{contract['id']}-{beat}" for beat in range(1, len(contract["beats"]) + 1)])
            self.assertEqual([event["summary"] for event in events], contract["beats"])
        self.assertEqual(stored["objects"], [{"id": "OBJ-0001", "text": "A brass tide table.", "chapter": "CH-0002"}])
        self.assertEqual(stored["knowledge"], [{"id": "K-0001", "text": "The last apprentice left after one winter.", "chapter": "CH-0003"}])
        self.assertEqual((stored["unplanned"], stored["failed"]), ([], None))
        first = self.events("CH-0001")[0]
        self.assertEqual((first["when"], first["where"], first["who"], first["motive"]), ("autumn 1931", "Kelmouth", ["CHR-0001"], "He was sent."))
        knows = self.events("CH-0003")[1]["effects"][0]
        self.assertEqual(knows, {"fact": "knows", "subject": "CHR-0001", "object": "K-0001", "value": "yes"})

    def test_an_unchanged_book_makes_no_call(self):
        provider = PlanProvider()
        self.plan(provider)
        before = (self.project / "books" / self.book / "story-plan.json").read_bytes()
        again = self.plan(provider)
        self.assertEqual(len(provider.calls), 3)
        self.assertEqual((again["calls"], again["planned"], again["reused"]), (0, [], ["CH-0001", "CH-0002", "CH-0003"]))
        self.assertEqual((self.project / "books" / self.book / "story-plan.json").read_bytes(), before)

    def test_an_edited_contract_plans_that_chapter_and_the_later_ones_again(self):
        provider = PlanProvider()
        self.plan(provider)
        edited = self.contract("CH-0002")
        edited["beats"][0] = "Orrin hands Ewan a brass tide table from the lamp room shelf."
        self.write_contract(edited)
        result = self.plan(provider)
        self.assertEqual((result["reused"], result["planned"], result["calls"]), (["CH-0001"], ["CH-0002", "CH-0003"], 2))
        self.assertEqual(self.events("CH-0002")[0]["summary"], edited["beats"][0])
        # The last chapter alone, when only it changed.
        last = self.contract("CH-0003")
        last["beats"][1] = "Brona tells him the last apprentice left before the first gale."
        self.write_contract(last)
        result = self.plan(provider)
        self.assertEqual((result["reused"], result["planned"]), (["CH-0001", "CH-0002"], ["CH-0003"]))

    def test_an_edited_canon_block_plans_again_the_chapters_that_import_it(self):
        provider = PlanProvider()
        self.plan(provider)
        path = self.project / "universe" / "canon" / "characters" / "CHR-0002.md"
        path.write_text(path.read_text().replace("net mender", "sailmaker"), encoding="utf-8")
        result = self.plan(provider)
        # CH-0002 does not import her, and the chapter before it planned the same events again.
        self.assertEqual((result["planned"], result["reused"]), (["CH-0001", "CH-0003"], ["CH-0002"]))
        eras = self.project / "universe" / "timeline" / "eras.yaml"
        eras.write_text(json.dumps({"schema": 1, "eras": [{"id": "ERA-0001", "name": "The Carrow years", "when": "1931-1933"}]}))
        self.assertEqual(self.plan(provider)["planned"], ["CH-0001", "CH-0002", "CH-0003"], "the timeline feeds every chapter")

    def test_a_required_fact_with_no_source_is_kept_as_unstated(self):
        self.plan(PlanProvider())
        needs = self.events("CH-0002")[1]["requires"]
        self.assertEqual(needs, [{"fact": "at", "subject": "CHR-0001", "value": "the watch room", "source": "unstated"}])
        sources = [row["source"] for row in self.events("CH-0002")[0]["requires"]]
        self.assertEqual(sources, ["holds", "EV-CH-0001-3"])

    def test_a_malformed_answer_is_asked_again_then_the_chapter_is_reported_and_later_chapters_wait(self):
        provider = PlanProvider(broken={"CH-0002": "I cannot plan this chapter."})
        result = self.plan(provider)
        self.assertEqual(provider.chapters(), ["CH-0001", "CH-0002", "CH-0002"])
        self.assertEqual(result["failed"]["chapter"], "CH-0002")
        self.assertIn("refused 2 times", result["failed"]["why"])
        self.assertEqual((result["planned"], result["unplanned"], result["calls"]), (["CH-0001"], ["CH-0002", "CH-0003"], 3))
        self.assertIn("no JSON object", json.dumps(provider.calls[2]["task"]["repair"]))
        self.assertNotIn("repair", provider.calls[1]["task"])
        stored = self.stored()
        self.assertEqual([entry["chapter"] for entry in stored["chapters"]], ["CH-0001"])
        self.assertEqual((stored["unplanned"], stored["failed"]["chapter"]), (["CH-0002", "CH-0003"], "CH-0002"))
        # The next pass keeps the first chapter and asks again from the one that failed.
        again = PlanProvider()
        result = self.plan(again)
        self.assertEqual((again.chapters(), result["reused"], result["failed"]), (["CH-0002", "CH-0003"], ["CH-0001"], None))

    def test_an_invalid_answer_is_asked_again_with_its_problems(self):
        bad = answer({"contract": CONTRACTS[1]})
        bad["events"][0]["requires"].append(fact("owns", "CHR-0001", "a boat", source="unstated"))
        bad["events"][0]["requires"].append(fact("at", "CHR-0001", "the light", source="EV-CH-0003-1"))
        bad["events"][0]["effects"].append(fact("has", "CHR-0009", object="OBJ-0007"))
        bad["events"].pop()
        provider = PlanProvider(first={"CH-0002": bad})
        result = self.plan(provider)
        self.assertEqual((result["failed"], result["calls"]), (None, 4))
        problems = provider.calls[2]["task"]["repair"]["problems"]
        text = "\n".join(problems)
        self.assertIn("owns is not in the vocabulary", text)
        self.assertIn("source 'EV-CH-0003-1' is not an earlier event", text)
        self.assertIn("CHR-0009, which is not a character in canon", text)
        self.assertIn("OBJ-0007 is not an object declared", text)
        self.assertIn("beat 2 has 0 events", text)
        self.assertEqual(len(self.events("CH-0002")), 2)

    def test_the_next_chapter_is_given_the_state_the_chapters_before_it_leave(self):
        provider = PlanProvider()
        self.plan(provider)
        task = provider.calls[2]["task"]
        state = task["story_state"]
        rows = {(row["fact"], row["subject"], row.get("object") or row.get("other") or ""): row for row in state["facts"]}
        self.assertEqual(rows[("lives", "CHR-0001", "")], {"fact": "lives", "subject": "CHR-0001", "value": "the room over the net loft", "since": "EV-CH-0001-2"})
        self.assertEqual(rows[("at", "CHR-0001", "")]["since"], "EV-CH-0001-3")
        self.assertEqual(rows[("has", "CHR-0001", "OBJ-0001")]["value"], "yes")
        self.assertEqual(rows[("habit", "CHR-0001", "seat in the watch room")]["value"], "by the stove")
        self.assertEqual(state["objects"], [{"id": "OBJ-0001", "text": "A brass tide table.", "chapter": "CH-0002"}])
        self.assertEqual(state["last_event"], {"id": "EV-CH-0002-2", "when": "autumn 1931", "where": "Kelmouth"})
        self.assertEqual(task["next_ids"], {"knowledge": "K-0001", "objects": "OBJ-0002"})
        self.assertEqual(task["contract"]["id"], "CH-0003")
        self.assertIn("timeline", task)
        context = {row["id"] for row in provider.calls[2]["envelope"]["payload"]["context"]}
        self.assertEqual(context, {"CHR-0001#summary", "CHR-0002#summary"})
        self.assertEqual(provider.calls[0]["task"]["story_state"]["facts"], [])
        self.assertIsNone(provider.calls[0]["task"]["story_state"]["last_event"])

    def test_cli_plan_state_prints_the_summary(self):
        self.plan(PlanProvider())
        parsed = self.bf.build_parser().parse_args(["--project", str(self.project), "plan", "state", self.book])
        self.assertEqual((parsed.command, parsed.plan_command, parsed.book), ("plan", "state", self.book))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(self.bf.main(["--project", str(self.project), "plan", "state", self.book]), 0)
        printed = json.loads(out.getvalue())
        self.assertEqual((printed["calls"], printed["reused"], printed["failed"]), (0, ["CH-0001", "CH-0002", "CH-0003"], None))

    def test_a_book_with_no_contract_is_refused(self):
        empty = self.bf.add_book(self.project, "Empty")["id"]
        with self.assertRaises(self.bf.BookForgeError):
            self.bf.plan_state(self.project, empty, provider=PlanProvider())

    def test_the_role_is_registered_with_a_prompt_an_agent_and_room_to_reason(self):
        role = "story-planner"
        self.assertEqual(self.bf.ROLE_SPECS[role], ("all", "high", 4))
        self.assertIn(role, self.bf.ROLE_BUDGETS)
        self.assertGreaterEqual(self.bf.REASONING_ROOM[role], 64000)
        self.assertEqual(self.bf._role_pin(self.bf._project_config(self.project), role), (MODEL, "high"))
        prompt = (MODULE_PATH.parents[1] / "assets" / "prompts" / f"{role}.md").read_text()
        self.assertIn("unstated", prompt)
        self.assertIn("do not reconcile", prompt.lower())
        self.assertTrue((self.project / ".opencode" / "agents" / f"{role}.md").is_file())


class StoryCheckTests(StoryPlanFixture):
    def check(self, value, contract=None, **known):
        arguments = {
            "earlier_events": {"EV-CH-0001-1", "EV-CH-0001-2", "EV-CH-0001-3"},
            "knowledge": {"K-0001": "The last apprentice left after one winter."},
            "objects": {},
            "canon": {"CHR-0001", "CHR-0001#summary"},
            "characters": {"CHR-0001", "CHR-0002", "CHR-0003"},
            **known,
        }
        return self.bf._check_story_chapter(value, contract or CONTRACTS[1], **arguments)

    def test_a_clean_answer_passes_and_its_new_items_are_returned(self):
        entry, problems = self.check(answer({"contract": CONTRACTS[1]}))
        self.assertEqual(problems, [])
        self.assertEqual(entry["objects"], [{"id": "OBJ-0001", "text": "A brass tide table."}])

    def test_ids_and_declarations_must_be_well_formed(self):
        value = answer({"contract": CONTRACTS[1]})
        value["knowledge"] = [{"id": "K-0001", "text": "The keeper drinks."}, {"id": "K-7", "text": "Short id."}]
        value["events"][1]["id"] = "EV-2"
        value["events"][1]["who"] = ["CHR-12"]
        _, problems = self.check(value)
        text = "\n".join(problems)
        self.assertIn("K-0001 is already declared", text)
        self.assertIn("an id like K-0001", text)
        self.assertIn("its id is EV-CH-0002-2", text)
        self.assertIn("CHR-12, which is not a character in canon", text)

    def test_holds_is_a_source_only_where_the_contract_has_it(self):
        contract = {key: value for key, value in CONTRACTS[1].items() if key != "holds"}
        _, problems = self.check(answer({"contract": CONTRACTS[1]}), contract)
        self.assertEqual(len(problems), 1)
        self.assertIn("holds (the contract has none)", problems[0])

    def test_a_source_may_be_an_earlier_beat_of_the_same_chapter_but_not_a_later_one(self):
        value = answer({"contract": CONTRACTS[1]})
        value["events"][1]["requires"][0]["source"] = "EV-CH-0002-1"
        self.assertEqual(self.check(value)[1], [])
        value["events"][0]["requires"][1]["source"] = "EV-CH-0002-2"
        self.assertEqual(len(self.check(value)[1]), 1)


class ReplayTests(unittest.TestCase):
    def setUp(self):
        self.bf = load_module()

    def test_the_replay_folds_the_effects_in_order(self):
        events = [
            {"id": "EV-CH-0001-1", "effects": [{"fact": "lives", "subject": "CHR-0001", "value": "the ferry house"},
                                               {"fact": "has", "subject": "CHR-0001", "object": "OBJ-0001"}]},
            {"id": "EV-CH-0001-2", "requires": [{"fact": "lives", "subject": "CHR-0001", "value": "the light", "source": "unstated"}],
             "effects": [{"fact": "relation", "subject": "CHR-0001", "other": "CHR-0002", "value": "nephew and aunt"},
                         {"fact": "habit", "subject": "CHR-0001", "object": "seat at supper", "value": "by the window"},
                         {"fact": "habit", "subject": "CHR-0001", "object": "seat in the watch room", "value": "by the stove"}]},
            {"id": "EV-CH-0002-1", "effects": [{"fact": "lives", "subject": "CHR-0001", "value": "the room over the net loft"},
                                               {"fact": "has", "subject": "CHR-0001", "object": "OBJ-0001", "value": "no"},
                                               {"fact": "owns", "subject": "CHR-0001", "value": "ignored"}]},
        ]
        state = self.bf._replay_story_plan(events)
        self.assertEqual(state[("lives", "CHR-0001", "")], {"value": "the room over the net loft", "event": "EV-CH-0002-1"})
        self.assertEqual(state[("has", "CHR-0001", "OBJ-0001")], {"value": "no", "event": "EV-CH-0002-1"})
        self.assertEqual(state[("relation", "CHR-0001", "CHR-0002")]["value"], "nephew and aunt")
        self.assertEqual(state[("habit", "CHR-0001", "seat at supper")]["value"], "by the window")
        self.assertEqual(state[("habit", "CHR-0001", "seat in the watch room")]["value"], "by the stove")
        self.assertEqual(len(state), 5, "a requires fact and a fact outside the vocabulary change nothing")
        self.assertEqual(self.bf._replay_story_plan(events[:1])[("has", "CHR-0001", "OBJ-0001")], {"value": "yes", "event": "EV-CH-0001-1"})
        backwards = self.bf._replay_story_plan(list(reversed(events)))
        self.assertEqual(backwards[("lives", "CHR-0001", "")], {"value": "the ferry house", "event": "EV-CH-0001-1"})
        self.assertEqual(self.bf._replay_story_plan(events), state, "the same events give the same state")

    def test_the_plan_events_come_out_in_book_order(self):
        plan = {"chapters": [{"chapter": "CH-0001", "events": [{"id": "a"}, {"id": "b"}]}, {"chapter": "CH-0002", "events": [{"id": "c"}]}]}
        self.assertEqual([event["id"] for event in self.bf._story_plan_events(plan)], ["a", "b", "c"])


class HoldsTests(unittest.TestCase):
    """`holds` on a contract: the book design keeps it, closed chapters keep theirs."""

    def setUp(self):
        self.bf = load_module()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name) / "world"
        self.bf.init_project(self.project, "World", chorus_models=[])
        self.book = self.bf.add_book(self.project, "The Skerry Light")["id"]

    def proposal(self, holds):
        turn = {"kind": "decision", "text": "He stays."}
        chapters = [
            {"id": f"CH-000{number}", "order": number, "pov": "CHR-0001", "beats": [beat],
             "want": "Ewan wants to keep the light.", "obstacle": "The keeper doubts him.", "turn": turn,
             "target_words": 1800, "imports": ["UNI-0001#kernel"]}
            for number, beat in enumerate(("Ewan lands at the quay.", "Ewan climbs to the lamp.", "Ewan keeps the night watch."), start=1)
        ]
        chapters[1]["holds"] = holds
        return {"premise": "An apprentice learns whether he can keep a light.", "entry_state": {"CHR-0001": "new"},
                "arc": ["arrival", "doubt", "watch"], "exit_boundary": {"CHR-0001": "trusted"}, "chapters": chapters}

    def test_holds_survives_the_book_design_outputs(self):
        holds = ["Ewan has lodged with Aunt Brona since the start of term."]
        proposal = self.proposal(holds)
        codes = {finding["code"] for finding in self.bf.validate_book_design(self.project, self.book, proposal)}
        self.assertNotIn("chapter.holds", codes)
        outputs = self.bf._book_design_outputs(self.project, self.book, proposal)
        contract = json.loads(outputs[f"books/{self.book}/chapters/CH-0002.json"])
        self.assertEqual(contract["holds"], holds)
        self.assertNotIn("holds", json.loads(outputs[f"books/{self.book}/chapters/CH-0001.json"]))
        outline = json.loads(outputs[f"books/{self.book}/outline.yaml"])
        self.assertEqual(outline["chapters"][1]["holds"], holds)

    def test_holds_that_are_not_sentences_are_refused(self):
        for bad in ("one sentence", ["", "ok"], [3]):
            with self.subTest(holds=bad):
                findings = self.bf.validate_book_design(self.project, self.book, self.proposal(bad))
                held = [finding for finding in findings if finding["code"] == "chapter.holds"]
                self.assertTrue(held)
                self.assertEqual({(finding["severity"], finding["chapter"]) for finding in held}, {("blocking", "CH-0002")})

    def test_a_closed_chapter_keeps_its_holds(self):
        kept = ["Ewan has lodged with Aunt Brona since the start of term."]
        proposal = self.proposal(kept)
        for path, value in self.bf._book_design_outputs(self.project, self.book, proposal).items():
            target = self.project / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(value.encode() if isinstance(value, str) else value)
        self.bf._write_json(self.project / "books" / self.book / "state.yaml", {"schema": 1, "closed_chapters": ["CH-0002"]})
        repaired = self.proposal(["Ewan sleeps at the light."])
        written, contracts = self.bf._hold_closed_contracts(self.project, self.book, repaired, set(), False)
        self.assertEqual(contracts["CH-0002"]["holds"], kept)
        self.assertEqual(written["chapters"][1]["holds"], kept)
        dropped = self.proposal(kept)
        del dropped["chapters"][1]["holds"]
        written, contracts = self.bf._hold_closed_contracts(self.project, self.book, dropped, set(), False)
        self.assertEqual((contracts["CH-0002"]["holds"], written["chapters"][1]["holds"]), (kept, kept))


if __name__ == "__main__":
    unittest.main()
