CLAUDE TERMINAL KIT
===================

What's inside
  chat.py            Plain chat with Claude in the terminal (streaming, markdown, history)
  agent.py           Claude Code style coding agent (reads/edits files, runs commands, asks first)
  1-setup.bat        One-time install (creates a private .venv in this folder)
  2-set-api-key.bat  Saves your API key for your Windows user
  start-chat.bat     Opens the chat
  start-agent.bat    Opens the agent (asks which folder, or drag a folder onto it)
  skills.py          Used by the agent to install and manage skills
  requirements.txt   Package list used by setup

First time
  1. Unzip this folder somewhere permanent, e.g. C:\Claude-Terminal-Kit
     (not inside the zip preview, and not in Downloads if you clean that out).
  2. Double-click 1-setup.bat
  3. Double-click 2-set-api-key.bat and paste your key
  4. Double-click start-chat.bat or start-agent.bat

Commands (type inside chat or agent)
  /help                          list commands
  /model fable|opus|sonnet|haiku switch model (Sonnet is the default and cheapest of the big ones)
  /model claude-...              any full model ID also works
  /exit                          quit
  """                            on its own line starts/ends a multi-line paste

  Chat only:   /new  /system <text>  /usage

  Agent only:
  /new                           start a fresh conversation
  /resume                        pick up an earlier conversation in the same folder
  /compact                       shrink a long conversation to free up room
  /context                       show how full the conversation is
  /cost                          what this session has cost so far
  /plan                          plan mode: Claude proposes a plan and changes nothing until you approve
  /rewind                        undo the file edits from Claude's last turn (repeat to go further back)
  /init                          have Claude write a CLAUDE.md for the folder (notes it reads at every start)
  /mcp                           list connected tool servers
  /yolo                          stop asking before edits and commands; careful
  Ctrl+C                         stops the reply Claude is working on

Skills (agent only)
  A skill is a folder with a SKILL.md file: instructions Claude follows for one kind of task.
  /skills                        list installed skills
  /skills install <source>       source can be:
                                   a GitHub link     https://github.com/anthropics/skills
                                   one folder in it  https://github.com/anthropics/skills/tree/main/skills/pdf
                                   owner/repo        anthropics/skills
                                   a folder or .zip  C:\Downloads\my-skill.zip
                                 You see what is inside and confirm before anything is installed.
  /skills remove <name>          uninstall one
  /skills new <name>             create a blank skill to fill in
  /<skill-name>                  run a skill yourself; Claude also uses them on its own when they fit

  Skills are kept in C:\Users\<you>\.claude\skills, the same folder Claude Code uses,
  so a skill installed in one works in the other. A project can also carry its own
  in <project>\.claude\skills. Installing from GitHub needs git (https://git-scm.com).
  Only install skills you trust: Claude follows them, and they can include scripts.

Agent approvals
  y = allow once   a = always allow that tool this session   n = deny (then say why)
  Edits show a diff of what will change before you answer.

Using a different key for one session
  Open CMD in this folder and run:
    set ANTHROPIC_API_KEY=sk-ant-...otherkey
    .venv\Scripts\python.exe chat.py
  That only affects that window.

Billing notes
  Both tools use the Claude API, not Claude Code. Promotional API credit works for them
  when it covers "API" (chat) and "Agent SDK" (agent). Claude Code itself needs
  regular purchased credits. Fable and Opus cost much more per message than Sonnet.

Troubleshooting
  "Python was not found"      install Python from python.org, tick "Add python.exe to PATH"
  "Credit balance too low"    the key's Console org has no credit that covers this use
  "API key was rejected"      run 2-set-api-key.bat again, then open a NEW window
  Moved the folder?           run 1-setup.bat again
