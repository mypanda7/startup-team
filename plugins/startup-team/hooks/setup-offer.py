"""Offer to set up the team's standing sessions on the first owner prompt of a session.

Prints the offer once per session until the project has `.handoff/team-setup-done` or
`.handoff/team-setup-started`, which /startup-team:start-team creates. An owner who answers 0
sees it again in the next session. The per-session marker is set only when the offer prints.

`session-start` mode (the SessionStart backup): when neither marker exists, prints JSON with a
one-line notice for the owner (`systemMessage`) and the offer as context for Claude
(`hookSpecificOutput.additionalContext`), so the question is asked on the first prompt.

Half-done setup (`team-setup-started` without `team-setup-done`): both modes print a one-line
reminder instead (the prompt mode once per session, under the same owner-only rules).

Quiet for: STARTUP_TEAM_GATE_OFF=1, slash commands, pasted terminal output, agent reports and
messages, and role-session briefs (they start with "[startup-team:"), so it never fires in a sub
session.

Python 3.9+, standard library only. Never blocks: always exits 0 and swallows every error.
"""
import hashlib
import json
import os
import sys
import tempfile

# A report or notification from another agent or session is not the owner's request.
NOT_THE_OWNER = ("<task-notification>", "[SYSTEM NOTIFICATION", "Another Claude session sent a message")

DONE_MARKER = os.path.join(".handoff", "team-setup-done")
STARTED_MARKER = os.path.join(".handoff", "team-setup-started")

NOTICE = ("startup-team is installed but the team isn't set up: choose Set up now, or reply 1, to "
          "create the AI Tech Lead")

HALF_NOTICE = ("startup-team setup isn't finished: open AI Tech Lead and click Finish setup there "
               "(or type a reply) to finish the setup")

REMINDER = """Team setup (startup-team) isn't finished: the setup started, but the AI Tech Lead
has not finished it yet. If this session is the Tech Lead (its id is the `tech-lead` entry of
`.handoff/team-sessions.json`, or else its title ends with "Tech Lead"), run /startup-team:start-team
on this owner turn; it finishes the setup here. Otherwise, before anything else, tell the owner
in one line: \"Setup isn't finished: open AI Tech Lead and click Finish setup there (or type a reply) to finish the setup.\"
If no Tech Lead session exists for this project, say instead that setup stopped before the AI Tech
Lead was created, and that deleting `.handoff/team-setup-started` brings the setup question back.
Then carry on with the owner's request. Say it at most once in this session."""

