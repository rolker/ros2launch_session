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

## Plan Review
**Status**: complete
**When**: 2026-12-02 08:50 -05:00
**By**: Claude Code Agent (claude-opus-5-5)
**Verdict**: needs-work

**Issue**: #6 — test_echo_and_shutdown can hang forever: LaunchSession.run() does not return after a short-lived process exits
**Plan**: `.agent/work-plans/issue-6/plan.md` at `c96701b`
**Branch**: `feature/issue-6`
**Serves**: none (project has no goals or design document written down)

Checked by running, not only reading: a scratch prototype of the plan's design (a `LaunchSession` subclass with the lock, flags, start hook, `call_soon_threadsafe` hand-over and loop-side `_emit_shutdown`, exactly as the Design section describes) against the installed jazzy launch 3.4.13, every run bounded. Nothing in the repository was changed; the scratch files are removed.

### Evaluation

| Dimension | Verdict | Notes |
|---|---|---|
| Scope | Good | One code file, a new conftest, tests, README. Single PR. |
| Issue alignment | Good | The hand-over closes the reported deadlock: 0 hangs in 900 echo sessions over 3 processes and in 30 fresh processes of 5 sessions each. The unfixed code in the same harness hung in most processes, usually at the first or second session, with the issue's two-thread stack. |
| File targeting | Good | Right files. `test/test_launch_session.py` also holds `test_from_service`, which the change breaks (finding 1). |
| Consequences | Concern | A non-blocking `session.shutdown()` followed by the caller's own `LaunchService.shutdown()`, which is the README's borrowed-mode example and the existing `test_from_service`, now deadlocks almost every time (finding 1). |
| Principle alignment | Needs work | Test what breaks: the before-start test asserts something the design does not deliver (finding 2). Verify before claiming: the colcon outcome and the loop test's miss rate are stated wrongly (findings 3, 4). |
| ADR compliance | Good | No ADR triggered; no new dependency. |
| ROS conventions | Good | Uses launch's public `event_loop`, `context`, `emit_event_sync`, `Shutdown`, `OpaqueFunction`, `EmitEvent`. No topics, QoS or parameters. |

### Claims checked against the installed code

- `LaunchService.event_loop` is a plain attribute read with no lock (launch_service.py:441-444); it is the running loop while `run()` runs and `None` after. Confirmed.
- `call_soon_threadsafe(_emit_shutdown)` plus `context.emit_event_sync(Shutdown)` on the loop thread ends a running service: `sleep 60` with `shutdown_when_idle=False` got SIGINT and `run()` returned with rc 0 within milliseconds; the `shutdown()` call itself took 0.015-0.3 ms. Same in borrowed mode (service on the main thread, session on a worker). Confirmed, and it cannot block the caller.
- A callback that lands after the loop went idle stays queued on osrf_pycommon's reused default loop and runs at the start of the next `run()` of any service in the process. The identity check turns it into a no-op (seen 17 times across the loop runs, never harmful). On a closed loop `call_soon_threadsafe` raises `RuntimeError: Event loop is closed`. Confirmed. A later run of the same service would pass the identity check, but `context.is_shutdown` is never reset in 3.4.13, so a re-run service is unusable anyway; no action needed.
- Two quick `shutdown()` calls can queue two `Shutdown` events, because `is_shutdown` only flips when the first is processed. Seen once; harmless (rc 0).
- The start hook (`OpaqueFunction` first, returning `[EmitEvent(Shutdown)]`) makes `run()` return promptly for a request made before start, with `shutdown_when_idle` both True and False. Confirmed, but the process still starts (finding 2).
- Borrowed mode: 10 of 10 runs ended through the hand-over alone; on a service that is not running `shutdown()` returns at once and does nothing. Confirmed, but see finding 1 for what happens when the caller also calls `ls.shutdown()`.
- Hang guard: `capman.global_and_fixture_disabled()` + `os.dup(2)` in a session fixture, `dump_traceback_later(limit, exit=True, file=fd)` in an autouse fixture, `hang_limit` marker registered. With pytest 7.4.4 fd capture, a deliberately hung test's stacks (naming the test's file and line) reached the real stderr and pytest exited rc 1. Confirmed.

### Findings

