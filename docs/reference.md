# discord.blood reference

This reference covers the `discord` Blood package, including its API and current limits. For an overview, see the project [README](../README.md).

> The package is pre-alpha. Blood's TLS and cryptography packages are unaudited, and the bindings target Discord's preview OpenAPI spec. Do not treat the package as production-ready.

## Package contents

| Area | What it provides |
|---|---|
| REST transport | Bot/bearer/public auth, JSON and multipart uploads, audit-log reasons, Discord error mapping, reactive 429 retries with `retry_after` |
| REST endpoints | **250 generated `RestClient` methods** across all **157 paths** in `specs/discord-openapi.json` |
| Gateway | TLS WebSocket, HELLO/IDENTIFY/RESUME, heartbeats, ACK tracking, zombie detection, reconnect/invalid-session signals, shard and presence config, 64 MiB message limit |
| Events | 76 typed dispatch variants plus `Unknown` and `DecodeFailed` fallbacks |
| Models | 104 `discord.model.*` structs |
| Builders | Embeds, messages, classic components, modals, application command options, interaction callback payloads |
| Interactions | Callback/deferred/update/autocomplete/modal helpers, followup messages, `discord.webhook.verify_signature` |
| Utilities | 128-bit permissions, intent masks, snowflakes, mentions, markdown escaping, CDN URLs |
| Cache | Optional bounded event-driven cache for users, guilds, channels, members and messages |

## Installation

The package requires **Blood 0.0.24**. Inside this workspace:

```bash
blood pkg fetch
blood check discord
blood test discord
```

When upgrading from Blood 0.0.23, use this checkout's updated `package.lock`. If your bot has its own lockfile, run `blood pkg update` with the new compiler, review the dependency changes, then run `blood pkg fetch`.

To use a local copy in another project, place the `discord/` package directory beside your bot package and add both as workspace members. For example, with directories named `discord/` and `my_bot/`, use this root `workspace.blood`:

```blood
Workspace {
    members: ["discord", "my_bot"]
    grants: [
        Grant { via: ["http", "schedule"], caps: [.Clock] }
        Grant { via: ["http", "tls"], caps: [.Fs] }
        Grant { via: ["http", "tls.io"], caps: [.Fs, .Net] }
    ]
}
```

In `my_bot/package.blood`, declare the dependency and its capabilities:

```blood
Package {
    name: "my_bot"
    entry: "my_bot.main"
    caps: [.Clock, .Env, .Fs, .Net, .Process, .Random, .Scheduler, .Stdio]
    deps: [
        Dep {
            name: "discord"
            caps: [.Clock, .Fs, .Net, .Process, .Random, .Scheduler]
        }
    ]
}
```

From the workspace root, run `blood pkg lock` to resolve the external `http` dependencies, then `blood check my_bot` or `blood build my_bot.main -o my_bot.exe`. The example above relies on `discord` being a workspace member. A fetched dependency requires its own source and grant paths rather than the workspace-member grants shown here.

Provide `discord.Host` around network calls. It bundles `std.sys.Host`, `std.tasks.PoolTasks`, `http.DnsLookup` and `http.Client.Live`.

## REST

### Generated routes

Each operation in the pinned OpenAPI snapshot has a method on `discord.rest.RestClient`. Method names come from the spec's `operationId`; methods accept typed path and query parameters and an optional trailing `audit_log_reason`.

```blood
let rest: discord.rest.RestClient = discord.Client.new(token, intents).rest()

// GET /channels/{channel_id}/messages?before=...&limit=50
// Query argument order follows the generated signature: around, before, after, limit.
let resp: discord.rest.RestResponse = rest.list_messages(channel_id, .None, .Some(last_id.clone()), .None, .Some(50i64))?
let messages: Vec<discord.model.Message> = resp.json<Vec<discord.model.Message>>()?

// POST /channels/{channel_id}/messages
let payload: str = discord.builder.MessageBuilder.new().content("hello").build()
let sent: discord.model.Message = rest.create_message(channel_id, payload)?.json<discord.model.Message>()?

// PUT /applications/{application_id}/commands
let _ = rest.bulk_set_application_commands(application_id, "[${command.build()}]")?
```

