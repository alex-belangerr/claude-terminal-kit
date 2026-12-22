"""
Claude coding agent for the terminal, built on the Claude Agent SDK.
Works like Claude Code (reads, edits and creates files, runs commands),
but is billed as Agent SDK usage.

Setup (once):
    pip install claude-agent-sdk rich

Run (from the folder you want Claude to work in):
    python agent.py
or point it at a folder:
    python agent.py C:\\dev\\myproject

The API key is read from the ANTHROPIC_API_KEY environment variable.
"""

import os
import sys
import asyncio
import difflib
import getpass
import warnings
from datetime import datetime

try:
    from claude_agent_sdk import (
        ClaudeSDKClient, ClaudeAgentOptions,
        AssistantMessage, ResultMessage, StreamEvent, SystemMessage, UserMessage,
        TaskStartedMessage, TaskNotificationMessage, TaskUpdatedMessage, TERMINAL_TASK_STATUSES,
        TextBlock, ToolUseBlock,
        PermissionResultAllow, PermissionResultDeny,
        list_sessions, get_session_messages,
    )
    from rich.console import Console
    from rich.live import Live
    from rich.markdown import Markdown
    from rich.markup import escape
    from rich.panel import Panel
    from rich.syntax import Syntax
    from rich.table import Table
except ImportError:
    print("Missing packages. Run:  pip install claude-agent-sdk rich")
    sys.exit(1)

import skills
import subagents

MODELS = {
    "fable": "claude-fable-5-2",
    "opus": "claude-opus-5-5",
    "sonnet": "claude-sonnet-5-5",
    "haiku": "claude-haiku-5-5",
}
DEFAULT_MODEL = "sonnet"

# Tools that only read, so they run without asking.
SAFE_TOOLS = ["Read", "Glob", "Grep", "WebSearch", "WebFetch", "TodoWrite"]

# How many lines of a diff or new file to show in an approval prompt.
PREVIEW_LINES = 60

HELP = """
**Conversation**
- `/new` start a fresh conversation
- `/resume` pick up an earlier conversation in this folder
- `/compact` shrink a long conversation into a summary to free up room
- `/context` show how full the conversation is
- `/cost` show what this session has cost so far
- `/model fable|opus|sonnet|haiku` switch model (or paste a full model ID like claude-fable-5-2)
- `/exit` quit

**Skills**
- `/skills` list installed skills
- `/skills install <source>` install from a GitHub link, `owner/repo`, a folder or a .zip
- `/skills remove <name>` uninstall one
- `/skills new <name>` create a blank skill to fill in
- `/<skill-name>` run a skill yourself (Claude also uses them on its own when they fit)

**Sub-agents** (helpers Claude hands work to, each on a model you choose)
- `/sub-agents` list them and the model each one uses
- `/sub-agents new <name> [model]` create one
- `/sub-agents model <name> <model>` change its model (`default` to stop choosing one)
- `/sub-agents default <model>` model for helpers that have none of their own (`off` to clear)
- `/sub-agents remove <name>` delete one
- `/swarm <task>` split a task across several helpers working at the same time

**Working on files**
- `/plan` plan mode on/off: Claude looks and proposes a plan, but changes nothing until you approve
- `/rewind` undo the file edits from Claude's last turn (repeat to go further back)
- `/init` have Claude write a CLAUDE.md for this folder (notes it reads at every start)
- `/yolo` auto-approve on/off. It starts ON: Claude edits files and runs commands without asking
- `/mcp` list connected tool servers

**Typing**
- `\"\"\"` on its own line starts and ends a multi-line message
- Ctrl+C while Claude is working stops the reply

With auto-approve OFF (`/yolo`), you get asked before each edit or command:
`y` = allow once, `a` = always allow that tool this session, `n` = deny
"""

console = Console()

QUIT = object()  # run_session returns this to end the program


class State:
    """Everything that outlives a single turn."""
    workdir = ""
    model = DEFAULT_MODEL
    yolo = True          # auto-approve edits and commands; /yolo turns it off
    plan = False
    always_allowed = set()
    total_cost = 0.0     # cost of conversations already closed in this run
    session_cost = 0.0   # cost of the conversation that is open now
    session_id = None
    checkpoints = []     # (user message uuid, prompt text) for /rewind
    note = ""            # one-off context to prepend to the next message
    recap = False        # show the last exchange after reconnecting (/resume)
    reply = None         # the Reply being streamed, if any
    helper_models = {}   # sub-agent name -> model, for labelling the helpers Claude starts
    running = set()      # task ids of helpers that are still working


state = State()


# ---------------------------------------------------------------- display --

