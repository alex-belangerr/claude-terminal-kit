"""
Sub-agent management for agent.py: list, create and remove helper agents and
choose which model each one runs on.

A sub-agent is a Markdown file whose frontmatter gives it a name, a description
and (optionally) a model; the rest of the file is its instructions. They live in
~/.claude/agents (the same place Claude Code uses, so they are shared), and a
project can carry its own in <project>/.claude/agents.
"""

import json
import re
from pathlib import Path

from skills import read_frontmatter, safe_name

USER_AGENTS_DIR = Path.home() / ".claude" / "agents"

# Kit settings that should survive a restart. Only the default helper model so far.
SETTINGS_FILE = Path.home() / ".claude" / "terminal-kit.json"

TEMPLATE = """---
name: {name}
description: {description}
{model_line}---

You are "{name}", a helper agent that the main Claude hands work to.

Your job: {job}

Do the work you are given, then report back what you found or did. Keep the
report short and specific: the main Claude only sees your final message.
"""


class AgentError(Exception):
    """A problem worth showing to the user as-is."""


def installed(workdir=None):
    """Sub-agents Claude can use: [(scope, info)], scope is 'user' or 'project'."""
    roots = [("user", USER_AGENTS_DIR)]
    if workdir:
        project = Path(workdir) / ".claude" / "agents"
        if project.resolve() != USER_AGENTS_DIR.resolve():
            roots.append(("project", project))
    found = []
    for scope, root in roots:
        if not root.is_dir():
            continue
        for path in sorted(root.rglob("*.md")):
            meta = read_frontmatter(path)
            # Claude skips files without both a name and a description, so we do too.
            if meta.get("name") and meta.get("description"):
                found.append((scope, {
                    "name": meta["name"],
                    "description": meta["description"],
                    "model": meta.get("model", ""),
                    "path": path,
                }))
    return found


def find(name, workdir=None):
    """The installed sub-agent called `name`. A project one wins over a user one, as it does for Claude."""
    name = name.lstrip("/").lower()
    matches = [info for _scope, info in installed(workdir)
               if name in (info["name"].lower(), info["path"].stem.lower())]
    if not matches:
        raise AgentError(f"No sub-agent called '{name}'.")
    return matches[-1]


def new_name(name):
    """Turn what the user typed into a name for a new sub-agent, or say why it cannot be used."""
    clean = safe_name(name)
    if not clean:
        raise AgentError("Give the sub-agent a name using letters, numbers or dashes.")
    if (USER_AGENTS_DIR / f"{clean}.md").exists() or any(
            info["name"].lower() == clean for _scope, info in installed()):
        raise AgentError(f"A sub-agent called '{clean}' already exists.")
    return clean


def create(name, description, model=None):
    """Write a new sub-agent file in the user folder. Returns its path."""
    clean = new_name(name)
    description = " ".join(description.split())
    if not description:
        raise AgentError("A sub-agent needs a description: Claude reads it to decide when to use it.")
    path = USER_AGENTS_DIR / f"{clean}.md"
    USER_AGENTS_DIR.mkdir(parents=True, exist_ok=True)
    path.write_text(TEMPLATE.format(
        name=clean,
        description=json.dumps(description, ensure_ascii=False),  # a quoted string is safe YAML
        model_line=f"model: {model}\n" if model else "",
        job=description,
    ), encoding="utf-8")
    return path


def set_model(name, model, workdir=None):
    """Change the model in a sub-agent's file; None removes it. Returns the sub-agent's info."""
    info = find(name, workdir)
    with open(info["path"], encoding="utf-8-sig", newline="") as f:   # newline="" keeps line endings as they are
        lines = f.read().splitlines(keepends=True)
    end = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None)
    if end is None:
        raise AgentError(f"{info['path']} has no closing --- line, so it cannot be edited safely.")
    ending = "\r\n" if lines[0].endswith("\r\n") else "\n"
    new_line = [f"model: {model}{ending}"] if model else []
    at = next((i for i in range(1, end) if re.match(r"model\s*:", lines[i])), None)
    if at is None:
        lines[end:end] = new_line
    else:
        lines[at:at + 1] = new_line
    with open(info["path"], "w", encoding="utf-8", newline="") as f:
        f.write("".join(lines))
    return {**info, "model": model or ""}


def remove(name, workdir=None):
    """Delete a sub-agent's file. Returns the path that was removed."""
    info = find(name, workdir)
    info["path"].unlink()
    return info["path"]


def default_model():
    """The model for helpers that have none of their own, or '' to follow the conversation."""
    try:
        value = json.loads(SETTINGS_FILE.read_text(encoding="utf-8")).get("subagent_model", "")
    except (OSError, ValueError, AttributeError):
        return ""
    return value if isinstance(value, str) else ""


def set_default_model(model):
    """Save the default helper model; None or '' clears it."""
    try:
        settings = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        if not isinstance(settings, dict):
            settings = {}
    except (OSError, ValueError):
        settings = {}
    if model:
        settings["subagent_model"] = model
    else:
        settings.pop("subagent_model", None)
    SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
    SETTINGS_FILE.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")
