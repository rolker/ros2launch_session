---
issue: 6
---

# Issue #6 — test_echo_and_shutdown can hang forever: LaunchSession.run() does not return after a short-lived process exits

## Issue Review
**Status**: complete
**When**: 2026-12-02 12:00 -05:00
**By**: Claude Code Agent (claude-sonnet-5-5)

**Issue**: #6

### Scope Assessment

**Well-scoped?** Yes — one bug, one file (`launch_session.py`) plus test timeouts. Reproduction and diagnosis come first; the fix follows from the diagnosis.
**Right repo?** Yes — the defect is in this package's `run()`/`_run_callback()`/`shutdown()`.
**Serves**: none (project has no goals or design document written down)
**Design picture?** No change — no design document exists.
**Dependencies**: none. The runner-side time limit is agent_workspace#643 and is a separate issue.

Read from the installed launch (jazzy, `launch_service.py`), not run:
- `LaunchService.shutdown()` returns without doing anything if the service is not running, and the check and the call are guarded by an RLock.
- `_shutdown()` checks and sets `__shutting_down` with no lock. The idle path in `run_async` (line ~293) and the cross-thread `emit_event` path (line ~411) can both run for a process like `echo`. This supports the issue's hypothesis but is not proof. A stack dump is still needed.
- `_run_callback` calls `shutdown()` in a `finally`. If the callback thread runs `shutdown()` before the service has started its loop, the call does nothing. With `shutdown_when_idle=False` that would hang `run()` forever. This is a second, related hole that the issue does not mention.

### Principle Alignment

| Principle | Status | Notes |
|---|---|---|
| Only what's needed | OK | A guarded shutdown and a test timeout are the minimum. |
| Test what breaks | Action needed | A hang must fail fast and say where it stuck. Add a per-test timeout (for example `pytest-timeout` or `faulthandler.dump_traceback_later`) to `test_launch_session.py`, so a hang dumps stacks and fails in seconds. The first hang is also the best evidence we have, because the cause is unconfirmed. |
| Verify before claiming | Watch | The cause is unconfirmed. Confirm it with a looped reproduction and stack dump before changing `shutdown()`. |

### ADR Applicability

| ADR | Triggered | Notes |
|---|---|---|
| none from the workspace set | No | The change is internal to a ROS package. ADR-0009 (Python package management) applies only if `pytest-timeout` becomes a new dependency, so check that it is available via rosdep or apt. |

### Consequences

- README or docstring for `run()`/`shutdown()`: update if the guarded-shutdown semantics change (for example whether `shutdown()` before start is remembered).
- `package.xml` test dependencies: update if a timeout plugin is added.

### Recommendations

- Reproduce first: run `test_echo_and_shutdown` in a loop (with `timeout -k 10 300` and `faulthandler.dump_traceback_later`) and capture the Python stacks of both threads. Record the result on the issue before fixing.
- Make shutdown from the callback thread safe when the service is idle, shutting down or finished. Also decide what `shutdown()` called before the service starts should do (remember the request versus ignore it), because the current silent no-op can hang `run(shutdown_when_idle=False)`.
- Add a test timeout so any future hang fails in seconds with a stack dump.
- Add a regression test that runs several short-lived processes in a loop (including `shutdown_when_idle=False`) with a hard timeout.

### Actions
- [ ] A hang must fail fast and say where it stuck. Add a per-test timeout (for example `pytest-timeout` or `faulthandler.dump_traceback_later`) to `test_launch_session.py`, so a hang dumps stacks and fails in seconds. The first hang is also the best evidence we have, because the cause is unconfirmed.
- [ ] Reproduce first: run `test_echo_and_shutdown` in a loop (with `timeout -k 10 300` and `faulthandler.dump_traceback_later`) and capture the Python stacks of both threads. Record the result on the issue before fixing.
- [ ] Make shutdown from the callback thread safe when the service is idle, shutting down or finished. Also decide what `shutdown()` called before the service starts should do (remember the request versus ignore it), because the current silent no-op can hang `run(shutdown_when_idle=False)`.
- [ ] Add a test timeout so any future hang fails in seconds with a stack dump.
- [ ] Add a regression test that runs several short-lived processes in a loop (including `shutdown_when_idle=False`) with a hard timeout.

## Checkpoint
**Status**: complete
**When**: 2026-12-02 08:27 -05:00
**By**: Claude Code Agent (claude-fable-5-2)
**Decided-by**: host (the review's actions stay inside the issue: reproduce, guard the shutdown, time-limit the tests, add a regression test)
**After**: issue-actions
**Decision**: proceed

The Issue Review found the issue well-scoped and in the right repository, with five open actions. All five are how the fix is done, and three are the issue's own open questions. One goes a little past the issue's text: `LaunchService.shutdown()` does nothing when the service has not started, so a `shutdown()` from the callback thread before the loop starts is lost and `run(shutdown_when_idle=False)` could hang the same way. The host reads that as the same defect (run() not returning after the callback asked for shutdown) and leaves it to the plan; it is listed for the owner's veto in the hand-back.

Note: the Issue Review entry's `**When**` (12:00 -05:00) is ahead of the host clock, which read 08:26 -05:00 when it returned.

## Plan Authored
**Status**: complete
**When**: 2026-12-02 08:28 -05:00
**By**: Claude Code Agent (claude-sonnet-5-5)
**Plan**: `.agent/work-plans/issue-6/plan.md` at `c4900fdbe16ee19393078faa5fe81b5bc1674058`

Hang guard first (faulthandler fixture, no new dependency), then a looped reproduction with stack dump recorded on the issue before any fix, with a stated fallback if it does not reproduce. Fix: `shutdown()` before start is remembered and shutdown is serialised against idle shutdown; regression tests loop both `shutdown_when_idle` values; every test command bounded by `timeout -k 10`.
