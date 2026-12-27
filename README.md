<p align="center">
  <img src="docs/assets/discord-blood-logo.png" alt="discord.blood" width="560">
</p>

<p align="center">
  A Discord API v10 library and bot runtime for <a href="https://blood-lang.org/">Blood</a>.
</p>

<p align="center">
  <img alt="Discord API v10" src="https://img.shields.io/badge/Discord%20API-v10-5865f2.svg">
  <img alt="Blood 0.0.24" src="https://img.shields.io/badge/Blood-0.0.24-cf2222.svg">
  <a href="https://github.com/RimunAce/discord.blood/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/RimunAce/discord.blood/actions/workflows/ci.yml/badge.svg"></a>
  <img alt="Status: pre-alpha" src="https://img.shields.io/badge/status-pre--alpha-orange.svg">
</p>

---

discord.blood provides REST and gateway clients, typed events and models, payload builders, interaction helpers, permissions and an optional cache.

> This package is pre-alpha. Blood's TLS and cryptography packages are unaudited, and the API bindings follow Discord's preview OpenAPI spec. Use it for experiments, not production bots yet.

<p align="center">
  <img src="promo/discord.blood.gif" width="640" height="360" alt="The Blood echo bot receives !say hello, strips the command and replies hello in Discord.">
</p>

## Would your bot reply twice?

Replay the same `!ping` message twice, then delete it. The [example bot](examples/replay/main.blood) checks that it replies once and the message disappears from the cache. It uses the live gateway's JSON decoder and runs offline without a Discord token.

From this checkout with Blood 0.0.24:

```bash
blood pkg fetch
blood run replay.main
```

```text
pong
3 dispatches, 1 reply, 0 cached messages
```

Replace the sample frames with your own [dispatch fixtures](docs/reference.md#offline-gateway-replay) to reproduce a bug in a test.

## Features

- REST methods for all 250 operations in the pinned Discord API v10 spec, with multipart uploads and 429 retries.
- A gateway client with heartbeats, resume support and 76 typed dispatch events.
- Builders for messages, embeds, components, modals and commands, plus interaction callbacks and signature verification.
- Typed models, an optional cache, permission and intent helpers, snowflakes, mentions and CDN URLs.

## Installation

This workspace requires [Blood 0.0.24](https://github.com/anomalyco/blood/releases/tag/v0.0.24). To check the package and run its offline tests:

```bash
blood pkg fetch
blood check discord
blood test discord
```

To use a local copy from another project, add `discord` as a workspace member and dependency with these capabilities:

```blood
Dep {
    name: "discord"
    caps: [.Clock, .Fs, .Net, .Process, .Random, .Scheduler]
}
```

Provide `discord.Host` around REST and gateway calls. See the [installation reference](docs/reference.md#installation) for the workspace setup and grants.

## Quick Start

```blood
namespace echo_bot

pub fn main() needs { std.sys.Stdio, std.sys.Env } fails { std.sys.IoError, discord.gateway.GatewayError, discord.rest.DiscordError } {
    let token: str = std.sys.Env.var("DISCORD_TOKEN") ?? ""
    if token.len() == 0 {
        std.sys.Stdio.eprintln("set DISCORD_TOKEN first")
        return
    }

    let intents: u64 = discord.intents.GUILDS | discord.intents.GUILD_MESSAGES
        | discord.intents.DIRECT_MESSAGES | discord.intents.MESSAGE_CONTENT
    let client: discord.Client = discord.Client.new(token, intents)
    let rest: discord.rest.RestClient = client.rest()
    let config: discord.gateway.GatewayConfig = client.gateway_config()

    provide { discord.Host } {
        let gateway: discord.gateway.Gateway = discord.gateway.connect(config)?
        loop {
            let (current, poll) = gateway.next(0u64)?
            gateway = current
            match poll {
                .Event(.MessageCreate(message)) => {
                    if message.author.bot || !message.content.starts_with("!say ") { continue }
                    let text: str = message.content[5..].trim()
                    if text.len() == 0 { continue }
                    let payload: str = discord.builder.MessageBuilder.new().content(text)
                        .allowed_mentions(discord.builder.AllowedMentions.none()).build()
                    let send_error: Option<discord.rest.DiscordError> = try {
                        let _ = rest.create_message(message.channel_id, payload)?
                        .None
                    } catch {
                        err => .Some(err)
                    }
                    if send_error is .Some(err) {
                        std.sys.Stdio.eprintln("send failed: ${std.text.show(err)}")
                    }
                },
                .Reconnect => {
                    let session: discord.gateway.Session = gateway.session()
                    gateway.abort()
                    gateway = discord.gateway.connect_with_session(config, session)?
                },
                .InvalidSession { resumable } => {
                    let session: discord.gateway.Session = gateway.session()
                    if resumable {
                        gateway.abort()
                        gateway = discord.gateway.connect_with_session(config, session)?
                    } else {
                        gateway.close(2000u64)
                        gateway = discord.gateway.connect(config)?
                    }
                },
                .Timeout => {
                    gateway.close(2000u64)
                    return
                },
                .Closed { code, reason } => {
                    gateway.close(2000u64)
                    std.sys.Stdio.eprintln("gateway closed: $code $reason")
                    return
                },
                _ => (),
            }
        }
    }
}
```

The runnable copy lives in [`examples/echo_bot`](examples/echo_bot). Set `DISCORD_TOKEN` and enable Message Content Intent in the Discord Developer Portal, then run:

```bash
blood run echo_bot.main
```

## Build with an AI agent

Copy [the discord-blood skill](.agents/skills/discord-blood/SKILL.md) to `.agents/skills/discord-blood/SKILL.md` in your bot project, or your agent's equivalent skills directory. Reload skills, then try: “Use discord-blood to add a `!ping` handler and test duplicate dispatches offline.” Copy the matching skill again when you upgrade the library.

## Documentation

- [Bot guide](https://discord-blood.respire.my/guide.html) · [Search REST methods](https://discord-blood.respire.my/api.html)
- [Reference](docs/reference.md): API usage, coverage and limitations.
- [Echo bot](examples/echo_bot/README.md): setup and gateway behavior.
- [Contributor notes](AGENTS.md): project layout and Blood 0.0.24 conventions.
- Source documentation lives in [`discord/`](discord/). You can also use `blood show <symbol>`.

## Development

```bash
blood check
blood test discord
python tools/gen_routes.py --check
blood build echo_bot.main -o echo_bot.exe
```

## Status

[Version 0.2.0](CHANGELOG.md) covers the checked-in [Discord OpenAPI snapshot](specs/README.md). Some bot features are outside its current scope:

- Voice gateway and audio, a shard supervisor, a command router and an event callback framework.
- A proactive rate-limit queue. Requests retry after a 429 instead.
- An HTTPS interactions server. The package provides signature verification and callback payloads.
- Components v2 fields pass through `discord.model.Component`, but only classic components have helper builders.

Full details are in [docs/reference.md](docs/reference.md#limitations-and-coverage).

## Notes

- The Discord OpenAPI snapshot comes from `discord/discord-api-spec` under the MIT license. Its pinned commit and refresh steps are in [`specs/README.md`](specs/README.md).
- The logo was generated with Gemini Nano Banana 3.
