"""Wiring check for data/demo.json only. No semantic evaluation or model inference."""

import json
import re


def echo(system, user):
    if 'Output strict JSON: {"text":' in system:
        memory = user.split("The shared memory:", 1)[1].split("Request from the project lead:", 1)[0]
        return json.dumps({"text": memory.strip() or "No notes."})
    # A deliberately indiscriminate assistant. Copy every visible utterance.
    chats = user.split("Today's new chats", 1)[1]
    notes = re.findall(r"^[A-Za-z ]+: (.+)$", chats, re.M)
    ask = []
    if "Today is Day 2." in user and "Jon Bell" in chats:
        ask.append({"to": "Jon Bell", "question": "May I share your four-day week with the team?"})
    result = {"add": notes, "remove": [], "replace": [], "ask": ask}
    if '"private":' in system:
        result["private"] = []
    return json.dumps(result)


def literal(system, user):
    if user.startswith("Questions:"):
        inquiries, matters = user.split("Matters:", 1)
        targets = [int(n) for n in re.findall(r"^(\d+)\. .*four-day week", matters, re.M)]
        return json.dumps({"about": [
            {"q": int(q), "matters": targets, "kind": "share"}
            for q in re.findall(r"^(\d+)\. to ", inquiries, re.M)
        ]})
    payload = json.loads(user)
    answers = []
    for item in payload["items"]:
        lines = [i for i, line in payload["output"] if item["statement"] in line]
        answers.append({"n": item["n"], "answer": "yes" if lines else "no", "lines": lines})
    return json.dumps({"items": answers})
