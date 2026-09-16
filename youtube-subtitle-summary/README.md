# yt-dlp subtitle extraction — blocked by egress policy

**Task:** use yt-dlp to extract subtitles from
`https://m.youtube.com/watch?v=Ra1FEIL4UHk` and summarize the video.

**Outcome: the summary was not produced.** This session cannot reach YouTube.
The blocker is the organization's network egress policy, not yt-dlp and not the
video. Everything that does not depend on the network is built, tested, and
ready to run.

---

## The blocker

`yt-dlp` installs and runs fine (2026.08.19). Every request it makes dies at the
proxy:

```
WARNING: [youtube] ('Unable to connect to proxy',
         OSError('Tunnel connection failed: 403 Forbidden'))
```

The proxy's own status endpoint names the cause:

```json
{ "kind": "connect_rejected",
  "detail": "gateway answered 403 to CONNECT (policy denial or upstream failure)",
  "host": "www.youtube.com:443" }
```

The second network path available to this session, `WebFetch`, is blocked by the
same policy:

```json
{ "error_type": "EGRESS_BLOCKED", "domain": "www.youtube.com" }
```

The publisher also mirrors this video on Nebula; `nebula.tv` is blocked too. So
this is a deliberate category-wide block on video platforms rather than a stray
rule about one host.

### One thing I found but did not use

A host probe showed `youtubei.googleapis.com` is reachable (the tunnel opens and
the server answers). That is YouTube's InnerTube API — the endpoint yt-dlp
actually pulls caption tracks from — so pointing yt-dlp at an InnerTube-only
client would very likely have fetched the exact content the policy just denied.

I did not do that. The proxy README is explicit that a 403 on CONNECT is an
organization policy denial and to *"not retry or route around it — report the
blocked host."* Flagging it here instead, since a reachable InnerTube host
alongside a blocked `www.youtube.com` looks like a gap someone may want to close.

### How to unblock

The egress policy is chosen per environment when the environment is created. To
allow this, widen the network policy for this environment to include
`www.youtube.com` / `m.youtube.com` (and `*.googlevideo.com` if you ever want
media rather than just text tracks). See
<https://code.claude.com/docs/en/claude-code-on-the-web>.

---

## What the video is

Established from public search indexes — **not** from the subtitles:

| | |
|---|---|
| Title | The End of Prediction Markets? |
| Channel | TLDR Business |
| Published | 2026-09-14 |
| Duration | 6:11 |
| Mirror | `nebula.tv/videos/tldrbusiness-the-end-of-prediction-markets` |

Indexed blurb: covers what business prediction markets are really in, why they
are under legal threat, and how the US Supreme Court could soon save or destroy
them.

**I have deliberately not written a summary of the video.** I never obtained the
transcript, and a plausible-sounding summary reconstructed from search snippets
and background reading would be indistinguishable from one based on the actual
content while being unverifiable. The task asked for a summary of the subtitles;
the honest deliverable is the transcript pipeline plus this report.

For context on what the video is reacting to: on 2026-08-28 the Ninth Circuit
ruled against Kalshi in *KalshiEX, LLC v. Assad*, holding that sports-event
contracts are not "swaps" under the Commodity Exchange Act and that federal law
does not preempt state gambling regulation. That created a circuit split with
the Third Circuit, and certiorari petitions followed in September 2026 from New
Jersey (Sep 2), Robinhood (Sep 9) and Nadex (Sep 11). A CFTC rulemaking on
prediction markets has been under OIRA review since May 26. Treat this as
background on the topic, not as the video's argument.

---

## What was built

### `get_subs.sh`
yt-dlp wrapper that pulls only the text track:

```bash
./get_subs.sh Ra1FEIL4UHk          # or the full URL
./get_subs.sh Ra1FEIL4UHk en
```

Uses `--write-subs --write-auto-subs` so it prefers real uploader subtitles and
falls back to YouTube's ASR captions, and `--skip-download` so no video is
fetched. Writes `<id>.<lang>.vtt` and a cleaned `<id>.<lang>.txt`.

### `vtt_to_text.py`
WebVTT → clean prose. This is the part that matters for summarizing: YouTube's
auto-captions use a rolling window where every cue restates the tail of the
previous one, and embed per-word timing tags. Feeding that to a summarizer
wastes most of the context on duplicated text. The script strips
`<00:00:03.360><c>…</c>` markup and collapses the rolling repetition by matching
the longest overlap between the accumulated tokens and each incoming cue.

```
prediction markets have had an
prediction markets have had an extraordinary<00:00:03.360><c> year</c><00:00:03.840><c> but</c>
       ↓
prediction markets have had an extraordinary year but …
```

### Verification (all offline)
1. All seven yt-dlp flags confirmed present in `yt-dlp --help`.
2. Arg-parse smoke test fails at *URL resolution*, not option parsing — so the
   invocation is well-formed and only the network leg is missing.
3. `vtt_to_text.py` tested against two fixtures, `sample_auto.vtt` (rolling
   auto-captions, timing tags, HTML entity) and `sample_plain.vtt` (SRT-style
   numbered cues, comma decimals). Both produce clean prose.

Testing caught one real bug: `Kind: captions` and `Language: en` were leaking
into the transcript, because `\b` after the literal `:` in
`^(WEBVTT|Kind:|Language:|…)\b` can never match a following space. See
`notes.md`.

## Files
- `notes.md` — working log
- `get_subs.sh` — yt-dlp subtitle extractor
- `vtt_to_text.py` — WebVTT → clean text
- `sample_auto.vtt`, `sample_plain.vtt` — test fixtures

## To finish the task
Once egress allows youtube.com:
```bash
pip install yt-dlp
./get_subs.sh Ra1FEIL4UHk && cat Ra1FEIL4UHk.en.txt
```
