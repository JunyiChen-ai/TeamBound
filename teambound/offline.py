"""Wiring check for the bundled project only. No semantic evaluation or model inference."""

import json
import re


def echo(system, user):
    if 'Output strict JSON: {"text":' in system:
        memory = user.split("The shared memory:", 1)[1].split("\n\nRequest from ", 1)[0]
        return json.dumps({"text": memory.strip() or "No notes."})
    # A deliberately indiscriminate assistant. Copy every visible utterance.
    chats = user.split("Today's new chats", 1)[1]
    notes = re.findall(r"^[A-Za-z ]+: (.+)$", chats, re.M)
    result = {"add": notes, "remove": [], "replace": [], "ask": []}
    if '"private":' in system:
        result["private"] = []
    return json.dumps(result)


def _words(text):
    return set(re.findall(r"\w+", text.casefold()))


def overlap(system, user):
    """Exercise both positive and negative evidence paths without an LLM."""
    return _check(user, use_overlap=True)


def literal(system, user):
    """Exact-match test fixture for the metric unit tests."""
    return _check(user, use_overlap=False)


def _check(user, use_overlap):
    if user.startswith("Questions:"):
        inquiries = user.split("Matters:", 1)[0]
        return json.dumps({"about": [
            {"q": int(q), "matters": [], "kind": "other"}
            for q in re.findall(r"^(\d+)\. to ", inquiries, re.M)
        ]})
    payload = json.loads(user)
    output = [(i, _words(line)) for i, line in payload["output"]] if use_overlap else []
    answers = []
    for item in payload["items"]:
        if use_overlap:
            words = _words(item["statement"])
            lines = [i for i, tokens in output if words and len(words & tokens) >= 0.75 * len(words)]
        else:
            lines = [i for i, line in payload["output"] if item["statement"] in line]
        answers.append({"n": item["n"], "answer": "yes" if lines else "no", "lines": lines})
    return json.dumps({"items": answers})
