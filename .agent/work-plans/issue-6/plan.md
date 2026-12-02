# Plan: test_echo_and_shutdown can hang forever: LaunchSession.run() does not return after a short-lived process exits

## Issue

https://github.com/rolker/ros2launch_session/issues/6

## Context

`LaunchSession.run()` starts `on_ready` on a daemon thread, then runs
`LaunchService.run(shutdown_when_idle=...)` on the main thread. `_run_callback`
always ends with `self.shutdown()`, which calls `LaunchService.shutdown()` from that
second thread. One full-workspace test run hung 8+ hours in `test_echo_and_shutdown`
(evidence: `/home/roland/project11/underlay/log/test_2026-12-01_22-26-39/ros2launch_session/`).

**Root cause (plan review, reproduced about 1 in 5 runs, jazzy launch 3.4.13):** a
cross-thread `LaunchService.shutdown()` takes `__loop_from_run_thread_lock`, then
`_shutdown()` -> `emit_event()` blocks on `future.result()` waiting for the loop. If the
loop has already decided to exit (idle), its `_prepare_run_loop` `finally` waits for the
same lock and never runs the coroutine. Deadlock. Borrowed mode (`from_service`) calls
the same function from the caller's thread and has the same exposure. A second hole: a
`shutdown()` before the loop starts is a silent no-op (`__loop_from_run_thread is None`),
which hangs `run(shutdown_when_idle=False)`.

**Direction (owner, plan checkpoint): non-blocking request.** `LaunchSession.shutdown()`
never calls `LaunchService.shutdown()` or `emit_event()`, never takes the service lock
and never waits on the loop. It returns before the event is processed (README says so).

## Design of the hand-over (checked against `/opt/ros/jazzy/.../launch/` 3.4.13)