class Reply:
    """Streams one turn of Claude's text to the terminal as it arrives."""

    def __init__(self):
        self.live = None
        self.text = ""
        self.message_id = None
        self.streamed = set()   # message ids whose text was already shown live
        self.printed = False    # did this turn show anything at all

    def event(self, event):
        kind = event.get("type")
        if kind == "message_start":
            self.message_id = event.get("message", {}).get("id")
        elif kind == "content_block_start" and event.get("content_block", {}).get("type") == "text":
            self.end()
            self.text = ""
            self.streamed.add(self.message_id)
            self.printed = True
            console.print("[bold dark_orange]Claude ›[/]")
            self.live = Live(Markdown(""), console=console, refresh_per_second=12,
                             vertical_overflow="visible")
            self.live.start()
        elif kind == "content_block_delta" and self.live:
            delta = event.get("delta", {})
            if delta.get("type") == "text_delta":
                self.text += delta.get("text", "")
                self.live.update(Markdown(self.text))
        elif kind == "content_block_stop":
            self.end()

    def end(self):
        if self.live:
            self.live.stop()
            self.live = None


def short(tool, data):
    """One-line summary of what a tool call is doing."""
    if tool in ("Agent", "Task"):   # Claude starting a helper: say which one and on what model
        kind = str(data.get("subagent_type") or "general-purpose")
        model = data.get("model") or state.helper_models.get(kind.lower())
        if not model and (kind.lower() in state.helper_models or kind == "general-purpose"):
            model = subagents.default_model()   # other built-in helpers keep a model of their own
        label = f"{kind} ({model_name(model)})" if model and model != "inherit" else kind
        return f"{label}: {' '.join(str(data.get('description', '')).split())}"[:110]
    for key in ("command", "file_path", "path", "pattern", "url", "query", "skill", "description"):
        if key in data:
            val = str(data[key]).replace("\n", " ")
            return val if len(val) < 110 else val[:107] + "..."
    return ""


def clipped(lines):
    """Cut a long preview down, saying how much was left out."""
    if len(lines) <= PREVIEW_LINES:
        return "\n".join(lines)
    return "\n".join(lines[:PREVIEW_LINES]) + f"\n... {len(lines) - PREVIEW_LINES} more lines"


def diff_text(old, new):
    lines = list(difflib.unified_diff(old.splitlines(), new.splitlines(), lineterm="", n=2))[2:]
    return clipped(lines)


def show_change(tool, data):
    """Show what an edit or command would do, before the user approves it."""
    path = str(data.get("file_path", ""))
    if tool == "Bash" and "\n" in str(data.get("command", "")):
        console.print(Panel(Syntax(str(data["command"]), "bash", word_wrap=True),
                            title="command", border_style="dim"))
    elif tool == "Edit" and "new_string" in data:
        body = diff_text(str(data.get("old_string", "")), str(data["new_string"]))
        console.print(Panel(Syntax(body, "diff", word_wrap=True), title=path, border_style="dim"))
    elif tool == "MultiEdit" and isinstance(data.get("edits"), list):
        body = "\n".join(diff_text(str(e.get("old_string", "")), str(e.get("new_string", "")))
                         for e in data["edits"] if isinstance(e, dict))
        console.print(Panel(Syntax(body, "diff", word_wrap=True), title=path, border_style="dim"))
    elif tool == "Write" and "content" in data:
        full = path if os.path.isabs(path) else os.path.join(state.workdir, path)
        new = str(data["content"])
        try:
            with open(full, encoding="utf-8", errors="replace") as f:
                old = f.read()
        except OSError:
            old = None
        if old is None:
            console.print(Panel(Syntax(clipped(new.splitlines()), "text", word_wrap=True),
                                title=f"new file: {path}", border_style="dim"))
        else:
            console.print(Panel(Syntax(diff_text(old, new) or "(no changes)", "diff", word_wrap=True),
                                title=f"overwrite: {path}", border_style="dim"))


async def ask(prompt):
    return (await asyncio.to_thread(console.input, prompt)).strip()


# ------------------------------------------------------------ permissions --

