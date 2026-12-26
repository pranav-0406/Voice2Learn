"""Reads a JSON list of texts, and prints what the server says about each one.

    echo ["read the last option"] | python turn_states.py

It uses the rules in `app/voice` directly. No server, database or model is needed.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "backend"))

from app.voice.interpreter import interpret_text  # noqa: E402
from app.voice.turns import turn_state  # noqa: E402

answers = {}
for text in json.load(sys.stdin):
    found = interpret_text(text, active_quiz=True)
    answers[text] = {"state": turn_state(text), "command": found.command, "intent": found.intent}
json.dump(answers, sys.stdout, ensure_ascii=True, indent=1, sort_keys=True)
