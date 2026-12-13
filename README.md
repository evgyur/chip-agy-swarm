# chip-agy-swarm

A read-only terminal board for direct workers in Codex and Prime Local.
Inspired by AGY Swarm. Uses Python 3.11+ with curses, Linux, Bash, tmux 3.3+
and a UTF-8 terminal. No AGY installation, network service or GUI required.

```sh
git clone https://github.com/evgyur/chip-agy-swarm.git
cd chip-agy-swarm
./install
```

Keep this checkout and include `~/.local/bin` in PATH. The installer creates
symlinks and preserves existing commands.

## Open in the chat terminal

| Runtime | Start a chat | Monitor an existing chat from a shell |
| --- | --- | --- |
| [Codex](adapters/codex.py) | `swarm codex` | `swarm-board codex [root-id]` |
| [Prime Local](adapters/prime.py) | `swarm prime` | `swarm-board prime [root-id]` |

**Alt+B** opens the board full-screen in the same tmux client. **Esc** returns
to the chat. The launcher forwards CLI arguments, including resume arguments.
In the launched session an agent with local tmux access can run `swarm show`
to open the same view. Prime's Alt+S remains its own native panel.
This is a tmux overlay. It cannot attach to a chat started outside the launcher.

Each invocation loads one adapter. The popup uses the runtime session ID
if supplied or checks the launcher process's open session files. Ambiguous
matches prompt for a session. Standalone mode defaults to the latest root.
The session picker shows the most recent 50 roots in the selected runtime.

## Screens and controls

The board combines Overview, Roster, Posts and Message. Tall terminals show
the pixel bee. Small windows collapse to the focused pane. Overview counts
worker completions. A worker can handle several tasks.

| Key | Action |
| --- | --- |
| Tab / Shift+Tab | Cycle through visible panes |
| z | Zoom the focused pane or return to the board |
| ↑ ↓, j k, PgUp PgDn, Home End | Move through the roster, posts or message |
| ← → | Step between posts |
| Enter / Space | Toggle the message pane / expand post previews |
| `p` · `/` · `a` | Select a sender / search / clear filters |
| o | Inspect the selected member and their post history |
| f | Follow new posts or hold the current post |
| 0 1 2 / 3 | Focus Overview, Roster, Posts / open the mention graph |
| s / ? | Choose a session / show shortcuts |
| Esc / q | Back / close the board |

## Data and boundaries

Codex uses `CODEX_HOME` (default `~/.codex`), state_5.sqlite and rollouts.
Prime uses `PRIME_AGENT_CODING_AGENT_DIR` (default `~/.local/share/prime-local/agent`),
session files and inboxes. Set `SWARM_PRIME_BIN` to change the Prime executable
from `prime-local`. Each adapter exposes read, recent and resolve.

The board reads local public assistant messages and routed events every two
seconds. It omits reasoning and tool payloads. Encrypted messages can show
routing only. Status comes from events, with five minutes of inactivity
treated as idle during unfinished turns. Graph counts explicit mentions.
The AGY narrator, conversation switching, channels and remote controls require
host APIs. Here member details open local history. No agent is started by
the viewer. The host CLI handles delegation.

Run `python3 -m unittest -v` for layout, navigation and popup tests using
synthetic sessions and temporary CLI stubs.
