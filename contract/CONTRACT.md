# SC motion bridge ↔ add-on contract, version 1

This is the only thing the SC Motion Haptic Bridge ("the bridge") and an add-on such as the SC MFD
agree on. Each side may change anything else without telling the other. An add-on never imports
bridge code and the bridge never imports add-on code; they meet through **files and local UDP ports
only**.

Status: **proposed**. The bridge does not implement it yet (see `docs/BRIDGE-PLAN.md`). Until it
does, the MFD runs in *compat mode* (section 6).

## 1. Telemetry posts (bridge → add-ons)
- UDP datagrams to `127.0.0.1:<tap port>`, receive only on the add-on side. Nothing is ever sent
  back to the bridge.
- Payload: the capture server's JSON posts, byte for byte as the bridge receives them. One or more
  posts per datagram, one post per line, UTF-8:
  `{"t": <float>, "ev": <int>, "name": <str>, "m": [<field id>, ...], "v": [<value>, ...]}`.
  `m` and `v` have the same length; a value is a number, a string, or a list of 3 numbers (`xyz`).
- Posts whose `name` is listed in the database's `post.synthetic_names` (today
  `sc_start_selftest`, the launcher's self-test) are not game data. Add-ons ignore them.
- Add-ons must accept and ignore: unknown events, unknown field ids, malformed lines.

## 2. Field database (bridge → add-ons)
- File: `telemetry/sc_fields.json` in the bridge repository (Linux: the repository that
  `~/sc_start.py` links to; Windows: the repository saved as `repo` in
  `%APPDATA%\sc-motion\config.json`, or `%USERPROFILE%\sc-motion\telemetry\`). Env `SC_FIELDS_DB`
  overrides the path.
- Read at every add-on start. An add-on keeps a fallback copy for bridges that predate the file.
- Top level: `schema` = `"sc-telemetry-fields"`, `contract` = 1, `db_version` (any string,
  changes with every edit), `post`, `taps`, `resets`, `events`, `fields`.
- `events[]`: `ev` (int, unique), `name` (stable identifier), `label`, `rate`, `confidence`
  (`Observed` | `Probable` | `Inferred` | `Unknown`), optional `notes`.
- `fields[]`: `key` (`"ev<N>.id<M>"`, stable), `ev`, `id`, `name`, `label`, `short` (≤ 8 chars),
  `type` (`int` | `float` | `xyz` | `string`), `unit` (SI symbol or `""`), `confidence`, `mfd`
  (`high` | `medium` | `low` | `none`), optional `range` [min, max], `enum`
  [{`value`, `name`}], `notes`.
- `resets[]`: `{"on_ev": N, "clear_ev": [..]}`: event N makes the values of those events stale
  (today: leaving a vehicle clears vehicle state).
- `taps`: `{"supported": true, "dir": "taps.d", "ports": [[61704, 61708], [61720, 61739]]}` when the bridge honours
  section 3; `{"supported": false}` or absent otherwise.

## 3. Taps: extra local output ports (add-ons → bridge)
- An add-on asks for a copy of the telemetry by writing one file
  `<bridge config>/taps.d/<addon name>.json`, where `<bridge config>` is `~/.config/sc-motion`
  (Linux) or `%APPDATA%\sc-motion` (Windows):
  `{"name": "mfd", "port": 61704, "enabled": true, "run": [...optional command...]}`.
- The bridge reads `taps.d/*.json` when it starts. For each enabled tap with a port inside
  one of the `taps.ports` ranges (61704–61708, 61720–61739; 61709/61710 are the bridge's
  probe/watch control ports) that is not a bridge port and not used by another tap, it sends a
  copy of every datagram to `127.0.0.1:<port>`, **after** its own bridge and plugin copies,
  non-blocking, errors counted and ignored. Invalid files are skipped with one log line.
- Optional `run`: a command the bridge launcher starts after its self-test and stops (Ctrl-C
  first) when it ends. `{python}` in the command is replaced by the launcher's interpreter.
- Removing the file removes the tap at the next bridge start.

## 4. Add-on package (add-on → bridge installer)
- The add-on repository has `addon.json` at its root and publishes GitHub releases whose
  `release.json` lists every file with its sha256 (same format as the bridge's release.json).
- `addon.json`: `name`, `title`, `version`, `contract` {`min`, `max`}, `platforms`, `install`,
  `plan`, `remove` (commands, `{python}` replaced), `python_modules` {`required`, `optional`},
  `taps` [{`name`, `port`}].
- The bridge installer may download the latest release, check every sha256, unpack it to its
  add-on folder, run `install`, and later `remove`. It never edits add-on files.
- Commands run with the add-on folder as working directory. They print one line per step and
  end with `RESULT <command>: <n> TODO, <m> CHANGED`; exit code 0 means the command ran (TODO
  steps are things the person still has to do, such as installing a Python package).

## 5. Versioning
- Adding events, fields, enum values, notes or keys to the database, or new optional keys
  anywhere, is **not** a contract change.
- Removing or renaming a field `key`, changing a field's `type` or `unit`, changing the post
  format, the tap file format or the port range **is**: the contract number goes up, and the
  bridge keeps serving the old contract for at least one release.
- An add-on states which contracts it supports (`addon.json` `contract`). The bridge installer
  refuses an add-on outside that range.

## 6. Compat mode (until the bridge implements sections 2–3)
The MFD ships `compat/sc_mfd_tee.py`, which runs the bridge's unchanged `lm_simhub4t.py` in its
own process and adds the MFD copy (refuses any tee file whose sha256 it does not know), and
`sc_mfd_start.py`, which runs the bridge launcher in-process with that tee. Compat mode is
retired once the bridge's database says `taps.supported = true`.
