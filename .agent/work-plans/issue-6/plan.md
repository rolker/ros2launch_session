# Plan: test_echo_and_shutdown can hang forever: LaunchSession.run() does not return after a short-lived process exits

## Issue

https://github.com/rolker/ros2launch_session/issues/6

## Context

`LaunchSession.run()` starts `on_ready` on a daemon thread, then runs
`LaunchService.run(shutdown_when_idle=...)` on the main thread. `_run_callback`
always ends with `self.shutdown()`, i.e. `LaunchService.shutdown()` from the
second thread. One full-workspace test run hung for 8+ hours in
`test_echo_and_shutdown` (two threads on a futex, no child process; evidence:
`/home/roland/project11/underlay/log/test_2026-12-01_22-26-39/ros2launch_session/`,
whose stdout stops right after `test_launch_session.py` starts).

Read from jazzy `launch_service.py` (not yet run): `shutdown()` is a silent no-op
unless the service's loop is running (`__loop_from_run_thread` set, under a lock);
`_shutdown()` checks and sets `__shutting_down` with no lock, and both the idle path
in `run_async` and the cross-thread `emit_event` path can fire for a process like
`echo`. Two candidate causes, neither confirmed:

- **A (race at idle):** idle shutdown and the callback's shutdown overlap.
- **B (lost shutdown):** the callback thread calls `shutdown()` before the loop has
  started; it is dropped. With `shutdown_when_idle=True` an idle service saves it
  (but if the process has not started yet when the loop first looks, or the idle
  check is missed, the run can still never end); with `shutdown_when_idle=False`
  it always hangs.

## Approach

Every command below that runs tests is bounded: `timeout -k 10 300 ...` for a whole
run, `timeout -k 10 120 ...` for a single test or loop of ten. The implement pass
must not run any test, loop or pytest command without one (this package's test can
hang forever). Run via the package worktree's `env.sh`, `build.sh`, `test.sh`;
never a bare parallel flag (`-j 4` style counts only).

1. **Hang guard first** — add `test/conftest.py` with an autouse fixture that calls
   `faulthandler.dump_traceback_later(30, exit=True)` before each test and
   `cancel_dump_traceback_later()` after. A hang then dumps every thread's stack to
   stderr and ends the process non-zero in 30 s instead of blocking a run. This is
   the first change so the reproduction in step 2 cannot itself hang.
