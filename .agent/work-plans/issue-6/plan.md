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

**Directions (owner).** (1) Non-blocking request: `LaunchSession.shutdown()` hands the
`Shutdown` event to the loop without waiting and without the service lock; owned mode
(`run()`) stays that way and returns before the event is processed (README says so).
(2) Borrowed mode keeps the README pattern (`ls.shutdown()` after the session) working: a
borrowed `shutdown()` called off the loop thread waits, time-limited and lock-free, until
the service has taken the shutdown.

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
  lose; a request before start does NOT keep processes from starting (the hook only queues the event, and the
  description is visited before it is processed): they start briefly and are stopped at once.
- **Owned-mode start hook placement.** `_wrap_launch_description(self, launch_description)` is
  overridden by a real subclass (see below), so its signature stays and the hook is not put
  in it. `run()` includes a separate one-entity `LaunchDescription([hook])` before
  `_wrapped_ld`. All new attributes are set in `_create_borrowed` too (it uses
  `cls.__new__`, no `__init__`).
- **Borrowed mode** (`from_service`): `_started = True` from creation, no start hook, no
  remembered request. `shutdown()`:
  1. `loop = service.event_loop`; `None` -> return (service not running; nothing to wait for).
  2. On the loop thread (`asyncio.get_running_loop() is loop`, `RuntimeError` -> not on it):
     call `_emit_shutdown(loop)` directly and return. It never waits on itself.
  3. Else `loop.call_soon_threadsafe(self._emit_shutdown, loop)` (`RuntimeError` for a closed
     loop -> return). Then poll without any lock, every 2 ms, up to a limit (class constant
     `_SHUTDOWN_WAIT = 5.0` s, keyword `timeout=` on `shutdown()` for borrowed mode), and return as soon as
     `service.context.is_shutdown` is true **or** `service.event_loop is not loop` (the run ended
     first). On expiry: return silently (log a warning through `launch.logging`); never raise,
     never hang, so a `with` exit cannot fail on it.
  The poll takes no session lock and no service lock, so it cannot join the deadlock cycle.

### Why a following `LaunchService.shutdown()` then returns without waiting on the loop

Read in `/opt/ros/jazzy/lib/python3.12/site-packages/launch/launch_service.py` (3.4.13):
- `__on_shutdown` (line 387-390), run on the loop thread when it processes our `Shutdown`:
  `self.__shutting_down = True` then `self.__context._set_is_shutdown(True)`. Our wait ends on the
  second, so the first is already set.
- `_shutdown` (line 395): `if not self.__shutting_down:` guards the whole emit; with the flag
  set it skips `emit_event()` and only repeats the two assignments (lines 412-413). It never blocks.
- `shutdown()` (line 428-433) still takes `__loop_from_run_thread_lock` for that short, non-waiting
  call; the loop's exit path (`_prepare_run_loop` finally, line 223) can take it right after, so
  nothing waits on anything.
If the wait ended because the run ended instead, `__loop_from_run_thread` is `None` and
`shutdown()` returns at once (line 429). The one open case is the 5 s expiry (loop stuck):
a later `ls.shutdown()` has upstream's exposure; documented.

**Checked by running (this plan round):** a scratch prototype (subclass of `LaunchSession`
overriding `shutdown()` with the step 1-3 logic, run via the worktree `env.sh`) on the README
pattern (worker: `from_service`, wait for `echo` to exit, leave the `with`, `ls.shutdown()`;
main thread `ls.run(shutdown_when_idle=False)`), 5 iterations per fresh process, 6 processes
per variant, each under `timeout -k 5 40`: fully non-blocking variant 0 of 6 completed (all hit the
40 s bound; the issue's deadlock); waiting variant 6 of 6 completed, no expiry message.
**Only read, not run:** the loop-thread self-call branch and the closed-loop `RuntimeError`
branch (covered by tests in step 3).

### launch_manager_proto (read-only, not changed)

`/home/roland/project11/simulation/src/unh_marine_simulation/launch_manager_proto/launch_manager_proto/manager.py`:
`_GroupSession(LaunchSession)` overrides `_wrap_launch_description(self, launch_description)`
and is used only as `_GroupSession.from_service(self._service, description)` (line ~324)
inside a `hold()` thread. Its overridden wrapper registers no handlers, so
`session._proc_info.process_names()` stays empty and `from_service`'s `finally` never calls
`session.shutdown()`; the manager's own stop paths call `LaunchService.shutdown()` directly
(`stop_all`, line ~351; `shutdown_if_running`, line ~95) and `emit_event(ShutdownProcess)`.
So the design keeps it working: nothing it calls changes behaviour. Its bare
`LaunchService.shutdown()` from the manager thread keeps upstream's exposure (README says so;
not ours to fix, no change planned there). What a subclass may rely on, kept and tested:
the `_wrap_launch_description(self, launch_description)` signature, `_create_borrowed(launch_service)`
(classmethod, `cls.__new__`, so new state is initialised there), `_proc_info`/`_proc_output`
and `launch_service`. Not promised: private attributes beyond these.

