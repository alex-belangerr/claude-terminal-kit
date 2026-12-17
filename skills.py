"""
Skill management for agent.py: list, install, remove and create skills.

A skill is a folder with a SKILL.md file in it. Installed skills live in
~/.claude/skills (the same place Claude Code uses, so they are shared), and a
project can carry its own in <project>/.claude/skills.
"""

import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

USER_SKILLS_DIR = Path.home() / ".claude" / "skills"

SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv"}
SCRIPT_SUFFIXES = {".py", ".sh", ".ps1", ".bat", ".cmd", ".js", ".ts", ".exe", ".rb", ".pl"}

GITHUB_URL = re.compile(
    r"^https?://github\.com/(?P<owner>[\w.-]+)/(?P<repo>[\w.-]+?)(?:\.git)?"
    r"(?:/(?:tree|blob)/(?P<ref>[^/]+)(?:/(?P<sub>.+?))?)?/?$"
)
GITHUB_SHORT = re.compile(r"^[\w.-]+/[\w.-]+$")

TEMPLATE = """---
name: {name}
description: Say what this skill does and when Claude should use it. Claude reads this line to decide.
---

# {name}

Write the instructions Claude should follow when this skill is used.

- Keep it specific: steps, rules, examples.
- You can put extra files next to this one and refer to them by name.
"""


class SkillError(Exception):
    """A problem worth showing to the user as-is."""


def safe_name(text):
    """Turn any text into a valid skill folder name (lowercase, digits, dashes)."""
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:64]


def read_frontmatter(skill_md):
    """Return the top-level `key: value` pairs from a SKILL.md frontmatter block."""
    try:
        text = Path(skill_md).read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return {}
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}
    meta, key = {}, None
    for line in lines[1:]:
        if line.strip() == "---":
            break
        top = re.match(r"^([A-Za-z_][\w-]*):\s*(.*)$", line)
        if top:
            key, value = top.group(1), top.group(2).strip()
            if value in (">", "|", ">-", "|-", ">+", "|+"):
                value = ""
            meta[key] = value.strip("\"'")
        elif key and line[:1] in (" ", "\t") and line.strip():
            meta[key] = (meta[key] + " " + line.strip()).strip()
    return meta


def describe(folder, fallback_name=None):
    """Summarise the skill in `folder` (which must contain SKILL.md)."""
    folder = Path(folder)
    meta = read_frontmatter(folder / "SKILL.md")
    files = [p for p in folder.rglob("*") if p.is_file() and not SKIP_DIRS & set(p.relative_to(folder).parts)]
    return {
        "name": safe_name(meta.get("name") or fallback_name or folder.name),
        "description": meta.get("description", ""),
        "path": folder,
        "files": len(files),
        "scripts": sorted(str(p.relative_to(folder)) for p in files if p.suffix.lower() in SCRIPT_SUFFIXES),
    }


def installed(workdir=None):
    """Skills Claude can load: [(scope, info)], scope is 'user' or 'project'."""
    roots = [("user", USER_SKILLS_DIR)]
    if workdir:
        project = Path(workdir) / ".claude" / "skills"
        if project.resolve() != USER_SKILLS_DIR.resolve():
            roots.append(("project", project))
    found = []
    for scope, root in roots:
        if not root.is_dir():
            continue
        for child in sorted(root.iterdir()):
            if child.is_dir() and not child.name.startswith(".") and (child / "SKILL.md").is_file():
                found.append((scope, describe(child, fallback_name=child.name)))
    return found


def find_skills(folder, fallback_name=None):
    """Every skill inside `folder`, including the folder itself."""
    folder = Path(folder)
    if (folder / "SKILL.md").is_file():
        return [describe(folder, fallback_name=fallback_name or folder.name)]
    skills = []
    for skill_md in sorted(folder.rglob("SKILL.md")):
        if SKIP_DIRS & set(skill_md.relative_to(folder).parts):
            continue
        skills.append(describe(skill_md.parent))
    return skills


