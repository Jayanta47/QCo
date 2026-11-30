"""Excerpts are stored as a turn's line number plus a start phrase and an end
phrase, not as character offsets. Phrases survive small edits to other parts
of a transcript and can be read by a person.

The excerpt runs from the first occurrence of the start phrase to the first
occurrence of the end phrase after it. An end phrase of None means "to the
end of the turn".
"""
import re


def locate_phrases(text, start, end):
    a = text.find(start)
    if a == -1:
        raise ValueError(f"start phrase not found in the turn: {start!r}")
    if end is None:
        return a, len(text)
    b = text.find(end, a)
    if b == -1:
        raise ValueError(f"end phrase not found after the start: {end!r}")
    return a, b + len(end)


def trim(text, a, b):
    a, b = max(0, int(a)), min(len(text), int(b))
    while a < b and text[a].isspace():
        a += 1
    while b > a and text[b - 1].isspace():
        b -= 1
    if a >= b:
        raise ValueError("The selection is empty")
    return a, b


def phrases(text, a, b):
    """The shortest readable phrases (at least eight words where possible)
    that locate_phrases maps back to exactly [a, b)."""
    sel = text[a:b]
    ends = [m.end() for m in re.finditer(r"\S+", sel)]
    starts = [m.start() for m in re.finditer(r"\S+", sel)]
    n = len(ends)
    start = None
    for k in range(min(8, n), n + 1):
        p = sel[:ends[k - 1]]
        if text.find(p) == a:
            start = p
            break
    if start is None:
        raise ValueError("The selected text also appears earlier in this turn, so it cannot be located "
                         "uniquely. Select a slightly different stretch.")
    end = None
    for k in range(min(8, n), n + 1):
        p = sel[starts[n - k]:]
        pos = text.find(p, a)
        if pos != -1 and pos + len(p) == b:
            end = p
            break
    if end is None:
        raise ValueError("The end of the selection cannot be located uniquely. Select a slightly different stretch.")
    return start, end
