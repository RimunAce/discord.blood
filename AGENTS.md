# discordblood project notes

Blood package (`discord`) implementing Discord API v10 bindings and bot runtime for Blood 0.0.24.

## Commands

Use the Blood 0.0.24 toolchain from the workspace root, one Blood command at a time:

```powershell
blood check discord
blood test discord
blood lint discord
python tools/gen_routes.py --check
python tools/check_docs.py
```

Lint has many `swappable_str_params` advice items on generated routes; warnings should stay at zero for non-test production files.

## Architecture

- `discord/discord.blood` — `discord.Client`, `ClientConfig`, `discord.Host` bundle.
- `discord/rest.blood` — REST transport, auth modes, 429 retry, error mapping, multipart builder.
- `discord/routes_generated.blood` — 250 generated `RestClient` methods from `specs/discord-openapi.json` (157 paths). Do not hand-edit; edit `tools/gen_routes.py` and regenerate.
- `discord/events.blood` — `GatewayEvent`, `parse_dispatch`, `event_name`; unknown events stay as `Unknown`, decode mismatches as `DecodeFailed`.
- `discord/gateway.blood` — WebSocket lifecycle, identify/resume/heartbeat. `Gateway.next(move g, timeout_ms = 0) -> (Gateway, GatewayPoll)` consumes the linear gateway and returns it with the poll result, so `let (gw2, poll) = gw.next(0)?; gw = gw2` keeps plain `?` safe. `next_borrowed` is private.
- To resume a gateway session, save `gateway.session()` and call `gateway.abort()` before reconnecting. `gateway.close()` sends code 1000, which invalidates the session.
- `discord/models.blood`, `discord/models_events.blood` — `discord.model.*` structs. `kind` fields map to JSON `"type"` via `@std.Json(rename: "type")`.
- `discord/builders.blood`, `discord/interactions.blood` — ergonomic payload builders and interaction callbacks.
- `discord/permissions.blood`, `discord/intents.blood`, `discord/util.blood`, `discord/webhook.blood` — bitfields, helpers, Ed25519 verification.
- `discord/cache.blood` — optional bounded event-driven cache.
- Tests live beside sources as `*_tests.blood` and must stay offline (no live Discord calls). Live probes are run temporarily and deleted.
- `README.md` is the short showcase README; `docs/reference.md` holds detailed usage, limitations and layout notes. `docs/assets/discord-blood-logo.png` is the README logo (Gemini Nano Banana 3).

## Blood 0.0.24 conventions and traps

- Write `let`, never `let mut`; use `if x is .Some(v)`, never `if let`.
- Methods use named receivers, not `self`; attribute syntax is `@std.Json(...)`, never `#[...]`.
- Strings are immutable and have no `+`; use interpolation or owned `str`/`std.bytes.Bytes` builders.
- `str` iteration must index bytes (`0..s.len()`, `s.byte(i)`). `std.text.push_byte` requires byte < 128; for arbitrary UTF-8 use `std.bytes.Bytes` + `to_str()` (rename/markdown helpers) or `std.text.push_char`.
- Constructors that store borrowed params need `.clone()`; builder methods can take owned `move` params.
- Linear values (like `discord.gateway.Gateway`, which owns `http.WsConn`) must be consumed with `.close(...)`/`.abort()` on every return path, including error paths.
- `try { f()? } catch { ... }` is the only `try` form; `?` on `Option` does not exist (use `??`, `is`, or `match`).
- Package grants live only in root `workspace.blood`; `discord/package.blood` must not contain `grants` while it is a workspace member.

## Route generator

`tools/gen_routes.py` reads `specs/discord-openapi.json` (MIT, commit in `specs/README.md`) and writes `discord/routes_generated.blood`. Security routing: auth-only -> `request`, empty + auth alternatives -> `request_auto`, public-only -> `request_public`. Query arrays use repeated keys. Path params are interpolated raw (safe for Discord snowflakes/hashes; do not pass hostile values).

## Updating spec or Blood

Re-check the `@std.Json` `omit_empty` behavior and `http.Client`/`WsConn` APIs when upgrading Blood; v0.0.24 is the tested compiler. Re-run all tests and the temporary live probes (public `GET /gateway`, gateway bogus-token close 4004) when changing transport or gateway code.
Run `blood pkg update` with the new toolchain, then `blood pkg fetch`. Blood 0.0.24 `rewrite` requires Linux or macOS. Windows builds can check the workspace directly.

Update `.agents/skills/discord-blood/SKILL.md` alongside bot-facing API, setup, example or lifecycle changes. Keep it usable when copied alone. Before each release align the package version, VERSION, user agent, skill, README, reference, site and CI compiler pin. Run `python tools/check_docs.py` and review the skill's instructions against the current sources.