async def answer_questions(data):
    """Claude is asking the user to choose something (the AskUserQuestion tool)."""
    answers = {}
    for item in data.get("questions", []):
        question = str(item.get("question", ""))
        options = item.get("options", [])
        multi = bool(item.get("multiSelect"))
        console.print(f"\n[bold yellow]Claude asks:[/] {escape(question)}")
        for number, option in enumerate(options, 1):
            detail = f" [dim]{escape(str(option.get('description', '')))}[/]" if option.get("description") else ""
            console.print(f"  [bold]{number}.[/] {escape(str(option.get('label', '')))}{detail}")
        hint = "numbers like 1,3" if multi else "a number"
        raw = await ask(f"[yellow]Type {hint}, or your own answer ›[/] ")
        picked = []
        for part in raw.replace(",", " ").split():
            if part.isdigit() and 1 <= int(part) <= len(options):
                picked.append(str(options[int(part) - 1].get("label", "")))
            else:
                picked = []
                break
        answers[question] = ", ".join(picked if multi else picked[:1]) or raw
    return PermissionResultAllow(updated_input={**data, "answers": answers})


async def approve_plan(data):
    """Claude finished planning (the ExitPlanMode tool) and wants to start work."""
    console.print(Panel(Markdown(str(data.get("plan", "")) or "*(no plan text)*"),
                        title="Claude's plan", border_style="yellow"))
    while True:
        ans = (await ask("[yellow]Go ahead with this plan? (y/n) ›[/] ")).lower()
        if ans in ("y", "yes"):
            state.plan = False
            return PermissionResultAllow()
        if ans in ("n", "no"):
            reason = await ask("[dim]What should change? (Enter to skip) ›[/] ")
            return PermissionResultDeny(message=reason or "The user wants to keep planning.")


async def can_use_tool(tool, data, context):
    if state.reply:
        state.reply.end()
    if tool == "AskUserQuestion":
        return await answer_questions(data)
    if tool == "ExitPlanMode":
        return await approve_plan(data)
    if state.yolo or tool in state.always_allowed:
        return PermissionResultAllow()
    console.print(f"[yellow]Claude wants to use [bold]{tool}[/bold]:[/] {escape(short(tool, data))}")
    show_change(tool, data)
    while True:
        ans = (await ask("[yellow]Allow? (y/a/n) ›[/] ")).lower()
        if ans in ("y", "yes"):
            return PermissionResultAllow()
        if ans in ("a", "always"):
            state.always_allowed.add(tool)
            return PermissionResultAllow()
        if ans in ("n", "no"):
            reason = await ask("[dim]Tell Claude why or what to do instead (Enter to skip) ›[/] ")
            return PermissionResultDeny(message=reason or "The user denied this action.")


# ------------------------------------------------------------- sub-agents --

def model_id(text):
    """The full model ID for a name the user typed, or None if it is not a model."""
    text = text.lower()
    return MODELS.get(text) or (text if text.startswith("claude-") else None)


def model_name(model):
    """The short name for a model ID where there is one (claude-haiku-5-5 -> haiku)."""
    return next((name for name, full in MODELS.items() if full == model), model)


def default_helper_model():
    default = subagents.default_model()
    return model_name(default) if default else "the conversation's model"


def helper_model(setting):
    """In words, the model a helper with this `model:` setting runs on."""
    if setting == "inherit":
        return "the conversation's model"
    return model_name(setting) if setting else default_helper_model()


def show_subagents():
    found = subagents.installed(state.workdir)
    if not found:
        console.print("[dim]No sub-agents yet. Try:[/] /sub-agents new researcher haiku")
        console.print(f"[dim]They are kept in {subagents.USER_AGENTS_DIR}[/]")
    else:
        table = Table(box=None, padding=(0, 2, 0, 0))
        table.add_column("Sub-agent", style="bold cyan", no_wrap=True)
        table.add_column("Model", no_wrap=True)
        table.add_column("Where", style="dim")
        table.add_column("What it does")
        for scope, info in found:
            if info["model"] == "inherit":
                model = "[dim]conversation's[/]"
            else:
                model = escape(model_name(info["model"])) if info["model"] else "[dim]default[/]"
            brief = " ".join(info["description"].split())
            table.add_row(info["name"], model, scope, escape(brief if len(brief) < 100 else brief[:97] + "..."))
        console.print(table)
    console.print(f"[dim]Helpers with no model of their own, and Claude's built-in general-purpose helper, "
                  f"use {default_helper_model()}. Change that with /sub-agents default <model>.[/]")


