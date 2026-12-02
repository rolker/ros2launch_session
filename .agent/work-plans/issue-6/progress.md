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

## Plan Review
**Status**: complete
**When**: 2026-12-02 08:36 -05:00
**By**: Claude Code Agent (claude-opus-5-5)
**Verdict**: needs-work

**Issue**: #6 — test_echo_and_shutdown can hang forever: LaunchSession.run() does not return after a short-lived process exits
**Plan**: `.agent/work-plans/issue-6/plan.md` at `c4900fd`
**Branch**: `feature/issue-6`
**Serves**: none (project has no goals or design document written down)

### Evaluation

| Dimension | Verdict | Notes |
|---|---|---|
| Scope | Good | One file of code, one new conftest, tests, README. Single PR. |
| Issue alignment | Concern | The hang reproduces readily here, and the stack shows a specific deadlock that neither cause A nor B describes. The expected fix shape in step 3 does not close it (finding 1). |
| File targeting | Good | Right files. README is described as conditional but does describe `shutdown()` (finding 6). |
| Consequences | Needs work | README and docstrings call `shutdown()` thread-safe, which is the claim the bug breaks. Borrowed mode shares the deadlock and the wrapper (finding 4). |
| Principle alignment | Concern | Test what breaks: the hang guard as specified loses its stack dump under pytest's capture (finding 3). Look for prior art: pytest's own `faulthandler_timeout` was not considered. |
| ADR compliance | Good | ADR-0009 is not triggered: no new dependency. No other ADR applies. |
| ROS conventions | Good | Uses launch's own events and actions. No topics, QoS or parameters touched. |

### Findings

1. **[Issue alignment, Concern]** The hang reproduces without any injection. With jazzy launch 3.4.13 on an idle machine (load 0.5), unmodified `test/test_launch_session.py` hung 2 of 2 times and `test_echo_and_shutdown` alone hung 2 of 10. The stack (pytest `-o faulthandler_timeout=25`) matches the issue's evidence of two threads on a futex:
   - callback thread: `_run_callback` → `LaunchSession.shutdown` (launch_session.py:187) → `LaunchService.shutdown` (launch_service.py:430, **holding `__loop_from_run_thread_lock`**) → `_shutdown` (:411) → `emit_event` (:118) → `concurrent.futures` `result()`, waiting for the loop to run the coroutine;
   - main thread: `run_async` → `_prepare_run_loop` `finally` (:223), waiting for that same RLock. The loop has already decided to exit and will never run the coroutine.

   So the mechanism is this: a cross-thread `LaunchService.shutdown()` blocks on the loop while it holds the lock that the loop's exit path needs. The plan's expected shape (a session lock, and skipping when "already shutting down") does not prevent it. The loop's idle shutdown never takes the session lock, the check-then-call window stays open, and the call still goes through the blocking `LaunchService.shutdown()`. Step 3 has to be worked out again from this stack. Fix directions are open questions for the owner, not prescribed here: hand the request to the loop without waiting on it, keep the callback thread from calling the service once the loop is ending, and/or report it upstream to ros2/launch.
2. **[Approach, step 2, Needs work]** Reproduction is no longer the open question, so the "nothing reproduces" branch is moot on this machine. That branch was written honestly: it fixes only B, keeps the guard, claims nothing about the original hang and leaves the issue open. The 200-run loop's bound is per run only (`timeout -k 10 60`). At about a 20 % hang rate that is roughly 40 hangs × up to 70 s ≈ 45 min, or 3.9 h worst case. Give the loop a total bound, or stop after the first few hangs. Use a short per-run bound: a passing run takes about 2 s.
3. **[Test what breaks, Concern]** The hang guard as specified does not report anything. Verified here with pytest 7.4.4: an autouse fixture calling `faulthandler.dump_traceback_later(n, exit=True)` with the default `file` writes the dump into pytest's fd-capture temp file. The process exits with rc 1, stderr is empty and no stack survives. pytest's built-in `faulthandler_timeout` ini option does write to the real stderr (through an fd it duplicated before capture), but it does not exit. faulthandler has one global timer, so a fixture that also arms it replaces pytest's (also verified, and that dump was lost too). The guard must write to an fd that pytest does not capture, and the plan should check it with a deliberately hung test whose stacks reach stderr. Other points:
   - The limit is reset per test (each call replaces the previous timer, and the fixture cancels it afterwards).
   - `exit=True` ends the whole pytest run, so colcon gets no junit XML for the package and only a non-zero return.
   - 30 s is safe for today's tests (about 2 s each). The plan's 20-session loop tests need measuring against it on a loaded machine.
   - The per-test "shorter limit" marker must be registered.
