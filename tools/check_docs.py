"""Check release metadata and bot examples against their compiled sources."""
import re
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def read(path):
    return (ROOT / path).read_text(encoding="utf-8")


def require(path, expected):
    if expected not in read(path):
        raise SystemExit(f"{path}: missing {expected!r}")


version = re.search(r'version: "([^"]+)"', read("discord/package.blood"))[1]
compiler = re.search(r"Install Blood ([\d.]+)", read(".github/workflows/ci.yml"))[1]
skill = ".agents/skills/discord-blood/SKILL.md"
require(skill, f"compatibility: discord.blood {version} with Blood {compiler}")
require("discord/discord.blood", f'VERSION: str = "{version}"')
require("discord/rest.blood", f', {version})"')
require("README.md", f"Version {version}")
require("README.md", read("examples/echo_bot/main.blood").strip())
for doc in ("README.md", "docs/reference.md", "site/home.html"):
    require(doc, f"Blood {compiler}")

sources = [
    "workspace.blood", "examples/echo_bot/package.blood", "examples/echo_bot/main.blood",
    "discord/builders_tests.blood", "discord/replay_tests.blood",
]
examples = re.findall(r"```blood\n(.*?)\n```", read(skill), re.S)
if not examples:
    raise SystemExit(f"{skill}: missing Blood examples")


def contains_example(source, example):
    lines = source.splitlines()
    first, *rest = example.splitlines()
    for i, line in enumerate(lines):
        if line.strip() == first:
            block = "\n".join(lines[i:i + 1 + len(rest)])
            if textwrap.dedent(block) == example:
                return True
    return False


contents = [read(path) for path in sources]
for example in examples:
    if not any(contains_example(source, example) for source in contents):
        raise SystemExit(f"{skill}: example differs from source:\n{example}")
print(f"discord.blood {version}, Blood {compiler}: README and {len(examples)} skill examples match")