async def subagents_command(args):
    """Handle /sub-agents. Returns True if Claude needs reloading to see a change."""
    action = args[0].lower() if args else "list"
    name = args[1] if len(args) > 1 else ""
    choice = args[2] if len(args) > 2 else ""
    options = "|".join(MODELS)
    try:
        if action in ("list", "ls"):
            show_subagents()
        elif action in ("new", "create", "add") and name:
            subagents.new_name(name)   # complain about a bad or taken name before asking anything
            if not choice:
                choice = await ask(f"[yellow]Model? ({options}, Enter for the default) ›[/] ")
            model = model_id(choice) if choice else None
            if choice and not model:
                console.print(f"[red]'{escape(choice)}' is not a model. Options: {options}, or a full model ID.[/]")
                return False
            job = await ask("[yellow]What is it for? (one line; Claude reads it to decide when to use it) ›[/] ")
            if not job:
                console.print("[dim]Nothing created.[/]")
                return False
            path = subagents.create(name, job, model)
            console.print(f"[green]Created[/] {path.stem} [dim]on {model_name(model) if model else 'the default model'}[/]")
            console.print(f"[dim]{path}\nOpen that file to give it fuller instructions, or ask Claude to.[/]")
            return True
        elif action == "model" and name and choice:
            model = None if choice.lower() == "default" else model_id(choice)
            if choice.lower() != "default" and not model:
                console.print(f"[red]'{escape(choice)}' is not a model. Options: {options}, a full model ID, "
                              "or default.[/]")
                return False
            info = subagents.set_model(name, model, state.workdir)
            console.print(f"[dim]{escape(info['name'])} now uses {helper_model(model)}.[/]")
            return True
        elif action == "default":
            if not name:
                console.print(f"[dim]Helpers with no model of their own use {default_helper_model()}. "
                              f"Set it with /sub-agents default {options}, or off to clear.[/]")
                return False
            model = None if name.lower() in ("off", "none", "clear") else model_id(name)
            if name.lower() not in ("off", "none", "clear") and not model:
                console.print(f"[red]'{escape(name)}' is not a model. Options: {options}, a full model ID, or off.[/]")
                return False
            subagents.set_default_model(model)
            console.print(f"[dim]Helpers with no model of their own now use {default_helper_model()}.[/]")
            return True
        elif action in ("remove", "rm", "delete") and name:
            info = subagents.find(name, state.workdir)
            if (await ask(f"[yellow]Remove sub-agent '{escape(info['name'])}'? (y/n) ›[/] ")).lower() in ("y", "yes"):
                console.print(f"[dim]Removed {subagents.remove(name, state.workdir)}[/]")
                return True
        else:
            console.print(f"[dim]Usage: /sub-agents · /sub-agents new <name> <{options}> · "
                          "/sub-agents model <name> <model> · /sub-agents default <model> · "
                          "/sub-agents remove <name>[/]")
    except subagents.AgentError as problem:
        console.print(f"[red]{escape(str(problem))}[/]")
    except OSError as problem:
        console.print(f"[red]Could not save that: {escape(str(problem))}[/]")
    return False


def swarm_prompt(task):
    """The message that asks Claude to spread `task` over several helpers at once."""
    helpers = subagents.installed(state.workdir)
    default = subagents.default_model()
    if helpers:
        roster = "Use the helper whose job fits each part. Each one runs on the model set for it:\n" + "\n".join(
            f"- {info['name']} ({helper_model(info['model'])}): "
            f"{' '.join(info['description'].split())[:200]}"
            for _scope, info in helpers
        ) + "\nFor a part none of them fit, use a general-purpose helper."
    else:
        roster = "No helpers of my own are set up, so use general-purpose helpers."
    if default:
        roster += f" General-purpose helpers run on {model_name(default)}; leave their model alone."
    else:
        roster += (" For a general-purpose helper you may pick a model with the Agent tool's model option: "
                   "a lighter one for simple lookups, a stronger one for hard reasoning.")
    return (
        f"Swarm task: {task}\n\n"
        "Work on this as a swarm of helper agents:\n"
        "1. Split the task into parts that can be done independently. If it is too small to split, "
        "say so and just do it yourself.\n"
        "2. Start one helper per part with the Agent tool, all in one message so they run at the same time. "
        "Brief each one fully, because it sees none of this conversation. Never give two helpers the same "
        "file to edit.\n"
        f"3. {roster}\n"
        "4. When they have all reported back, check their work, put it together and tell me the result, "
        "including anything that failed or that you are unsure of."
    )


# ----------------------------------------------------------------- skills --

def show_skills():
    found = skills.installed(state.workdir)
    if not found:
        console.print("[dim]No skills installed yet. Try:[/] /skills install <GitHub link, folder or .zip>")
        console.print(f"[dim]They are kept in {skills.USER_SKILLS_DIR}[/]")
        return
    table = Table(box=None, padding=(0, 2, 0, 0))
    table.add_column("Skill", style="bold cyan", no_wrap=True)
    table.add_column("Where", style="dim")
    table.add_column("What it does")
    for scope, info in found:
        table.add_row("/" + info["name"], scope, info["description"] or "[dim](no description)[/]")
    console.print(table)
    console.print(f"[dim]Kept in {skills.USER_SKILLS_DIR}. "
                  "Skills that come with Claude Code plugins also work but are not listed here.[/]")


