# Discord OpenAPI snapshot

`discord-openapi.json` is a snapshot of the Discord API v10 OpenAPI 3.1 specification from [`discord/discord-api-spec`](https://github.com/discord/discord-api-spec), commit `860a27080be053cf05dc1a7f810eec5e0631ef43` (2026-12-22). The snapshot is MIT licensed; see [LICENSE](LICENSE) for Discord's copyright and license notice.

`tools/gen_routes.py` uses the snapshot to generate `discord/routes_generated.blood`. The generated file exposes one `discord.rest.RestClient` method per operation: 250 operations across 157 paths.

Discord labels the spec a public preview and says its documentation takes precedence when the two disagree. To refresh the snapshot from the workspace root:

```bash
curl -fsSL https://raw.githubusercontent.com/discord/discord-api-spec/main/specs/openapi.json -o specs/discord-openapi.json
python tools/gen_routes.py
blood check discord
blood test discord/routes_tests.blood
```

Record the source commit and date above when the snapshot changes. Check the generated routes before committing them.
