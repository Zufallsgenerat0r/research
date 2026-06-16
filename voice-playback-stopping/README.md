# Why Voice keeps "stopping" at 1.85× speed with skip‑silence on

**Investigation date:** 2026‑06‑16 · **App:** [Voice](https://github.com/PaulWoitaschek/Voice) by Paul Woitaschek (Android audiobook player), repo @ `c9ca70f`, version ~26.6.x, audio engine **Media3 / ExoPlayer 1.10.1**.

## TL;DR

The "stopping" is almost certainly the **skip‑silence feature interacting with your high playback speed**, not the sleep timer, a crash, or your files.

- The audio engine Voice uses (Media3/ExoPlayer) **rewrote its silence‑skipping algorithm in v1.3.0**. The old version *deleted* silences cleanly; the new version only *shortens* them and leaves a short **fade‑out → near‑mute → fade‑in "dip"** at every gap.
- At **1.85× you hear roughly a dozen of these dips per minute** (≈ one every ~5 seconds). Each one sounds like the playback briefly stopping. The faster you go, the more dips per minute — which is exactly why it "scales badly with speed."
- This is a **known, still‑open bug**: Voice issue [#2986](https://github.com/PaulWoitaschek/Voice/issues/2986) ("skipsilence (with +speed) has been bad for a while, random pauses"). It is an **upstream Media3 issue**, so Voice can't trivially fix it.

**Fastest fix:** turn **skip silence OFF**. The dips disappear. (If you want to confirm the diagnosis: toggle skip silence off — if the stopping stops, it was this.)

---

## Your setup and the symptom

- Playback speed **1.85×**.
- **"without silence"** = the *skip‑silence* feature ("Stille überspringen") is **on** — the book plays with silences removed.
- Symptom: playback "keeps stopping."

The combination you describe (high speed **+** skip silence → frequent stop‑like interruptions) matches a documented Voice bug exactly, down to the wording.

## What the code does

In Voice, both settings are thin wrappers over ExoPlayer defaults
(`core/playback/.../player/VoicePlayer.kt`):

```kotlin
player.setPlaybackSpeed(book.content.playbackSpeed)   // -> SonicAudioProcessor
setSkipSilenceEnabled(book.content.skipSilence)       // -> player.skipSilenceEnabled = enabled
```

`skipSilenceEnabled = true` switches on ExoPlayer's built‑in
`SilenceSkippingAudioProcessor` **with default parameters** — Voice does not build a
custom audio sink or tune anything. So whatever Media3's default skip‑silence
behaviour is, that is what users get. Nothing in Voice's own code pauses playback
based on speed or silence (the only programmatic pause is the *end‑of‑chapter sleep
timer*, which you aren't using).

## Root cause: Media3 changed how skip‑silence works

The original reporter of [#2986](https://github.com/PaulWoitaschek/Voice/issues/2986)
noted the last good version was **Voice 8.2.0** and it broke in **8.3.x**. Checking the
Media3 version Voice pinned at those tags (`gradle/libs.versions.toml`) explains why:

| Voice version | Media3 version | Skip‑silence algorithm | Reporter |
|---|---|---|---|
| 8.2.0 | **1.2.1** | old (clean removal) | "last good" |
| 8.3.0 | **1.6.1** | new (shorten + fade) | "bad" |
| ~26.6.x (now) | **1.10.1** | new (shorten + fade) | still affected |

The `SilenceSkippingAudioProcessor` was **rewritten in Media3 1.3.0** (verified by
reading the source at tags 1.2.1, 1.3.0, 1.4.0, 1.6.1 and 1.10.1):

**Old algorithm (≤ 1.2.1 — what 8.2.0 used):**
- 3‑state machine: `NOISY → MAYBE_SILENT → SILENT`.
- `minimumSilenceDuration = 150 ms`, `paddingSilence = 20 ms`, `threshold = 1024`.
- A silence ≥ 150 ms is **discarded entirely**, keeping only ~20 ms of *speech* padding
  at the boundaries. No volume shaping.
- Net effect: dead air vanishes; the listener hears **no residual pause**.

**New algorithm (≥ 1.3.0 — 8.3.x through today's 1.10.1):**
- 2‑state machine: `NOISY → SHORTENING_SILENCE`.
- `minimumSilenceDuration = 100 ms`, **`silenceRetentionRatio = 0.2`**,
  `maxSilenceToKeep = 2 s`, `minVolumeToKeep = 10 %`, `threshold = 1024`.
- A silence ≥ 100 ms is **shortened but partly retained** (~20 % kept), wrapped in a
  **`FADE_OUT → MUTE → FADE_IN`** envelope.
- Net effect: a short, volume‑dipped pause **survives at every gap** — literally a fade
  down to near‑silence and back. That is the "weird pause."

> The deprecated old constructor in the new code even says: *"Specify silence behaviour
> via `silenceRetentionRatio` instead"* — confirming the behaviour deliberately changed.

## Why it gets worse with speed

The processor order in ExoPlayer's `DefaultAudioSink` is, verified from source:

```
[ …user processors…, SilenceSkippingAudioProcessor, SonicAudioProcessor ]
```

So **silence is trimmed at 1× first, then Sonic applies your 1.85× speed.** Each retained
dip therefore gets *shorter* in wall‑clock time as speed rises — but you also **burn
through more original audio per minute of listening**, so you encounter **more dips per
minute**. The *rate* of interruptions scales with speed even though the total dead‑air
fraction stays about constant.

A small model of this (`sim_silence_skip.py`, using the documented defaults and a plausible
narration profile — illustrative, not the real DSP) makes the trend concrete:

```
 speed | OLD dips/min OLD pause% | NEW dips/min NEW pause%
----------------------------------------------------------------
  1.00 |          0.0      0.00% |          6.3      1.14%
  1.50 |          0.0      0.00% |          9.4      1.14%
  1.85 |          0.0      0.00% |         11.7      1.14%
  2.00 |          0.0      0.00% |         12.6      1.14%
  3.00 |          0.0      0.00% |         18.9      1.14%
```

At **1.85× ≈ 12 fade‑mute‑fade dips per minute** — about one every 5 seconds. Each is
perceived as the audio briefly stopping; against fast 1.85× speech the contrast is
especially jarring. The old algorithm produced none of these.

## A second, related upstream bug (position desync)

Skip silence also trips up Media3's **position reporting**, tracked as
[androidx/media #765](https://github.com/androidx/media/issues/765) (open): the
`MediaController` layer estimates the current position *from the playback speed and
elapsed time* and **gets no correction when silence is skipped**, so the reported
position drifts and then jumps. Voice's UI and progress bar read position through the
`MediaController`, so on top of the audible dips you may also see the position/seek bar
behave oddly — reinforcing the feeling that playback is hiccuping. This is independent of
the audio dips but is triggered by the same skip‑silence + speed combination.

(Other corroborating, still‑open upstream skip‑silence bugs from the same era:
[#712](https://github.com/androidx/media/issues/712) "toggling skip silence breaks the
output", [#1352](https://github.com/androidx/media/issues/1352) silence‑skip exceptions.)

## Why Voice can't just fix it

Voice uses ExoPlayer's default `SilenceSkippingAudioProcessor`. There is **no simple API
to tune its parameters** — exactly the complaint in
[androidx/media #681](https://github.com/androidx/media/issues/681) ("`buildAudioRenderers`
does not expose `audioProcessors` anymore"), which is the issue the Voice bug report links
to. Restoring the old "clean removal" feel would require Voice to build a **custom
`DefaultAudioSink`** with a `SilenceSkippingAudioProcessor` configured for a very low
`silenceRetentionRatio` (and/or a larger minimum‑silence duration) — or for Google to add
back a less intrusive default. So for now it is effectively an upstream limitation.

## What you can do right now

1. **Turn off skip silence (recommended).** This removes the dips entirely. You lose
   automatic silence‑trimming, but at 1.85× the silences are already played 1.85× faster,
   so the time cost is small; nudge speed to ~1.9–2.0× if you want to make it up. This also
   doubles as the **confirmation test**: if the stopping disappears, the diagnosis is
   confirmed.
2. **Or lower the speed** (e.g. 1.5×): fewer dips per minute and each is less jarring.
3. **Track / support the fix:** subscribe to Voice issue
   [#2986](https://github.com/PaulWoitaschek/Voice/issues/2986). It is still open with no
   maintainer response yet; a clear report ("skip silence + 1.85× = a stutter every few
   seconds, regressed from 8.2.0/Media3 1.2.1") would help.

If turning skip silence **off does not** stop it, then your case is *not* this bug and the
likely culprits are different: a device decoder that struggles at high speed
([ExoPlayer #7623](https://github.com/google/ExoPlayer/issues/7623)) or buffering at file
boundaries with very many tiny files
([Voice #3422](https://github.com/PaulWoitaschek/Voice/issues/3422)). The toggle test
above distinguishes them.

## For a maintainer (fix direction)

Provide a custom `AudioSink` from `OnlyAudioRenderersFactory` (it already extends
`DefaultRenderersFactory`) whose `DefaultAudioProcessorChain` uses a
`SilenceSkippingAudioProcessor` constructed with a low `silenceRetentionRatio` (≈ clean
removal) and a slightly higher `minimumSilenceDurationUs`, restoring 8.2.0‑era behaviour.
Separately, the [#765](https://github.com/androidx/media/issues/765) position estimation is
upstream and would need a Media3 fix or a position‑source workaround.

## Evidence summary

- Symptom + settings match Voice [#2986](https://github.com/PaulWoitaschek/Voice/issues/2986) verbatim ("random pauses … scale badly with speed setting").
- Version bisect from `gradle/libs.versions.toml`: 8.2.0→Media3 **1.2.1** (good), 8.3.0→**1.6.1** (bad).
- Source diff of `SilenceSkippingAudioProcessor.java` across 1.2.1 / 1.3.0 / 1.4.0 / 1.6.1 / 1.10.1: algorithm **rewritten in 1.3.0**, still present in **1.10.1** (Voice today).
- `DefaultAudioSink` source: processor order is **silence‑skip → speed**.
- Voice `VoicePlayer.kt`: uses **ExoPlayer defaults**, no parameter tuning.

## Caveats / what I did not do

- I did **not** build/run the Android app or reproduce on a device; the diagnosis is from
  source analysis, the version bisect, and matching public issue reports.
- "without silence" is interpreted as **skip‑silence enabled** (most consistent with the
  symptom and German "ohne Stille"). The toggle test in step 1 settles it definitively.
- `sim_silence_skip.py` is an **illustrative model** of the silence budget, not Media3's
  actual DSP; it shows the *direction and scaling* of the effect, not exact millisecond
  values for your specific files.

## Files in this folder

- `notes.md` — chronological investigation log.
- `sim_silence_skip.py` — runnable model comparing old vs new skip‑silence behaviour across speeds.
- `README.md` — this report.
