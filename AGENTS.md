# Windows Party contributor instructions

- Every new or changed user-facing label, option, choice, hint, dialog and error
  in the configurator must be available in both French and English in the same
  change. Use `tr()` and maintain `scripts/partydeck_i18n.py`.
- Keep the language policy: French when Batocera uses a French locale; English
  for every other language. Batocera's explicit setting takes precedence over
  an inherited terminal locale.
- Translate display text only. Do not translate stored option identifiers,
  file paths, user-provided player names, room IDs or save contents.
- Verify new game options in both languages. Preserve the existing French
  regression tests and extend `tests/check_i18n.py` when adding a UI surface.
- When a mod provides LAN support, let PartyDeck provision its version and
  give that copy priority in multiplayer sessions. Keep the original game
  files and each player's settings and saves available across mod updates.
- Publish each new or updated redistributable third-party dependency in
  Thomson67/partydeck-dependencies, including bundled dependencies. Include
  credits, license notices and corresponding source where applicable. Verify
  the published asset size and SHA-256. For downloads, prefer the mirror and
  keep the upstream release as a fallback when available.
