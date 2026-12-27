---
name: discord-blood
description: Build, debug and test Discord bots written in Blood with discord.blood. Use for Blood workspace setup, gateway events and reconnects, slash commands, buttons, REST calls, message edits, permissions, caching and offline dispatch replay.
compatibility: discord.blood 0.2.0 with Blood 0.0.24
---

# Develop a Discord bot in Blood

Check `blood --version`, the bot's `workspace.blood`, its `package.blood` and the installed `discord/package.blood` first. Prefer the installed API if the versions differ. Blood is pre-alpha and its TLS and crypto packages are unaudited. Use a private test server for live work.

## Set up a bot

1. Preserve the bot's existing workspace. For a new bot, place `discord/` and the bot package beside each other. Register both in `workspace.blood`. Merge these root grants into the existing grants:

```blood
Grant { via: ["http", "schedule"], caps: [.Clock] }
Grant { via: ["http", "tls"], caps: [.Fs] }
Grant { via: ["http", "tls.io"], caps: [.Fs, .Net] }
```

2. Add this entry to the bot's `deps` and include its capabilities in the bot's `caps`. Add `.Env` and `.Stdio` if reading the token and writing diagnostics.

```blood
Dep { name: "discord", caps: [.Clock, .Fs, .Net, .Process, .Random, .Scheduler] }
```

3. For a new workspace run `blood pkg lock`, then `blood pkg fetch`. Reuse the checked-in lockfile for an existing checkout. Consult the [installation guide](https://github.com/RimunAce/discord.blood/blob/main/docs/reference.md#installation) and [runnable echo bot](https://github.com/RimunAce/discord.blood/tree/main/examples/echo_bot) for the full manifests and entry point.
4. Read `DISCORD_TOKEN` from the environment. Stop on missing input. Keep tokens, interaction URLs and raw private events out of logs and fixtures. Never ask for credentials in chat.

## Choose the event and response

- For guild prefix commands, enable `GUILD_MESSAGES` and `MESSAGE_CONTENT` in `discord.intents` and enable Message Content Intent in the Developer Portal. Include `DIRECT_MESSAGES` for DMs. Ignore bot authors, validate the prefix before slicing, and skip blank arguments. Suppress mentions in user-supplied text with `.allowed_mentions(discord.builder.AllowedMentions.none())`.
- For slash commands, check registration separately from handling `.Event(.InteractionCreate(interaction))`. Inspect the installed `discord.model.Interaction` and match the interaction kind before reading optional data. Validate permissions and component ownership before side effects. Slash commands alone don't require message content.
- Acknowledge each interaction once within three seconds. Send `discord.builder.message_callback(msg, true)` for a private reply or `discord.builder.defer_callback(true)` before slow work. Pass the JSON to `rest.interaction_callback(interaction.id, interaction.token, payload)?`. After deferring, use `edit_original_interaction_response` with the application ID, token and message JSON. For an HTTP endpoint, verify the exact signed body before parsing, enforce timestamp freshness, and answer PING with `discord.builder.pong()`.
- To retire a button after a click without replacing the text, use this callback body:

```blood
let edit = discord.builder.MessageBuilder.new().clear_components()
assert discord.builder.update_message_callback(edit) == r#"{"type":7,"data":{"components":[]}}"#
```

For edits, omitted fields remain unchanged. Use `.clear_content()` or `.clear_embeds()` for explicit removal. Keep visible message content. Use `MessageBuilder.send` or `send_followup` for files; callback JSON alone does not upload bytes.

## Keep gateway ownership valid

Create `discord.Client.new(token, intents)` and reuse `client.rest()` and `client.gateway_config()`. Connect inside `provide { discord.Host }`. Each `next` consumes the gateway. Restore it before matching `poll`:

```blood
let (current, poll) = gateway.next(0u64)?
gateway = current
```

Catch fallible handler calls while the gateway is live. A bare `?` on a REST call can return without consuming the gateway. Keep slow work off the heartbeat loop. On `.Reconnect` or resumable `.InvalidSession`, save `gateway.session()`, call `gateway.abort()`, then use `discord.gateway.connect_with_session(config, session)?`. Normal close invalidates the session. For a non-resumable session, close and reconnect fresh with backoff. Consume the gateway before returning. Stop on authentication failure (4004).

Check parameter order in `discord/routes_generated.blood` or the [REST index](https://discord-blood.respire.my/api.html). Validate IDs before passing them into raw path slots. Keep snowflakes as strings. The client retries 429s; avoid blind retries of message creation.

## Verify offline

Put fixtures in a sibling `*_tests.blood` file. Inside a test, decode an op 0 frame and apply it to the cache in one call:

```blood
let cache = discord.cache.Cache.new()
let frame = r#"{"op":0,"s":9,"t":"MESSAGE_CREATE","d":{"id":"7","channel_id":"2","content":"!ping"}}"#
for _ in 0..2 {
    let step = discord.gateway.replay_dispatch(mut cache, frame)?
    assert step.sequence == .Some(9)
    assert step.event is .MessageCreate(m) && m.content == "!ping"
    assert cache.message_count() == 1
}
```

Replay deliberately delivers duplicates. Exercise the actual handler and count replies separately from cache entries. Cover bot authors, malformed or unknown events, and failed sends. Use `http.Client.Stub` for REST tests. Run `blood check`, `blood test <bot-package>` and `blood build <bot-package>.main` sequentially. Report which checks passed and which live behavior remains untested.
