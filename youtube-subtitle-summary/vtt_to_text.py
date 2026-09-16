#!/usr/bin/env python3
"""Convert a WebVTT subtitle file to clean, de-duplicated plain text.

YouTube's auto-generated captions are painful to summarize directly: they use a
"rolling window" where each cue repeats the tail of the previous cue, and they
embed per-word timing tags like <00:00:01.234><c>word</c>. This strips all of
that and emits readable prose.

    python3 vtt_to_text.py captions.vtt > captions.txt
"""
import html
import re
import sys

# <00:00:01.234> per-word timestamps and <c>/<c.colorE5E5E5> karaoke spans
TAG_RE = re.compile(r"<[^>]+>")
# "00:00:01.234 --> 00:00:03.456 align:start position:0%"
CUE_RE = re.compile(r"^\d{2}:\d{2}:\d{2}[.,]\d{3}\s*-->")
# WebVTT block headers we never want in the transcript
SKIP_RE = re.compile(r"^(?:(?:WEBVTT|NOTE|STYLE|REGION)\b|(?:Kind|Language)\s*:)")


def cue_lines(text):
    """Yield the text lines of each cue, in order, with markup removed."""
    for raw in text.splitlines():
        line = raw.strip()
        if not line or SKIP_RE.match(line) or CUE_RE.match(line):
            continue
        # a bare integer on its own line is an SRT-style cue number
        if line.isdigit():
            continue
        line = html.unescape(TAG_RE.sub("", line)).strip()
        if line:
            yield line


def dedupe(lines):
    """Collapse YouTube's rolling-window repetition.

    Each new cue typically restates the previous cue's trailing words. We keep a
    running token list and, for each incoming cue, drop the longest prefix that
    already matches the tail of what we have.
    """
    out = []
    for line in lines:
        words = line.split()
        if not words:
            continue
        # longest overlap between the end of `out` and the start of `words`
        max_ov = min(len(out), len(words))
        overlap = 0
        for n in range(max_ov, 0, -1):
            if out[-n:] == words[:n]:
                overlap = n
                break
        new = words[overlap:]
        if new:
            out.extend(new)
    return out


def rewrap(words, width=90):
    """Greedy wrap so the output diffs and reads sanely."""
    lines, cur = [], ""
    for w in words:
        if cur and len(cur) + 1 + len(w) > width:
            lines.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    if cur:
        lines.append(cur)
    return "\n".join(lines)


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    with open(sys.argv[1], encoding="utf-8") as fh:
        text = fh.read()
    print(rewrap(dedupe(cue_lines(text))))


if __name__ == "__main__":
    main()
