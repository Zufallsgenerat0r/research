#!/usr/bin/env python3
"""
Illustrative model of ExoPlayer/Media3 SilenceSkippingAudioProcessor behaviour,
old (<= Media3 1.2.1, used by Voice 8.2.0) vs new (>= Media3 1.3.0, used by Voice 8.3.x+),
and how it interacts with playback speed.

This is NOT the real DSP code. It is a deliberately simple model of the *silence
budget* each algorithm leaves, using the documented default constants, so we can
reason about WHY skip-silence "leaves weird pauses that scale badly with speed"
(PaulWoitaschek/Voice issue #2986).

Key facts encoded (from androidx/media source):
  - Processor chain order is [SilenceSkippingAudioProcessor, SonicAudioProcessor],
    i.e. silence is trimmed at 1x, THEN Sonic applies the speed factor.
  - OLD (1.2.1): silences >= 150ms are DISCARDED entirely (only ~20ms speech padding
    kept at the boundaries). No volume shaping. => audible residual pause ~ 0.
  - NEW (1.3.0+): silences >= 100ms are SHORTENED but partly RETAINED
    (SILENCE_RETENTION_RATIO = 0.2 => ~20% kept, capped at MAX_SILENCE_TO_KEEP = 2s),
    wrapped in a FADE_OUT -> MUTE -> FADE_IN envelope. => a short faded "dip" remains
    at every gap.
"""

from dataclasses import dataclass

# ---- documented Media3 defaults ----------------------------------------------
OLD_MIN_SILENCE_US = 150_000          # 1.2.1
OLD_PADDING_US = 20_000               # 1.2.1: 20ms speech padding kept (not a "pause")

NEW_MIN_SILENCE_US = 100_000          # 1.3.0+
NEW_RETENTION_RATIO = 0.2             # 1.3.0+: keep ~20% of the detected silence
NEW_MAX_KEEP_US = 2_000_000           # 1.3.0+: never keep more than 2s


@dataclass
class SilenceKind:
    name: str
    duration_ms: float       # length of one such silence
    per_input_minute: float  # how many occur per minute of ORIGINAL audio


# A plausible narration profile (per minute of original, 1x audio).
# Micro inter-word gaps are below both thresholds and pass through unchanged, so
# they are not "residual pauses" introduced by the trimmer; we list them to show
# they are ignored.
PROFILE = [
    SilenceKind("inter-word (<100ms)", 80, 25.0),   # below threshold -> untouched
    SilenceKind("inter-sentence",      400, 5.0),
    SilenceKind("inter-paragraph",     1100, 1.3),
]


def old_residual_ms(dur_ms: float) -> float:
    """Audible residual pause left by the OLD algorithm for one silence."""
    if dur_ms * 1000 >= OLD_MIN_SILENCE_US:
        return 0.0                      # discarded; 20ms padding is speech, not a pause
    return dur_ms                       # too short to trim -> plays as-is


def new_residual_ms(dur_ms: float) -> float:
    """Audible residual (faded/muted) pause left by the NEW algorithm for one silence."""
    if dur_ms * 1000 < NEW_MIN_SILENCE_US:
        return dur_ms                   # too short to trim -> plays as-is
    kept = dur_ms * NEW_RETENTION_RATIO
    return min(kept, NEW_MAX_KEEP_US / 1000)


def is_trimmable(dur_ms: float, min_us: float) -> bool:
    return dur_ms * 1000 >= min_us


def report(speed: float) -> dict:
    """
    Per one minute of OUTPUT (what the listener experiences) at the given speed.
    Output-minute corresponds to `speed` minutes of original audio.
    Silence is produced at 1x then divided by `speed` by Sonic.

    We count only TRIMMER-INDUCED residual pauses: silences long enough to be
    trimmed, where the algorithm leaves an audible faded "dip". Sub-threshold
    micro-gaps pass through unchanged in BOTH versions (normal speech rhythm),
    so they are excluded from both columns for a fair comparison.
    """
    old_events = new_events = 0.0
    old_pause_ms = new_pause_ms = 0.0
    for k in PROFILE:
        n = k.per_input_minute * speed              # events in one output-minute
        if is_trimmable(k.duration_ms, OLD_MIN_SILENCE_US):
            residual = old_residual_ms(k.duration_ms) / speed  # /speed: Sonic compresses
            if residual > 1e-6:
                old_events += n
            old_pause_ms += n * residual
        if is_trimmable(k.duration_ms, NEW_MIN_SILENCE_US):
            residual = new_residual_ms(k.duration_ms) / speed
            if residual > 1e-6:
                new_events += n
            new_pause_ms += n * residual
    return {
        "speed": speed,
        "old_events_per_min": old_events,
        "new_events_per_min": new_events,
        "old_pause_pct": 100 * old_pause_ms / 60_000,
        "new_pause_pct": 100 * new_pause_ms / 60_000,
    }


def main():
    print("Model: residual pauses left by skip-silence, per minute of LISTENING\n")
    print(f"{'speed':>6} | {'OLD dips/min':>12} {'OLD pause%':>10} | "
          f"{'NEW dips/min':>12} {'NEW pause%':>10}")
    print("-" * 64)
    for s in (1.0, 1.5, 1.85, 2.0, 3.0):
        r = report(s)
        print(f"{r['speed']:>6.2f} | {r['old_events_per_min']:>12.1f} "
              f"{r['old_pause_pct']:>9.2f}% | {r['new_events_per_min']:>12.1f} "
              f"{r['new_pause_pct']:>9.2f}%")
    print()
    print("Reading the table:")
    print("- OLD algo: ~0 trimmer-made dips at any speed (silence cleanly removed).")
    print("- NEW algo: a faded fade-out/mute/fade-in 'dip' survives at every sentence/")
    print("  paragraph gap; the COUNT of these dips per listening-minute scales ~linearly")
    print("  with playback speed (you burn through more original audio per minute).")
    print("- Total dead-air % is small and roughly speed-independent, but the *rate* of")
    print("  interruptions rises with speed -> 'random pauses that scale badly with speed'.")


if __name__ == "__main__":
    main()