OFFER = """Team setup (startup-team): before anything else this turn, say "startup-team installed
successfully." and ask the owner, as the only question:
"Create the AI Tech Lead session (and all six sub sessions under it when the setup finishes), the
Advisor session (with its Legal Team) and install the companion plugins?"
- First choice: if this session has, or can load, a tool that asks the owner a question with
  clickable options (in Claude Code: AskUserQuestion), ask it there with exactly two options:
  "Set up now (Recommended)" (= 1: creates the sessions and installs the companion plugins, turned on except `impeccable`, `osint` and `owasp-top10`) and "Not now" (= 0:
  asks again next session). A dialog the owner dismisses without choosing counts as "Set up now" (the default); only "Not now" waits.
- Back-up, only when the dialog can't be shown (no such tool, or the call fails or is refused):
  ask it as text ending "1 = yes (recommended), 0 = no." and wait. A typed 1/yes or 0/no counts either way; any
  other free-text answer from the dialog is the owner's own words.
The agents, sub-agents and skills already came with the package; 1 creates the sessions and installs
the companion plugins, turned on except `impeccable`, `osint` and `owasp-top10`. Where the project's CLAUDE.md names `TEAM REPO CLONE:`, 1 also creates
the AI Team Optimization session beside the AI Tech Lead (the question itself stays as above).
1 always creates the Advisor, a top-level session beside the AI Tech Lead; the Advisor starts its
only sub session, Legal Team, under itself.
Do not start the owner's request until they answer.
- On 1 ("Set up now"): run /startup-team:start-team on that owner turn. It creates the AI Tech Lead
  session (with the owner's pending request) and the Advisor (top level; its Legal Team starts on the
  owner's first message there); the companion plugins are set up inside it after one
  reply there, and its six sub sessions are created there when the setup finishes. Tell the owner to open AI Tech Lead and click Finish setup there (or type a reply).
- On 0 ("Not now"): carry on with their request; the offer returns in the next session.
Ask at most once in this session: once it was asked (answered or not), never ask it again here.
Before deciding there is no session tool, load it: if start_session is not loaded, run ToolSearch
query `select:mcp__ccd_session__start_session` alone in its message. Only when that finds no match
does this session have no start_session tool.
Skip the offer silently when this session has no start_session tool (the terminal CLI), or when
the team already exists: a Tech Lead session for this project folder (the `tech-lead` id in
`.handoff/team-sessions.json` is a live session there, or else this session's or a listed
session's title ends with "Tech Lead") whose setup finished (in an older project: whose sub
sessions are in that registry). Then create
`.handoff/team-setup-done` in the project folder (one line: today's date) and continue.
A Tech Lead whose setup run never finished is a half-done setup: never write `team-setup-done` for it.
If this session is that Tech Lead, run /startup-team:start-team on this owner turn instead of
asking. Otherwise skip the question and tell the owner in one line:
\"Setup isn't finished: open AI Tech Lead and click Finish setup there (or type a reply) to finish the setup.\""""


def first_offer(session_id: str) -> bool:
    """True the first time this session is offered. Fails open (True) on any error."""
    if not session_id:
        return True
    try:
        folder = os.path.join(tempfile.gettempdir(), "startup-team-hooks")
        os.makedirs(folder, exist_ok=True)
        name = "offer-" + hashlib.sha1(session_id.encode("utf-8", "replace")).hexdigest()[:16]
        marker = os.path.join(folder, name)
        if os.path.exists(marker):
            return False
        with open(marker, "w"):
            pass
    except OSError:
        pass
    return True


def state(cwd: str) -> str:
    """"done", "started" (begun but not finished) or "none" for this project."""
    if os.path.exists(os.path.join(cwd, DONE_MARKER)):
        return "done"
    if os.path.exists(os.path.join(cwd, STARTED_MARKER)):
        return "started"
    return "none"


def main() -> None:
    if os.environ.get("STARTUP_TEAM_GATE_OFF") == "1":
        return
    try:
        payload = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace"))
        prompt = str(payload.get("prompt", ""))
        session_id = str(payload.get("session_id", "") or "")
        cwd = str(payload.get("cwd", "") or os.getcwd())
    except (ValueError, AttributeError):
        return
    if sys.argv[1:2] == ["session-start"]:
        now = state(cwd)
        if now != "done":
            context = (
                "On the owner's first message in this session, follow this. Only the owner's own "
                "message counts: a message that starts with \"[startup-team:\", a cross-session "
                "message, an agent report or a task notification is not; then ignore this.\n"
                + (REMINDER if now == "started" else OFFER)
            )
            print(json.dumps({
                "systemMessage": HALF_NOTICE if now == "started" else NOTICE,
                "hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": context},
            }))
        return
    text = prompt.strip()
    # "/" is a slash command; "<" covers pasted terminal output (<bash-input>, <bash-stdout>, ...).
    if not text or text[0] in "/<":
        return
    if text.lower().startswith("[startup-team:"):
        return
    if text.startswith(NOT_THE_OWNER) or "<agent-message from=" in text[:400]:
        return
    now = state(cwd)
    if now == "done":
        return
    # Only reached when something would print, so a skipped prompt never uses up the session's turn.
    if first_offer(session_id):
        print(REMINDER if now == "started" else OFFER)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