- Generated methods return `discord.rest.RestResponse` and can fail with `discord.rest.DiscordError`.
- Optional query parameters use types such as `Option<str>`, `Option<i64>`, `Option<bool>` and `Vec<str>`. They default to unset. Arrays serialize as repeated keys.
- Operations that accept either bot/OAuth authentication or a token in the path use `request_auto`. Token-only webhooks work with `RestClient.public()` or `RestClient.new(token)`.
- The generated methods for `upload_application_attachment`, `create_guild_sticker` and `update_invite_target_users` accept a `payload_json` string. To upload files, call `RestClient.request_multipart` or `request_multipart_public` with the path and a `Vec<FileUpload>`.
- Run `python tools/gen_routes.py` to regenerate routes, or add `--check` to check whether they are current.

### Transport basics

```blood
let bot: discord.rest.RestClient = discord.rest.RestClient.new(token)          // Authorization: Bot <token>
let oauth: discord.rest.RestClient = discord.rest.RestClient.bearer(token)     // Authorization: Bearer <token>
let anon: discord.rest.RestClient = discord.rest.RestClient.public()           // no Authorization header

let gateway_info = anon.get_gateway()?.json<discord.model.GatewayBot>()?
```

- `RestClient.request(method, path, body?, audit_log_reason?)` is authenticated; `request_public` never sends auth; `request_auto` sends the configured auth unless the client is `.Public`.
- Non-2xx responses fail `DiscordError.Api { status, error: ApiError { code, message, errors }, retry_after_ms, global }`; transport failures fail `DiscordError.Transport { detail }`.
- On a 429, the client waits for Discord's `retry_after`, falling back to `Retry-After` or `X-RateLimit-Reset-After`, and retries up to `max_retries` times (default 3). It then returns `DiscordError.Api`. Responses expose `bucket`, `limit`, `remaining` and `reset_after_ms`. There is no shared bucket queue.
- `FileUpload.new("cat.png", bytes)` guesses the MIME type. Use `.with_type(...)` and `.with_description(...)` to set details. The multipart request methods send `payload_json` and numbered files in order. `discord.rest.build_multipart(payload, files, boundary)` builds the body without making a request.
- `RestResponse.json<T>()` decodes `std.Json` types; `.value()` parses `std.json.Value`; both fail `DiscordError.Decode`.

## Gateway

```blood
let config: discord.gateway.GatewayConfig = discord.gateway.GatewayConfig.new(token, intents)
    .with_shard(0u64, 2u64)
    .with_presence(discord.gateway.UpdatePresence {
        status: "idle",
        activities: [discord.gateway.PresenceActivity { name: "with blood", kind: 0 }],
    })
let gw: discord.gateway.Gateway = discord.gateway.connect(config)?
```

- `Gateway.next(move g, timeout_ms = 0)` returns `(Gateway, GatewayPoll)`. Reassign the gateway with `let (gw2, poll) = gw.next(0)?; gw = gw2` before inspecting `poll`. On error, `next` closes the socket before failing, so using `?` is safe. A timeout of zero waits for an event or lifecycle signal; a nonzero timeout returns `.Timeout` when it expires.
- `GatewayPoll` variants: `.Event(GatewayEvent)`, `.Reconnect`, `.InvalidSession { resumable }`, `.Closed { code, reason }`, `.Timeout`.
- `next` handles heartbeats and ACKs. If an ACK is missing when the next heartbeat is due, it returns `.Reconnect`. Save `gateway.session()`, call `gateway.abort()` to disconnect without invalidating the session, then call `connect_with_session(config, session)`. Do the same after `.InvalidSession { resumable: true }`. If `resumable` is false, close the gateway and call `connect(config)` for a fresh IDENTIFY. `Gateway.close()` sends close code 1000, which invalidates the session.
- `connect` sends IDENTIFY after HELLO; `connect_with_session` sends RESUME when the session has an id and sequence, using `resume_gateway_url` when present.
- Other methods: `Gateway.set_presence`, `Gateway.request_guild_members` (op 8), `Gateway.session`, `Gateway.latency_ms`, `Gateway.awaiting_ack`, `Gateway.heartbeat_interval_ms`, `Gateway.close`, `Gateway.abort`.
- Outbound payload builders (`identify_json`, `resume_json`, `heartbeat_json`, `presence_json`) and the `parse_payload` and `parse_dispatch` functions have unit tests. `parse_dispatch` returns `GatewayEvent.Unknown { name, data }` for unrecognized events and `GatewayEvent.DecodeFailed { name, detail, data }` when a known model rejects a payload.
- Configurable via `GatewayConfig`: `intents`, `shard`, `presence`, `gateway_url`, `connect_timeout_ms`, `identify_timeout_ms`, `large_threshold`. The transport accepts messages up to 64 MiB and frames up to 16 MiB.