1. **[Consequences, Concern]** The planned design turns the README's borrowed-mode example and the existing `test_from_service` into the original deadlock. Both do `with LaunchSession.from_service(ls, ld)` on a worker, whose exit calls `session.shutdown()`, and then call `ls.shutdown()` from the same worker, with the main thread in `ls.run(shutdown_when_idle=False)`.
   - Today `session.shutdown()` is synchronous, so `LaunchService.__shutting_down` is already True when `ls.shutdown()` runs, and that call does nothing.
   - With the hand-over, `__shutting_down` is still False at that moment. `ls.shutdown()` takes `__loop_from_run_thread_lock` and blocks in `emit_event` → `future.result()`. Meanwhile the loop processes our `Shutdown`, finds itself idle, leaves the loop and waits for the same lock in `_prepare_run_loop`'s `finally`.
   - Evidence: this pattern with the prototype hung in 10 of 10 fresh processes, within the first two iterations, with the same two stacks as the issue (launch_service.py:118/411/430 on the worker, :223/276/383 on the main thread). The current code ran the same pattern 500 of 500 times without a hang.
   - The plan's step 6 `./test.sh` would hit this through the guard, but the plan needs to say how it is handled. Fix directions are open questions for the owner, not prescribed here: change the README example and test so they no longer call `ls.shutdown()` after the session and say why in the README; make a borrowed `shutdown()` called off the loop thread wait, bounded, until the service reports shutting down; or something else. Users' code written from the README will have the same pattern.
2. **[Test what breaks, Needs work]** A request made before start does not stop the process starting. The hook's `EmitEvent` only queues the `Shutdown`; the rest of the description, including `ExecuteProcess.execute()`, is visited in the same pass before that event is processed, so `context.is_shutdown` is still False when ExecuteProcess checks it (execute_local.py:660). Observed: `started=['sleep-1']` for both `shutdown_when_idle` values; the sleep was then SIGINTed and `run()` returned in milliseconds with rc 0. The Design section's "a request before start means no process starts" is wrong, and step 3's second test ("`sleep` never started") would fail on the fixed code. Either the test asserts prompt return plus the process being stopped, or the plan finds a way to keep processes from starting; which one is the owner's call.
3. **[Verify before claiming, Minor]** What colcon records after a guard exit, checked with `colcon test` on a scratch copy of the package plus a deliberately hung test. colcon writes a placeholder `build/<pkg>/pytest.xml` before running pytest, and it survives. pytest's exit code 1 equals `ExitCode.TESTS_FAILED`, so colcon reports "Finished <<< ros2launch_session [ with test failures ]" and `colcon test --return-code-on-test-failure` exits 1. `colcon test-result` shows one error, `pytest.missing_result` ("The test invocation failed without generating a result file"), not the hung test's name. The stacks are in `log/latest_test/ros2launch_session/stderr.log` and `stdout_stderr.log`. Tests after the hung one do not run. The plan's "no junit XML for that package (a failed package, not a hung one)" should say this instead.
4. **[Test what breaks, Minor]**
   - The "20 runs miss with p ~0.01" for the deadlock loop test is not supported. The unfixed rate per session varies a lot between processes: most processes hung at their first or second session, one ran 171 before hanging. In-process sessions do not follow the per-pytest-run 20 % figure. Keep "run it up to 3 times against the unfixed code and report", and drop the number.
   - The borrowed test reads "`from_service` on a service running on a thread". `LaunchService.run()` raises unless called on the main thread, so the service runs on the main thread and the session on a worker, as in `test_from_service`. If that test keeps the trailing `ls.shutdown()`, it hits finding 1.
5. **[Plan text, Minor]** Step 4 ends in a broken fragment: "race by leaving `_run_callback` as is (it now cannot block)." Restore the sentence.
6. **[Consequences, Minor; read, not run]** `from_service` enters through `launch_service.emit_event(IncludeLaunchDescription)` from the caller's thread. That waits on `future.result()` outside the lock (ros2/launch#369) but with no bound. If a borrowed service with `shutdown_when_idle=True` leaves its loop between scheduling and running the coroutine, the caller waits forever. The owner's direction says the fix covers borrowed mode. The plan should say this entry path is left as it is (out of scope, unchanged) or include it.

### Status of the first review's findings

