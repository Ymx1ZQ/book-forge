"""M188: a validator replays the plan and flags the events that do not hold.

The story plan records each beat's event with the facts it needs and the facts it
changes, contradictions included (M187). The plan check replays it in book order and
flags what does not hold, then a plan-judge call flags what code cannot see. The
findings are stored in books/<book>/plan-logic.json, and a person may waive one.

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


def load_module():
    spec = importlib.util.spec_from_file_location("book_forge_plan_check", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


NAMES = {
    "CHR-0001": "Ewan Carrow",
    "CHR-0002": "Brona Carrow",
    "CHR-0003": "Orrin Vale",
    "CHR-0004": "Nell Drummond",
    "CHR-0005": "Tam Hesketh",
}
SUMMARIES = {
    "CHR-0001": "A boy of fifteen sent from Dunmore to Kelmouth to learn the light.",
    "CHR-0002": "Ewan's aunt, a net mender in the house on Quay Row, who lets the room over her net loft.",
    "CHR-0003": "Keeper of the breakwater light for thirty years; lives in the keeper's cottage.",
    "CHR-0004": "The chandler's daughter, top of the harbour school.",
    "CHR-0005": "The ferryman who brings the post across twice a week.",
}
CANON = {
    f"characters/{person}.md": (
        f"---\nid: {person}\ncontinuity: CNT-0001\n---\n\n# {name}\n\n<!-- bf:block summary -->\n{SUMMARIES[person]}\n"
        + ("\n<!-- bf:block past -->\nThe son of a fisherman lost at sea in 1929.\n" if person == "CHR-0001" else "")
    )
    for person, name in NAMES.items()
}
CANON["places/PLC-0001.md"] = (
    "---\nid: PLC-0001\ncontinuity: CNT-0001\n---\n\n# Kelmouth\n\n"
    "<!-- bf:block summary -->\nA port town of net lofts and one breakwater, with the light at its end.\n"
)


def fact(name, subject, value=None, **fields):
    row = {"fact": name, "subject": subject, **fields}
    if value is not None:
        row["value"] = value
    return row


def event(chapter, beat, when, where, who, summary, motive="", requires=(), effects=()):
    return {
        "id": f"EV-{chapter}-{beat}", "chapter": chapter, "beat": beat, "when": when, "where": where,
        "who": list(who), "summary": summary, "motive": motive,
        "requires": [dict(row) for row in requires], "effects": [dict(row) for row in effects],
    }


# A plan with nothing wrong in it. Every person on stage has somewhere to live,
# every object an origin, every acting event a motive, and the dates run forward.
# CH-0003 requires the seat "beside Nell" where the state has "beside CHR-0004":
# the ids are read as names, so the two agree.
CLEAN = {
    "schema": 1,
    "knowledge": [{"id": "K-0001", "text": "The last apprentice left after one winter.", "chapter": "CH-0002"}],
    "objects": [
        {"id": "OBJ-0001", "text": "A brass tide table.", "chapter": "CH-0002"},
        {"id": "OBJ-0002", "text": "The key to the lantern gallery.", "chapter": "CH-0003"},
    ],
    "chapters": [
        {"chapter": "CH-0001", "order": 1, "events": [
            event("CH-0001", 1, "September 1931", "Kelmouth quay", ["CHR-0001", "CHR-0002"],
                  "Ewan comes off the ferry with one bag and Aunt Brona meets him.", "His mother sent him to learn the light.",
                  requires=[fact("lives", "CHR-0001", "his mother's house in Dunmore", source="CHR-0001#summary"),
                            fact("lives", "CHR-0002", "the house on Quay Row", source="CHR-0002#summary"),
                            fact("relation", "CHR-0001", "nephew and aunt", other="CHR-0002", source="CHR-0002#summary")],
                  effects=[fact("at", "CHR-0001", "Kelmouth quay")]),
            event("CH-0001", 2, "September 1931", "the house on Quay Row", ["CHR-0001", "CHR-0002"],
                  "Aunt Brona gives him the room over the net loft.", "She promised his mother a bed for him.",
                  effects=[fact("lives", "CHR-0001", "the room over the net loft")]),
            event("CH-0001", 3, "September 1931", "the breakwater light", ["CHR-0001", "CHR-0003"],
                  "Ewan walks the breakwater and meets Orrin.", "He wants to see the light before he starts.",
                  requires=[fact("lives", "CHR-0003", "the keeper's cottage", source="CHR-0003#summary")],
                  effects=[fact("at", "CHR-0001", "the light"),
                           fact("relation", "CHR-0001", "apprentice and keeper", other="CHR-0003")]),
        ]},
        {"chapter": "CH-0002", "order": 2, "events": [
            event("CH-0002", 1, "October 1931", "the lamp room", ["CHR-0001", "CHR-0003"],
                  "Orrin hands Ewan a brass tide table from the lamp room shelf.", "Orrin wants him to learn the tides first.",
                  requires=[fact("relation", "CHR-0001", "apprentice and keeper", other="CHR-0003", source="EV-CH-0001-3")],
                  effects=[fact("has", "CHR-0001", "yes", object="OBJ-0001"),
                           fact("origin", "OBJ-0001", "handed over by Orrin from the lamp room shelf")]),
            event("CH-0002", 2, "October 1931", "the harbour school", ["CHR-0001", "CHR-0004"],
                  "Ewan takes the desk beside Nell at the harbour school.", "It is the only free desk.",
                  requires=[fact("lives", "CHR-0004", "the chandler's house", source="CHR-0004#summary")],
                  effects=[fact("habit", "CHR-0001", "beside CHR-0004", object="seat in class")]),
            event("CH-0002", 3, "October 1931", "the watch room", ["CHR-0001", "CHR-0003"],
                  "Orrin tells Ewan the last apprentice left after one winter.",
                  effects=[fact("knows", "CHR-0001", "yes", object="K-0001")]),
        ]},
        {"chapter": "CH-0003", "order": 3, "events": [
            event("CH-0003", 1, "November 1931", "the harbour school", ["CHR-0001", "CHR-0004"],
                  "Ewan moves to the back row after Nell laughs at his accent.", "He wants to be out of her sight.",
                  requires=[fact("habit", "CHR-0001", "beside Nell", object="seat in class", source="EV-CH-0002-2")],
                  effects=[fact("habit", "CHR-0001", "the back row", object="seat in class")]),
            event("CH-0003", 2, "November 1931", "Aunt Brona's kitchen", ["CHR-0001", "CHR-0002"],
                  "Aunt Brona gives Ewan the key to the lantern gallery that hung on her dresser.",
                  "She wants him to stop waking her at four.",
                  requires=[fact("knows", "CHR-0001", "yes", object="K-0001", source="EV-CH-0002-3"),
                            fact("has", "CHR-0001", "yes", object="OBJ-0001", source="EV-CH-0002-1")],
                  effects=[fact("has", "CHR-0001", "yes", object="OBJ-0002"),
                           fact("origin", "OBJ-0002", "kept on a nail of Brona's dresser since her brother kept the light")]),
        ]},
    ],
    "unplanned": [],
    "failed": None,
}

CONTRACTS = {
    "CH-0001": {"id": "CH-0001", "order": 1, "pov": "CHR-0001",
                "imports": ["CHR-0001#summary", "CHR-0002#summary", "CHR-0003#summary", "PLC-0001#summary"]},
    "CH-0002": {"id": "CH-0002", "order": 2, "pov": "CHR-0001",
                "imports": ["CHR-0001#summary", "CHR-0003#summary", "CHR-0004#summary"]},
    "CH-0003": {"id": "CH-0003", "order": 3, "pov": "CHR-0001",
                "imports": ["CHR-0001#summary", "CHR-0002#summary", "CHR-0004#summary"]},
}


def chapter_events(plan, chapter):
    return next(entry["events"] for entry in plan["chapters"] if entry["chapter"] == chapter)


def found(findings):
    return sorted((row["category"], row["severity"], tuple(row["events"])) for row in findings)


class ReplayTests(unittest.TestCase):
    """The deterministic replay, on the plan written directly: no provider."""

    def setUp(self):
        self.bf = load_module()
        self.plan = copy.deepcopy(CLEAN)

    def events(self, chapter):
        return chapter_events(self.plan, chapter)

    def add_chapter(self, chapter, events, **contract):
        self.plan["chapters"].append({"chapter": chapter, "order": len(self.plan["chapters"]) + 1, "events": events})
        self.contracts[chapter] = {"id": chapter, "order": len(self.plan["chapters"]), "pov": "CHR-0001", **contract}

    def findings(self):
        rows = self.bf._story_plan_findings(self.plan, names=NAMES, contracts=self.contracts)
        for row in rows:
            self.assertIn(row["category"], self.bf.PLAN_REPLAY_CATEGORIES)
            self.assertIn(row["severity"], self.bf.PLAN_SEVERITIES)
            self.assertEqual((row["source"], row["state"]), ("replay", "open"))
            self.assertIn(row["chapter"], {event.rsplit("-", 1)[0][3:] for event in row["events"]})
        return rows

    def run_check(self):
        return found(self.findings())

    @property
    def contracts(self):
        if not hasattr(self, "_contracts"):
            self._contracts = copy.deepcopy(CONTRACTS)
        return self._contracts

    def test_a_clean_plan_gives_no_finding(self):
        self.assertEqual(self.findings(), [])

    def test_an_arrival_planned_twice_is_found(self):
        self.events("CH-0003")[1]["effects"].append(fact("lives", "CHR-0001", "The room over the net-loft"))
        self.assertEqual(self.run_check(), [("planned-twice", "breaks-logic", ("EV-CH-0001-2", "EV-CH-0003-2"))])
        finding = self.findings()[0]
        self.assertEqual(finding["facts"][1], {"fact": "lives", "subject": "CHR-0001", "value": "the room over the net loft", "since": "EV-CH-0001-2"})
        self.assertIn("already true since EV-CH-0001-2", finding["reason"])

    def test_learning_what_is_known_and_a_meeting_again_are_planned_twice(self):
        self.events("CH-0003")[1]["effects"].append(fact("knows", "CHR-0001", object="K-0001"))
        self.events("CH-0003")[0]["effects"].append(fact("relation", "CHR-0001", "apprentice and keeper", other="CHR-0003"))
        self.assertEqual(self.run_check(), [
            ("planned-twice", "breaks-logic", ("EV-CH-0001-3", "EV-CH-0003-1")),
            ("planned-twice", "breaks-logic", ("EV-CH-0002-3", "EV-CH-0003-2")),
        ])

    def test_an_object_held_again_and_an_origin_given_twice(self):
        self.events("CH-0003")[1]["effects"].append(fact("has", "CHR-0001", object="OBJ-0001"))
        self.events("CH-0003")[1]["effects"].append(fact("origin", "OBJ-0001", "Handed over by Orrin from the lamp-room shelf."))
        self.assertEqual(self.run_check(), [
            ("planned-twice", "breaks-logic", ("EV-CH-0002-1", "EV-CH-0003-2")),
            ("planned-twice", "strains", ("EV-CH-0002-1", "EV-CH-0003-2")),
        ])

    def test_an_object_used_with_no_origin_is_found_once(self):
        last = self.events("CH-0003")[1]
        last["effects"] = [row for row in last["effects"] if row["fact"] != "origin"]
        self.add_chapter("CH-0004", [event("CH-0004", 1, "December 1931", "the lantern gallery", ["CHR-0001"],
                                           "Ewan unlocks the lantern gallery.", "He wants to see the storm.",
                                           requires=[fact("has", "CHR-0001", object="OBJ-0002", source="EV-CH-0003-2")])])
        self.assertEqual(self.run_check(), [("object-origin", "strains", ("EV-CH-0003-2",))])
        self.assertIn("no event of the plan gives where it came from", self.findings()[0]["reason"])

    def test_an_object_held_before_its_origin_and_a_second_origin_break_logic(self):
        self.events("CH-0002")[0]["effects"].append(fact("has", "CHR-0001", object="OBJ-0002"))
        self.events("CH-0003")[1]["effects"].append(fact("origin", "OBJ-0001", "bought at the chandler's"))
        self.assertEqual(self.run_check(), [
            ("object-origin", "breaks-logic", ("EV-CH-0002-1", "EV-CH-0003-2")),
            ("object-origin", "breaks-logic", ("EV-CH-0002-1", "EV-CH-0003-2")),
            ("planned-twice", "strains", ("EV-CH-0002-1", "EV-CH-0003-2")),
        ])
        reasons = " ".join(row["reason"] for row in self.findings())
        self.assertIn("OBJ-0002 is held at EV-CH-0002-1, before EV-CH-0003-2 gives where it came from", reasons)
        self.assertIn("OBJ-0001 comes from", reasons)

    def test_a_knowledge_item_required_before_it_is_learned_is_found(self):
        self.events("CH-0002")[0]["requires"].append(fact("knows", "CHR-0001", object="K-0001", source="EV-CH-0001-3"))
        self.assertEqual(self.run_check(), [("knowledge", "breaks-logic", ("EV-CH-0002-1", "EV-CH-0002-3"))])
        self.assertIn("the plan gives it only at EV-CH-0002-3", self.findings()[0]["reason"])

    def test_a_knowledge_item_the_contract_holds_is_not_a_finding_and_learning_it_again_is(self):
        self.events("CH-0002")[2]["effects"] = []
        self.events("CH-0003")[1]["requires"][0]["source"] = "holds"
        self.assertEqual(self.run_check(), [])
        self.events("CH-0002")[2]["effects"] = [fact("knows", "CHR-0001", object="K-0001")]
        self.events("CH-0002")[0]["requires"].append(fact("knows", "CHR-0001", object="K-0001", source="holds"))
        self.assertEqual(self.run_check(), [("planned-twice", "breaks-logic", ("EV-CH-0002-1", "EV-CH-0002-3"))])

    def test_a_standing_arrangement_contradicted_by_a_later_requirement_is_found(self):
        self.add_chapter("CH-0004", [event("CH-0004", 1, "December 1931", "the harbour school", ["CHR-0001", "CHR-0004"],
                                           "Ewan copies Nell's sums from the desk beside her, as he does every day.", "He is behind in arithmetic.",
                                           requires=[fact("habit", "CHR-0001", "beside Nell", object="seat in class", source="EV-CH-0002-2")])])
        self.assertEqual(self.run_check(), [("precondition", "breaks-logic", ("EV-CH-0003-1", "EV-CH-0004-1"))])
        finding = self.findings()[0]
        self.assertEqual(finding["facts"][1]["value"], "the back row")
        self.assertIn("the state before it has 'the back row', from EV-CH-0003-1", finding["reason"])

    def test_values_are_compared_normalized(self):
        words = self.bf._story_words
        agree = self.bf._story_values_agree
        self.assertEqual(words("The Room, over the net-loft!"), ("room", "over", "net", "loft"))
        self.assertEqual(words("beside CHR-0004", NAMES), ("beside", "nell", "drummond"))
        self.assertEqual(words("la stanza sopra il magazzino"), ("stanza", "sopra", "magazzino"))
        self.assertEqual(words("Café"), ("cafe",))
        self.assertTrue(agree(words("the net loft"), words("the room over the net loft")))
        self.assertTrue(agree(words("beside Nell"), words("beside CHR-0004", NAMES)))
        self.assertFalse(agree(words("beside Nell"), words("the back row, away from Nell")))
        self.assertFalse(agree(words("yes"), words("no")))
        self.assertTrue(agree((), words("anything")))

    def test_where_someone_is_is_not_compared(self):
        self.events("CH-0002")[1]["requires"].append(fact("at", "CHR-0001", "the harbour school", source="EV-CH-0001-3"))
        self.events("CH-0002")[2]["effects"].append(fact("at", "CHR-0001", "the light"))
        self.assertEqual(self.run_check(), [])

    def test_an_acting_event_with_no_motive_strains(self):
        self.events("CH-0001")[1]["motive"] = ""
        self.assertEqual(self.run_check(), [("motive", "strains", ("EV-CH-0001-2",))])
        # Learning something is not an act: the clean plan's EV-CH-0002-3 has no motive.
        self.assertEqual(self.events("CH-0002")[2]["motive"], "")

    def test_a_date_that_runs_backwards_within_a_chapter_breaks_logic(self):
        self.events("CH-0002")[2]["when"] = "September 1931"
        self.assertEqual(self.run_check(), [("timeline", "breaks-logic", ("EV-CH-0002-2", "EV-CH-0002-3"))])

    def test_a_backwards_year_with_no_month_strains(self):
        self.events("CH-0002")[2]["when"] = "1930"
        self.assertEqual(self.run_check(), [("timeline", "strains", ("EV-CH-0002-2", "EV-CH-0002-3"))])

    def test_a_chapter_that_opens_before_the_last_one_ends_is_one_finding_that_strains(self):
        for row in self.events("CH-0003"):
            row["when"] = "summer 1931"
        self.assertEqual(self.run_check(), [("timeline", "strains", ("EV-CH-0002-3", "EV-CH-0003-1"))])
        self.contracts["CH-0003"]["chapter_kind"] = "interlude"
        self.assertEqual(self.run_check(), [], "an interlude is not compared with its neighbours")

    def test_dates_that_cannot_be_told_apart_are_not_flagged(self):
        self.events("CH-0002")[1]["when"] = "the next morning"
        self.events("CH-0002")[2]["when"] = "autumn 1931"
        self.events("CH-0003")[0]["when"] = "winter 1931"
        self.events("CH-0003")[1]["when"] = "1931"
        self.assertEqual(self.run_check(), [])
        when = self.bf._story_when
        self.assertEqual(when("March 1932"), (1932 * 12 + 2, 1932 * 12 + 2, "month"))
        self.assertEqual(when("ottobre 1931"), when("October 1931"))
        self.assertEqual(when("autunno 1931")[2], "season")
        self.assertEqual(when("1931-1933"), (1931 * 12, 1933 * 12 + 11, "year"))
        self.assertIsNone(when("the next morning"))

    def test_an_unstated_requirement_is_a_state_gap(self):
        self.events("CH-0003")[1]["requires"].append(fact("relation", "CHR-0002", "old friends", other="CHR-0003", source="unstated"))
        self.assertEqual(self.run_check(), [("state-gap", "strains", ("EV-CH-0003-2",))])
        self.events("CH-0003")[1]["requires"].append(fact("at", "CHR-0001", "Aunt Brona's kitchen", source="unstated"))
        self.assertIn(("state-gap", "note", ("EV-CH-0003-2",)), self.run_check())

    def test_an_unstated_requirement_the_state_already_holds_is_not_a_gap(self):
        self.events("CH-0003")[1]["requires"].append(fact("lives", "CHR-0001", "the room over the net loft", source="unstated"))
        self.assertEqual(self.run_check(), [])

    def test_a_person_on_stage_with_nowhere_to_live_is_a_gap_once_per_chapter(self):
        for row in self.events("CH-0003"):
            row["who"].append("CHR-0005")
        self.assertEqual(self.run_check(), [("state-gap", "note", ("EV-CH-0003-1",))])
        self.events("CH-0001")[0]["requires"] = self.events("CH-0001")[0]["requires"][1:]
        self.assertIn(("state-gap", "strains", ("EV-CH-0001-1",)), self.run_check(), "the chapter's POV strains")

    def test_signatures_are_stable_and_distinct(self):
        self.events("CH-0001")[1]["motive"] = ""
        self.events("CH-0002")[2]["when"] = "September 1931"
        first = [row["signature"] for row in self.findings()]
        self.assertEqual(first, [row["signature"] for row in self.findings()])
        self.assertEqual(len(set(first)), 2)


class DualProvider:
    """Stands in for both roles. The story planner answers each chapter from `plan`;
    the plan judge answers from `judge`, a list of texts or objects taken in turn,
    the last one repeated."""

    def __init__(self, plan, judge=None):
        self.plan = plan
        self.judge = list(judge) if judge is not None else [{"findings": []}]
        self.calls = []

    def __call__(self, role, envelope, attempt_dir):
        task = envelope["payload"]["task"]
        self.calls.append({"role": role, "task": task, "envelope": envelope})
        if role == "story-planner":
            chapter = task["chapter"]
            answer = {
                "knowledge": [{"id": row["id"], "text": row["text"]} for row in self.plan["knowledge"] if row["chapter"] == chapter],
                "objects": [{"id": row["id"], "text": row["text"]} for row in self.plan["objects"] if row["chapter"] == chapter],
                "events": copy.deepcopy(chapter_events(self.plan, chapter)),
            }
            text = json.dumps(answer)
        elif role == "plan-judge":
            given = self.judge.pop(0) if len(self.judge) > 1 else self.judge[0]
            text = given if isinstance(given, str) else json.dumps(given)
        else:
            raise AssertionError(f"unexpected role {role}")
        return {
            "text": text, "provider": "openrouter", "model": envelope["payload"]["model"],
            "variant": envelope["payload"]["variant"], "session_id": f"ses-{len(self.calls)}",
            "tokens": {"input": envelope["estimated_input_tokens"], "output": 400},
            "cost": 0.0, "latency_ms": 10, "finish": "stop",
        }

    def roles(self):
        return [call["role"] for call in self.calls]


class PlanCheckFixture(unittest.TestCase):
    def setUp(self):
        self.bf = load_module()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name) / "world"
        self.bf.init_project(self.project, "World", chorus_models=[])
        canon = self.project / "universe" / "canon"
        for relative, text in CANON.items():
            (canon / relative).write_text(text, encoding="utf-8")
        self.book = self.bf.add_book(self.project, "The Breakwater Light")["id"]
        self.chapters = self.project / "books" / self.book / "chapters"
        self.chapters.mkdir(parents=True, exist_ok=True)
        self.plan = copy.deepcopy(CLEAN)
        for chapter, contract in CONTRACTS.items():
            beats = [row["summary"] for row in chapter_events(self.plan, chapter)]
            self.write_contract({**contract, "beats": beats})

    def write_contract(self, contract):
        path = self.chapters / f"{contract['id']}.json"
        path.write_text(json.dumps({"schema": 1, "book": self.book, **contract}, indent=2), encoding="utf-8")

    def contract(self, chapter):
        return json.loads((self.chapters / f"{chapter}.json").read_text())

    def check(self, provider):
        return self.bf.plan_check(self.project, self.book, provider=provider)

    def stored(self):
        return json.loads((self.project / "books" / self.book / "plan-logic.json").read_text())


JUDGED = {"findings": [
    {"category": "behaviour", "severity": "strains", "events": ["EV-CH-0003-1"],
     "quote": "moves to the back row after Nell laughs", "reason": "A new boy in a village school of the time is seated by the master."},
    {"category": "object-origin", "severity": "breaks-logic", "events": ["EV-CH-0003-2", "EV-CH-0002-1"],
     "quote": "hung on her dresser", "reason": "A keeper does not leave the gallery key with a net mender."},
    {"category": "motive", "severity": "note", "events": ["EV-CH-0009-1"],
     "quote": "Ewan walks the breakwater", "reason": "An event the plan does not have."},
    {"category": "timeline", "severity": "strains", "events": ["EV-CH-0001-3"],
     "quote": "Ewan rows out to the light", "reason": "A quote the plan does not have."},
    {"category": "style", "severity": "note", "events": ["EV-CH-0001-3"],
     "quote": "Ewan walks the breakwater", "reason": "Not a category of the judge."},
    {"category": "motive", "severity": "urgent", "events": ["EV-CH-0001-3"],
     "quote": "Ewan walks the breakwater", "reason": "Not a severity of the judge."},
]}


class PlanCheckTests(PlanCheckFixture):
    def test_plan_check_plans_a_stale_book_then_replays_and_judges_it(self):
        provider = DualProvider(self.plan)
        result = self.check(provider)
        self.assertEqual(provider.roles(), ["story-planner"] * 3 + ["plan-judge"])
        self.assertEqual((result["plan"]["planned"], result["plan"]["calls"]), (["CH-0001", "CH-0002", "CH-0003"], 3))
        self.assertEqual((result["judge"]["ran"], result["judge"]["calls"]), (True, 1))
        self.assertEqual((result["open"], result["breaks_logic"]), ({"breaks-logic": 0, "strains": 0, "note": 0}, []))
        stored = self.stored()
        self.assertEqual((stored["book"], stored["findings"]), (self.book, []))
        self.assertEqual(set(stored["checked"]), {"plan_hash", "judge_key"})
        task = provider.calls[-1]["task"]
        self.assertEqual(task["format"], "events")
        moved = task["events"][6]
        self.assertEqual(moved["id"], "EV-CH-0003-1")
        self.assertIn({"fact": "habit", "subject": "CHR-0001", "object": "seat in class", "value": "beside CHR-0004", "since": "EV-CH-0002-2"}, moved["before"])
        context = {row["id"] for row in provider.calls[-1]["envelope"]["payload"]["context"]}
        self.assertTrue({"CHR-0001#summary", "CHR-0001#past", "CHR-0004#summary"} <= context)
        self.assertNotIn("CHR-0005#summary", context, "only the people on stage")

    def test_the_judge_answer_is_anchored_and_its_severities_kept(self):
        result = self.check(DualProvider(self.plan, [JUDGED]))
        self.assertEqual((result["judge"]["kept"], result["judge"]["dropped"]), (2, 4))
        judged = sorted((row for row in self.stored()["findings"] if row["source"] == "judge"), key=lambda row: row["category"])
        self.assertEqual(
            [(row["category"], row["severity"], row["events"], row["quote"], row["state"]) for row in judged],
            [("behaviour", "strains", ["EV-CH-0003-1"], "moves to the back row after Nell laughs", "open"),
             ("object-origin", "breaks-logic", ["EV-CH-0002-1", "EV-CH-0003-2"], "hung on her dresser", "open")],
        )
        self.assertEqual([row["id"] for row in result["breaks_logic"]], [judged[1]["id"]])
        self.assertEqual(result["open"], {"breaks-logic": 1, "strains": 1, "note": 0})
        self.assertRegex(judged[0]["id"], rf"^PL-{self.book}-\d{{4}}$")

    def test_a_malformed_judge_answer_is_asked_again(self):
        provider = DualProvider(self.plan, ["The plan reads well to me.", JUDGED])
        result = self.check(provider)
        judge_calls = [call for call in provider.calls if call["role"] == "plan-judge"]
        self.assertEqual((len(judge_calls), result["judge"]["calls"], result["judge"]["kept"]), (2, 2, 2))
        self.assertNotIn("repair", judge_calls[0]["task"])
        self.assertIn("no JSON object", json.dumps(judge_calls[1]["task"]["repair"]))

    def test_a_judge_refused_twice_leaves_the_replay_and_asks_again_next_time(self):
        self.plan["chapters"][0]["events"][1]["motive"] = ""
        provider = DualProvider(self.plan, [{"verdict": "fine"}])
        result = self.check(provider)
        self.assertIn("refused 2 times", result["judge"]["failed"])
        self.assertEqual(result["open"]["strains"], 1, "the replay's motive finding is stored")
        self.assertIsNone(self.stored()["checked"]["judge_key"])
        again = DualProvider(self.plan)
        self.assertEqual(self.check(again)["judge"]["ran"], True)
        self.assertEqual(again.roles(), ["plan-judge"])

    def test_an_unchanged_plan_makes_no_judge_call(self):
        self.check(DualProvider(self.plan, [JUDGED]))
        before = self.stored()
        provider = DualProvider(self.plan, [JUDGED])
        result = self.check(provider)
        self.assertEqual(provider.calls, [])
        self.assertEqual((result["judge"]["ran"], result["judge"]["skipped"]), (False, "the judge already read this plan"))
        self.assertEqual(self.stored(), before)
        # An edited contract plans its chapter again; a plan that says the same is not judged again.
        edited = self.contract("CH-0003")
        edited["beats"][1] = edited["beats"][1] + " "
        self.write_contract(edited)
        provider = DualProvider(self.plan, [JUDGED])
        self.check(provider)
        self.assertEqual(provider.roles(), ["story-planner"])
        # A plan that changes is judged again.
        self.plan["chapters"][2]["events"][0]["where"] = "the harbour schoolroom"
        edited["beats"][1] = edited["beats"][1] + " "
        self.write_contract(edited)
        provider = DualProvider(self.plan, [JUDGED])
        self.check(provider)
        self.assertEqual(provider.roles(), ["story-planner", "plan-judge"])

    def test_findings_that_name_only_closed_chapters_are_downgraded(self):
        self.plan["chapters"][0]["events"][2]["effects"].append(fact("lives", "CHR-0001", "the room over the net loft"))
        self.plan["chapters"][2]["events"][1]["effects"].append(fact("knows", "CHR-0001", object="K-0001"))
        self.bf._write_json(self.project / "books" / self.book / "state.yaml", {"schema": 1, "closed_chapters": ["CH-0001", "CH-0002"]})
        result = self.check(DualProvider(self.plan))
        rows = {tuple(row["events"]): row for row in self.stored()["findings"]}
        closed = rows[("EV-CH-0001-2", "EV-CH-0001-3")]
        self.assertEqual((closed["severity"], closed["closed"], closed["found_severity"]), ("strains", True, "breaks-logic"))
        crossing = rows[("EV-CH-0002-3", "EV-CH-0003-2")]
        self.assertEqual(crossing["severity"], "breaks-logic")
        self.assertNotIn("closed", crossing)
        self.assertEqual(result["open"], {"breaks-logic": 1, "strains": 1, "note": 0})

    def test_a_waiver_survives_a_rerun_and_a_fixed_finding_is_gone(self):
        self.plan["chapters"][0]["events"][1]["motive"] = ""
        self.plan["chapters"][1]["events"][2]["when"] = "September 1931"
        self.check(DualProvider(self.plan))
        rows = {row["category"]: row for row in self.stored()["findings"]}
        motive, timeline = rows["motive"], rows["timeline"]
        waived = self.bf.plan_waive(self.project, motive["id"], "Brona's reason is in her summary.")
        self.assertEqual((waived["book"], waived["open"]), (self.book, {"breaks-logic": 1, "strains": 0, "note": 0}))
        self.assertEqual([row["id"] for row in self.bf.plan_findings(self.project, self.book)], [timeline["id"]])
        # The timeline is fixed in the plan; the chapter is planned again and the check re-run.
        self.plan["chapters"][1]["events"][2]["when"] = "October 1931"
        edited = self.contract("CH-0002")
        edited["beats"][2] = edited["beats"][2] + " "
        self.write_contract(edited)
        result = self.check(DualProvider(self.plan))
        rows = {row["id"]: row for row in self.stored()["findings"]}
        self.assertEqual((rows[motive["id"]]["state"], rows[motive["id"]]["waived"]["reason"]), ("waived", "Brona's reason is in her summary."))
        self.assertEqual(rows[timeline["id"]]["state"], "gone")
        self.assertEqual((result["waived"], result["gone"], result["open"]["breaks-logic"]), (1, 1, 0))
        self.assertEqual(self.bf.plan_findings(self.project, self.book), [])
        self.assertEqual(len(self.bf.plan_findings(self.project, self.book, include_all=True)), 2)
        with self.assertRaises(self.bf.BookForgeError):
            self.bf.plan_waive(self.project, motive["id"], "again")
        with self.assertRaises(self.bf.BookForgeError):
            self.bf.plan_waive(self.project, f"PL-{self.book}-0099", "no such finding")

    def test_the_judge_reads_a_long_plan_in_overlapping_windows(self):
        self.bf.plan_state(self.project, self.book, provider=DualProvider(self.plan))
        plan = self.bf._load_story_plan(self.project, self.book)
        events = self.bf._story_plan_events(plan)
        index = self.bf.rebuild_indexes(self.project)
        timeline = self.bf._audit_timeline(self.project)
        two = [row for row in events if row["chapter"] in {"CH-0001", "CH-0002"}]
        budget = self.bf._plan_judge_capsule(self.project, self.book, plan, two, [], timeline, index, lines=True)[2]
        config_path = self.project / "book-forge.yaml"
        config = json.loads(config_path.read_text())
        config.setdefault("context", {})["plan_judge_max_input_tokens"] = budget
        config_path.write_text(json.dumps(config), encoding="utf-8")
        provider = DualProvider(self.plan, [JUDGED])
        result = self.check(provider)
        windows = [call["task"] for call in provider.calls if call["role"] == "plan-judge"]
        self.assertEqual([task["window"]["chapters"] for task in windows], [["CH-0001", "CH-0002"], ["CH-0002", "CH-0003"]])
        self.assertEqual({task["format"] for task in windows}, {"lines"})
        self.assertTrue(windows[0]["events"][0].startswith("EV-CH-0001-1 | September 1931 | Kelmouth quay"))
        self.assertEqual(result["judge"]["windows"], 2)
        # A finding both windows give is kept once.
        self.assertEqual(result["judge"]["kept"], 2)

    def test_cli_plan_commands_parse_and_print(self):
        parser = self.bf.build_parser()
        parsed = parser.parse_args(["plan", "check", self.book])
        self.assertEqual((parsed.plan_command, parsed.book), ("check", self.book))
        parsed = parser.parse_args(["plan", "findings", self.book, "--all"])
        self.assertEqual((parsed.plan_command, parsed.all), ("findings", True))
        parsed = parser.parse_args(["plan", "waive", f"PL-{self.book}-0001", "--reason", "kept as written"])
        self.assertEqual((parsed.plan_command, parsed.finding_id, parsed.reason), ("waive", f"PL-{self.book}-0001", "kept as written"))
        self.plan["chapters"][0]["events"][1]["motive"] = ""
        self.check(DualProvider(self.plan))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(self.bf.main(["--project", str(self.project), "plan", "findings", self.book]), 0)
        printed = json.loads(out.getvalue())
        self.assertEqual([row["category"] for row in printed["findings"]], ["motive"])
        finding_id = printed["findings"][0]["id"]
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(self.bf.main(["--project", str(self.project), "plan", "waive", finding_id, "--reason", "kept"]), 0)
        self.assertEqual(json.loads(out.getvalue())["waived"], finding_id)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(self.bf.main(["--project", str(self.project), "plan", "check", self.book]), 0)
        printed = json.loads(out.getvalue())
        self.assertEqual((printed["plan"]["calls"], printed["judge"]["calls"], printed["waived"]), (0, 0, 1))

    def test_the_role_is_registered_with_a_prompt_an_agent_and_room_to_reason(self):
        role = "plan-judge"
        self.assertEqual(self.bf.ROLE_SPECS[role], ("all", "high", 4))
        self.assertIn(role, self.bf.ROLE_BUDGETS)
        self.assertGreaterEqual(self.bf.REASONING_ROOM[role], 64000)
        self.assertEqual(self.bf._role_pin(self.bf._project_config(self.project), role), (self.bf.PLAN_JUDGE_MODEL, "high"))
        self.assertIn(self.bf.PLAN_JUDGE_MODEL, self.bf.CHORUS_MODEL_CONFIGS)
        prompt = (MODULE_PATH.parents[1] / "assets" / "prompts" / f"{role}.md").read_text()
        for category in self.bf.PLAN_JUDGE_CATEGORIES + self.bf.PLAN_SEVERITIES:
            self.assertIn(f"`{category}`", prompt)
        self.assertIn(str(self.bf.PLAN_JUDGE_MAX_FINDINGS), prompt)
        agent = (self.project / ".opencode" / "agents" / f"{role}.md").read_text()
        self.assertIn(f"model: {self.bf.PLAN_JUDGE_MODEL}\n", agent)


if __name__ == "__main__":
    unittest.main()
