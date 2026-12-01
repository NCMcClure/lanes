# Lanes: notes for agents working in this repo

- `plugin/lanes/<id>/` and `plugin/blocks/` are the sources. Everything under
  `plugin/skills/*/references/{catalog.md,blocks.md,lanes/}` is generated: edit the sources, then
  run `python3 tools/lanes.py build`. Never run `build` from a parallel agent: it rewrites every
  skill's references at once, so two agents building together clobber each other.
- Before finishing any change: `python3 tools/lanes.py lint && python3 tools/lanes.py check &&
  python3 -m unittest discover -s tests`.
- Changing a pack's instructions or a block it uses changes its marker hash. Bump the pack's
  `version` when the change is one existing users should be offered. The marker and `Yours:`
  contract (the hash covers only the fixed part above `Yours:`) is in the docstring of
  `tools/lanes.py`.
- Pack text must pass the instructions card's rules (module docstring of `tools/lanes.py`):
  plain printable ASCII, reactions written as words, under 2,000 characters. `lint` enforces
  them on every pack, with placeholders filled and unfilled.
- Nothing personal ships in `plugin/`: no names, IDs, hostnames or paths from the install this was
  generalized from. `python3 tools/privacy_scan.py` checks the whole repository and `lint` runs
  the same check on the plugin; add a new private word with `privacy_scan.py add <word>`, never
  in the clear.
- No top-level `bin/` in the plugin (Chat and Cowork refuse a plugin that has one). Hooks run on
  Duet's cloud computer and are not told which channel they are in, so keep them generic;
  `docs/duet-capabilities.md` has what a hook receives.
- Hub: `cd hub && uv run pytest` runs on SQLite. Run it on Postgres too when you touch SQL:
  `uv sync --extra postgres`, start a throwaway Postgres 17, and set `LANES_TEST_DATABASE_URL`
  (the exact commands are in `hub/tests/conftest.py`; `-k postgres` runs only that half). CI runs
  both. Source SQL is one portable dialect (rules in `hub/lanes_hub/sdk.py`). Every query on a
  source's own table filters on `user`: on a shared hub that filter is the only thing between two
  people's data.
- App: `cd app && npm run build && npm run design:check` (0 findings). The design system is
  pinned in `app/.agents/design.json`. No shadcn/studio variants in this public repo: their
  licence forbids it.
- A new source goes in `hub/lanes_hub/connectors/` with an `about=` sentence, gets a
  capability in `plugin/connectors.toml`, and a lane pack that needs it. A companion source also
  gets a card in `CATALOGUE` in `companion/lanes_companion/api.py`.
- `hub/lanes_hub/connectors/countdown.py` and its test are the worked example in
  `docs/connector-guide.md`: change them together.
- How the pieces fit and why is in `docs/design.md`; the guides for users, hosts and source
  authors sit next to it.
