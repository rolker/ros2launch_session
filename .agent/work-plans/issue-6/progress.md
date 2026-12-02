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

## Plan Review
**Status**: complete
**When**: 2026-12-02 09:13 -05:00
**By**: Claude Code Agent (claude-opus-5-5)
**Verdict**: ready

**Issue**: #6 — test_echo_and_shutdown can hang forever: LaunchSession.run() does not return after a short-lived process exits
**Plan**: `.agent/work-plans/issue-6/plan.md` at `c955b70`
**Branch**: `feature/issue-6`
**Serves**: none (project has no goals or design document written down)

Third review, of the second revision. The hand-over (`call_soon_threadsafe` + `emit_event_sync`) and the hang guard were confirmed by the second review and are not redone. Checked by running here: a scratch prototype of the plan's borrowed-mode `shutdown()` (steps 1-3 of the Design, with counters), against jazzy launch 3.4.13 through the package worktree's `env.sh`, every process under `timeout -k 5 40..60` and every batch under `timeout -k 10 280..290`. Nothing in the repository was changed; the scratch files are removed.

### Evaluation

| Dimension | Verdict | Notes |
|---|---|---|
| Scope | Good | Same four files; single PR. |
| Issue alignment | Good | Both owner directions are carried out as stated: owned `shutdown()` non-blocking, borrowed `shutdown()` off the loop thread waits (bounded, lock-free) until the service has taken the shutdown. The late `ls.shutdown()` the owner asked this review to check is harmless (below). |
| File targeting | Good | Right files. `launch_manager_proto` correctly left read-only. |
| Consequences | Good | Manager claims hold. The README API row for the new `timeout=` keyword is not named in step 5 (finding 3). |
| Principle alignment | Needs work (minor) | Test what breaks: the stuck-loop test as described would pass without reaching the expiry, and the closed-loop branch is said to be tested but no test is listed (findings 1, 2). Both are test-design notes an implement pass can carry. |
| ADR compliance | Good | No ADR triggered; no new dependency. |
| ROS conventions | Good | Public launch API only (`event_loop`, `context.is_shutdown`, `emit_event_sync`, `Shutdown`, `OpaqueFunction`, `EmitEvent`). |

### Checked by experiment