async def install_skills(source):
    """Returns True if anything was installed."""
    with skills.scratch_dir() as scratch:
        with console.status("Fetching..."):
            folder, name = await asyncio.to_thread(skills.fetch, source, scratch)
        found = skills.find_skills(folder, fallback_name=name)
        if not found:
            console.print("[red]No skills found there (a skill is a folder with a SKILL.md file).[/]")
            return False

        for number, info in enumerate(found, 1):
            console.print(f"[bold]{number}.[/] [bold cyan]{info['name']}[/]  [dim]{info['files']} files[/]")
            console.print(f"   {escape(info['description']) or '[dim](no description)[/]'}")
            if info["scripts"]:
                listed = ", ".join(info["scripts"][:6]) + (" ..." if len(info["scripts"]) > 6 else "")
                console.print(f"   [yellow]includes scripts Claude may run:[/] {escape(listed)}")
        console.print("[dim]A skill is a set of instructions Claude will follow. Only install ones you trust.[/]")

        if len(found) == 1:
            chosen = found if (await ask("[yellow]Install it? (y/n) ›[/] ")).lower() in ("y", "yes") else []
        else:
            raw = (await ask("[yellow]Install which? (numbers like 1,3 · all · Enter to cancel) ›[/] ")).lower()
            if raw == "all":
                chosen = found
            else:
                numbers = [int(p) for p in raw.replace(",", " ").split() if p.isdigit()]
                chosen = [found[n - 1] for n in numbers if 1 <= n <= len(found)]

        done = 0
        for info in chosen:
            try:
                await asyncio.to_thread(skills.install, info)
            except skills.SkillError:
                ans = await ask(f"[yellow]'{info['name']}' is already installed. Replace it? (y/n) ›[/] ")
                if ans.lower() not in ("y", "yes"):
                    continue
                await asyncio.to_thread(skills.install, info, True)
            console.print(f"[green]Installed[/] /{info['name']}")
            done += 1
        if not done:
            console.print("[dim]Nothing installed.[/]")
        return done > 0


async def skills_command(args):
    """Handle /skills. Returns True if Claude needs reloading to see a change."""
    action = args[0].lower() if args else "list"
    rest = " ".join(args[1:]).strip()
    try:
        if action in ("list", "ls"):
            show_skills()
        elif action in ("install", "add") and rest:
            return await install_skills(rest)
        elif action in ("remove", "rm", "uninstall", "delete") and rest:
            name = rest.lstrip("/")
            if (await ask(f"[yellow]Remove skill '{escape(name)}'? (y/n) ›[/] ")).lower() in ("y", "yes"):
                console.print(f"[dim]Removed {skills.remove(name, state.workdir)}[/]")
                return True
        elif action in ("new", "create") and rest:
            path = skills.create(rest)
            console.print(f"[green]Created[/] {path}")
            console.print("[dim]Open that file and fill it in, or ask Claude to write it for you.[/]")
            return True
        else:
            console.print("[dim]Usage: /skills · /skills install <GitHub link, owner/repo, folder or .zip> · "
                          "/skills remove <name> · /skills new <name>[/]")
    except skills.SkillError as problem:
        console.print(f"[red]{escape(str(problem))}[/]")
    return False


# --------------------------------------------------------------- sessions --

def message_text(message):
    """Plain text of a stored message, ignoring tool calls and results."""
    content = message.get("content") if isinstance(message, dict) else None
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        return "\n".join(b.get("text", "") for b in content
                         if isinstance(b, dict) and b.get("type") == "text").strip()
    return ""


def show_recap(session_id):
    """Print the last exchange of a conversation that is being resumed."""
    try:
        messages = get_session_messages(session_id, directory=state.workdir)
    except Exception:
        return
    last = {}
    for item in messages:
        text = message_text(item.message)
        if text and not text.startswith("<"):
            last[item.type] = text
    if last.get("user"):
        console.print(f"[dim]Last thing you said:[/] {escape(last['user'][:300])}")
    if last.get("assistant"):
        console.print("[dim]Claude's last reply:[/]")
        tail = last["assistant"]
        console.print(Markdown(tail if len(tail) < 1500 else "..." + tail[-1500:]))


