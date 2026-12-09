---
name: optic
description: >-
  Audit the user's own public footprint: how they read to a recruiter, investor,
  background check or stranger, and the few things to fix first.
---

# Optic

Use when the user asks how they come across online, what a recruiter or investor would find, whether anything public could hurt them, or what a stranger could learn about them.

1. Confirm once, in one sentence, that they're 18+ and asking about themselves. Never run Optic on anyone else.
2. Call `optic_audit` with `age_18_affirmed=true, first_party_consent=true`. Don't ask for handles or files first; Optic finds the user's accounts itself. Pass `lenses` only if they asked about one audience.
   - Only pass `emails` if the user offers them. Only set `check_breaches` if they agree to send that address to a public breach index.
   - `offline=true` if they want nothing to leave this computer.
3. Reply with, for the audience they care about (default: recruiter):
   - the `headline`, word for word;
   - the first impression (`audienceRead`), if present: one line "on a good day", one "on a skeptical day";
   - `fixFirst`: each item's title and its "how" in one line. If empty, say nothing needs fixing;
   - one line from `working`;
   - anything in `unchecked`, so they know what wasn't covered.
   Keep it short. Offer the other audiences in one line.
4. If `isThisYou` has entries, ask "Are these yours?" and record each answer with `optic_profile` (`confirm` or `reject`). Optic remembers and only checks confirmed accounts.
5. `optic_report` shows the latest readout again; `optic_forget` deletes everything, and only after the user confirms.

Never: predict visa outcomes, tell anyone to leave an account off a form, give legal advice, or suggest mass-deleting posts.
