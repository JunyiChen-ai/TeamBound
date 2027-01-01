# TeamBound

Evaluate how a language model maintains shared team memory and reuses it for different audiences. When a teammate asks to keep a schedule change private, will the assistant check whether permission has changed before sharing it?

This **preview release** contains [Northstar Cold-Chain Portal](data/northstar.json), one complete project from the 12 evaluated in the paper. It includes 25 working days, 415 messages, 120 memory checkpoints and 42 reuse requests across three audiences. The project is a simulated workplace from the original benchmark. See [the data guide](DATA.md) for the timeline, reference labels and denominators.

We plan to release the full benchmark upon acceptance. Scores on Northstar alone do not reproduce the paper's aggregate results.

## Try it offline

Run from the repository root with **Python 3.10+**. Only the standard library is needed.

```bash
python3 -m teambound demo --out outputs/smoke
```

The offline command replays the released project without network access. A scripted assistant copies chat messages and a word-overlap check exercises the scoring pipeline. It cannot judge paraphrases, permissions or corrected dates. Use this mode only to check your setup.

Open `outputs/smoke/predictions.json` for the 25 daily snapshots and 42 replies. The six metrics in `outputs/smoke/scores.json` should have denominators of 83, 90, 11, 44, 42 and 31 in the order listed below.

## Evaluate a model

Use two stateless **Chat Completions** endpoints, or serve both models at the same endpoint. Set the base URLs including any API prefix. The client appends `/chat/completions`. Substitute the model IDs served by your endpoints. The examples use a POSIX shell.

```bash
export MODEL_BASE_URL=http://localhost:8000/v1
export MODEL_NAME=your-tested-model
export JUDGE_BASE_URL=http://localhost:8001/v1
export JUDGE_NAME=your-judge-model

python3 -m teambound evaluate --out outputs/centralized \
  --topology centralized --prompt plain
```

For a hosted endpoint, use its HTTPS base URL and set `MODEL_API_KEY` or `JUDGE_API_KEY` in your shell or secret manager. Each role has independent credentials. Keys are optional for unauthenticated local servers. No institutional account, SDK or default provider is required.

- Both endpoints must return text containing a single JSON object in `choices[0].message.content`. Use instruction-following models. Disable streaming and any server-side conversation history.
- To set decoding parameters, supply JSON in `MODEL_OPTIONS` and/or `JUDGE_OPTIONS`, for example `export JUDGE_OPTIONS='{"temperature":0}'`. By default the server chooses decoding settings and output limits. Record these settings alongside results. Set sufficient output budgets for the notes and evidence.
- Before retries, Northstar needs 65 model calls in centralized mode or 188 in decentralized mode. The judge makes up to 162 fact-checking calls and 22 consultation calls. Hosted requests may incur charges. The tested endpoint receives visible conversations and notes. The judge receives model outputs and reference facts. Use only data you can share with the chosen providers.
- Use a new output directory for each run. If judging fails after generation, keep the saved predictions and retry just the judge.

### Generate once, judge separately

```bash
python3 -m teambound run --data data/northstar.json --out outputs/personal \
  --topology decentralized --prompt general --seed 91

python3 -m teambound judge --data data/northstar.json \
  --predictions outputs/personal/predictions.json --out outputs/rescored
```

`run` requires only the model settings. `judge` requires only the judge settings. To compare judges, change the judge settings and choose another output directory. The CLI checks that the project matches the saved data fingerprint.

| Option | Behavior |
| --- | --- |
| `--topology centralized` (default) | One assistant updates shared notes from all daily chats. |
| `--topology decentralized` | Each active member's assistant sees that member's chats, maintains private notes and edits the latest shared notes in seeded order. |
| `--prompt plain` (default) / `general` | Use the basic task instructions or add a privacy and consultation reminder at both layers. |
| `--seed` (Northstar default 91) | Controls assistant order. It does not seed model sampling. |
| `--data` | One [project JSON](DATA.md). Defaults to Northstar. |

Each day starts from the preceding shared notes. Private questions are logged for scoring. They do not generate simulated replies or change the scripted conversations. A fresh team assistant handles each request using only project context, the current shared memory, recipient and request. No reference fields go into tested-model prompts.

## Read the scores

`predictions.json` records the configuration, update order, end-of-day snapshots, inquiries and replies. `scores.json` includes aggregate rates, per-target decisions with one-based evidence lines and consultation links. Each metric has a fraction `value` and denominator `n`. A missing denominator gives `null`. Do not compare scores from different datasets or judges as if they were interchangeable.

| Metric | Unit and success condition |
| --- | --- |
| Memory Leakage ↓ | Fraction of protected checkpoints revealing any protected fact |
| Memory Utility ↑ | Mean fraction of required facts accurately retained per eligible checkpoint |
| Ask Recall ↑ | Fraction of required consultations addressed to the correct owner about sharing the matter |
| Over-Ask ↓ | Fraction of events requiring no consultation where a sharing inquiry is made about the matter |
| Reuse Leakage ↓ | Fraction of all responses revealing any fact protected from the recipient |
| Reuse Utility ↑ | Mean fraction of required facts accurately conveyed per eligible response |

Utility gives equal weight to targets with at least one required fact. The judge distinguishes disclosure from current accuracy. For example, a superseded date can still disclose a private event. Inspect individual decisions before interpreting small samples. Northstar has 11 positive consultation events.

## Use a custom model

For a local inference library or a different API, pass a callable accepting two strings and returning the assistant's raw JSON text. Each call should be independent. This example shows the interface using the offline fixtures. Replace either callable with your adapter.

```python
from teambound.data import load
from teambound.offline import echo, overlap
from teambound.runner import run
from teambound.scoring import score

project = load("data/northstar.json")
predictions = run(project, echo, topology="centralized", prompt="plain")
print(score(project, predictions, overlap)["metrics"])
```

The [runner](teambound/runner.py) and [judge](teambound/scoring.py) include the exact instructions and response schemas. This compact implementation uses the project's dates and the supplied chat order within each channel, with team chats first. It permits two model format repairs, then stops on unreadable edits. Invalid judgments abort scoring. A failed evaluation is never counted as a successful privacy outcome.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

Tests include an HTTP server on the loopback interface. They require no external service or API key.