async def pick_session():
    """Let the user choose an earlier conversation. Returns its id or None."""
    sessions = [s for s in list_sessions(directory=state.workdir, limit=15)
                if s.session_id != state.session_id]
    if not sessions:
        console.print("[dim]No earlier conversations in this folder.[/]")
        return None
    for number, info in enumerate(sessions, 1):
        when = datetime.fromtimestamp(info.last_modified / 1000).strftime("%d %b %H:%M")
        title = " ".join((info.summary or "(untitled)").split())[:80]
        console.print(f"  [bold]{number}.[/] [dim]{when}[/]  {escape(title)}")
    raw = await ask("[yellow]Resume which? (number, Enter to cancel) ›[/] ")
    if raw.isdigit() and 1 <= int(raw) <= len(sessions):
        return sessions[int(raw) - 1].session_id
    return None


# ------------------------------------------------------------------ turns --

async def handle(client, msg, reply):
    if isinstance(msg, StreamEvent):
        if msg.parent_tool_use_id is None:
            reply.event(msg.event)
    elif isinstance(msg, AssistantMessage):
        nested = msg.parent_tool_use_id is not None   # from a helper agent Claude started
        for block in msg.content:
            if isinstance(block, TextBlock) and block.text.strip():
                if not nested and msg.message_id not in reply.streamed:
                    reply.end()
                    console.print("[bold dark_orange]Claude ›[/]")
                    console.print(Markdown(block.text))
                    reply.printed = True
            elif isinstance(block, ToolUseBlock):
                reply.end()
                indent = "  " if nested else ""
                console.print(f"{indent}[cyan]● {block.name}[/] [dim]{escape(short(block.name, block.input))}[/]")
                reply.printed = True
    elif isinstance(msg, UserMessage):
        # The SDK echoes each prompt back with an id; /rewind restores files to that point.
        if msg.uuid and msg.parent_tool_use_id is None and isinstance(msg.content, str):
            if not any(uuid == msg.uuid for uuid, _ in state.checkpoints):
                state.checkpoints.append((msg.uuid, msg.content))
    elif isinstance(msg, SystemMessage):
        if isinstance(msg, TaskStartedMessage):
            if "agent" in (msg.task_type or ""):
                state.running.add(msg.task_id)
        elif isinstance(msg, (TaskNotificationMessage, TaskUpdatedMessage)):
            if msg.status in TERMINAL_TASK_STATUSES:
                state.running.discard(msg.task_id)
        elif msg.subtype == "init" and msg.data.get("session_id"):
            state.session_id = msg.data["session_id"]
        elif msg.subtype == "compact_boundary":
            console.print("[dim]Conversation compacted.[/]")
    elif isinstance(msg, ResultMessage):
        reply.end()
        state.session_id = msg.session_id or state.session_id
        before = state.session_cost
        if msg.total_cost_usd is not None:
            state.session_cost = max(state.session_cost, msg.total_cost_usd)
        if msg.is_error:
            console.print(f"[red]Error: {escape(str(msg.result or msg.subtype))}[/]")
        elif msg.result and not reply.printed:
            console.print(Markdown(msg.result))   # output of a built-in command like /compact
        console.print(f"[dim]turn cost ${state.session_cost - before:.4f} · "
                      f"session ${state.total_cost + state.session_cost:.4f}[/]"
                      f"{await context_note(client)}\n")
        if state.running:
            # Helpers Claude left working in the background; it carries on when they report back.
            console.print(f"[dim]Waiting for {len(state.running)} helper{'' if len(state.running) == 1 else 's'} "
                          "to finish (Ctrl+C stops them)...[/]")


async def run_turn(client, text):
    if state.note:
        text, state.note = f"{state.note}\n\n{text}", ""
    reply = state.reply = Reply()
    await client.query(text)
    try:
        async for msg in client.receive_response():
            await handle(client, msg, reply)
    except (KeyboardInterrupt, asyncio.CancelledError):
        # Ctrl+C: stop this reply but keep the program and the conversation alive.
        reply.end()
        task = asyncio.current_task()
        while task and task.uncancel():
            pass
        try:
            await client.interrupt()
            for task_id in list(state.running):   # helpers working in the background stop too
                try:
                    await client.stop_task(task_id)
                except Exception:
                    pass                          # it had already finished
            state.running.clear()
            async for msg in client.receive_response():
                if isinstance(msg, ResultMessage) and msg.total_cost_usd is not None:
                    state.session_cost = max(state.session_cost, msg.total_cost_usd)
        except Exception:
            pass
        console.print("[dim]Stopped.[/]")
    finally:
        reply.end()
        state.reply = None


def brief_tokens(count):
    """A token count in a few characters: 46k, 1M."""
    return f"{count / 1_000_000:g}M" if count >= 1_000_000 else f"{count / 1000:.0f}k"


