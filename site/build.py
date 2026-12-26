"""From the repository root: python site/build.py"""
import html
import re
import shutil
from pathlib import Path

import markdown
from PIL import Image

root = Path(__file__).resolve().parents[1]
site = root / "site"
out = root / "_site"
out.mkdir(exist_ok=True)
repo = "https://github.com/RimunAce/discord.blood"


def read(path):
    return (root / path).read_text(encoding="utf-8")


def artwork():
    # Sample the existing speech bubble and drop at a monospace cell aspect ratio.
    mark = Image.open(root / "docs/assets/discord-blood-logo.png").convert("RGB")
    mark = mark.crop((116, 105, 435, 440)).resize((64, 34))
    rows = []
    for y in range(mark.height):
        row = ""
        for x in range(mark.width):
            red, _, blue = mark.getpixel((x, y))
            row += " " if max(red, blue) < 70 else "·:+=#@"[min(5, max(red, blue) // 40)]
        rows.append(row)
    return "\n".join(rows)


def routes():
    code = read("discord/routes_generated.blood")
    matches = re.findall(r"^/// `([^`]+)` ([^\n]*(?:\n/// [^\n]*)*)\n(pub fn RestClient\.(\w+)\(.*?\) -> RestResponse)", code, re.M | re.S)
    expected = int(re.search(r"GENERATED_FUNCTION_COUNT: u64 = (\d+)", code)[1])
    if len(matches) != expected:
        raise ValueError(f"Parsed {len(matches)} of {expected} methods")
    items = []
    for route, info, signature, name in sorted(matches, key=lambda m: m[3]):
        line = code.count("\n", 0, code.index(signature)) + 1
        items.append(f'''<details id="{name}">
<summary><strong>{name}</strong><span>{html.escape(route)}</span></summary>
<p>{html.escape(info.removeprefix("- ").replace("/// ", "").replace("`", ""))}</p>
<pre><code>{html.escape(signature)}</code></pre>
<a href="{repo}/blob/main/discord/routes_generated.blood#L{line}">Source on GitHub</a>
</details>''')
    return "\n".join(items)


guide = read("docs/reference.md").split("## Package contents", 1)[1]
guide = "## Package contents" + guide.replace("(../examples/", f"({repo}/blob/main/examples/")
example = read("examples/echo_bot/main.blood")
guide = guide.replace("## REST\n", f"""## Your first bot

From the repository root, set `DISCORD_TOKEN` in your environment for a **test bot**. Enable Message Content Intent in the Discord Developer Portal. Invite the bot to a private server with permission to view the channel and send messages.

Run `blood run echo_bot.main` and send `!say hello` in the channel. The bot replies `hello`. Keep the token out of your source and logs.

```blood
{example.rstrip()}
```

## REST
""")
template = read("site/page.html")
md = markdown.Markdown(extensions=["toc", "tables", "fenced_code"])
chapters = md.convert(guide)
for filename, title, content in [
    ("index", "Discord bots in Blood", read("site/home.html").replace("{{mark}}", artwork())),
    ("guide", "Guide", f'<div class="manual"><nav aria-label="Chapters">{md.toc}</nav><article><h1>Guide</h1>{chapters}</article></div>'),
    ("api", "REST API", f"""<h1>REST API</h1>
<p>Search RestClient methods by name, HTTP verb or path. See the <a href="guide.html#rest">REST guide</a> for authentication, payloads and errors.</p>
<label for="search">Filter methods</label>
<input type="search" id="search" placeholder="create_message or /channels" autocomplete="off">
<p id="count" role="status"></p>
{routes()}"""),
]:
    page = template.replace("{{title}}", title).replace("{{content}}", content)
    page = page.replace(f'href="{filename}.html" class="nav"', f'href="{filename}.html" class="nav" aria-current="page"')
    (out / f"{filename}.html").write_text(page, encoding="utf-8")
for asset in ["style.css", "docs.js"]:
    shutil.copy(site / asset, out)