### Offline gateway replay

Pass one JSON dispatch envelope at a time. Keep the same cache across calls to check how a sequence of events changes state.

```blood
test "a message arrives" {
    let cache = discord.cache.Cache.new()
    let frame = r#"{"op":0,"s":9,"t":"MESSAGE_CREATE","d":{"id":"7","channel_id":"2","content":"!ping"}}"#
    let step = discord.gateway.replay_dispatch(mut cache, frame)?
    assert step.sequence == .Some(9)
    assert step.event is .MessageCreate(m) && m.content == "!ping"
    assert cache.message("7") is .Some(_)
}
```

`replay_dispatch` applies each event before returning `ReplayStep`. It preserves input order, repeated events and missing sequence numbers (`.None`). The [demo](../examples/replay/main.blood) tracks message IDs itself to prevent duplicate replies.

Malformed envelopes and control frames fail with `GatewayError` before the cache changes. Unknown event names and mismatched event bodies return `.Unknown` and `.DecodeFailed` just as they do online. Replay skips sockets, session management and timing. Use synthetic fixtures or strip private content and session credentials before saving real frames.

### Events

`GatewayEvent` has typed variants for READY/RESUMED, channels and threads, guilds/roles/members/emojis/stickers, messages and reactions, interactions, invites, webhooks, audit-log entries, scheduled events, soundboard sounds, stage instances, entitlements, subscriptions, presence and voice state updates. `discord.gateway.event_name(event)` returns the Discord wire name.

## Builders and interactions

```blood
let embed: discord.builder.EmbedBuilder = discord.builder.EmbedBuilder.new()
    .title("Deployed")
    .description("Blood bot is online")
    .color(0xD92121u64)
    .field("Build", "0.2.0", true)
    .footer("discordblood")

let message: discord.builder.MessageBuilder = discord.builder.MessageBuilder.new()
    .content("Hello from Blood")
    .embed_builder(embed)
    .allowed_mentions(discord.builder.AllowedMentions.none())

let msg: discord.model.Message = message.send(rest, channel_id)?

// Components are free functions returning discord.model.Component.
let row: discord.model.Component = discord.builder.action_row([
    discord.builder.button("confirm:42", "Confirm", discord.builder.BUTTON_SUCCESS),
    discord.builder.link_button("Docs", "https://example.invalid/docs"),
])
let with_buttons: str = discord.builder.MessageBuilder.new().content("Proceed?").component(row).build()

// Application commands.
let echo_option: discord.model.CommandOption = discord.builder.string_option("text", "What to echo")
    .required()
    .max_length(200u64)
    .name_localization("fr", "texte")
    .build()
let command: discord.builder.CommandBuilder = discord.builder.CommandBuilder.new("ping", "Check latency")
    .option(echo_option)
let _ = rest.bulk_set_application_commands(application_id, "[${command.build()}]")?
```

### MessageBuilder

