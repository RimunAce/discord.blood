# echo_bot

This gateway bot replies in the same channel to messages that start with `!say `. It ignores bots and blank arguments, and suppresses mentions in its replies.

Enable Message Content Intent for your bot in the Discord Developer Portal. From the workspace root, set your bot token and run the example:

```bash
export DISCORD_TOKEN="your bot token"
blood run echo_bot.main
```

On PowerShell, use `$env:DISCORD_TOKEN = "your bot token"` instead of `export`. To build an executable, run `blood build echo_bot.main -o echo_bot.exe`.

`Gateway.next` consumes and returns the gateway, so the loop assigns the returned value back to `gateway`. The bot aborts the connection before attempting to resume after a reconnect signal or a resumable invalid session. It closes the connection and starts a fresh session when an invalid session cannot be resumed. It closes the gateway on `.Closed` or `.Timeout`. Send failures are logged; gateway errors end the program. Add retry and backoff handling for a longer-running bot.
