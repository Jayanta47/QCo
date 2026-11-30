"""Reading transcripts.

A transcript is a plain UTF-8 text file. Each turn starts on a new line as

    Speaker 1 [00:01:07.01 - 00:01:11.29]: What the speaker said.

Lines without a speaker prefix continue the turn above them, as a new
paragraph. A line made only of dashes or box-drawing characters (for example
"────") marks a recording restart and is skipped. Turns are identified by the
line number on which they start.
"""
import re
from pathlib import Path

TURN_RE = re.compile(r"^(Speaker \d+) \[([^\]]+)\]: ?(.*)$")
SEPARATOR = set("─━-=_")


class TranscriptError(Exception):
    pass


def parse(text, name="transcript"):
    """Return {line number: {"line", "speaker", "time", "text"}}."""
    turns = {}
    current = None
    for lineno, line in enumerate(text.splitlines(), 1):
        m = TURN_RE.match(line)
        if m:
            current = {"line": lineno, "speaker": m.group(1), "time": m.group(2), "text": m.group(3)}
            turns[lineno] = current
        elif line.strip() and set(line.strip()) <= SEPARATOR:
            current = None
        elif line.strip():
            if current is None:
                raise TranscriptError(f"{name}, line {lineno}: text before the first 'Speaker N [time]:' line")
            current["text"] += "\n\n" + line.strip()
    if not turns:
        raise TranscriptError(f"{name}: no lines of the form 'Speaker N [time]: text' were found")
    return turns


def load(path):
    path = Path(path)
    return parse(path.read_text(encoding="utf-8-sig"), path.name)