**Owned mode, same exposure?** The callback thread's last act is `shutdown()`, and nothing in the
package calls `LaunchService.shutdown()` afterwards, so no. A user who reaches for
`session.launch_service.shutdown()` after `session.shutdown()` in an `on_ready` callback would hit
it; README says to use `session.shutdown()` only. Owned mode stays per direction 1.

Out of scope and unchanged: `from_service`'s entry `launch_service.emit_event(IncludeLaunchDescription)`
waits on `future.result()` without a bound (ros2/launch#369); a borrowed service that leaves its
loop between scheduling and running it leaves the caller waiting. Not touched here.

## Approach

Every command that runs this package's tests is `timeout -k 10 <s> ./test.sh ...` or
`timeout -k 10 <s> python3 -m pytest ...` run through the package worktree's `env.sh`;
loops also have a total bound. Counted parallelism only (`-j 4` style), never bare.

1. **Hang guard (`test/conftest.py`)** - session-scoped fixture dups the real stderr fd
   once, with global capture suspended (`capman.global_and_fixture_disabled(): fd = os.dup(2)`);
   autouse function fixture calls `faulthandler.dump_traceback_later(limit, exit=True, file=fd)`
   and cancels it after the test. Limit 30 s, or marker `hang_limit(seconds)` (registered in
   `pytest_configure`). pytest's `faulthandler_timeout` is zero code but dumps once and never
   ends the process, and shares faulthandler's single timer. What colcon sees after a guard exit
   (checked by the plan review with `colcon test`): colcon's placeholder `build/<pkg>/pytest.xml`
   survives; pytest's rc 1 is `TESTS_FAILED`, so colcon prints "[ with test failures ]" and
   `--return-code-on-test-failure` exits 1; `colcon test-result` shows one error
   `pytest.missing_result`, not the hung test's name; stacks are in
   `log/latest_test/<pkg>/stderr.log`; later tests do not run. **Show it works**: a temporary
   deliberately hung test (`threading.Event().wait()`) under `timeout -k 10 60` with `2>file`;
   stacks in the file, rc != 0; remove the temp test.
2. **Reproduce, bounded** - scratchpad script (not committed): `test_echo_and_shutdown` as separate
   processes, each `timeout -k 5 20`; stop after 3 hangs or 20 runs; whole script
   `timeout -k 10 300`. Post a signed comment on issue #6 with counts, rate, and the two-thread
   stack. A different stack: stop and ask. No repro: say so, still fix, claim nothing about
   the original hang.
3. **Regression tests first, run against the unfixed code, each under `timeout -k 10 120`, and
   recorded failing** (`test/test_launch_session.py`):
   - before-start, deterministic: `session.shutdown()` on the main thread, then `run()` of `sleep 60`
     with `shutdown_when_idle=False`, no callback; asserts `run()` returns within seconds and the
     process is stopped (rc/exit info; not that it never started). Fails unfixed (no-op, hangs; guard).
   - same with `shutdown_when_idle=True`.
   - deadlock loop: 20 sessions of `echo` (callback waits for output), `hang_limit(90)`. Statistical on
     unfixed code; run up to 3 times unfixed and report the counts; no probability is claimed.
   - idempotence: `shutdown()` twice from the callback, and after `run()` returned (no-op).
   - **README pattern (new), shown to exercise the hazard**: service on the main thread
     (`LaunchService.run()` requires it), worker does `with LaunchSession.from_service(ls, ld)`,
     waits for `echo` to exit, leaves the `with`, then calls `session.shutdown()` explicitly and
     `ls.shutdown()`; repeated 10 times in one test, `hang_limit(90)`, join with timeout. The
     existing `test_from_service_with_running_service` stays unchanged and covers the same
     pattern. Evidence it fails on a fully non-blocking variant: the scratch prototype hung 6 of
     6 fresh processes (40 s bound each); the plan records the same run of the test against a
     temporary non-blocking `shutdown()` (edit, run under `timeout -k 10 120`, revert) in the PR.
   - borrowed, other cases: `shutdown()` on a borrowed session whose service is not running returns
     at once; called on the loop thread (from an `OpaqueFunction` in the borrowed description) it
     returns without waiting and the service ends; with a stuck loop (service on the main thread
     whose loop is blocked by a `time.sleep` in an `OpaqueFunction`) `shutdown(timeout=0.3)` returns
     in under about 1 s and raises nothing.
   - subclass contract: a subclass overriding `_wrap_launch_description(self, launch_description)`
     and using `from_service` works, `shutdown()` on it does not raise (guards the manager's shape).
4. **Fix `launch_session.py`** as in Design above: `_lock`/flags, `_emit_shutdown`, owned-mode start
   hook in `run()` (not in the wrapper), borrowed-mode bounded wait; `_run_callback` unchanged (it
   cannot block in owned mode).
5. **Docs** - `run()`/`shutdown()` docstrings and README (line 104, "thread-safe, idempotent"; the
   shutdown paragraphs; the borrowed example stays as is): `shutdown()` is thread-safe and idempotent;
   in owned mode it returns before the event is processed (use `run()`'s return or
   `wait_for_shutdown()`); a request before `run()` starts the loop is remembered and ends the run
   at once, but processes may start briefly and are then stopped; in borrowed mode, off the loop
   thread, it waits up to the time limit until the service has taken the shutdown, so a following
   `ls.shutdown()` is safe, and on expiry returns without raising; nothing happens if the service is
   not running; **a bare `LaunchService.shutdown()` from another thread, without a session, keeps
   upstream's exposure** (it can block on the loop while the loop is leaving).
6. **Verify, bounded** - `timeout -k 10 300 ./test.sh` (flake8/pep257/copyright included), then the
   step 2 script against the fixed code (same bounds), counts on the PR. Remove scratch files.

## Files to Change

| File | Change |
|------|--------|
| `test/conftest.py` | new: hang guard (real-stderr dump, `exit=True`), `hang_limit` marker |
| `ros2launch_session/launch_session.py` | lock/flags, non-blocking owned `shutdown()`, bounded-wait borrowed `shutdown()`, loop-side `_emit_shutdown`, start hook in `run()` |
| `test/test_launch_session.py` | regression tests above |
| `README.md` | line 104 and the shutdown paragraphs; borrowed example unchanged |

## Prior Art

Upstream `LaunchService.shutdown()` and `_shutdown(force_sync=True)` show the `emit_event_sync(Shutdown)`
pattern; reused. `launch_testing`'s `_RunnerWorker` (4-handler pattern) already taken. The
manager's own `make_signal_handler` (queue the event directly, no lock) is the same idea.
Timeout: `faulthandler_timeout` and `pytest-timeout` (not installed) weighed in step 1. Upstream
search done separately by the host; no report planned.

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
| owned `shutdown()` asynchronous | docstrings, README line 104 | Yes (step 5) |
| borrowed `shutdown()` waits (<= limit) | README, new test; README example and `test_from_service_with_running_service` unchanged | Yes |
| `launch_manager_proto` (subclass, sibling repo) | nothing; read-only; contract kept and tested | Yes (checked, no change) |
| runner-side time limit | agent_workspace#643 | No, separate issue |

## Open Questions

- Time limit for the borrowed wait: 5 s default with a `timeout=` keyword. Owner to confirm (or say fixed).
- Should owned mode use the same bounded wait for uniformity? Direction 1 says no; left as is.
- Guard limit 30 s on a slow machine: one constant in `conftest.py`.

## Estimated Scope

Single PR.
