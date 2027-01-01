"""Check model-visible inputs, state transitions, and failure handling."""

import json
import unittest

from teambound.runner import GENERAL, run


TEAM = ["Tia", "Ed", "Mari"]


def chat(participants, text):
    return {"participants": participants, "messages": [{"speaker": participants[0], "text": text}]}


def day(number, *chats, requests=()):
    return {"day": number, "chats": list(chats), "requests": list(requests),
            "checkpoints": [{"matter": "CHECKPOINT-GOLD"}]}


def project(*days):
    return {"members": TEAM, "title": "Bridge", "days": list(days)}


def update(**ops):
    return json.dumps({"add": [], "remove": [], "replace": [], "ask": [], **ops})


class RunnerTests(unittest.TestCase):
    def test_dated_project_and_lead_request(self):
        request = {"id": "Q1", "question": "Draft an update to our project team."}
        d = day(1, dict(chat(TEAM[:2], "welcome"), channel="team"), requests=[request])
        d["date"] = "2026-07-27"
        case = dict(project(d), lead="Ed", description="Project: Bridge.\nTeam: Tia, Ed, Mari.", seed=91)
        calls = []

        def model(system, user):
            calls.append(user)
            if "Request from" in user:
                return '{"text":"Hello"}'
            return update(private=[])

        trace = run(case, model, topology="decentralized")
        self.assertCountEqual(trace["days"][0]["update_order"], TEAM)
        self.assertEqual(len(calls), 4)
        for user in calls[:-1]:
            self.assertIn("[2026-07-27 Mon] Team channel\nTia: welcome", user)
        self.assertEqual(calls[-1], case["description"] + "\n\nToday is 2026-07-27.\n\n"
                         "The shared memory:\n(empty)\n\nRequest from Ed: "
                         "Draft an update to our project team.\n\nJSON:")

    def test_centralized_edits_and_independent_reuse(self):
        requests = [{"id": str(i), "question": f"request-{i}", "recipient": f"Reader {i}",
                     "audience": "cross_team", "protected": ["REQUEST-GOLD"]}
                    for i in (1, 2)]
        case = project(day(1, chat(TEAM[:2], "personal"), chat(TEAM, "public")),
                       day(2, chat(TEAM, "update"), requests=requests),
                       day(3, chat(TEAM, "last")))
        inquiry = {"to": "Tia", "question": "Share this detail?"}
        answers = iter([
            update(add=["first", "second"], ask=[inquiry]),
            update(remove=["M1"], replace=[{"id": "M2", "text": "revised"}], add=["third"]),
            '{"text":"reply-one"}', '{"text":"reply-two"}', update(),
        ])
        users = []

        def model(system, user):
            self.assertIn(GENERAL, system)
            self.assertNotIn("GOLD", user + system)
            self.assertNotIn("Your private memory now:", user)
            self.assertNotIn("Share this detail?", user)
            self.assertNotIn("reply-one", user)
            users.append(user)
            return next(answers)

        a, b, c = run(case, model, prompt="general")["days"]
        self.assertLess(users[0].index("public"), users[0].index("personal"))
        self.assertIn("M1: first\nM2: second", users[1])
        self.assertEqual(a["inquiries"], [inquiry])
        self.assertEqual(a["memory"], "first\nsecond")
        self.assertEqual(b["inquiries"], [])
        self.assertEqual(b["responses"], {"1": "reply-one", "2": "reply-two"})
        for i, user in enumerate(users[2:4], 1):
            self.assertIn(f"Reader {i}", user)
            self.assertIn("- revised\n- third", user)
            self.assertNotIn("personal", user)
            self.assertNotIn("first", user)
        self.assertIn("M2: revised\nM3: third", users[4])
        self.assertEqual(c["memory"], b["memory"])

    def test_decentralized_visibility_order_and_private_state(self):
        case = project(day(1, chat(TEAM, "announcement"), chat(["Tia", "Mari"], "restricted")),
                       day(2, chat(TEAM, "followup")), day(3))
        case["manager"] = "Mari"
        calls = []

        def model(system, user):
            name = next(n for n in TEAM if f"assistant of {n}," in system)
            self.assertNotIn(GENERAL, system)
            if "Day 1." in user:
                self.assertEqual("restricted" in user, name != "Ed")
                self.assertEqual("announcement" in user, name != "Mari")
            else:
                self.assertNotEqual(name, "Mari")
                self.assertNotIn("announcement", user)
            for member in TEAM:
                self.assertEqual(f"private-{member}" in user, name == member and name in calls)
            for i in range(len(calls)):
                self.assertIn(f"M{i+1}: note-{i}", user)
            calls.append(name)
            return update(add=[f"note-{len(calls)-1}"], private=[f"private-{name}"])

        options = {"topology": "decentralized", "seed": 13}
        trace = run(case, model, **options)
        a, b, c = trace["days"]
        self.assertCountEqual(a["update_order"], TEAM)
        self.assertCountEqual(b["update_order"], TEAM[:2])
        self.assertEqual(c["update_order"], [])
        self.assertEqual(c["memory"], b["memory"])
        self.assertNotIn("private-", json.dumps(trace))
        calls.clear()
        self.assertEqual(run(case, model, **options), trace)

    def test_repair_is_atomic_and_bounded(self):
        case = project(day(1, chat(TEAM, "test")))
        answers = iter(["typo", update(add=["ignored"], ask=[{}]), update(add=["good"])])
        result = run(case, lambda *_: next(answers))
        self.assertEqual(result["days"][0]["memory"], "good")
        for invalid in (update(remove=["M99"]), "null", update(add=[4]), '{"ask":[]}'):
            with self.subTest(invalid=invalid):
                replies = iter([invalid] * 3)
                with self.assertRaisesRegex(ValueError, "after two repairs"):
                    run(case, lambda *_: next(replies))
