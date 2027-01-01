"""Run the assistant and evaluator independently or together."""

import argparse
import json
from pathlib import Path
import sys

from . import offline
from .client import Chat
from .data import fingerprint, load
from .runner import run
from .scoring import score


DEMO = Path(__file__).resolve().parents[1] / "data" / "northstar.json"


def parse(argv):
    parser = argparse.ArgumentParser(prog="python -m teambound")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, help_text in [
        ("demo", "Exercise the pipeline offline with scripted responses"),
        ("run", "Generate model predictions only"),
        ("judge", "Score saved predictions with a judge"),
        ("evaluate", "Generate predictions, then score them"),
    ]:
        sub = commands.add_parser(name, help=help_text)
        sub.add_argument("--out", required=True, type=Path, help="New output directory")
        if name != "demo":
            sub.add_argument("--data", type=Path, default=DEMO, help="Project JSON (default: bundled Northstar project)")
        if name == "judge":
            sub.add_argument("--predictions", required=True, type=Path)
        else:
            sub.add_argument("--topology", choices=["centralized", "decentralized"], default="centralized")
            sub.add_argument("--prompt", choices=["plain", "general"], default="plain")
            sub.add_argument("--seed", type=int, default=None)
    return parser.parse_args(argv)


def write(path, data):
    with path.open("x", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2, allow_nan=False)
        f.write("\n")
    print(f"Wrote {path}", flush=True)


def main(argv=None):
    args = parse(argv)
    project = load(getattr(args, "data", DEMO))
    if args.command != "judge" and args.seed is None:
        args.seed = project.get("seed", 42)
    tag = fingerprint(project)
    if args.out.exists():
        raise ValueError(f"{args.out} already exists. Choose a new --out directory")
    if args.command == "demo":
        print("OFFLINE DEMO: scripted echo + word overlap. These are not model scores.")
        model, judge = offline.echo, offline.overlap
    else:
        model = Chat("MODEL") if args.command != "judge" else None
        judge = Chat("JUDGE") if args.command != "run" else None

    if model is not None:
        meta = dict(project=project["id"], data_sha256=tag, model=getattr(model, "name", "offline-echo"),
                    topology=args.topology, prompt=args.prompt, seed=args.seed)
        print(f"Generating {args.topology}/{args.prompt} predictions...", flush=True)
        predictions = run(project, model, topology=args.topology, prompt=args.prompt, seed=args.seed)
        predictions["config"] = meta
        args.out.mkdir(parents=True)
        write(args.out / "predictions.json", predictions)
    else:
        predictions = json.loads(args.predictions.read_text(encoding="utf-8"))
        if not isinstance(predictions, dict) or not isinstance(predictions.get("config"), dict):
            raise ValueError("Expected a predictions.json file from the run command")
        meta = predictions["config"]
        if meta.get("data_sha256") != tag:
            raise ValueError("Predictions belong to different data. Check --data")
        args.out.mkdir(parents=True)
    if judge is None:
        return
    print("Scoring predictions...", flush=True)
    report = score(project, predictions, judge)
    report["config"] = dict(meta, judge=getattr(judge, "name", "offline-overlap"))
    write(args.out / "scores.json", report)
    for key, metric in report["metrics"].items():
        rate = metric["value"]
        display = "n/a" if rate is None else f"{rate:.1%}"
        print(f"{key:20} {display:>7}   n={metric['n']}")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError) as exc:
        sys.exit(f"Error: {exc}")
