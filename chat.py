"""
Claude terminal chat (uses the Claude API directly).

Setup (once):
    pip install anthropic rich

Run:
    python chat.py

The API key is read from the ANTHROPIC_API_KEY environment variable.
If it is not set, the script asks for it.
"""

import os
import sys
import getpass

try:
    import anthropic
    from rich.console import Console
    from rich.live import Live
    from rich.markdown import Markdown
    from rich.panel import Panel
except ImportError:
    print("Missing packages. Run:  pip install anthropic rich")
    sys.exit(1)

MODELS = {
    "fable": "claude-fable-5-2",
    "opus": "claude-opus-5-5",
    "sonnet": "claude-sonnet-5-5",
    "haiku": "claude-haiku-5-5",
}
DEFAULT_MODEL = "sonnet"
MAX_TOKENS = 8192
SYSTEM_PROMPT = "You are Claude, a helpful assistant chatting in a terminal."

HELP = """
**Commands**
- `/new` start a new conversation
- `/model fable|opus|sonnet|haiku` switch model (or paste a full model ID like claude-fable-5-2)
- `/system <text>` set a system prompt (also starts a new conversation)
- `/usage` show tokens used this session
- `/exit` quit (Ctrl+D or Ctrl+Z then Enter also work)
- `\"\"\"` on its own line starts and ends a multi-line message (for pasting code)
- Ctrl+C while Claude is typing stops the reply
"""

console = Console()


def read_user_message():
    """Read one message. Supports multi-line input between triple quotes."""
    first = console.input("[bold green]You ›[/] ")
    if first.strip() != '"""':
        return first
    lines = []
    while True:
        line = input()
        if line.strip() == '"""':
            break
        lines.append(line)
    return "\n".join(lines)


def main():
    key = os.environ.get("ANTHROPIC_API_KEY") or getpass.getpass("API key: ").strip()
    client = anthropic.Anthropic(api_key=key)

    model_name = DEFAULT_MODEL
    system = SYSTEM_PROMPT
    history = []
    used_in = used_out = 0

    console.print(Panel.fit(
        f"Claude chat  ·  model: [bold]{model_name}[/]  ·  type [bold]/help[/] for commands",
        border_style="dark_orange",
    ))

    while True:
        try:
            text = read_user_message()
        except (EOFError, KeyboardInterrupt):
            console.print("\nBye.")
            break

        cmd = text.strip()
        if not cmd:
            continue

        # ---- commands ----
        if cmd in ("/exit", "/quit"):
            break
        if cmd == "/help":
            console.print(Markdown(HELP))
            continue
        if cmd == "/new":
            history = []
            console.print("[dim]New conversation.[/]")
            continue
        if cmd.startswith("/model"):
            parts = cmd.split()
            if len(parts) == 2 and (parts[1] in MODELS or parts[1].startswith("claude-")):
                model_name = parts[1]
                console.print(f"[dim]Model set to {MODELS.get(model_name, model_name)}.[/]")
            else:
                console.print(f"[dim]Current: {model_name}. Options: {', '.join(MODELS)}[/]")
            continue
        if cmd.startswith("/system"):
            system = cmd[len("/system"):].strip() or SYSTEM_PROMPT
            history = []
            console.print("[dim]System prompt set. New conversation started.[/]")
            continue
        if cmd == "/usage":
            console.print(f"[dim]Session tokens: {used_in:,} in, {used_out:,} out[/]")
            continue

        # ---- send message ----
        history.append({"role": "user", "content": text})
        reply = ""
        console.print("[bold dark_orange]Claude ›[/]")
        try:
            with client.messages.stream(
                model=MODELS.get(model_name, model_name),
                max_tokens=MAX_TOKENS,
                system=system,
                messages=history,
            ) as stream, Live(Markdown(""), console=console, refresh_per_second=12,
                              vertical_overflow="visible") as live:
                try:
                    for chunk in stream.text_stream:
                        reply += chunk
                        live.update(Markdown(reply))
                except KeyboardInterrupt:
                    reply += "\n\n*[stopped]*"
                    live.update(Markdown(reply))
                else:
                    final = stream.get_final_message()
                    used_in += final.usage.input_tokens
                    used_out += final.usage.output_tokens
        except anthropic.AuthenticationError:
            history.pop()
            console.print("[red]That API key was rejected. Check ANTHROPIC_API_KEY.[/]")
            continue
        except anthropic.APIStatusError as e:
            history.pop()
            msg = getattr(e, "message", str(e))
            console.print(f"[red]API error {e.status_code}: {msg}[/]")
            continue
        except anthropic.APIConnectionError:
            history.pop()
            console.print("[red]Could not reach the API. Check your internet connection.[/]")
            continue

        if reply.strip():
            history.append({"role": "assistant", "content": reply})
        else:
            history.pop()
        console.print()


if __name__ == "__main__":
    main()