- Methods include `.content`, `.embed`, `.embed_builder`, `.embeds`, `.component`, `.components`, `.tts`, `.flags`, `.ephemeral` (64), `.suppress_embeds` (4), `.silent` (4096), `.allowed_mentions`, `.reply(message_id, fail_if_not_exists = false)`, `.poll(poll)`, `.poll_duration_hours(hours)`, `.file(FileUpload)`, `.files(Vec<FileUpload>)` and `.uploads()`.
- `.build()` omits unset JSON fields and adds `attachments` placeholders for queued uploads, with IDs `0..n-1`.
- Edits leave omitted fields unchanged. Use `.clear_content()` to send an empty string, or `.clear_embeds()` and `.clear_components()` to send empty arrays. `.content("")` still omits the field. For example, `discord.builder.update_message_callback(discord.builder.MessageBuilder.new().clear_components())` removes the buttons after a click while preserving the text. Keep some visible content on the message.
- `Poll` follows the response shape. `.poll(poll)` converts it to a create-request shape, with a duration of 24 hours unless `.poll_duration_hours(hours)` is set. It omits response-only fields (`expiry`, `results`, `answer_id`).
- `.send(rest, channel_id) -> discord.model.Message` uses multipart when files are queued. `.send_followup(rest, application_id, interaction_token) -> discord.model.Message` posts a followup with `wait=true`.
- `.send` and `.send_followup` need `http.Client`, `std.tasks.Tasks` and `std.sys.Random` (all in `discord.Host`).

### AllowedMentions

`AllowedMentions.default()` emits `{}`, leaving the context default in place. `.all()` enables user, role and everyone mentions; `.none()` emits `{"parse":[]}`. You can also use `.everyone()`, `.users(ids)` or `.roles(ids)`. Modifiers include `.with_users`, `.with_roles`, `.with_everyone`, `.replied_user(bool)` and `.parse(types)`; `.to_json()` serializes the result. Setting a user or role list removes that type from `parse` to respect Discord's mutual-exclusion rule.

### Components and modals

- Free functions: `action_row`, `button(custom_id, label, style = BUTTON_PRIMARY)`, `link_button(label, url)`, `premium_button(sku_id, label = "")`, `string_select`, `user_select`, `role_select`, `mentionable_select`, `channel_select`, `text_input(custom_id, label, style = TEXT_INPUT_SHORT, required = true, placeholder = "", value = "", min_length = 0, max_length = 0)`, `select_option`.
- Sparse JSON emitters: `component_to_json`, `components_to_json`.
- Constants: `COMPONENT_*` (1–8), `BUTTON_PRIMARY/SECONDARY/SUCCESS/DANGER/LINK/PREMIUM` (1–6), `TEXT_INPUT_SHORT/PARAGRAPH` (1–2), `MESSAGE_FLAG_SUPPRESS_EMBEDS/EPHEMERAL/SUPPRESS_NOTIFICATIONS` (4/64/4096).
- Create a modal with `ModalBuilder.new(custom_id, title)`, then use `.text_input(...)`, `.component(...)` or `.components(...)` before calling `.build()`. Each text input is wrapped in an Action Row. `build()` does not validate Discord's limits.
- `discord.model.Component` carries Components v2 passthrough fields (`content`, `accessory`, `items`, `media`, `file`, `divider`, `spacing`, `spoiler`, `flags`, `allowed_mentions`) that the sparse emitter writes when set. There are no dedicated v2 helper constructors and `ModalBuilder` does not construct Label (type 18) wrappers.

### Commands

Create a command with `CommandBuilder.new(name, description)`. Its methods include `.kind`, `.option`, `.options`, `.default_member_permissions`, `.dm_permission`, `.nsfw`, `.contexts`, `.integration_types`, `.name_localization` and `.description_localization`. Call `.build()` to get a `str`.

Option constructors: `subcommand_option`, `subcommand_group_option`, `string_option`, `integer_option`, `boolean_option`, `user_option`, `channel_option`, `role_option`, `mentionable_option`, `number_option`, `attachment_option`. Fluent methods: `.description`, `.required(flag = true)`, `.autocomplete(flag = true)`, `.choice`, `.int_choice`, `.number_choice`, `.choices`, `.min_value`/`.max_value` (aliases `.min`/`.max`), `.min_length`/`.max_length`, `.channel_types`, `.option`/`.options`, `.name_localization`, `.description_localization`, `.build() -> discord.model.CommandOption`. `command_choice`, `command_int_choice`, `command_number_choice`, `command_option_to_json` build/emit choices and options.

