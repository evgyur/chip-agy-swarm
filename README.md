# chip-agy-swarm

A terminal swarm monitor inspired by AGY. Independent Python implementation with
read-only adapters for Codex and Prime Local. No AGY installation required.

```sh
git clone https://github.com/evgyur/chip-agy-swarm.git
cd chip-agy-swarm
./install
swarm codex  # or swarm prime
```

Run `./install` from this directory. Requires Python 3.11+ with curses, tmux 3.3+ and
a UTF-8 terminal. The optional launchers `swarm codex` and `swarm prime` start
the original CLI in a dedicated tmux server. Alt+B opens the board over the chat.
Prime Local keeps Alt+S for its own native panel. No browser or network service.

For an existing chat run `swarm-board codex` or `swarm-board prime` in another
terminal. Pass a root session ID as the next argument to pin it. Without an ID,
the board uses the runtime session environment variable if present, otherwise
the most recently updated root on opening. With concurrent chats press s to
select from the last 50 local roots. The popup reselects on each open.

1 shows direct agents. Enter opens the selected sender's feed, a shows all,
2 shows the feed and 3 shows the coordination tree with mention counts.
Use arrows or j/k to navigate, PgUp/PgDn to scroll, c/p to switch runtime,
q to close. Esc dismisses a selection or closes the board.

The read-only adapters use local Codex state_5.sqlite and rollout events and
Prime Local session files and inboxes. They omit reasoning and tool payloads.
Encrypted messages may show only routing. Activity is inferred from recorded
events, not process health. The graph counts explicit @mentions, not deliveries.

## Adapters

- [Codex](adapters/codex.py) reads `CODEX_HOME` (default `~/.codex`).
- [Prime](adapters/prime.py) reads `PRIME_AGENT_CODING_AGENT_DIR` (default
  `~/.local/share/prime-local/agent`). Set `SWARM_PRIME_BIN` to change the
  launcher from `prime-local` to another compatible executable.

Both adapters expose `recent()` and `read(session_id=None)`. The board refreshes
every two seconds. It monitors agents started by the host CLI. It cannot
send messages or start workers. Local log formats can change between releases.

The installer creates symlinks in `~/.local/bin`. Keep the checkout in place
and add that directory to PATH. Existing commands are preserved. For a direct
launch use `./swarm-board codex` or `./swarm-board prime`.

Run `python3 -m unittest -v` on Linux with tmux installed. Tests use synthetic
sessions and temporary CLI stubs.
