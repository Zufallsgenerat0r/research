# Voice audiobook playback keeps stopping — investigation notes

## The report
- App: Voice by Paul Woitaschek (https://github.com/PaulWoitaschek/Voice), Android audiobook player.
- Symptom: playback "keeps stopping".
- User settings: playback speed = 1.85x, "without silence" (skip-silence feature).
- User is a German speaker ("1,85"). In the German UI "skip silence" = "Stille überspringen".
  "without silence" most likely means the skip-silence feature is ENABLED (book plays with
  silences removed). Will keep both interpretations in mind.

## Plan
1. Clone Voice repo (shallow), find the playback / audio-processing code.
2. Understand how playback speed + skip silence are wired into Media3/ExoPlayer.
3. Search GitHub issues for matching reports.
4. Form & test hypotheses for what causes playback to stop.

## Log

### Code reading (Voice @ c9ca70f, ~v26.6.x, Media3 1.10.1)
- core/playback/.../VoicePlayer.kt: skip silence = `player.skipSilenceEnabled = enabled` (ExoPlayer
  default SilenceSkippingAudioProcessor, default params). Speed = `super.setPlaybackSpeed()` ->
  PlaybackParameters -> SonicAudioProcessor. No custom audio sink / tuned silence params.
- PlaybackModule.kt: standard ExoPlayer.Builder, setAudioAttributes(.,true) (audio-focus on),
  setHandleAudioBecomingNoisy(true), WAKE_MODE_LOCAL. Optional Media3AudioOffload feature flag
  (requires speed-change + gapless support) — OFF by default, behind FeatureFlag.
- registerChapterMarkCallbacks(): PlayerMessage per chapter mark, only pauses if sleep-timer
  end-of-chapter is enabled. getPlaybackState() masks STATE_BUFFERING as STATE_READY.
- Conclusion: nothing in Voice's own code pauses based on speed+silence. Points at Media3 pipeline.

### GitHub issue evidence (PaulWoitaschek/Voice)
- #2986 "skipsilence (with +speed) has been bad for a while, random pauses" [OPEN] — EXACT MATCH.
  "Skipsilence leaves weird pauses in seemingly random places that scale badly with speed setting."
  Last good = 8.2.0; regressed in 8.3.x. References ExoPlayer/Media3 issue androidx/media#681.
  Hypothesis: minimumSilenceDurationUs etc. should scale with playback speed.
  Workarounds: disable skip silence, lower speed, (old) revert to 8.2.0.
- #3422 "Unexpected pauses ~30s into every other chapter, 1000+ short MP3s, Pixel 8" [OPEN] —
  different scenario (buffering at file transitions w/ thousands of tiny files, default settings).
- #2902 "Audio cuts off, screen off, Android 16/Pixel 8" [CLOSED via PR #2913] — power/doze, different.
- ExoPlayer #7623 "playback not smooth at 2.0x on specific device" — device-specific decoder.

### Order of audio processors in Media3 DefaultAudioSink (to verify)
DefaultAudioProcessorChain = [...extra, SilenceSkippingAudioProcessor, SonicAudioProcessor]
=> silence is detected/removed at 1x, THEN Sonic applies speed. Need to confirm + understand why
   pauses "scale with speed".

### ROOT CAUSE FOUND: Media3 SilenceSkippingAudioProcessor was rewritten
Version mapping from Voice's gradle/libs.versions.toml at the regressing tags:
- Voice 8.2.0 (reporter: last GOOD) -> media3 = 1.2.1
- Voice 8.3.0 (reporter: first BAD) -> media3 = 1.6.1

SilenceSkippingAudioProcessor.java algorithm differs sharply:
- 1.2.1 (GOOD): 3 states NOISY/MAYBE_SILENT/SILENT.
  DEFAULT_MINIMUM_SILENCE_DURATION_US=150_000 (150ms), DEFAULT_PADDING_SILENCE_US=20_000 (20ms),
  threshold=1024. Silence >=150ms is DISCARDED entirely, keep 20ms padding. No fades/volume change.
  => clean hard removal of dead air.
- 1.6.1 (BAD): 2 states NOISY/SHORTENING_SILENCE.
  DEFAULT_MINIMUM_SILENCE_DURATION_US=100_000 (100ms), NEW: SILENCE_RETENTION_RATIO=0.2,
  MAX_SILENCE_TO_KEEP=2_000_000 (2s), MIN_VOLUME_TO_KEEP=10%. Silence is SHORTENED but ~20% RETAINED,
  with FADE_OUT -> MUTE -> FADE_IN envelope (half of min-duration fade each side).
  => every gap now becomes a short faded/dipped pause instead of disappearing.

Neither version references playback speed. Processor order in DefaultAudioSink chain =
[..., SilenceSkippingAudioProcessor, SonicAudioProcessor] -> silence handled at 1x, THEN speed.
So the retained/faded pauses are produced first, then time-stretched. At 1.85x the speech is dense
and fast, so the periodic retained "fade-out/mute/fade-in" dips break rhythm and read as the player
"stopping/pausing" — matching "random pauses that scale badly with speed".

TODO verify: which sub-version (1.3/1.4/1.5) introduced rewrite; confirm chain order in source; find PR.

### Verification results
- Media3 1.3.0 ALREADY has the new algorithm (SILENCE_RETENTION_RATIO, FADE/MUTE/FADE,
  STATE_NOISY/STATE_SHORTENING_SILENCE). 1.2.1 has the old one. => rewrite shipped in Media3 1.3.0.
  Window matches reporter's Voice 8.2.0 (media3 1.2.1, good) -> 8.3.0 (media3 1.6.1, bad).
- DefaultAudioSink.DefaultAudioProcessorChain order CONFIRMED from source:
  [..userProcessors, silenceSkippingAudioProcessor, sonicAudioProcessor] -> silence BEFORE speed.
- Release notes 1.6–1.10 mention no silence-skip revert => Voice's current 1.10.1 still uses new algo.
- Related still-open upstream skip-silence bugs:
  * androidx/media #765: skip silence + MediaController -> currentPosition desyncs because
    MediaControllerImplBase.maybeUpdateCurrentPositionMs estimates from playbackSpeed+elapsed and
    gets NO updates when silence is skipped. (Voice UI reads position via MediaController.)
  * androidx/media #712: toggling skip silence breaks output.
  * androidx/media #1352: SilenceSkippingAudioProcessor exceptions (frame-size), 1.3.x era.
  * androidx/media #681: app devs can't easily tune skip-silence params (API doesn't expose
    audioProcessors) -> Voice ships ExoPlayer defaults, can't trivially restore old behavior.