### Interaction callbacks

- Free functions returning exact JSON strings: `pong()` (1), `message_callback(msg, ephemeral = false)` (4), `defer_callback(ephemeral = false)` (5), `defer_update_callback()` (6), `update_message_callback(msg)` (7), `autocomplete_callback(choices)` (8), `modal_callback(modal)` (9).
- `RestClient` methods in `discord/interactions.blood` use interaction-token auth and send no `Authorization` header: `interaction_callback(id, token, payload_json, with_response = false)`, `original_interaction_response(app_id, token)`, `edit_original_interaction_response(app_id, token, payload_json)`, `delete_original_interaction_response(app_id, token)`, `followup_message(app_id, token, msg)`, `edit_interaction_response(app_id, token, message_id, msg)`, `delete_interaction_response(app_id, token, message_id)`.
- `edit_original_interaction_response` is JSON-only. `edit_interaction_response` supports files through `MessageBuilder`, but the emitted `attachments` array only lists that builder's own uploads; retaining existing attachments requires a hand-built payload.

### HTTP interaction signatures

```blood
let ok: bool = discord.webhook.verify_signature(
    public_key_hex,      // application verify_key
    signature_hex,       // X-Signature-Ed25519 header
    timestamp,           // X-Signature-Timestamp header
    raw_body,            // exact raw request body text
)
if !ok { /* return 401 */ }
// Discord's endpoint validation sends type 1 ("PING"); answer with discord.builder.pong().
```

`verify_signature` returns `false` for malformed hex, wrong lengths, invalid keys or signature mismatches. It does not check timestamp freshness or prevent replay attacks.

## Permissions, intents and helpers

```blood
let base: discord.permissions.PermissionSet = discord.permissions.compute_guild_permissions(
    guild.owner_id ?? "", user.id, everyone_permissions, guild.roles, member.roles,
)
let effective: discord.permissions.PermissionSet = discord.permissions.compute_channel_permissions(
    base, guild.id, user.id, member.roles, channel.permission_overwrites,
)
if effective.has(discord.permissions.PERM_MANAGE_MESSAGES) { /* allowed */ }

let mask: u64 = discord.intents.GUILDS | discord.intents.GUILD_MESSAGES | discord.intents.DIRECT_MESSAGES
let when: str = discord.format.timestamp_markdown(discord.snowflake.unix_timestamp_secs(message.id) ?? 0u64, "R")
let avatar: str = discord.cdn.avatar_url(user.id, user.avatar ?? "", 256u64)
```

- `PermissionSet` is a 128-bit set (`lo`, `hi`) parsed/formatted as Discord decimal bitfield strings: `from_str`, `to_decimal`, `has`, `lacks`, `with`, `without`, `union`, `intersect`, `difference`, `is_administrator`, plus `PERM_*` constants for 52 documented bits (bits 0–46 and 48–52).
- `compute_guild_permissions` gives the guild owner all documented permissions. For other members, it combines `@everyone` with assigned roles; ADMINISTRATOR grants all documented permissions.
- `compute_channel_permissions` bypasses overwrites for administrators. Otherwise, it applies the `@everyone` overwrite, member-role overwrites and the member overwrite, in that order. Each tier applies deny before allow. Pass `member_role_ids` so only the member's role overwrites apply.
- Intents are bit masks in `discord.intents` (`DEFAULT`, `PRIVILEGED`, `ALL`, plus `has`/`has_any`/`combine`/`without`/`is_privileged`). Documented bits: 0–16, 20, 21, 24, 25.
- `discord.snowflake`: `discord_timestamp_ms`, `unix_timestamp_ms`, `unix_timestamp_secs`, `worker_id`, `process_id`, `increment`, `is_valid`, `from_unix_ms`.
- `discord.format`: mentions, `<t:...>` timestamps, markdown/code/quote escaping (preserves non-ASCII text).
- `discord.cdn`: avatar/default avatar/user banner, guild icon/splash/discovery splash/banner, role icon, emoji, sticker, scheduled-event cover, member avatar/banner.

## Cache

