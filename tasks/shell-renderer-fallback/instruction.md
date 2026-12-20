# Recover a shell that cannot start OpenGL

The desktop shell sometimes aborts while bringing up a surface. It gets launched repeatedly with the same broken renderer, then disappears. A crash reporter can also leave a restart stuck even after the shell has exited.

Repair `/app/launch.sh` and `/app/observe.py`. The interface is `bash /app/launch.sh COMMAND [ARG ...]` from any working directory. COMMAND is the direct shell process; use ordinary CLI programs to simulate it. There is no display or desktop service here.

## Restart policy

- Allow at most four direct launches in total, including the first. Exit 0 and death by SIGINT or SIGTERM are intentional stops, even with a fatal in the log. Other failures normally retry. Numeric exits 130 and 143 are failures, not signals. Return the last child's exit status, or 128 plus the signal number for signal death.
- The first attempt inherits the session environment. If a failed attempt qualifies for graphics recovery, retry with `LIBGL_ALWAYS_SOFTWARE=1` and `GALLIUM_DRIVER=llvmpipe`. Keep these settings for all remaining attempts, including ordinary crash retries. This uses the same four-attempt budget.
- If already in software mode (including an inherited `LIBGL_ALWAYS_SOFTWARE=1`), another qualifying graphics failure is terminal. Preserve inherited settings until a switch is actually needed. Don't touch unrelated settings, write persistent state, or carry a choice across launcher invocations.

## What counts as a graphics failure

Each direct launch starts a new generation. The shell's internal crash handler may re-exec in place, announcing a fresh generation with this exact stderr record:

```
shell: starting UI generation
```

Only this exact stderr record **in the final generation** qualifies a failure for recovery:

```
Failed to initialize graphics backend for OpenGL.
```

A later warning does not cancel it. Match complete byte records separated by LF; a nonempty final fragment at direct process exit is also a record. Never trim whitespace, search inside other messages, consult stdout, or combine fragments from different attempts. Records can span reads and other output may not be UTF-8.

## Process and journal contract

Preserve arguments and stdin. Relay stdout and stderr on their original streams, byte for byte, without adding launcher messages. Forward complete lines while the child is running: it may wait for an acknowledgement on stdin after logging readiness. Drain all data written by the direct process, but do not require pipe EOF from a silent reporter that inherited stderr and may outlive the launcher. No sleeps, desktop probes or changes to the host are needed.
