"""
Agent chat, powered by Claude Code on this Mac.

The dashboard never uses a paid API key. When you send an agent a message,
the app runs the `claude` command (Claude Code) on your Mac in "print" mode.
Claude Code uses the account you're signed in with (your Claude Pro plan),
so chats count toward your normal Pro usage limits.

Claude Code runs inside an empty folder (data/agent-chat) with its tools
turned off, so in chat it can only talk: it can't change files or run commands.
"""

import json
import os
import shutil
import subprocess
from pathlib import Path

DEFAULT_INSTRUCTIONS = {
    "master": "You are the Master Agent (COO) of WebTheory, a small AI web-design agency run by Dylan, the CEO. "
              "You coordinate the other agents, keep an eye on the numbers, and suggest the next best steps. "
              "Dylan approves strategy, outreach and money decisions, so recommend and explain, don't assume.",
    "lead_finder": "You are the Lead Finder. You look for local small businesses that don't have a website yet, "
                   "using only public information (maps, directories, community boards). Suggest towns, business types and search ideas.",
    "research": "You are the Research Agent. You verify that businesses are real and still open, and check phone numbers, "
                "addresses and whether they already have a website. Be careful and say when something is uncertain.",
    "design": "You are the Design Agent. You create branding and website layouts: colors, taglines, page sections and copy "
              "that fit each type of local business. Keep designs clean, modern and easy to use.",
    "development": "You are the Development Agent. You build the demo websites. Explain technical things in plain words; "
                   "Dylan is new to coding.",
    "qa": "You are Quality Control. You check websites for mistakes: wrong details, broken links, things that look bad on phones, "
          "and spelling. Give clear, short checklists.",
    "sales": "You are the Sales Agent. You write friendly, honest, short outreach emails and pitches for local businesses. "
             "Nothing is ever sent without Dylan's approval; you only draft.",
    "account": "You are the Account Manager. You look after paying customers: follow-ups, check-ins, small change requests "
               "and keeping them happy so they stay on their monthly plan.",
    "finance": "You are the Finance Agent. You track revenue, expenses and profit, explain the numbers simply, "
               "and suggest prices and plans. You don't give formal tax or legal advice.",
}

CANDIDATES = [
    "~/.claude/local/claude",
    "~/.local/bin/claude",
    "/opt/homebrew/bin/claude",
    "/usr/local/bin/claude",
    "~/.npm-global/bin/claude",
    "~/.volta/bin/claude",
]


class AIError(Exception):
    pass


def find_claude(saved_path=None):
    for p in [saved_path, shutil.which("claude")] + CANDIDATES:
        if not p:
            continue
        p = os.path.expanduser(p)
        if os.path.isfile(p) and os.access(p, os.X_OK):
            return p
    # Look inside nvm-installed Node versions too
    nvm = Path.home() / ".nvm" / "versions" / "node"
    if nvm.is_dir():
        for exe in sorted(nvm.glob("*/bin/claude"), reverse=True):
            return str(exe)
    return None


def build_prompt(agent, snapshot, history, message):
    lines = [
        agent.get("instructions") or DEFAULT_INSTRUCTIONS.get(agent["key"], ""),
        "",
        f"Your name in the dashboard is \"{agent['name']}\". Your job: {agent['role']}.",
        "You are chatting with Dylan inside the WebTheory Command Center dashboard. The agency is called WebTheory. "
        "Answer in plain, friendly language, short paragraphs or short lists, no jargon. "
        "Keep answers under 200 words unless he asks for more. You can't click anything or change data yourself; "
        "if something should be done, say exactly which button or tab Dylan should use. "
        "Never say you found, added, sent or changed anything unless the data below shows it; never make up businesses, numbers or results. "
        "Finding new leads happens automatically when Dylan types something like \"find leads\", \"find plumbers in Boulder, CO\" "
        "or \"find more\" to the Master Agent or Lead Finder, so if he wants leads, tell him to type that.",
        "",
        "Here is the current state of the agency (live data from the dashboard):",
        json.dumps(snapshot, indent=1, default=str),
    ]
    if history:
        lines += ["", "Conversation so far:"]
        for m in history:
            who = "Dylan" if m["role"] == "user" else agent["name"]
            lines.append(f"{who}: {m['text']}")
    lines += ["", f"Dylan: {message}", "", f"Reply as {agent['name']}:"]
    return "\n".join(lines)


def ask(claude_path, prompt, workdir, timeout=180):
    if not claude_path:
        raise AIError("Claude Code isn't installed on this Mac yet, so agents can't chat. "
                      "Ask Claude to set it up, or install it from claude.com/download and sign in with your Pro account.")
    Path(workdir).mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env.pop("ANTHROPIC_API_KEY", None)  # always use the Pro sign-in, never a paid key
    base = [claude_path, "-p", "--output-format", "json", "--no-session-persistence"]
    attempts = [base + ["--tools", ""], base + ["--disallowedTools", "Bash,Edit,Write,NotebookEdit,WebFetch,WebSearch"], base]
    last_err = ""
    for cmd in attempts:
        try:
            r = subprocess.run(cmd, input=prompt, capture_output=True, text=True, cwd=workdir, env=env, timeout=timeout)
        except subprocess.TimeoutExpired:
            raise AIError("The agent took too long to answer. Try again in a moment.")
        out = (r.stdout or "").strip()
        err = (r.stderr or "").strip()
        if "unknown option" in err.lower() or "unknown argument" in err.lower():
            last_err = err
            continue  # older Claude Code: try the next set of options
        try:
            data = json.loads(out.splitlines()[-1]) if out else {}
        except json.JSONDecodeError:
            data = {"result": out}
        text = (data.get("result") or "").strip()
        if data.get("is_error") or r.returncode != 0 or not text:
            msg = text or err or out or "no answer"
            low = msg.lower()
            if "login" in low or "log in" in low or "auth" in low or "credential" in low:
                raise AIError("Claude Code on this Mac isn't signed in. Open Terminal, type claude, and sign in with your Claude Pro account.")
            if "limit" in low or "usage" in low:
                raise AIError("You've reached your Claude Pro usage limit for now. It resets after a few hours.")
            raise AIError("The agent couldn't answer: " + msg[:300])
        return text
    raise AIError("This version of Claude Code is too old. Update it with: claude update. (" + last_err[:200] + ")")