- **A late `ls.shutdown()` after the borrowed wait never waits on the loop.** README pattern (service on the main thread, worker `with from_service`, leave, random 0-20 ms delay, `ls.shutdown()`), `ls.emit_event` wrapped to count calls made during that `ls.shutdown()`:
  - `shutdown_when_idle=False`, `echo`: 150 iterations over 5 fresh processes (a 6th was cut by the batch bound after its 30th echo, no stuck or error line). The wait returned on `is_shutdown` 150 times; the loop was still running at the `ls.shutdown()` call 40 times and had ended between the wait and the call 110 times. `emit_event` was never reached; the longest `ls.shutdown()` took 0.02 ms.
  - Further variants, 12 iterations in each of 3 fresh processes: `shutdown_when_idle=True` with `echo` (36: the service had already left on idle before the session's `shutdown()` 18 times, the wait returned on `is_shutdown` 18 times); `sleep 30` still running at the `with` exit, with `shutdown_when_idle` False and True (36 each; loop still running at `ls.shutdown()` 26 times each, ended in between 10 times each). Every case: `emit_event` never reached, longest `ls.shutdown()` 0.024 ms, no worker stuck, no error.
  - Read in launch_service.py: `__on_shutdown` (387-389) sets `__shutting_down` before `is_shutdown`; `_shutdown` (395-413) sets them in the same order; the only reset of `__shutting_down` is in `_prepare_run_loop`'s `finally` (223-226), together with `__loop_from_run_thread = None` under the same lock `shutdown()` takes. So `shutdown()` sees either the flag set (skips `emit_event`) or no loop (returns at line 429); there is no state in between. The invariant "is_shutdown ⇒ shutting down or loop gone" was checked at every wait return: never broken.
- **Polling without a lock.** Both reads are plain attribute getters (`launch_context.py:90-92`, `launch_service.py:441-444`). Two extra threads read both in a tight loop through every iteration above: no exception, no broken invariant. Safe under the GIL (Python 3.12 on jazzy); a free-threaded build is out of scope.
- **Loop-thread self-call.** `shutdown()` called from an `OnProcessStart` handler in the borrowed description (on `MainThread`): took the direct branch, returned in 0.008 ms, the service ended (rc 0); the later `with` exit and `ls.shutdown()` were immediate.
- **Closed-loop branch.** Reachable only when the caller closes the loop: `LaunchService.run()` uses osrf_pycommon's default loop and never closes it, but `asyncio.run(ls.run_async())` does. With the service under `asyncio.run`, the run ended and the loop closed between the loop read and `call_soon_threadsafe`: `RuntimeError` caught, the `with` exit returned in 1.3 ms, nothing raised.
- **Expiry.** Loop blocked 2 s after `from_service` returned, wait limit 0.3 s, through the `with` exit: returned after 300 ms with the warning, raised nothing; the queued `_emit_shutdown` then ended the service (rc 0, run 2.0 s). A following `ls.shutdown()` in that state blocked 1.65 s on the loop and then returned: the documented upstream exposure, as the plan says.
- **`launch_manager_proto`** (read only): `_GroupSession._wrap_launch_description` (manager.py:89-92) returns a bare `IncludeLaunchDescription`, so `_proc_info` never gets an entry, `process_names()` (launch_testing proc_info_handler.py:48-50, 101-107) stays empty and `from_service`'s `finally` never calls `session.shutdown()`. The subclass inherits `_create_borrowed`, so the new state is set for it. It keeps working unchanged. Its own `stop_all` / `shutdown_if_running` call `LaunchService.shutdown()` directly (lines 351, 104), upstream's exposure, as the plan says. (Its comment at lines 322-323, that leaving the context early would shut the shared service down, is not true for `_GroupSession`; not ours to change.)
- **`timeout=` keyword.** Sound as a keyword-only argument that bounds the borrowed wait and never raises. See finding 3 for what the docs must say.

### Findings

1. **[Test what breaks, Minor]** The stuck-loop test as described ("loop blocked by a `time.sleep` in an `OpaqueFunction`") would pass without reaching the expiry. A loop blocked by an action reached through `from_service` or `ls.emit_event(...)` also blocks that call: `emit_event`'s future completes only after the loop's next pass, which runs the sleep first. Observed: the worker's `with` exit started 2.0 s in, after the sleep, the wait returned on `is_shutdown` and no expiry happened, yet "returns in under 1 s, raises nothing" held. The test must block the loop after `from_service` has returned (for example `ls.event_loop.call_soon_threadsafe(time.sleep, 2)` from the worker, which reached the expiry here), and must assert that the expiry happened (the warning, or elapsed ≥ the limit), not only that the call was quick.
2. **[Test what breaks, Minor]** The plan says the closed-loop `RuntimeError` branch is "covered by tests in step 3", but step 3 lists no such test. The branch works (above). Either add one (a borrowed session over a service run with `asyncio.run(ls.run_async())`, or `_create_borrowed` over a stand-in whose `event_loop` is a closed loop) or drop the claim and say the branch is read, not tested.
3. **[Consequences, Minor]** The `timeout=` keyword is public API. Step 5 names README line 104 and the docstrings, but not what they must say about it: the README API row becomes `shutdown(*, timeout=5.0)`; the keyword applies only to a borrowed session called off the loop thread and is ignored in owned mode and on the loop thread; on expiry it warns and returns, unlike `wait_for_*`'s `timeout=`, which raises `AssertionError`; and what `None` or `0` mean (if allowed). The plan still lists the keyword itself as an open question for the owner. A class constant alone (which a test can patch) would avoid a parameter one mode ignores; that choice is the owner's, and the implementation is small either way.

### Suggestions (implement pass)

- A caller thread running its own asyncio loop is taken as "off the loop thread" and its loop is blocked for up to the limit by the 2 ms poll. Rare; one docstring line is enough.
- Keep "processes may start briefly" in the docstring for the before-start case, matching the test.

### Status of the second review's findings

- **1 (borrowed README pattern deadlocks)**: answered. Bounded lock-free wait; README example, `test_from_service_with_running_service` and the manager unchanged; new README-pattern test. Confirmed here: a late `ls.shutdown()` never waits on the loop.
- **2 (before-start claim)**: answered. Design and test now say the process starts briefly and is stopped; the test asserts prompt return and a stopped process.
- **3 (colcon outcome)**: answered; step 1 matches what was observed.
- **4 (p ~0.01, borrowed test threads)**: answered; no probability claimed, service on the main thread.
- **5 (step 4 fragment)**: answered.
- **6 (`from_service` entry wait)**: answered; named out of scope and unchanged.

None remain open.

### Summary

The revision carries out both owner directions, and the points the owner left to this review hold by experiment: after the borrowed wait a following `ls.shutdown()` never waits on the loop, including when the loop ends in between; the self-call, closed-loop and expiry branches behave as designed; the unlocked polling is safe. The start hook's move into `run()` keeps `launch_manager_proto` working unchanged. Ready for implementation; the three findings are test and documentation notes for the implement pass, and the `timeout=` keyword wants the owner's yes.

### Recommended Actions

- [ ] Stuck-loop test: block the loop after `from_service` returned, and assert the expiry happened (finding 1).
- [ ] Add a closed-loop test or drop "covered by tests" for that branch (finding 2).
- [ ] Document `timeout=` in the README API row and docstring: borrowed only, ignored in owned mode, warns on expiry (finding 3).
- [ ] Owner: confirm the public `timeout=` keyword, or a class constant only (plan's open question).

## Checkpoint
**Status**: complete
**When**: 2026-12-02 09:13 -05:00
**By**: Claude Code Agent (claude-fable-5-2)
**Decided-by**: host (the third Plan Review's verdict is ready; its three findings are minor and go to the implement pass)
**After**: plan
**Decision**: proceed

The third Plan Review (plan c955b70) found the plan ready and all six findings of the second review answered. It checked the borrowed-mode wait by experiment: in 258 iterations a late `ls.shutdown()` never waited on the loop. Its findings F1 (the stuck-loop test must block the loop after `from_service` returns and assert the expiry), F2 (add the closed-loop test or drop the claim) and F3 (document `timeout=`) are quoted into the implement handoff.

The review asked that the owner confirm the public `timeout=` keyword. The host reads that as how a behaviour he chose works (its limit and default) and keeps the keyword: keyword-only, seconds, default 5, borrowed mode only, 0 meaning no wait, a negative or non-numeric value refused. It is listed for his veto in the hand-back; undoing it before merge is a small code change.

## Implementation
**Status**: complete
**When**: 2026-12-02 09:29 -05:00
**By**: Claude Code Agent (claude-opus-5-5)
**Branch**: feature/issue-6 at `161ef1e`

Commits: `32b1ebd` hang guard, `a73a817` regression tests (red on the unfixed code), `161ef1e` fix and docs.

- **Step 1, hang guard** (`test/conftest.py`, new): autouse `faulthandler.dump_traceback_later(limit, exit=True)` writing to a copy of the real stderr taken with pytest's capture suspended; 30 s default, `@pytest.mark.hang_limit(s)` registered. Shown with a temporary deliberately hung test (`hang_limit(3)`, removed): `timeout -k 10 60 python3 -m pytest -q <tmp test> 2>file` gave rc 1 after 4 s, and the stack in the file named the test's line.
- **Step 2, reproduction** (unfixed code at `32b1ebd`): `test_echo_and_shutdown` once per fresh process with a 12 s faulthandler dump, each `timeout -k 5 20`, stop at 3 hangs or 20 runs, script `timeout -k 10 300`. Result: 6 runs, 3 passed, 3 hung (runs 3, 5, 6). All three had the issue's two-thread stack: callback thread in `LaunchService.shutdown` (launch_service.py:430 → 411 → 118 `future.result()`), main thread in `_prepare_run_loop` finally (:223). Posted as one signed comment: https://github.com/rolker/ros2launch_session/issues/6#issuecomment-7348263729
- **Step 3, regression tests** (`test/test_launch_session.py`). Each was run alone against the unfixed code: `timeout -k 10 120 python3 -m pytest -q -p no:cacheprovider test/test_launch_session.py::<test>`.
  - Failed through the guard: `test_shutdown_before_run_ends_run[False]` and `[True]` (rc 1, 21 s each); `test_many_short_sessions` (rc 1, 91 s; the issue's deadlock stack, 1 run of the "up to 3"); `test_borrowed_shutdown_on_loop_thread` (rc 1, 21 s).
  - Failed outright: `test_borrowed_shutdown_stuck_loop_expires` (TypeError: no `timeout=`), `test_borrowed_shutdown_on_closed_loop` (AttributeError), `test_shutdown_timeout_refused` ("3 failed, 3 passed").
  - Passed already: `test_shutdown_is_idempotent`, `test_from_service_readme_pattern_repeated`, `test_borrowed_shutdown_service_not_running`, `test_borrowed_session_with_asyncio_run`, `test_subclass_with_own_wrapper`.
  - The first version of `test_subclass_with_own_wrapper` also hung on the unfixed code, but for a test-design reason: its worker shut down before the service loop had started, which is upstream's silent no-op. It now waits on an `OpaqueFunction` in its description and then passed 3 of 3 on the unfixed code.
- **F1 (stuck loop):** the loop is blocked after `from_service` returns with `ls.event_loop.call_soon_threadsafe(time.sleep, 2.0)`. The test asserts 0.3 ≤ elapsed < 1.5 and that the warning was logged. launch's loggers have `propagate=False`, so the test attaches caplog's handler to the `ros2launch_session` logger directly.
- **F2 (closed loop):** `test_borrowed_shutdown_on_closed_loop` covers the `RuntimeError` branch deterministically (a stand-in service whose `event_loop` is a closed loop). `test_borrowed_session_with_asyncio_run` covers a caller that runs the service under `asyncio.run()`, which closes the loop. That test restores the main thread's loop afterwards for later tests. A real service does not hit the `RuntimeError` branch deterministically, because `event_loop` is reset before `asyncio.run` closes the loop.
- **README pattern vs a fully non-blocking variant:** the borrowed wait was temporarily skipped (edit, run, restore; the restore was checked). `test_from_service_readme_pattern_repeated` then hung 3 of 3 (`timeout -k 10 120` each, guard at 90 s), all with the deadlock stack (launch_service.py:118 and :223).
- **Step 4, fix** (`launch_session.py`): `shutdown()` no longer calls `LaunchService.shutdown()`.
  - It schedules `_emit_shutdown` with `call_soon_threadsafe`. On the loop thread, `_emit_shutdown` checks that `event_loop is loop` and the service is not already shutting down, then calls `context.emit_event_sync(Shutdown)`.
  - Owned mode returns at once. A request before the loop starts is remembered under `_shutdown_lock` (flags only) and emitted by a start-hook `OpaqueFunction` that `run()` includes ahead of the description, as an `EmitEvent`.
  - Borrowed mode, off the loop thread, polls without any lock (2 ms) until `context.is_shutdown` is true or the run has ended, up to `timeout`; on expiry it logs a warning and returns. On the loop thread it emits directly.
  - `timeout` is keyword-only, default 5 s, `0` means no wait. Negative or non-finite values raise ValueError; non-numbers and bool raise TypeError. Non-finite was added to the host's "negative or non-numeric" so the wait can never become unbounded. Owned mode ignores `timeout` after validating it.
  - `_create_borrowed` sets the new state. The `_wrap_launch_description` signature is unchanged.
- **Step 5, docs:** the `run()`, `shutdown()` and `from_service()` docstrings and the README now cover:
  - the API row `shutdown(*, timeout=5.0)`;
  - owned mode returns before the shutdown is processed;
  - a shutdown before start: processes may start briefly and are then stopped;
  - the borrowed wait, and that on expiry it warns and does not raise (unlike `wait_for_*`);
  - the loop-thread case and the not-running case;
  - an asyncio-loop caller is blocked during the wait;
  - the upstream hazard a bare cross-thread `LaunchService.shutdown()` keeps.
  The borrowed README example is unchanged.
- **Step 6, verification** (fixed code):
  - `cd <package worktree> && timeout -k 10 300 ./test.sh --parallel-workers 1`: rc 0 in 6 s, "Summary: 27 tests, 0 errors, 0 failures, 0 skipped" (24 session tests plus copyright, flake8, pep257).
  - `timeout -k 10 120 python3 -m pytest -q -p no:cacheprovider test/test_launch_session.py`: "24 passed" in 8 runs (about 2.3 s each).
  - The step 2 script against `161ef1e`, same bounds: "TOTAL runs=20 passes=20 hangs=0 other=0".
- **How the package worktree's scripts behaved** (first run on this machine):
  - `timeout -k 10 600 ./build.sh --parallel-workers 1`: rc 0, built the one package (symlink install, `--allow-overriding ros2launch_session`) in 3.6 s. The log confirms `parallel_workers=1`, so extra arguments reach colcon even though they follow `--cmake-args`. Only a setuptools "Unbuilt egg for pytest-repeat" warning on stderr.
  - `./test.sh` also worked as written, taking `--parallel-workers 1` through to `colcon test`.
  - Neither script needed a repair or a fallback.
- **Open:**
  - The hang guard's faulthandler watchdog thread makes Python 3.12 warn "multi-threaded, use of fork() may lead to deadlocks" 16 times in `test_flake8.py` (flake8 forks workers). The warnings go away with `--noconftest`, and all tests pass. How to handle it is open (leave it, skip the guard for the lint tests, or something else).
  - Scratch files were removed.

## Local Review (Pre-Push)
**Status**: complete
**When**: 2026-12-02 09:37 -05:00
**By**: Claude Code Agent (claude-opus-5-5)
**Verdict**: changes-requested

**Branch**: feature/issue-6 at `1407892`
**Base**: origin/jazzy
**Depth**: Deep (reason: 200+ changed lines)
**Must-fix**: 1 | **Suggestions**: 5
**Round**: 1 | **Ship**: continue — round 1: 1 must-fix; first round always re-reviews after fixes

Verified: `cd <package worktree> && timeout -k 10 300 ./test.sh --parallel-workers 1` gave rc 0, "Summary: 27 tests, 0 errors, 0 failures, 0 skipped" (16 fork warnings in test_flake8). Must-fix 1 reproduced with a counting OnShutdown handler: branch 2 calls per run in 10 of 10 runs, origin/jazzy 1 in 10 of 10. launch_manager_proto (manager.py) read: unaffected (its `_GroupSession` keeps proc_info empty, so the context exit never calls shutdown()).

Cross-model: Gemini ran (EXIT=0), 6 suggestions, of substance (two kept, one merged). Codex ran (EXIT=0), short but substantive, 2 findings, both real (one kept as must-fix, one downgraded to a suggestion). Claude adversarial ran: 6 suggestions, one false positive, one merged.

### Findings
- [x] (must-fix) Duplicate Shutdown events: `_emit_shutdown` guards only on `context.is_shutdown`, which flips when the event is processed, so the README's on_ready pattern (callback shutdown() + `_run_callback` finally) runs user OnShutdown handlers twice every run (base: once); "idempotent" does not hold. Fix direction open (per-session flag vs service-level check); add an OnShutdown-count test — `ros2launch_session/launch_session.py:346`
- [x] (suggestion) Re-run of the same LaunchService: upstream never resets `context.is_shutdown`, so a session's shutdown() is a silent no-op there and the stale-callback identity check does not hold; narrow, because upstream also blocks process starts on a re-run (execute_local.py:660). Document one run per service or track per-run state — `ros2launch_session/launch_session.py:344`
- [x] (suggestion) Hang guard fork warnings: not a real deadlock risk (the watchdog C thread holds nothing a forked child needs; the child has no watchdog; checked by experiment); smallest handling is to skip arming the guard for `linter`-marked tests, or a docstring sentence — `test/conftest.py:64`
- [x] (suggestion) `_run_service_with_worker`: a worker error before the service is stopped leaves `ls.run()` blocked until the guard kills pytest, hiding the error; add a fallback shutdown in `target()`'s except — `test/test_launch_session.py:46`
- [x] (suggestion) `timeout=_SHUTDOWN_WAIT` is bound at def time, so overriding the class constant does not change the default though the comment implies it — `ros2launch_session/launch_session.py:86`
- [x] (suggestion) README: context exit calls shutdown() only if the session started a process (line 103 says "any processes still running"); the "following ls.shutdown() returns without waiting" claim holds only then — `README.md:103`

## Implementation
**Status**: complete
**When**: 2026-12-02 09:44 -05:00
**By**: Claude Code Agent (claude-opus-5-5)

**Branch**: feature/issue-6 at `2e80e69`
**Addressed**: Local Review (Pre-Push) at `1407892` (2026-12-02 09:37 -05:00)
**Commits**: `8031c40`, `33c9b5d`, `74edde9`, `79db820`, `3ab851e`, `2e80e69`

### Actions
- [x] (must-fix) Duplicate Shutdown events — `ros2launch_session/launch_session.py:346`. Fixed in `8031c40`. A module-level `weakref.WeakSet` of services on which a session has queued a Shutdown; `_emit_shutdown` (loop thread only, so no lock) skips when the service is in it, adds it, then queues. The pre-start request now goes through `_emit_shutdown` from the start hook instead of returning an `EmitEvent`, so all queueing has one guard. The dedup is service-level, not per session, so two borrowed sessions on one service also queue one event (base dedup was service-level too, through `LaunchService._shutdown`).
  - Why no request is lost: the marker is set only in the same loop-thread step that puts the Shutdown in the service's queue, and only while `event_loop is loop` and `context.is_shutdown` is false. `run_async` ends only when the service is shutting down and idle, and idle needs an empty event queue, so a queued Shutdown is always processed in that run (only a cancelled or crashed run leaves it, and then the run is over). A request made while an earlier one is queued but not processed is therefore covered by that one, and a borrowed caller's wait still polls `context.is_shutdown` whether or not its own call queued. A later run: an owned session runs once (run() refuses a second call) and each new session has a new service; a re-run of a borrowed service is now documented as unsupported, and there `is_shutdown` is still set from the first run, so the old code was already a no-op and the marker changes nothing.
  - Properties kept: no service lock taken, no wait in owned mode, the bounded lock-free wait in borrowed mode, a request before start remembered, a caller's own `ls.shutdown()` after a borrowed session returning without waiting (`test_from_service_readme_pattern_repeated` passes).
  - Tests: `test_readme_on_ready_pattern_shuts_down_once` (README on_ready pattern, 5 runs, counts OnShutdown calls) and `test_borrowed_sessions_shut_down_once` (two borrowed sessions, `timeout=0` then a waiting call). Before the change: `timeout -k 10 120 python3 -m pytest -q -p no:cacheprovider test/test_launch_session.py -k "shuts_down_once or shut_down_once"` gave "2 failed" (2 calls and 3 calls). After: same command, "2 passed".
- [x] (suggestion) Re-run of the same LaunchService — `ros2launch_session/launch_session.py:344`. Fixed in `33c9b5d`, docs only: "one run per service" with the reason (upstream never resets `context.is_shutdown`; upstream refuses to start processes on a re-run) in the README, the `shutdown()` and `from_service()` docstrings, and the `_emit_shutdown` docstring (a late callback landing in a re-run on a reused loop is caught by `is_shutdown`, not the identity check). No per-run state tracking; the dedup did not need it.
- [x] (suggestion) Hang guard fork warnings — `test/conftest.py:64`. Fixed in `74edde9`: the guard is not armed for `linter`-marked tests, and the conftest docstring says so and why. No warning filter. `timeout -k 10 120 python3 -m pytest -q -p no:cacheprovider test/test_flake8.py` gave "1 passed, 16 warnings" with the previous conftest and "1 passed" with the new one; the full `./test.sh` output has no fork warning.
- [x] (suggestion) `_run_service_with_worker` fallback — `test/test_launch_session.py:46`. Fixed in `79db820`: on a worker error, `_stop_service_soon(ls)` schedules `ls.shutdown(force_sync=True)` on the loop thread (never a bare cross-thread `LaunchService.shutdown()`), waiting at most 5 s for a loop that has not started. Shown with a temporary test (removed) whose worker raises: with the fallback "2 passed in 0.64s" (error raised by the helper); with the line removed, the guard killed pytest after 15 s ("Timeout (0:00:15)!", rc 1), the error hidden.
- [x] (suggestion) `timeout` default vs comment — `ros2launch_session/launch_session.py:86`. Fixed in `3ab851e` by correcting the comment: the default is bound at class definition and overriding `_SHUTDOWN_WAIT` changes nothing; pass `timeout=`. Resolving at call time would need a sentinel default and would stop refusing `None` (a tested contract).
- [x] (suggestion) README context-exit statement — `README.md:103`. Fixed in `2e80e69`: the context exit calls `shutdown()` only if the session started a process, and that shuts down the whole service; the "following `ls.shutdown()` returns without waiting" claim is stated as holding only then, with "call `session.shutdown()` yourself" for a session that may have started nothing. `from_service()` docstring matches.

### Verification (fixed code at `2e80e69`)
- `cd <package worktree> && timeout -k 10 300 ./test.sh --parallel-workers 1`: rc 0, "Summary: 29 tests, 0 errors, 0 failures, 0 skipped" (26 session tests plus copyright, flake8, pep257), no fork warnings.
- Fresh-process runs, each `timeout -k 5 <per-run> python3 -m pytest -q -p no:cacheprovider <test>`, the whole batch under `timeout -k 10 550`:
  - `test_echo_and_shutdown` (40 s per run): "TOTAL runs=20 passes=20 hangs=0 other=0".
  - `test_from_service_readme_pattern_repeated` (100 s per run): "TOTAL runs=10 passes=10 hangs=0 other=0".
- Also, under `timeout -k 10 300`: `test_readme_on_ready_pattern_shuts_down_once` 10/10, `test_borrowed_sessions_shut_down_once` 10/10, `test_many_short_sessions` 3/3, no hangs.
- Hooks: this repository has no pre-commit config and no git hooks installed, so the commits ran none (none were skipped with --no-verify); flake8 and pep257 ran by hand on the changed code and through `./test.sh`. Scratch files were removed.

### Open
- The README borrowed example has no `try/finally` around the `with` block: if `wait_for_startup()` raises, `ls.shutdown()` is not reached and `ls.run()` keeps running. Same on origin/jazzy; not in this round's findings, so not changed.

## Local Review (Pre-Push)
**Status**: complete
**When**: 2026-12-02 09:55 -05:00
**By**: Claude Code Agent (claude-opus-5-5)
**Verdict**: changes-requested
**Dispatch**: resumed (agent a4a6c850b3ea79689, resume 1 of 3)

**Branch**: feature/issue-6 at `7d5b769`
**Base**: origin/jazzy
**Depth**: Deep (reason: 200+ changed lines on the whole diff; fix round classified as a first review)
**Must-fix**: 1 | **Suggestions**: 2
**Round**: 2 | **Ship**: recommended — round 2: 1 mechanical must-fix (prev 1), not rising; fix and ship

Verified: `cd <package worktree> && timeout -k 10 300 ./test.sh --parallel-workers 1`: rc 0, "Summary: 29 tests, 0 errors, 0 failures, 0 skipped", no fork warnings. Bounded experiment (`timeout -k 10 120`) on the dedup set: a pre-start shutdown() ends the run with 1 OnShutdown call and rc 0 in 5 of 5 runs for each of shutdown_when_idle False and True; two borrowed sessions requesting while the loop is blocked (event queued, not processed) gave 1 call, rc 0, the waiting call returned once the loop freed (3 of 3); the WeakSet holds no strong reference (entries left only for services still referenced elsewhere). Claude adversarial: replacing the set with a never-member set made both new dedup tests fail (2 and 3 calls), so they exercise it. launch_manager_proto unaffected (`_GroupSession` never calls shutdown()). Codex's finding reproduced: branch 2 OnShutdown calls in 3 of 3 runs; origin/jazzy hangs in the same scenario (cut at 90 s), so not a regression against the base.

Round 1 findings: all six closed (dedup of the session's own requests, one-run-per-service docs, guard off for linter tests, worker-error fallback, timeout comment, README context exit).

Host's open question: the README borrowed example's missing try/finally belongs in this pull request as a suggestion (this PR rewrote the paragraph after it and now describes the raise path); not must-fix, origin/jazzy has the same gap.

Cross-model: Gemini ran (EXIT=0), 6 suggestions, of substance (one merged into suggestion 1, the rest dropped as minor or already documented). Codex ran (EXIT=0), short (1 finding) but substantive with its own repro, confirmed: it is the must-fix. Claude adversarial ran: no must-fix, 3 suggestions (two merged into suggestion 1, one into suggestion 2).

### Findings
- [x] (must-fix) The docstring promise "at most one Shutdown event is queued, so OnShutdown handlers run once" is false when an upstream shutdown source (exception path, SIGINT, a caller's bare ls.shutdown()) fires while the session's Shutdown is queued but unprocessed: an OpaqueFunction that calls the borrowed shutdown() and then raises runs OnShutdown twice (3 of 3). Mechanical fix: narrow the claim to the session's own calls and name the upstream sources; coordinating with upstream state (private `_shutdown(force_sync=True)` on the loop thread) is optional — `ros2launch_session/launch_session.py:267`
- [x] (suggestion) `_SHUTDOWN_QUEUED` comment: entries do outlive the run (harmless only because `is_shutdown` stays set), and the set is shared across loops (per-entry single-threaded, safe under the GIL); say so, and move `.add()` after `emit_event_sync` — `ros2launch_session/launch_session.py:37`
- [x] (suggestion) README borrowed example: wrap the `with` block in try/finally with `ls.shutdown()` in the finally, since a raise in `wait_for_startup()` otherwise leaves `ls.run(shutdown_when_idle=False)` running forever; re-wrap the long line at 114 — `README.md:93`

## Implementation
**Status**: complete
**When**: 2026-12-02 09:58 -05:00
**By**: Claude Code Agent (claude-opus-5-5)
**Dispatch**: resumed (agent aad3a2bc151bf3006, resume 1 of 3)

**Branch**: feature/issue-6 at `507c8f5`
**Addressed**: Local Review (Pre-Push) at `7d5b769` (2026-12-02 09:55 -05:00)
**Commits**: `f305780`, `5a1cca9`, `507c8f5`

### Actions
- [x] (must-fix) Run-once promise false against upstream shutdown paths — `ros2launch_session/launch_session.py:267`. Fixed in `f305780` with the mechanical fix: the `shutdown()` docstring now says the sessions queue at most one Shutdown between them, so their own calls alone run the OnShutdown handlers once, and names the upstream paths that queue a second one while the session's event is still queued (an exception in the launch loop, SIGINT, a bare `LaunchService.shutdown()`). `_emit_shutdown`'s summary line now says "session Shutdown event". The README makes no run-once promise (its API row says "idempotent", about calls), so it is unchanged. Upstream's private `_shutdown(force_sync=True)` was not used: the plan chose public API only.
- [x] (suggestion) `_SHUTDOWN_QUEUED` comment and `.add()` order — `ros2launch_session/launch_session.py:37`, `:373`. Fixed in `5a1cca9`: the comment now says the set is shared by every service and loop, each entry is read and written only on its own service's loop thread, and an entry outlives the run, harmless only because upstream never resets `context.is_shutdown` (one run per service). `.add()` now follows `emit_event_sync`. No test changed behaviour: `test/test_launch_session.py` gave "26 passed" right after the move.
- [x] (suggestion) README borrowed example without try/finally; long line — `README.md:93`, `:114`. Fixed in `507c8f5`: the worker wraps the `with` block in `try`/`finally: ls.shutdown()`. The paragraph after it says that when `wait_for_startup()` raises, the context exit calls nothing and the `finally` stops the service with a bare `ls.shutdown()`, which avoids the upstream hazard unless something else (SIGINT, a launch-loop exception) is stopping the service at that moment. The 113-character line is re-wrapped; the only lines over 80 left are the API table rows. `test_from_service_readme_pattern_repeated` mirrors the example, so its worker takes the same `try`/`finally` shape, with an unchanged success path. `test_from_service_with_running_service` already had a `finally: ls.shutdown()`.

### Verification (at `507c8f5`)
- `cd <package worktree> && timeout -k 10 300 ./test.sh --parallel-workers 1`: rc 0, "Summary: 29 tests, 0 errors, 0 failures, 0 skipped", no fork warnings.
- Fresh-process runs, each `timeout -k 5 <per-run> python3 -m pytest -q -p no:cacheprovider <test>`, whole batch under `timeout -k 10 500`:
  - `test_echo_and_shutdown` (40 s per run): "TOTAL runs=10 passes=10 hangs=0 other=0"
  - `test_readme_on_ready_pattern_shuts_down_once` (80 s per run): "TOTAL runs=10 passes=10 hangs=0 other=0"
  - `test_borrowed_sessions_shut_down_once` (40 s per run): "TOTAL runs=10 passes=10 hangs=0 other=0"
- `ament_flake8` and `ament_pep257` on the changed code: "No problems found". The repository has no pre-commit config or git hooks, so the commits ran none and none were bypassed. Scratch files were removed.

## Local Review (Pre-Push)
**Status**: complete
**When**: 2026-12-02 10:00 -05:00
**By**: Claude Code Agent (claude-opus-5-5)
**Verdict**: approved
**Dispatch**: resumed (agent a4a6c850b3ea79689, resume 2 of 3)

**Branch**: feature/issue-6 at `c8c488d`
**Base**: origin/jazzy
**Depth**: Deep (reason: round 3 convergence check per handoff)
**Must-fix**: 0 | **Suggestions**: 1
**Round**: 3 | **Ship**: recommended — no must-fix findings; remaining suggestions can be applied or tracked

Scope: the round 2 findings and the fix diff since `f1b9dcc` (`f305780`, `5a1cca9`, `507c8f5`). Verified: `cd <package worktree> && timeout -k 10 300 ./test.sh --parallel-workers 1`: rc 0, "Summary: 29 tests, 0 errors, 0 failures, 0 skipped". A fresh narrow Claude adversarial pass (read only, checked against launch 3.4.13) agrees: the narrowed docstring and the dedup comment are accurate, marking after `emit_event_sync` is the safer order, the test still exercises the README pattern, and the bare `ls.shutdown()` in the example's `finally` is safe with `shutdown_when_idle=False` unless SIGINT or a loop exception is stopping the service, as the README says.

Round 2 findings: all three closed (run-once promise limited to the sessions' own calls with the upstream paths named; dedup comment corrected and `.add()` after the emit; README example with try/finally, long line re-wrapped, test mirrors it).

Cross-model: Gemini skipped (round-3 convergence check, per handoff). Codex skipped (round-3 convergence check, per handoff). Claude adversarial ran (narrow, fix diff only): 1 suggestion, merged below.

### Findings
- [ ] (suggestion) "If `wait_for_startup()` raises, the session started nothing" holds for the example's one process only; the context exit checks every recorded process, so with several processes (or a misspelled name) it does call shutdown(). Say "if … raises and no process of the session started" — `README.md:115`

## Checkpoint
**Status**: complete
**When**: 2026-12-02 10:00 -05:00
**By**: Claude Code Agent (claude-fable-5-2)
**Decided-by**: host (round 3 of the pre-push review approved the branch with 0 must-fix)
**After**: publish
**Decision**: publish

Three pre-push review rounds: round 1 found 1 must-fix (duplicate Shutdown events) and 5 suggestions, all fixed; round 2 found 1 must-fix (a docstring promise) and 2 suggestions, all fixed; round 3, a narrow convergence check, approved with 1 suggestion left open (`README.md:115`: "If `wait_for_startup()` raises, the session started nothing" holds for the example's single process, not in general). The last full test run at the reviewed head reported "Summary: 29 tests, 0 errors, 0 failures, 0 skipped". This is a project issue, so the host runs no full pre-commit pass; the repository has no pre-commit configuration.

Outside reviewers: Gemini ran in rounds 1 and 2 (suggestions only); Codex ran in rounds 1 and 2 and found both must-fixes; both were skipped in round 3 (convergence check).

## Integrated Review
**Status**: complete
**When**: 2026-12-02 10:03 -05:00
**By**: Claude Code Agent (claude-opus-5-5)
**Reviews-read**: none

**PR**: #7 at `5162d71`
**Sources**: 1 (Local Review (Pre-Push) @ `c8c488d` (covers `5162d71` via bookkeeping); no GitHub reviews, conversation comments or CI checks on the head)
**Cross-source confirmations**: 0
**CI**: none

The PR has no reviews or comments, and the repository has no `.github/workflows`, so no check runs on the head. The only open finding is the round-3 pre-push review's suggestion. Checked against the code: `from_service()`'s context exit (`ros2launch_session/launch_session.py:487-490`) calls `session.shutdown()` when `session._proc_info.process_names()` is non-empty, i.e. when any process of the session started, not only the one passed to `wait_for_startup()`. So "If `wait_for_startup()` raises, the session started nothing" is true for the example's single process but not in general (several processes, or a misspelled name passed to `wait_for_startup()`). Valid; documentation accuracy, not a must-fix.

### Findings
- [x] (suggestion, Local Review (Pre-Push) @ `c8c488d`, covers `5162d71` via bookkeeping) README says "If `wait_for_startup()` raises, the session started nothing"; the context exit checks every recorded process, so this holds only for the example's one process. Reword to "if `wait_for_startup()` raises and no process of the session started" — `README.md:115`

### False positives

## Checkpoint
**Status**: complete
**When**: 2026-12-02 10:03 -05:00
**By**: Claude Code Agent (claude-fable-5-2)
**Decided-by**: host (one valid suggestion is open, a one-sentence README correction; fixing it now costs less than carrying it to the merge question)
**After**: findings
**Decision**: address

The Integrated Review for pull request 7 has one open finding, a suggestion: `README.md:115` says "If `wait_for_startup()` raises, the session started nothing", which holds only for the example's single process. The context exit calls `session.shutdown()` if any process of the session started. Fix: "if `wait_for_startup()` raises and no process of the session started". CI: none (the repository has no workflow). Reviews-read: none.

## Implementation
**Status**: complete
**When**: 2026-12-02 10:03 -05:00
**By**: Claude Code Agent (claude-opus-5-5)
**Dispatch**: resumed (agent aad3a2bc151bf3006, resume 2 of 3)

**PR**: #7 at `87ed635`
**Addressed**: Integrated Review at `5162d71` (2026-12-02 10:03 -05:00)
**Commits**: `87ed635`

### Actions
- [x] (suggestion) README raise-path condition — `README.md:115`. Fixed in `87ed635`: the sentence now reads "If `wait_for_startup()` raises and no process of the session started, the context exit calls nothing; the `finally` still stops the service, with a bare `ls.shutdown()`." The rest of the paragraph already follows from that condition and is unchanged. The `from_service()` docstring has no such sentence; its "If the session started no process, nothing is called" already states the correct condition, so it is unchanged.

README-only change, so no test run (per the host's direction). The repository has no pre-commit config or git hooks, so the commit ran none and none was bypassed.

## Local Review
**Status**: complete
**When**: 2026-12-02 10:04 -05:00
**By**: Claude Code Agent (claude-opus-5-5)
**Verdict**: approved
**Dispatch**: resumed (agent a4a6c850b3ea79689, resume 3 of 3)

**PR**: #7 at `b21e567`
**Depth**: Deep (reason: 200+ changed lines on the whole diff; this pass scoped by the host to the one README commit since the round 3 approval)
**Must-fix**: 0 | **Suggestions**: 0

Scope: commit `87ed635`, the only change since the round 3 approval at `9493b32`; the rest of `9493b32..b21e567` is records under `.agent/work-plans/issue-6/`. PR head `b21e567` equals the local HEAD. The new sentence ("If `wait_for_startup()` raises and no process of the session started, the context exit calls nothing") matches the code: `from_service`'s exit calls `shutdown()` only when `process_names()` is non-empty (`ros2launch_session/launch_session.py:488-489`). It closes the round 3 suggestion at `README.md:115`. No test run: README-only change. PR 7 has no review comments yet.

Cross-model: Gemini skipped by the host: one README sentence; the cross-model cold read of the final diff follows at the pre-merge point. Codex skipped by the host: one README sentence; the cross-model cold read of the final diff follows at the pre-merge point.

### Findings
- [ ] No issues found. LGTM.

## Integrated Review
**Status**: complete
**When**: 2026-12-02 10:05 -05:00
**By**: Claude Code Agent (claude-opus-5-5)
**Dispatch**: resumed (agent aa0e262e19bddf77d, resume 1 of 3)
**Reviews-read**: none

**PR**: #7 at `d99b6aa`
**Sources**: 1 (Local Review @ `b21e567` (covers `d99b6aa` via bookkeeping); no GitHub reviews, conversation comments or CI checks at the pushed head `b21e567`)
**Cross-source confirmations**: 0
**CI**: none

Second triage round. The PR still has no reviews or comments, and the repository has no `.github/workflows`, so no check runs. The one finding the previous Integrated Review (at `5162d71`) left open, the round-3 pre-push suggestion at `README.md:115`, was fixed in `87ed635`. I checked it: the README now reads "If `wait_for_startup()` raises and no process of the session started, the context exit calls nothing", which matches `from_service()`'s exit (`ros2launch_session/launch_session.py:488-490`), where `shutdown()` is called only when `process_names()` is non-empty. The PR-mode Local Review at `b21e567` approved with 0 must-fix and 0 suggestions. The `sources` helper lists the pre-push entry at `c8c488d` as stale (README changed since); its only open finding is the one closed here.

### Findings
- [x] (suggestion, Local Review (Pre-Push) @ `c8c488d`) README raise-path condition: closed in `87ed635`, verified against the code — `README.md:115`

### False positives

## Local Review
**Status**: complete
**When**: 2026-12-02 10:07 -05:00
**By**: Claude Code Agent (claude-opus-5-5)
**Verdict**: approved

**PR**: #7 at `b21e567`
**Depth**: Deep (reason: cold read, cross-model only: codex, per handoff; 1547 changed lines)
**Must-fix**: 0 | **Suggestions**: 0

Codex (only reader; given the PR title, URL and the diff of README.md, launch_session.py, test/conftest.py and test/test_launch_session.py, no work-plan files and no earlier findings) completed in 29 s: "No issues found." Its summary says the hand-off avoids the upstream blocking call, the start flag and loop checks cover the lifecycle races, and the tests address the main failure modes; it read the local Jazzy launch sources and ran no tests. The answer is short (340 bytes) but specific, not a quota or permission message. Specialists 5a-5d skipped per handoff.

### Findings
- [ ] No issues found. LGTM.

## Integrated Review
**Status**: complete
**When**: 2026-12-02 10:07 -05:00
**By**: Claude Code Agent (claude-opus-5-5)
**Dispatch**: resumed (agent aa0e262e19bddf77d, resume 2 of 3)
**Reviews-read**: none

**PR**: #7 at `178f772`
**Sources**: 2 (Local Review @ `b21e567`, Codex cold read (covers `178f772` via bookkeeping); Local Review @ `b21e567`, Claude PR-mode pass on `87ed635` (covers `178f772` via bookkeeping); no GitHub reviews, conversation comments or CI checks at the pushed head `b21e567`)
**Cross-source confirmations**: 0
**CI**: none

Third triage round. My fetch again found 0 reviews, 0 conversation comments and 0 check-runs at the pushed head `b21e567`; the repository has no `.github/workflows`. Since the previous Integrated Review the only new entry is the cross-model cold read: Codex alone, given the PR title, URL and the code diff (README.md, launch_session.py, test/conftest.py, test/test_launch_session.py) without work-plan files or earlier findings, approved with 0 findings. Its answer was short: 340 bytes in 29 s, "No issues found." with a two-sentence summary (the hand-off avoids the upstream blocking call; the start flag and loop checks cover the lifecycle races, and the tests cover the main failure modes). The reviewer judged it specific, not a quota or permission message. It ran no tests. Its short length means it adds little beyond the Claude rounds, but it contradicts nothing in them. The `sources` helper finds no open local findings; the stale pre-push entry at `c8c488d` holds only the README suggestion, closed in `87ed635` and ruled on in the previous Integrated Review.

### Findings
- [x] No open findings from any source at this head.

### False positives

## Checkpoint
**Status**: complete
**When**: 2026-12-02 10:08 -05:00
**By**: Claude Code Agent (claude-fable-5-2)
**Decided-by**: owner
**After**: merge
**Decision**: merge

Asked, with the decision summary in the dialog: "Merge pull request 7 into `jazzy`?" Owner's answer: "Merge".

State shown to him: three plan reviews; three pre-push code review rounds (two must-fixes found and fixed); one suggestion fixed after publishing and re-reviewed; triage with nothing open; a Codex cold read with no findings, its answer short (29 s, two sentences). The repository has no CI, so every test result is a local run: "Summary: 29 tests, 0 errors, 0 failures, 0 skipped" at the last code head that changed code under test, and 20 of 20 clean fresh-process runs of `test_echo_and_shutdown`. Not checked: the SIGINT path (read, not run), launch versions other than Jazzy 3.4.13. Told: the built project11 tree needs a sync and a rebuild to pick the fix up, asked separately.

Outside reviewers: Gemini ran in pre-push rounds 1 and 2 (suggestions only); Codex ran in rounds 1 and 2 (found both must-fixes) and as the cold read (no findings, short answer).