```blood
let cache: discord.cache.Cache = discord.cache.Cache.new(discord.cache.CacheConfig { max_messages: 500u64 })
cache.apply(event)   // borrows the event; handlers can still inspect it
if cache.user(user_id) is .Some(user) { ... }
```

The cache tracks users, channels, guild members and guild snapshots from GUILD_CREATE and GUILD_UPDATE, along with role, emoji and sticker edits. It also keeps a bounded FIFO message cache. The cache is best-effort: MESSAGE_UPDATE replaces the cached message with the update payload, GUILD_UPDATE replaces the guild record, and presence and voice data are not cached. Accessors include `user`, `guild`, `channel`, `member`, `message`, `channels_of_guild`, `members_of_guild`, the `*_count` helpers and `clear`.

## Limitations and coverage

The package exposes every REST operation in the checked-in OpenAPI snapshot and implements the bot gateway. It does not have feature parity with discord.js or discordgo.

- Voice gateway opcodes 4 and 5, UDP and voice encryption, Opus encoding, and audio playback and receive are not implemented. Voice state and voice server updates arrive as typed events.
- Configure shard identity and count per connection. The application must launch and supervise shard tasks.
- `Gateway.next` returns lifecycle signals. The echo bot demonstrates a reconnect loop, but the package has no callback registry or collector framework.
- Builders handle command payloads; the application must dispatch commands by name or option.
- Requests retry after a 429, but concurrent tasks do not share a proactive per-bucket queue.
- The package provides interaction signature verification and callback payloads. Serving an HTTPS endpoint is left to `pkg/http` and your hosting setup.
- OAuth2 flows, RPC and embedded app SDKs, local/RPC voice, and lobby/game SDK helpers have no wrappers beyond the generated REST operations.
- The gateway has 76 typed event variants. Unrecognized dispatches fall through to `Unknown`, and some nested or experimental fields remain `std.json.Value`.
- Generated query types collapse `string | array` unions such as `sku_ids`, `tag` and `include_roles` to `Option<str>`. Use `RestClient.request` to build repeated-key union forms manually.
- Path parameters are interpolated without percent-encoding. Discord IDs and hashes are safe; do not pass hostile strings as path parameters.
- The snapshot is Discord's public preview spec from 2026-12-22, commit `860a27...`. Follow Discord's documentation when it disagrees with the spec. The spec types `answer_id` as `str`, and some names are spec-specific.
- Bot tokens are ordinary strings owned by `ClientConfig` and `RestClient`; they are not zeroized. Do not log or serialize configs. Blood's TLS and crypto packages are unaudited, and `verify_signature` does not check timestamp freshness or prevent replay attacks.
- Tests run offline. On Blood 0.0.24, a separate `discord.Host` probe returned HTTP 200 for public `GET /gateway` and gateway close 4004 after IDENTIFY with a bogus token.

## Repository layout

| Path | Purpose |
|---|---|
| `discord/` | Package sources and sibling `*_tests.blood` suites |
| `discord/routes_generated.blood` | Generated REST wrappers; do not hand-edit |
| `specs/discord-openapi.json` | Pinned Discord OpenAPI v10 snapshot (`specs/README.md` has commit and refresh steps) |
| `tools/gen_routes.py` | Deterministic route generator (`--check` supported) |
| `examples/echo_bot/` | Gateway echo bot example |
| `docs/assets/discord-blood-logo.png` | README logo, generated with Gemini Nano Banana 3 |
| `AGENTS.md` | Contributor notes and Blood 0.0.24 pitfalls |
| `.agents/skills/discord-blood/SKILL.md` | Portable bot development instructions |

## Development

```bash
blood check
blood test discord
python tools/gen_routes.py --check
blood build echo_bot.main -o echo_bot.exe
```

`blood lint discord` reports advice, including generated wrappers with adjacent string parameters. CI checks the offline suite and flags lint warnings.

## OpenAPI snapshot

`specs/discord-openapi.json` comes from `discord/discord-api-spec` under the MIT license (commit `860a27080be053cf05dc1a7f810eec5e0631ef43`, 2026-12-22). The generated route file is derived from that snapshot.