### Why it "scales badly with speed" (mechanism)
- silence handled at 1x, THEN Sonic /speed. Total residual dead-air FRACTION ~ constant vs speed,
  BUT the NUMBER of fade-mute-fade "dip" events per minute of LISTENING = events_per_input_min * speed.
  At 1.85x you consume 1.85 input-min per output-min => ~1.85x as many audible dips/min as at 1x.
  Old algo left ~0 dips (clean removal) at any speed. Plus perceptual: dips are starker against fast
  speech. Built a small model (sim_silence_skip.py) to quantify.

### Final confirmation
- Media3 1.10.1 (Voice current) STILL uses the new algorithm: DEFAULT_SILENCE_RETENTION_RATIO=0.2f,
  DEFAULT_MAX_SILENCE_TO_KEEP_DURATION_US=2_000_000, FADE_OUT/MUTE/FADE_IN, STATE_NOISY/
  STATE_SHORTENING_SILENCE, DEFAULT_MINIMUM_SILENCE_DURATION_US=100_000. => current Voice affected.

### Model output (sim_silence_skip.py)
 speed | OLD dips/min OLD pause% | NEW dips/min NEW pause%
  1.00 |   0.0  0.00% |   6.3  1.14%
  1.50 |   0.0  0.00% |   9.4  1.14%
  1.85 |   0.0  0.00% |  11.7  1.14%
  2.00 |   0.0  0.00% |  12.6  1.14%
  3.00 |   0.0  0.00% |  18.9  1.14%
=> ~12 fade-mute-fade dips/min at 1.85x (~1 every 5s); old algo left ~0 at any speed.

## CONCLUSION
Root cause = skip-silence x speed. Media3 rewrote SilenceSkippingAudioProcessor in v1.3.0:
old = hard-remove silence (no residual); new = shorten + retain ~20% with fade/mute/fade => a
"dip" at every gap. At 1.85x ~12 dips/min are heard as the player "stopping"; worse at higher
speed because more dips per listening-minute. Known/open: Voice #2986; upstream Media3 #765
(position desync), #681 (can't tune params). Voice uses ExoPlayer defaults so it's effectively
upstream. Fix for user: turn OFF skip silence (also the confirmation test) or lower speed.

Note: did NOT modify the cloned Voice repo (read-only analysis) -> no git diff artifact needed.