- **1 (deadlock inside `LaunchService.shutdown()`)**: answered. The design never calls it, and the prototype closes the deadlock. Recording the stack on the issue is planned in step 2 (not yet posted). The new finding 1 is the same deadlock reached through the caller's own `ls.shutdown()`.
- **2 (unbounded reproduction loop)**: answered. 20 s per run, stop after 3 hangs or 20 runs, 300 s in total.
- **3 (hang guard loses its stacks)**: answered and verified working. Only the colcon description is off (finding 3).
- **4 (OpaqueFunction coroutine, start hook location, borrowed mode)**: answered. The hook returns an `EmitEvent` action, lives in owned mode only, and borrowed mode is in scope. The new claim that no process starts is wrong (finding 2).
- **5 (non-deterministic before-start test, unfixed runs, idle-check claim)**: answered. The deterministic main-thread variant is there, every test runs against the unfixed code first, and the "idle check is missed" claim is gone.
- **6 (README update definite)**: answered for line 104 and the shutdown paragraphs. The README example itself now needs attention (finding 1).
- **7 (prior art)**: answered. `faulthandler_timeout` and `pytest-timeout` are weighed correctly, and the upstream search was done by the host.

### Summary

The hand-over works as designed: it ends a running service without blocking the caller, late callbacks are harmless, and the reported deadlock is gone in every run here. The hang guard works too. The plan is not ready, because the non-blocking `shutdown()` makes the README's borrowed-mode example and the existing `test_from_service` deadlock almost every time, and the before-start test asserts something the design does not deliver.

### Recommended Actions

- [ ] Put finding 1 to the owner with the evidence, decide how the README example, `test_from_service` and users' `ls.shutdown()` after a session are handled, and add a test of that pattern.
- [ ] Correct the before-start claim and test (finding 2): processes start and are then stopped, unless the plan finds and checks a way to stop them starting.
- [ ] Correct the colcon outcome in step 1 (finding 3), drop the p ~0.01 figure and fix the borrowed test's wording (finding 4), and repair step 4's text (finding 5).
- [ ] Say whether `from_service`'s blocking `emit_event` entry is in scope (finding 6).

## Checkpoint
**Status**: complete
**When**: 2026-12-02 08:55 -05:00
**By**: Claude Code Agent (claude-fable-5-2)
**Decided-by**: owner
**After**: plan
**Decision**: revise

The second Plan Review's verdict was needs-work. Its finding 1 went to the owner in a dialog with the evidence (the README's borrowed-mode example and `test_from_service` call `ls.shutdown()` after the session; with a non-blocking `session.shutdown()` that call hung in 10 of 10 processes; the demo's launch manager, `launch_manager_proto` in unh_marine_simulation, uses `from_service` and then the service's own `shutdown()`). His answer to "How should the plan handle a caller's own `ls.shutdown()` after a borrowed session?":

"Keep the pattern working (Recommended)". The option read: a borrowed session's shutdown(), called off the loop thread, waits with a time limit and without the service lock until the service has taken the shutdown. A following ls.shutdown() then finds it already shutting down. README example, existing test and the launch manager stay as they are; a test of the pattern is added. That a late ls.shutdown() is then harmless is not yet checked; the next plan review checks it.

Host decisions on the other findings, listed for the owner's veto in the hand-back:
- Finding 2: the before-start test asserts that `run()` returns promptly and the process is stopped, not that it never starts; the docs say a process may start briefly. Keeping processes from starting is not attempted.
- Finding 6: the unbounded wait in `from_service`'s entry call is left as it is and named in the plan as out of scope.
- Findings 3, 4 and 5: corrected as the review says.

## Plan Authored
**Status**: complete
**When**: 2026-12-02 09:01 -05:00
**By**: Claude Code Agent (claude-sonnet-5-5)
**Plan**: `.agent/work-plans/issue-6/plan.md` at `c955b70`

Second revision, answering plan review 2 (findings 1-6). Borrowed `shutdown()` called off the loop thread hands the Shutdown over, then polls lock-free (2 ms, 5 s limit, never raises) until `context.is_shutdown` or the run ended, so a following `ls.shutdown()` hits `_shutdown`'s `if not self.__shutting_down` guard and does not wait on the loop; on the loop thread it emits directly without waiting. Owned mode stays non-blocking. Start hook goes in `run()`, not in `_wrap_launch_description` (launch_manager_proto's `_GroupSession` overrides that signature; it stays working, no change there). Before-start test asserts prompt return and stopped process, not "never started". `from_service` entry wait named out of scope. Colcon outcome, p ~0.01 figure, borrowed test threads and step 4 sentence corrected. New README-pattern test. Prototype run: fully non-blocking 0 of 6 processes completed (all hit 40 s bound), bounded wait 6 of 6; loop-thread self-call and closed-loop branches only read.