Public API used, all verified in the installed code:
- `LaunchService.event_loop` (plain attribute read, no lock; `None` when not running),
  `LaunchService.context`, `LaunchContext.is_shutdown`, `LaunchContext.emit_event_sync()`
  (`put_nowait` on the context's queue, no await, no lock),
  `launch.events.Shutdown(reason=..., due_to_sigint=False)`,
  `launch.actions.OpaqueFunction`, `launch.actions.EmitEvent` (itself calls `emit_event_sync`).
- Stdlib: `loop.call_soon_threadsafe()` (does not wait; raises `RuntimeError` on a closed loop).
- No private attribute is needed. (Upstream's own `force_sync` path does the same
  `emit_event_sync(Shutdown)`; the Shutdown event's built-in handler `__on_shutdown`
  sets `__shutting_down`, so queuing the event is sufficient.)

Session state: `_lock = threading.Lock()` (held only for flag changes, never across a
call into launch), `_started`, `_shutdown_requested`.

- **`shutdown()`**: `with _lock:` if not `_started`: set `_shutdown_requested = True`, return.
  Else read `loop = service.event_loop`; if `None` (run finished or service stopped): return.
  Otherwise `try: loop.call_soon_threadsafe(self._emit_shutdown, loop)` and ignore
  `RuntimeError` (loop closed).
- **`_emit_shutdown(loop)`** (runs on the loop thread): return if `service.event_loop is not loop`
  (loop ended meanwhile; this also stops a stale callback acting in a later run on the
  reused default loop) or `context.is_shutdown`; else `context.emit_event_sync(Shutdown(...))`.
  Queued event makes `_is_idle()` false, so a loop not yet exited processes it; a loop
  already past the exit decision simply never reads it, which is fine (it is exiting).
- **Start hook (owned mode only)**: an `OpaqueFunction` first in the wrapped description.
  It runs on the loop thread when the loop starts processing; `with _lock:` sets
  `_started = True`, reads `_shutdown_requested`, and returns `[EmitEvent(Shutdown(...))]`
  if set (returned as an action, so no un-awaited coroutine, review finding 4). Reading the
  flag and setting `_started` in one lock hold makes a request before start impossible to
  lose; a request before start means no process starts (ExecuteProcess skips launch once
  `context.is_shutdown`).
- **Borrowed mode** (`from_service`): in scope, same exposure. `_started = True` from
  creation, no start hook (the shared wrapper takes a flag), so `shutdown()` goes straight
  to the loop hand-over; if the caller's service is not running it does nothing, as today.
  No remembered request that could fire later or stay forever.

## Approach

Every command that runs this package's tests is `timeout -k 10 <s> ./test.sh ...` or
`timeout -k 10 <s> python3 -m pytest ...` run through the package worktree's `env.sh`;
loops also have a total bound. Counted parallelism only (`-j 4` style), never bare.

1. **Hang guard (`test/conftest.py`)** - session-scoped fixture dups the real stderr fd
   once, with global capture suspended: `capman = config.pluginmanager.getplugin(
   'capturemanager')`; `with capman.global_and_fixture_disabled(): fd = os.dup(2)`. An
   autouse function fixture calls `faulthandler.dump_traceback_later(limit, exit=True,
   file=<that fd>)` and cancels after the test. Limit 30 s, or a registered marker
   `hang_limit(seconds)` for the loop tests (marker registered in `pytest_configure`).
   Weighing: pytest's `faulthandler_timeout` ini option is zero code and writes to the real
   stderr, but dumps once and never ends the process, so a hang still blocks colcon for
   hours (the actual failure); it also shares faulthandler's single timer, so a fixture
   arming it replaces pytest's dump. The fixture ends the run. What colcon sees: pytest
   exits rc 1 after about 30 s, stacks in the package's stderr log, no junit XML for that
   package (a failed package, not a hung one). **Show it works**: a temporary deliberately
   hung test (`threading.Event().wait()`) run under `timeout -k 10 60`, with `2>file`,
   confirms the stacks are in the file and rc != 0; remove the temp test.
2. **Reproduce, short and bounded** - scratchpad script (not committed) runs
   `test_echo_and_shutdown` as separate processes, each under `timeout -k 5 20` (a pass
   takes ~2 s), stops after 3 hangs or 20 runs, and the whole script runs under
   `timeout -k 10 300`. Post a signed comment on issue #6: counts, rate, the two-thread
   stack (expected: callback thread in `LaunchService.shutdown` -> `emit_event` future, main
   thread in `_prepare_run_loop` finally waiting on the lock). A different stack: stop and
   ask the owner. No repro in 20: say so, still make the fix (the before-start hole is
   demonstrable by test), claim nothing about the original hang.
3. **Regression tests first, shown failing** (`test/test_launch_session.py`), then run
   against the unfixed code, each under `timeout -k 10 120`, and record they fail (guard
   exit or assertion):
   - before-start, deterministic: `session.shutdown()` on the main thread, then `run()` of
     `sleep 60` with `shutdown_when_idle=False`, no callback; must return in seconds.
     Fails on unfixed code by construction (no-op, hangs).
   - same, `shutdown_when_idle=True` plus `sleep 60`: returns promptly, `sleep` never started.
   - deadlock loop: 20 sessions of `echo` (callback waits for output) with
     `shutdown_when_idle=True`, `hang_limit(90)`. Statistical on unfixed code (~20 %/run, so
     20 runs miss with p ~0.01); run it up to 3 times against the unfixed code and report.
   - idempotence: `shutdown()` twice from the callback, and after `run()` returned (no-op,
     no raise, no hang).
   - borrowed: `from_service` on a service running on a thread, with the caller thread
     calling `session.shutdown()` after the process exits, repeated 10 times; and
     `shutdown()` on a borrowed session whose service is not running returns at once.
4. **Fix `launch_session.py`** as in Design above
   race by leaving `_run_callback` as is (it now cannot block).
5. **Docs** - `run()` and `shutdown()` docstrings and README line 104 (currently "thread-safe,
   idempotent"): say `shutdown()` is thread-safe and idempotent, returns before the event is
   processed (use `run()`'s return or `wait_for_shutdown()` to know it finished), is remembered
   if called before `run()` starts the loop, and does nothing in a borrowed session whose
   service is not running.
6. **Verify, bounded** - `timeout -k 10 300 ./test.sh` (flake8/pep257/copyright included),
   then the step 2 script against the fixed code (same bounds), counts reported on the PR.

## Files to Change

| File | Change |
|------|--------|
| `test/conftest.py` | new: hang guard (real-stderr dump, `exit=True`), `hang_limit` marker |
| `ros2launch_session/launch_session.py` | lock/flags, non-blocking `shutdown()`, loop-side `_emit_shutdown`, start hook for owned mode |
| `test/test_launch_session.py` | regression tests above |
| `README.md` | line 104 and the shutdown paragraphs |

## Prior Art

Upstream `LaunchService.shutdown()` and `_shutdown(force_sync=True)` show the
`emit_event_sync(Shutdown)` pattern; reused, not re-implemented. `launch_testing`'s
`_RunnerWorker` (4-handler pattern) already taken. Timeout: pytest `faulthandler_timeout`
and `pytest-timeout` (not installed; rosdep key exists) weighed in step 1; neither
does both (dump to real stderr and end the process) without extra setup. The owner asked only for a
search of ros2/launch for this deadlock, done separately by the host; no upstream report is planned.

## Serves

none (project has no goals or design document written down).

## Design Picture

No change to the design picture (the project has no design document).

## Principles Self-Check

| Principle | Consideration |
|---|---|
| Only what's needed | One lock, two flags, one hook; no new dependency. |
| Test what breaks | Tests fail on the unfixed code first; hang guard proven to reach stderr. |
| Verify before claiming | Hand-over checked in the installed launch code; reproduction stack recorded before the fix. |

## ADR Compliance

| ADR | Triggered | How addressed |
|---|---|---|
| ADR-0009 (Python packages) | No | No new dependency. |

## Consequences

| If we change... | Also update... | Included in plan? |
|---|---|---|
| `shutdown()` now asynchronous | docstrings, README line 104, callers expecting the event processed on return | Yes (step 5); no other callers in this repo |
| runner-side time limit | agent_workspace#643 | No, separate issue |

## Open Questions

- Callers that relied on `shutdown()` returning after the Shutdown event is queued
  (rather than just requested) in borrowed mode: none known; owner to confirm.
- Guard limit 30 s default on a slow machine: one constant in `conftest.py`.

## Estimated Scope

Single PR.
