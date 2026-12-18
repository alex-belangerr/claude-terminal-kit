CLAUDE TERMINAL KIT
===================

A Claude Code style coding agent for the Windows terminal. It reads, edits and
creates files and runs commands in a folder you choose.

WARNING: AUTO-APPROVE IS ON BY DEFAULT
  Claude edits, creates and deletes files and runs commands WITHOUT asking first.
  It can make mistakes, and commands it runs can reach outside the folder you chose.
  Use it on work you have backed up or keep under git. Type /yolo inside the agent
  to make it ask before every change. You use this at your own risk.

What's inside
  start.bat          The only file you run. Sets up, asks for your key, starts the agent.
  agent.py           The agent
  skills.py          Used by the agent to install and manage skills
  subagents.py       Used by the agent to manage sub-agents and their models
  requirements.txt   Package list used by setup

Getting started
  1. Put this folder somewhere permanent, e.g. C:\Claude-Terminal-Kit
     (not inside a zip preview, and not in Downloads if you clean that out).
  2. Double-click start.bat

  The first run installs what it needs (about a minute) and asks for your
  Claude Console API key. After that it goes straight to asking which folder
  Claude should work in. You need Python from python.org installed, with
  "Add python.exe to PATH" ticked.

Ways to start
  start.bat                      asks which folder to work in
  start.bat C:\dev\myproject     works in that folder
  drag a folder onto start.bat   same thing
  start.bat --key                replace the saved API key

Commands (type inside the agent)
  /help                          list commands
  /model fable|opus|sonnet|haiku switch model (Sonnet is the default and cheapest of the big ones)
  /model claude-...              any full model ID also works
  /new                           start a fresh conversation
  /resume                        pick up an earlier conversation in the same folder
  /compact                       shrink a long conversation to free up room
  /context                       show how full the conversation is
  /cost                          what this session has cost so far
  /plan                          plan mode: Claude proposes a plan and changes nothing until you approve
  /rewind                        undo the file edits from Claude's last turn (repeat to go further back)
  /init                          have Claude write a CLAUDE.md for the folder (notes it reads at every start)
  /mcp                           list connected tool servers
  /yolo                          auto-approve on/off (starts ON: no asking before edits and commands)
  /exit                          quit
  """                            on its own line starts/ends a multi-line paste
  Ctrl+C                         stops the reply Claude is working on

Skills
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

Sub-agents
  A sub-agent is a helper that Claude hands part of a job to. Each one can run on its own
  model, so cheap work can go to Haiku while the hard parts go to Opus or Fable.
  /sub-agents                        list sub-agents and the model each one uses
  /sub-agents new <name> [model]     create one, e.g. /sub-agents new researcher haiku
                                     (it asks what the sub-agent is for)
  /sub-agents model <name> <model>   change its model: fable, opus, sonnet, haiku or a full
                                     model ID. "default" stops choosing one for it.
  /sub-agents default <model>        the model for sub-agents that have none of their own, and
                                     for Claude's built-in general-purpose helper. "off" clears
                                     it, and they go back to the conversation's model.
  /sub-agents remove <name>          delete one
  /swarm <task>                      Claude splits the task into parts and runs several
                                     sub-agents on them at the same time, each on its own model

  Claude also uses sub-agents on its own when their description fits the work. When it starts
  one you see which it is and its model, e.g.  Agent researcher (haiku): scan the tests
  A turn lasts until every sub-agent has reported back. Ctrl+C stops them as well.

  Each sub-agent is a text file in C:\Users\<you>\.claude\agents, the same folder Claude Code
  uses, so they work in both. Open the file to give a sub-agent fuller instructions. A project
  can also carry its own in <project>\.claude\agents. A swarm costs more than one agent doing
  the same job, since every sub-agent reads its own share of the files.

Approvals (when auto-approve is off)
  y = allow once   a = always allow that tool this session   n = deny (then say why)
  Edits show a diff of what will change before you answer.

Using a different key for one session
  Open CMD in this folder and run:
    set ANTHROPIC_API_KEY=sk-ant-...otherkey
    start.bat
  That only affects that window.

Billing notes
  The agent uses the Claude API through the Agent SDK, not Claude Code. Promotional
  API credit works when it covers "Agent SDK". Fable and Opus cost much more per
  message than Sonnet. Sub-agents are billed at the rate of the model each one runs on.

Troubleshooting
  "Python was not found"      install Python from python.org, tick "Add python.exe to PATH"
  "Credit balance too low"    the key's Console org has no credit that covers this use
  "API key was rejected"      run start.bat --key and paste the key again
  Moved the folder?           just run start.bat; it repairs its setup by itself