async def context_note(client):
    """How full the conversation is, for the details line under each reply."""
    try:
        usage = await asyncio.wait_for(client.get_context_usage(), timeout=5)
        percent = usage["percentage"]
        note = (f"context {percent:.0f}% "
                f"({brief_tokens(usage['totalTokens'])} of {brief_tokens(usage['maxTokens'])})")
    except Exception:
        return ""   # the costs are still worth showing without it
    if percent > 70:
        return f"[dim] · [/][yellow]{note}, /compact frees up room[/]"
    return f"[dim] · {note}[/]"


async def show_context(client):
    usage = await client.get_context_usage()
    console.print(f"[bold]{usage['percentage']:.0f}% full[/]  "
                  f"[dim]{usage['totalTokens']:,} of {usage['maxTokens']:,} tokens · {usage['model']}[/]")
    for category in usage.get("categories", []):
        if category.get("tokens") and "free" not in str(category.get("name", "")).lower():
            console.print(f"  [dim]{category['tokens']:>9,}[/]  {escape(str(category['name']))}")
    for memory in usage.get("memoryFiles", []):
        console.print(f"  [dim]notes file:[/] {escape(str(memory.get('path', '')))}")
    if usage["percentage"] > 70:
        console.print("[dim]Getting full. /compact frees up room.[/]")


async def show_mcp(client):
    servers = (await client.get_mcp_status()).get("mcpServers", [])
    if not servers:
        console.print("[dim]No tool servers connected. Add them to a .mcp.json file in the project folder.[/]")
    for server in servers:
        color = "green" if server["status"] == "connected" else "red"
        tools = f"  [dim]{len(server.get('tools', []))} tools[/]" if server.get("tools") else ""
        error = f"  [red]{escape(str(server['error']))}[/]" if server.get("error") else ""
        console.print(f"  [{color}]{server['status']:<10}[/] {escape(server['name'])}{tools}{error}")


async def read_user_message():
    label = "You (plan) ›" if state.plan else "You ›"
    first = await ask(f"[bold green]{label}[/] ")
    if first != '"""':
        return first
    lines = []
    while True:
        line = await asyncio.to_thread(input)
        if line.strip() == '"""':
            break
        lines.append(line)
    return "\n".join(lines)


def show_auto_approve_warning():
    console.print(Panel.fit(
        "[bold]Auto-approve is ON.[/] Claude will edit, create and delete files and run commands "
        "in this folder [bold]without asking first[/]. It can make mistakes, and commands it runs "
        "can reach outside this folder. Use it on work you have backed up or keep under git. "
        "You use this at your own risk.\n"
        "Type [bold]/yolo[/] to make Claude ask before every change.",
        title="Warning", border_style="red",
    ))


def show_engine_message(line):
    """Pass on warnings from the Claude engine, minus one that is expected with an API key."""
    if line.strip() and "claude.ai connectors are disabled" not in line:
        console.print(f"[dim]{escape(line.rstrip())}[/]")


