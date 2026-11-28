# SayIt Seva screen design

Direction from a DesignForge run on a Seva brief (2026-11-28): concept
"Triage Console", surface mode `operate`. DesignForge generates websites, so its
generated page is not used here. Its concept, colours and type stack, plus its
operate-mode and craft guidance, were applied by hand to `web/`.

## Operator screen

- Side rail: the order of the work (questions, documents, checks, read back,
  submit, receipt) and session tools.
- Status strip: what is happening now and what the operator should do. Amber
  when help is needed, red when documents do not match.
- Checks move to the top while a decision is open; the submission moves to the
  top once there is a reference.
- Values are typed in their own row (Enter saves, Esc closes).

## Citizen screen

One drawn icon, one question, one value, the microphone level, and a full-screen
yes or no mark. Nothing to click. No new Kannada or Hindi wording was added.

## Rules

- System fonts, inline SVG, no external assets: it must work offline.
- Light theme for a bright office. Motion only for state changes, none under
  `prefers-reduced-motion`.
- Colour tokens are at the top of `web/style.css`. The warning, success and
  control-border colours are darker than the engine's, for contrast.

## Departures from the engine's concept

- No j/k row navigation or detail drawer: the keyboard belongs to push-to-talk
  and the form is short.