4. **[Approach, OpaqueFunction, Needs work]**
   - Calling `LaunchService.shutdown()` from inside an OpaqueFunction (on the loop thread) returns a coroutine that is never awaited. `LaunchContext.emit_event` is `async` (launch_context.py:234). `__shutting_down` is set, but no `Shutdown` event is queued, so processes are not signalled, and with a long-running process `run()` never ends. A start-time remembered shutdown has to emit the event from the loop, for example as an action the function returns.
   - `_wrap_launch_description` is shared with `from_service`. If the started flag is set only for `run()`, a borrowed session's gated `shutdown()` is remembered forever, which is a regression. If it is set in the shared wrapper, a remembered request shuts down the borrowed service when the include is processed.
   - Borrowed mode's `shutdown()` also crosses threads and is exposed to the same deadlock. "Keeps its current behaviour" therefore keeps that hazard. Say whether it is in scope.
5. **[Test what breaks, Needs work]**
   - The before-start regression test with a callback thread is not deterministic. It hangs "by construction" only if the callback thread wins the race against `run()`. A deterministic variant calls `session.shutdown()` on the main thread before `run()`.
   - Say that each regression test is run against the unfixed code, with a bound, and fails there. At this machine's rate the 20-session echo loop would almost always catch the deadlock, but the rate is machine-dependent.
   - The plan says that under B with `shutdown_when_idle=True` "the idle check is missed". The code does not support that: `run_async` evaluates idleness on every iteration.
6. **[Consequences, Minor]** README line 104 says "`shutdown()` — Trigger clean shutdown (thread-safe, idempotent)", and the docstring says "Thread-safe". The README update is definite, not "if shutdown is described", and both texts must match whatever the fix guarantees.
7. **[Prior art, Minor]** pytest's built-in `faulthandler_timeout` was not weighed alongside `pytest-timeout`. Upstream ros2/launch issues were not checked for this deadlock. This review did not check them either.

### Summary

The plan's structure (guard first, reproduce before fixing, bounded commands, an honest no-repro path) is sound, but its premises have moved. The hang reproduces in about 1 run in 5, and its stack is a specific lock/future deadlock inside `LaunchService.shutdown()` that the proposed session lock would not prevent. The hang guard as written would also lose the stack it exists to capture. Not ready: revise steps 1–4 against the observed stack first.

### Recommended Actions

- [ ] Record the reproduced stack and rate (finding 1) on issue #6, and work out the fix shape from it with the owner (fix directions open).
- [ ] Make the hang guard write to a stream pytest does not capture, and show with a deliberately hung test that the stacks reach stderr (finding 3).
- [ ] Bound step 2's loop in total time, or stop after the first few hangs, with a short per-run limit (finding 2).
- [ ] If a start-time remembered shutdown stays: emit the `Shutdown` event from the loop instead of calling `LaunchService.shutdown()` there; say where the start hook lives and what borrowed mode gets (finding 4).
- [ ] Make the before-start test deterministic, and run every regression test against the unfixed code, bounded (finding 5).
- [ ] Make the README update definite (finding 6).

## Checkpoint
**Status**: complete
**When**: 2026-12-02 08:39 -05:00
**By**: Claude Code Agent (claude-fable-5-2)
**Decided-by**: owner
**After**: plan
**Decision**: revise

The Plan Review's verdict was needs-work: the hang reproduces (about 1 run in 5) and its stack is a deadlock inside `LaunchService.shutdown()` that the plan's fix would not prevent. The host put the fix direction to the owner in a dialog with the symptom, cause and evidence. His answers:

- Q1, "Which fix direction should the revised plan take?": "Non-blocking request (Recommended)". The option read: our shutdown() hands the Shutdown event to the event loop without waiting and without the service lock; if the loop is already gone it does nothing. Covers run() and borrowed mode. shutdown() then returns before the event is processed, which the README must say. Not yet checked in code; the revised plan and its review check it.
- Q2, "Should I look for an existing ros2/launch issue and, if there is none, draft a report for you to file?": "Search only". The option read: check whether upstream already knows, and tell you. No draft.

The plan goes back to plan-task with the review's findings 1 to 7 and this direction.

## Plan Authored
**Status**: complete
**When**: 2026-12-02 08:58 -05:00
**By**: Claude Code Agent (claude-sonnet-5-5)
**Plan**: `.agent/work-plans/issue-6/plan.md` at `c96701b`

Revision after plan review (findings 1-7) and the owner's "non-blocking request" direction. `LaunchSession.shutdown()` no longer calls `LaunchService.shutdown()`/`emit_event()`: it hands `emit_event_sync(Shutdown)` to the loop via `call_soon_threadsafe` (public API only; checked in launch 3.4.13), a request before start is remembered under a session lock and emitted by a start-hook OpaqueFunction as an EmitEvent, and borrowed mode gets the direct hand-over. Hang guard dumps to a dup of the real stderr with exit=True (proved by a deliberately hung test); short bounded reproduction recorded on the issue; regression tests shown failing on unfixed code first; README line 104 updated definitely.
