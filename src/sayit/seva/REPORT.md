# SayIt Seva: build report (2026-11-28)

Branch `feature/seva`. Full test run on the build machine (Windows 11, Python
3.12): **2330 passed, 65 skipped**, including 1047 Seva tests. The skips are in
SayIt's existing tests.

## Acceptance tests

| # | Test | Result | How it was checked |
|---|---|---|---|
| 1 | "naanooru rupayi, aidu dina, entu tingalu" gives ₹69,333 with formula | Pass | Text injection. With real local speech only the daily-earnings answer ran; days and months were typed. |
| 2 | Kamalamma vs Kamala: red card, Kannada warning, nothing edited | Pass | Text injection; card also seen in the browser. |
| 3 | "eradu acre hattu gunta" gives 2.25 acres | Pass | Text only. Synthetic audio of this phrase was often mis-decoded. |
| 4 | "illa" in read-back re-asks only that field | Pass | Text injection. A changed income input is also re-confirmed before read-back resumes. |
| 5 | Receipt: no Aadhaar, `DEMO-` reference, nothing without "haudu" | Pass | Text injection and HTTP. |
| 6 | Two failures, operator types, still read back | Pass | Text injection. |
| 7 | One English word does not switch language | Pass | Text injection with scripted Kannada and Hindi transcripts. |
| 8 | Network disabled, full demo completes | Pass, partial | Python sockets and DNS blocked, text injection, stand-in voice. **Not** run with Wi-Fi physically off. |

## What works

- Text-to-speech: Sherpa-ONNX VITS (MMS) loads and runs offline for Kannada and
  Hindi.
- Recognition: SayIt's Kannada, Hindi and English models are used unchanged.
- Browser: push-to-talk was driven with a synthetic microphone stream ("ನಾನೂರು
  ರೂಪಾಯಿ" came back as ₹400 for confirmation). Operator and citizen screens
  render and update.

## Not verified

- A real person speaking into a real microphone, in any language.
- Audible quality of the Kannada and Hindi voice: nobody has listened to it.
- Loudness and noise thresholds against a real room.
- ASR confidence: SayIt's backend returns tokens but no scores.
- Esc during recording and the 8-second silence timer in a real browser (the
  server side of both is tested).
- Second-monitor setup, macOS and Linux.
- Native-speaker review of all Kannada and Hindi text and number tables.

## Synthetic-speech check

23 clips made by the local voice and recognised by the local models, one attempt
each, gave about **half** correct (48% and 52% on two runs). Numbers such as
birth year and daily earnings did well; names and one-word yes/no did poorly.
The voice is not a stand-in for real speakers, so treat this only as a warning
to record the 20+ real clips early.

## Stubbed or simulated, by design

Submission, sharing to a phone, and the rules file (income limit and response
days are "not configured").

## Risks

1. Recognition of short answers (above).
2. The voice model licence is CC-BY-NC 4.0: fine for a demo, not for a
   commercial rollout. Generated fallback clips are therefore not committed, so a
   fresh clone has no audio until the models or recordings are added.
3. The 0.4 s minimum speech length may reject a quick "ಹೌದು".
4. New dependencies: `fastapi`, `uvicorn`, `websockets`,
   `indic-transliteration` (optional extra `seva`, also in the dev group).