async def run_session(resume):
    """
    Run one connection to Claude. Returns QUIT to end the program, or the
    conversation to open next: a session id to resume, or None for a new one.
    """
    env = {"ANTHROPIC_API_KEY": os.environ["ANTHROPIC_API_KEY"]}
    if subagents.default_model():
        # Used by helpers that have no model of their own, instead of the conversation's model.
        env["CLAUDE_CODE_SUBAGENT_MODEL"] = subagents.default_model()
    state.helper_models = {info["name"].lower(): info["model"]
                           for _scope, info in subagents.installed(state.workdir)}

    options = ClaudeAgentOptions(
        cwd=state.workdir,
        model=MODELS.get(state.model, state.model),
        system_prompt={"type": "preset", "preset": "claude_code"},
        allowed_tools=SAFE_TOOLS,
        permission_mode="default",
        can_use_tool=can_use_tool,
        env=env,
        resume=resume,
        stderr=show_engine_message,
        skills="all",                              # load installed skills
        include_partial_messages=True,              # stream text as it is written
        max_buffer_size=64 * 1024 * 1024,           # the 1 MB default is too small for a screenshot Claude reads
        wait_for_background_agents=True,            # a turn lasts until helpers Claude started report back
        enable_file_checkpointing=True,             # lets /rewind undo edits
        extra_args={"replay-user-messages": None},  # gives each prompt an id to rewind to
    )
    state.session_id = resume
    state.session_cost = 0.0
    state.checkpoints = []
    state.plan = False
    state.running = set()

    async with ClaudeSDKClient(options=options) as client:
        while True:
            try:
                text = await read_user_message()
            except (EOFError, KeyboardInterrupt):
                return QUIT
            if not text:
                continue
            command, _, argument = text.partition(" ")
            command, argument = command.lower(), argument.strip()

            if command in ("/exit", "/quit"):
                return QUIT
            elif command == "/help":
                console.print(Markdown(HELP))
            elif command == "/cost":
                console.print(f"[dim]Session cost so far: ${state.total_cost + state.session_cost:.4f}[/]")
            elif command == "/yolo":
                state.yolo = not state.yolo
                if state.yolo:
                    show_auto_approve_warning()
                else:
                    console.print("[dim]Auto-approve OFF: Claude asks before each edit and command.[/]")
            elif command == "/model":
                if argument in MODELS or argument.startswith("claude-"):
                    state.model = argument
                    await client.set_model(MODELS.get(argument, argument))
                    console.print(f"[dim]Model set to {MODELS.get(argument, argument)}.[/]")
                else:
                    console.print(f"[dim]Current: {state.model}. Options: {', '.join(MODELS)}[/]")
            elif command == "/plan":
                state.plan = not state.plan
                await client.set_permission_mode("plan" if state.plan else "default")
                console.print("[dim]Plan mode ON: Claude will look around and propose a plan, without "
                              "changing anything.[/]" if state.plan else "[dim]Plan mode OFF.[/]")
            elif command == "/context":
                await show_context(client)
            elif command == "/mcp":
                await show_mcp(client)
            elif command == "/rewind":
                if not state.checkpoints:
                    console.print("[dim]Nothing to undo in this conversation yet.[/]")
                    continue
                uuid, prompt = state.checkpoints.pop()
                try:
                    await client.rewind_files(uuid)
                except Exception as problem:
                    state.checkpoints.append((uuid, prompt))
                    console.print(f"[red]Could not rewind: {escape(str(problem))}[/]")
                    continue
                brief = " ".join(prompt.split())[:80]
                console.print(f"[dim]Files are back to how they were before:[/] {escape(brief)}")
                console.print("[dim]Only files Claude edited are restored; effects of commands it ran are not.[/]")
                state.note = (f'[The user undid the file edits made in response to "{brief}". '
                              "Those files are back to their earlier state.]")
            elif command == "/new":
                console.print("[dim]New conversation.[/]")
                return None
            elif command == "/resume":
                chosen = await pick_session()
                if chosen:
                    state.recap = True
                    return chosen
            elif command == "/skills":
                if await skills_command(argument.split()):
                    console.print("[dim]Reloading skills...[/]")
                    return state.session_id
            elif command in ("/sub-agents", "/subagents"):
                if await subagents_command(argument.split()):
                    console.print("[dim]Reloading sub-agents...[/]")
                    return state.session_id
            elif command == "/swarm":
                if argument:
                    await run_turn(client, swarm_prompt(argument))
                else:
                    show_subagents()
                    console.print("[dim]Usage: /swarm <task>. Claude splits the task across helpers that work "
                                  "at the same time. Choose their models with /sub-agents.[/]")
            else:
                # Normal messages, plus /compact, /init and /<skill-name>, go to Claude.
                await run_turn(client, text)


async def main():
    if not os.environ.get("ANTHROPIC_API_KEY"):
        os.environ["ANTHROPIC_API_KEY"] = getpass.getpass("API key: ").strip()

    state.workdir = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.getcwd())
    if "system32" in state.workdir.lower():
        console.print("[red]You're in C:\\Windows\\System32. cd into a project folder first.[/]")
        return

    # The SDK warns that SAFE_TOOLS skip the approval prompt, which is the intent.
    warnings.filterwarnings("ignore", message=".*can_use_tool.*")

    count = len(skills.installed(state.workdir))
    helpers = len(subagents.installed(state.workdir))
    console.print(Panel.fit(
        f"Claude agent  ·  model: [bold]{state.model}[/]  ·  folder: [bold]{escape(state.workdir)}[/]\n"
        f"{count} skill{'' if count == 1 else 's'}  ·  {helpers} sub-agent{'' if helpers == 1 else 's'}"
        f"  ·  type [bold]/help[/] for commands",
        border_style="dark_orange",
    ))
    show_auto_approve_warning()

    resume = None
    while True:
        try:
            resume = await run_session(resume)
        except Exception as problem:
            if resume is None:
                raise
            # A conversation that cannot be reopened should not end the program.
            console.print(f"[red]Could not reopen that conversation ({escape(str(problem))}). "
                          "Starting a new one.[/]")
            resume = None
            continue
        if resume is QUIT:
            break
        state.total_cost += state.session_cost
        if resume and state.recap:
            show_recap(resume)
        state.recap = False

    console.print("Bye.")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
