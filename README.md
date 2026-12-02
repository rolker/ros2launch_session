# ros2launch_session

Managed ROS 2 launch sessions for reliable startup, monitoring, and shutdown.

## What this is (and isn't)

This is **not** a replacement for launch files. You still write
`_launch.py` files for your packages and use `ros2 launch` as usual.

`ros2launch_session` is a **programmatic wrapper** for when you need to
launch ROS 2 processes from Python code — integration tests, automation
scripts, or AI agents debugging a system — and need more control than
shelling out to `ros2 launch` gives you.

Problems it solves:

- **Zombie processes** — if your test crashes or an agent's session is
  interrupted, child processes get left running. `LaunchSession` guarantees
  cleanup through `launch`'s SIGINT → SIGTERM → SIGKILL escalation.
- **Shutdown ordering** — killing a launch file doesn't always clean up all
  its children. `LaunchSession` manages the full process tree.
- **Readiness detection** — instead of `time.sleep(5)` and hoping a node is
  up, you can `wait_for_startup()` or `wait_for_output('Ready')` and
  proceed as soon as the process is actually ready.

It builds on `launch` and `launch_testing` — no new process management,
just a simpler interface to the machinery that already exists.

## Usage

### Standalone mode

Create a session, pass a callback to run once the launch service is up:

```python
import launch
import launch.actions
from ros2launch_session import LaunchSession

ld = launch.LaunchDescription([
    launch.actions.ExecuteProcess(
        cmd=['ros2', 'run', 'demo_nodes_cpp', 'talker'],
        output='both',
    ),
])

session = LaunchSession(ld)

def on_ready(s):
    # Block until the node is actually publishing
    s.wait_for_output('Publishing', timeout=10, stream='stdout')
    # ... interact with the running system ...
    s.shutdown()

exit_code = session.run(on_ready=on_ready)
```

The `on_ready` callback runs on a background thread while `run()` blocks
the main thread (a `LaunchService` requirement). When the callback returns
or raises, the session shuts down automatically.

In this mode `shutdown()` only asks: it hands a `Shutdown` event to the
launch service's loop and returns before the event is processed. `run()`
returning is what tells you the session has ended. A `shutdown()` made
before `run()` starts the loop is remembered and ends the run as soon as it
starts; processes in the description may still start briefly and are then
stopped.

### External service mode

If you already have a `LaunchService` running (e.g., in a test harness),
you can inject a launch description into it without creating a new one:

```python
import threading

import launch
import launch.actions
from ros2launch_session import LaunchSession

# An existing LaunchService, running on the main thread
ls = launch.LaunchService(noninteractive=True)
ls.include_launch_description(launch.LaunchDescription([]))

ld = launch.LaunchDescription([
    launch.actions.ExecuteProcess(
        cmd=['ros2', 'run', 'demo_nodes_cpp', 'listener'],
        output='both',
    ),
])

# Use from_service() on a worker thread while ls.run() blocks the main thread
def worker():
    try:
        with LaunchSession.from_service(ls, ld) as session:
            session.wait_for_startup('listener')
            # ... interact ...
    finally:
        # Reached even when wait_for_startup() raises, so ls.run() returns
        ls.shutdown()

threading.Thread(target=worker, daemon=True).start()
ls.run(shutdown_when_idle=False)
```

On context exit, if the session started a process, the session's
`shutdown()` is called. That shuts down the whole service, not only this
session's processes. If the session started no process, the context exit
calls nothing.

In this mode `shutdown()` waits until the service has taken the shutdown,
at most `timeout` seconds (default 5), so an `ls.shutdown()` after it, from
the same thread, returns without waiting on the loop. In the example that
holds when the context exit called `shutdown()`, that is when the session
started a process. If `wait_for_startup()` raises and no process of the
session started, the context exit calls nothing; the `finally` still stops
the service, with a bare `ls.shutdown()`. Unless something else (SIGINT, an
exception in the launch loop) is stopping the service at that moment, that
call does not meet the hazard described below. Where that matters, call
`session.shutdown()` yourself before `ls.shutdown()`. If the limit expires
(the service's loop is blocked), it logs a warning and returns; unlike the
`wait_for_*` methods it does not raise.
Called on the service's own loop thread (from an event handler or an
`OpaqueFunction`), it does not wait. If the service is not running, it does
nothing.

Use a `LaunchService` for one run only; create a new one for each run.
Upstream `launch` never resets `context.is_shutdown` after a run, so on a
second run of the same service a session's `shutdown()` sees a service that
is already shutting down and does nothing, and upstream refuses to start
processes on that run anyway.

A bare `LaunchService.shutdown()` called from another thread, without a
session's `shutdown()` before it (or after one whose wait expired), keeps an
upstream `launch` hazard: it can block for good on a loop that is already
leaving. Prefer the session's `shutdown()`. In an owned session's `on_ready`
callback, use `session.shutdown()`, not `session.launch_service.shutdown()`.

## API

| Method | Description |
|--------|-------------|
| `LaunchSession(ld, *, noninteractive=True, debug=False)` | Create a session that owns its own `LaunchService` |
| `run(on_ready=None, *, shutdown_when_idle=True)` | Run the session, blocking until completion |
| `shutdown(*, timeout=5.0)` | Trigger clean shutdown (thread-safe, idempotent). Owned session: returns before the shutdown is processed; `timeout` is ignored. Borrowed session, off the loop thread: waits up to `timeout` seconds (`0` = no wait) for the service to take it, then warns and returns, never raises. A negative, non-finite or non-numeric `timeout` raises |
| `wait_for_startup(process, *, timeout=10)` | Block until a process starts |
| `wait_for_shutdown(process, *, timeout=10)` | Block until a process exits |
| `wait_for_output(expected, *, process=None, timeout=10, stream='stderr')` | Block until output appears |
| `get_proxy(process_action, **kwargs)` | Get a `ProcessProxy` for fine-grained control |
| `LaunchSession.from_service(ls, ld)` | Context manager — borrow an existing `LaunchService` |

The `process` argument in wait methods accepts either a process name (string)
or an `ExecuteProcess` action object.

## License

Apache-2.0
