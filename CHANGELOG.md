# Release notes

## 0.2.0 (pre-alpha)

Upgrade to [Blood 0.0.24](https://github.com/anomalyco/blood/releases/tag/v0.0.24) and run `blood pkg fetch` with the updated lockfile. For a separate bot workspace, run `blood pkg update` first and review the lockfile changes.

- Use `MessageBuilder.clear_components()` to remove buttons after a click. `clear_content()` and `clear_embeds()` explicitly remove text and embeds on edits. Existing builders still omit unset fields.
- Replaying a deleted message now gives it a new position in the cache's eviction order.
- The echo bot skips blank `!say` arguments. The REST user agent now points to the library repository.
- The README shows the echo bot inline. The [bot development skill](.agents/skills/discord-blood/SKILL.md) includes workspace setup, interaction handling and offline replay. CI compares the examples with their sources.

Blood's TLS and cryptography packages remain unaudited. Use a test server for experiments.