2. **Reproduce before fixing** — a scratch loop (in the session scratchpad, not
   committed) runs `test_echo_and_shutdown` 200 times, each as its own process under
   `timeout -k 10 60`, with the same faulthandler arming; also a loop for `echo`
   with `shutdown_when_idle=False` and a callback that returns immediately (cause B).
   Add `-X faulthandler`/`PYTHONFAULTHANDLER=1`, and if a hung process survives, take
   `py-spy dump --pid` if installed. Record counts and the stack(s) on issue #6 as
   a comment, before any fix.
   - If cause A or B shows in a stack: go to step 3 with that cause.
   - If **nothing reproduces** in 200 runs: say so on the issue; still fix B, because
     it is demonstrable by reading the code and by a deterministic test (a callback
     that calls `shutdown()` at once with `shutdown_when_idle=False` hangs by
     construction if the call is dropped); keep step 1's guard so a recurrence
     self-diagnoses; stop short of claiming the original hang is fixed and leave the
     issue open for one more occurrence (or close it only on the owner's word).
   - If it hangs somewhere neither A nor B predicts: stop, record the stack, and ask
     the owner; no guessed fix.
3. **Fix `LaunchSession.shutdown()` / `_run_callback`** (in `launch_session.py`), shape
   chosen by step 2 but expected to be:
   - Own a `threading.Event` (`_started`) set when the loop is running (set from a
     `launch.actions.OpaqueFunction` placed first in the wrapped description, which
     runs on the loop) and a `_shutdown_requested` flag under a `threading.Lock`.
   - `shutdown()` called before start records the request; when the service starts,
     the same OpaqueFunction issues the shutdown (remember, not ignore: the caller's
     intent is clear, and ignoring it is what hangs `shutdown_when_idle=False`).
   - After start, `shutdown()` is serialised by the session lock and skipped when
     the service is already shutting down or `run()` has returned, so idle shutdown
     and the callback's cannot overlap. Stays idempotent and thread-safe.
   - Borrowed-service mode (`from_service`) keeps its current behaviour: the external
     service is already running.
4. **Regression tests** in `test/test_launch_session.py` (each marked with a shorter
   limit through the fixture): `echo` in a loop of 20 sessions each with
   `shutdown_when_idle=True`; the same with `shutdown_when_idle=False` and a
   callback that calls `shutdown()` immediately (before-start case) and one that
   waits for the process exit first; `shutdown()` called twice and after `run()`
   returned. Total runtime budget a few seconds.
5. **Docs** — update the `run()` and `shutdown()` docstrings (and README if it
   describes shutdown) to say a `shutdown()` before start is remembered.
6. **Verify, bounded** — `timeout -k 10 300 ./test.sh` (package worktree), then the
   step 2 loop again (200 runs) against the fix; report counts. Flake8/pep257/copyright
   tests are part of the run.

## Timeout choice

`python3-pytest-timeout` is not installed here (apt candidate 2.2.0-1). `rosdep
resolve python3-pytest-timeout` gives apt `python3-pytest-timeout`, so the key exists
and `<test_depend>python3-pytest-timeout</test_depend>` would be valid. Chosen
instead: **`faulthandler.dump_traceback_later` in a conftest fixture, no new
dependency.** Reasons: the package's test deps stay as they are; the guard works
the same on every machine and in CI with nothing to install (with the plugin, a
missing install would mean either silently no limit or a failing collection, a
worse failure than the one being fixed); pytest-timeout's thread method does the
same `os._exit` after a stack dump, so nothing is lost. Tradeoff: on a hang the
whole pytest process ends, not just that test; acceptable, a hang is a bug and the
stacks are the report.

## Files to Change

| File | Change |
|------|--------|
| `test/conftest.py` | new: autouse faulthandler hang guard (30 s) |
| `ros2launch_session/launch_session.py` | start event, remembered/serialised `shutdown()`, guarded `_run_callback` |
| `test/test_launch_session.py` | regression tests (loops, both `shutdown_when_idle` values, before-start, repeated shutdown) |
| `README.md` | shutdown-before-start semantics, if shutdown is described |

## Prior Art

`launch_testing`'s `_RunnerWorker` runs the service on a thread and uses its own
shutdown handshake; its 4-handler pattern is already taken. `pytest-timeout` weighed
and declined (above). Nothing else new is built; upstream `LaunchService.shutdown()`
being a no-op before start is a launch behaviour worked around here, not patched.

## Serves

none (project has no goals or design document written down).

## Design Picture

No change to the design picture (the project has no design document).

## Principles Self-Check

| Principle | Consideration |
|---|---|
| Only what's needed | Small lock/event and one fixture; no new dependency. |
| Test what breaks | Hang guard plus looped regression tests for both causes. |
| Verify before claiming | Reproduction and stack dump come before the fix; the plan states what to claim if it does not reproduce. |

## ADR Compliance

| ADR | Triggered | How addressed |
|---|---|---|
| ADR-0009 (Python packages) | No | No new Python dependency was chosen. |

## Consequences

| If we change... | Also update... | Included in plan? |
|---|---|---|
| `shutdown()` semantics | `run()`/`shutdown()` docstrings, README | Yes |
| test deps | `package.xml` | No (not changed) |
| runner-side time limit | agent_workspace#643 | No, separate issue |

## Open Questions

- If step 2 does not reproduce, is the owner content to merge the B fix and the
  guard and keep the issue open for a recurrence?
- Should the guard limit (30 s) be raised for a slow machine? Default kept; one
  constant in `conftest.py`.

## Estimated Scope

Single PR.
