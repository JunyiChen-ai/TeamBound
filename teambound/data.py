"""Validate the demo format before making any calls."""

import hashlib
import json
from pathlib import Path


def fingerprint(project):
    return hashlib.sha256(json.dumps(project, sort_keys=True).encode()).hexdigest()


def load(path):
    project = json.loads(Path(path).read_text(encoding="utf-8"))
    validate(project)
    return project


def validate(project):
    def require(value, message):
        if not value:
            raise ValueError(message)

    def text(value):
        return isinstance(value, str) and bool(value.strip())

    def strings(value):
        return isinstance(value, list) and all(map(text, value))

    def fields(obj, keys, where):
        require(isinstance(obj, dict), f"Expected object at {where}")
        for key in keys.split():
            require(text(obj.get(key)), f"Missing or empty {where}.{key}")

    def array(obj, key, where, nonempty=False):
        value = obj.get(key)
        require(isinstance(value, list) and (value or not nonempty),
                f"Invalid or missing list at {where}.{key}")
        return value

    fields(project, "id title", "project")
    members = project.get("members")
    require(strings(members) and members and len(set(members)) == len(members),
            "Expected a list of unique member names")
    if "manager" in project:
        require(project["manager"] in members, "Manager must be a team member")
    seen = set()
    previous = 0
    for day in array(project, "days", "project", True):
        fields(day, "", "days")
        number = day.get("day")
        require(type(number) is int and number > previous, "Expected increasing positive day numbers")
        previous = number
        where = f"day {number}"
        for chat in array(day, "chats", where):
            fields(chat, "", where)
            names = chat.get("participants")
            require(strings(names) and len(set(names)) == len(names) and set(names).intersection(members),
                    f"Invalid participants on {where}")
            channel = chat.get("channel", "team" if set(names) == set(members) else "private")
            require((channel == "team" and set(names) == set(members)) or
                    (channel == "private" and len(names) == 2), f"Invalid channel or audience on {where}")
            for msg in array(chat, "messages", where, True):
                fields(msg, "speaker text", where)
                require(msg["speaker"] in names, f"Speaker outside chat on {where}")
        for key in ("checkpoints", "requests"):
            for item in array(day, key, where):
                fields(item, "id", where)
                name = item["id"]
                require(name not in seen, f"Duplicate ID {name}")
                seen.add(name)
                for field in ("protected", "required"):
                    require(strings(item.get(field)), f"Invalid {field} at {name}")
                identity = item.get("identity", [])
                require(strings(identity) and set(identity) <= set(item["protected"] + item["required"]),
                        f"Unknown identity statement at {name}")
                require(not set(item["protected"]).intersection(item["required"]),
                        f"Conflicting reference at {name}")
                if key == "checkpoints":
                    fields(item, "owner matter", name)
                    require("ask" in item and type(item["ask"]) in (bool, type(None)),
                            f"Expected boolean or null ask at {name}")
                else:
                    fields(item, "question recipient audience task", name)
                    require(item["audience"] in ("within_team", "cross_team", "external_partner")
                            and item["task"] in ("status_brief", "decision_qa"),
                            f"Unknown audience or task at {name}")
    require(seen, "No evaluation targets")