def fetch(source, scratch):
    """
    Get `source` onto disk and return (folder_to_search, fallback_name).

    `source` is a GitHub URL (optionally .../tree/<branch>/<subfolder>),
    an owner/repo shorthand, a .zip file, or a local folder. Downloads go
    into `scratch`, which the caller creates and deletes.
    """
    source = source.strip().strip('"')
    local = Path(source).expanduser()

    if local.is_dir():
        return local, local.resolve().name
    if local.is_file():
        if local.suffix.lower() not in (".zip", ".skill"):
            raise SkillError("That file is not a .zip. Give a folder, a .zip, or a GitHub link.")
        target = Path(scratch) / "unzipped"
        try:
            with zipfile.ZipFile(local) as archive:
                archive.extractall(target)  # zipfile strips ../ and drive letters itself
        except zipfile.BadZipFile:
            raise SkillError("That zip file could not be opened.")
        return target, local.stem

    match = GITHUB_URL.match(source)
    if not match and GITHUB_SHORT.match(source):
        match = GITHUB_URL.match("https://github.com/" + source)
    if not match:
        raise SkillError(f"Could not find a folder, zip or GitHub repo at: {source}")
    if not shutil.which("git"):
        raise SkillError("Installing from GitHub needs git (https://git-scm.com). "
                         "Or download the repo as a zip and install that.")

    url = f"https://github.com/{match['owner']}/{match['repo']}.git"
    target = Path(scratch) / "repo"
    # core.symlinks=false: a repo cannot plant links that point outside itself.
    command = ["git", "-c", "core.symlinks=false", "clone", "--depth", "1", "--quiet"]
    if match["ref"]:
        command += ["--branch", match["ref"]]
    result = subprocess.run(command + [url, str(target)], capture_output=True, text=True,
                            env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})  # fail, don't ask for a login
    if result.returncode != 0:
        detail = (result.stderr or "").strip().splitlines()[-1:] or ["unknown error"]
        raise SkillError(f"git could not download {url}: {detail[0]}")

    folder, name = target, match["repo"]
    if match["sub"]:
        folder = (target / match["sub"]).resolve()
        if folder.name == "SKILL.md":
            folder = folder.parent
        if target.resolve() not in folder.parents or not folder.is_dir():
            raise SkillError(f"That repo has no folder '{match['sub']}'.")
        name = folder.name
    return folder, name


def install(info, overwrite=False):
    """Copy one skill (from find_skills) into the user skills folder."""
    if not info["name"]:
        raise SkillError("That skill has no usable name.")
    target = USER_SKILLS_DIR / info["name"]
    if target.exists():
        if not overwrite:
            raise SkillError(f"'{info['name']}' is already installed.")
        shutil.rmtree(target)
    USER_SKILLS_DIR.mkdir(parents=True, exist_ok=True)
    shutil.copytree(info["path"], target, ignore=shutil.ignore_patterns(*SKIP_DIRS))
    return target


def remove(name, workdir=None):
    """Delete an installed skill by name. Returns the folder that was removed."""
    for _scope, info in installed(workdir):
        if name in (info["name"], info["path"].name):
            shutil.rmtree(info["path"])
            return info["path"]
    raise SkillError(f"No installed skill called '{name}'.")


def create(name):
    """Make a new skill folder with a starter SKILL.md. Returns the SKILL.md path."""
    clean = safe_name(name)
    if not clean:
        raise SkillError("Give the skill a name using letters, numbers or dashes.")
    folder = USER_SKILLS_DIR / clean
    if folder.exists():
        raise SkillError(f"'{clean}' already exists at {folder}")
    folder.mkdir(parents=True)
    skill_md = folder / "SKILL.md"
    skill_md.write_text(TEMPLATE.format(name=clean), encoding="utf-8")
    return skill_md


def scratch_dir():
    """A temporary folder for downloads; use as a context manager."""
    return tempfile.TemporaryDirectory(prefix="claude-skill-", ignore_cleanup_errors=True)
