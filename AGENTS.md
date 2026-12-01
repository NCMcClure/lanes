# Lanes: notes for agents working in this repo

- `plugin/lanes/<id>/` and `plugin/blocks/` are the sources. Everything under
  `plugin/skills/*/references/{catalog.md,blocks.md,lanes/}` is generated: edit the sources, then
  run `python3 tools/lanes.py build`.
- Before finishing any change: `python3 tools/lanes.py lint && python3 tools/lanes.py check &&
  python3 -m unittest discover -s tests`.
- Changing a pack's instructions or a block it uses changes its marker hash. Bump the pack's
  `version` when the change is one existing users should be offered.
- Nothing personal ships in `plugin/`: no names, IDs, hostnames or paths from the install this was
  generalized from. `python3 tools/privacy_scan.py` checks the whole repository and `lint` runs
  the same check on the plugin; add a new private word with `privacy_scan.py add <word>`, never
  in the clear.
- No top-level `bin/` in the plugin (Chat and Cowork refuse a plugin that has one). Hooks run on
  Duet's cloud computer and are not told which channel they are in, so keep them generic;
  `docs/duet-capabilities.md` has what a hook receives.
- Hub: `cd hub && uv run pytest`. Every query on a source's own table filters on `user`: on a shared
  hub that filter is the only thing between two people's data.
- A new source goes in `hub/lanes_hub/connectors/`, gets a
  capability in `plugin/connectors.toml`, and a lane pack that needs it.
- `hub/lanes_hub/connectors/countdown.py` and its test are the worked example in
  `docs/connector-guide.md`: change them together.
- How the pieces fit and why is in `docs/design.md`; the guides for users, hosts and source
  authors sit next to it.
