# Copyright 2025 University of New Hampshire, Center for Coastal and Ocean Mapping
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Functional tests for LaunchSession."""

import asyncio
import functools
import logging
import threading
import time
import types

import launch
import launch.actions
import launch.event_handlers
import launch.events.process
import osrf_pycommon.process_utils
import pytest

from ros2launch_session import LaunchSession


def _stop_service_soon(ls, *, limit=5.0):
    """
    Ask ``ls`` to stop, from another thread, without waiting on its loop.

    A bare ``ls.shutdown()`` from another thread can block for good on a loop
    that is leaving (issue #6), so the request runs on the loop thread. If the
    run has not started yet, this waits for it, at most ``limit`` seconds.
    """
    deadline = time.monotonic() + limit
    while time.monotonic() < deadline:
        loop = ls.event_loop
        if loop is not None:
            try:
                loop.call_soon_threadsafe(
                    functools.partial(ls.shutdown, force_sync=True)
                )
            except RuntimeError:
                pass  # The loop is closed: the run has ended.
            return
        time.sleep(0.01)


def _run_service_with_worker(ls, worker, *, run=None, join_timeout=10):
    """
    Run ``worker`` on a thread while ``ls`` runs on the main thread.

    ``LaunchService.run()`` must be called from the main thread, so borrowed
    sessions are used from a worker thread. Re-raises the worker's error. A
    worker that raises also stops the service, so its error surfaces instead
    of ``run`` blocking until the hang guard ends the test process.

    :param run: Callable that runs the service; defaults to
        ``ls.run(shutdown_when_idle=False)``.
    :returns: Whatever ``run`` returned.
    """
    errors = []

    def target():
        try:
            worker()
        except BaseException as e:  # noqa: B902 - re-raised on the main thread
            errors.append(e)
            _stop_service_soon(ls)

    thread = threading.Thread(target=target, daemon=True)
    thread.start()
    if run is None:
        result = ls.run(shutdown_when_idle=False)
    else:
        result = run()
    thread.join(timeout=join_timeout)
    assert not thread.is_alive(), 'worker thread did not finish'
    if errors:
        raise errors[0]
    return result


def _idle_service():
    """Create a LaunchService with an empty description to start from."""
    ls = launch.LaunchService(noninteractive=True)
    ls.include_launch_description(launch.LaunchDescription([]))
    return ls


def test_echo_and_shutdown():
    """Verify that a simple echo command runs, output is captured, and exits cleanly."""
    ld = launch.LaunchDescription([
        launch.actions.ExecuteProcess(
            cmd=['echo', 'hello launch session'],
            output='both',
        ),
    ])

    session = LaunchSession(ld)

    def on_ready(s):
        s.wait_for_output('hello launch session', timeout=10, stream='stdout')

    exit_code = session.run(on_ready=on_ready)
    assert exit_code == 0


def test_shutdown_long_running_process():
    """Verify that shutdown() terminates a long-running process cleanly."""
    ld = launch.LaunchDescription([
        launch.actions.ExecuteProcess(
            cmd=['sleep', '60'],
        ),
    ])

    session = LaunchSession(ld)

    def on_ready(s):
        s.wait_for_startup('sleep', timeout=10)
        s.shutdown()

    exit_code = session.run(on_ready=on_ready)
    # Exit code is non-zero because sleep was killed
    assert exit_code is not None


def test_run_not_allowed_on_borrowed_service():
    """Verify that run() raises on a borrowed-service session."""
    ls = launch.LaunchService(noninteractive=True)
    ld = launch.LaunchDescription([])

    with pytest.raises(RuntimeError, match='Cannot call run'):
        with LaunchSession.from_service(ls, ld) as session:
            session.run()


def test_wait_for_shutdown():
    """Verify wait_for_shutdown() returns after a short-lived process exits."""
    ld = launch.LaunchDescription([
        launch.actions.ExecuteProcess(
            cmd=['echo', 'done'],
            output='both',
        ),
    ])

    session = LaunchSession(ld)

    def on_ready(s):
        s.wait_for_shutdown('echo', timeout=10)

    exit_code = session.run(on_ready=on_ready)
    assert exit_code == 0


def test_from_service_with_running_service():
    """Verify from_service() works with a LaunchService running on the main thread."""
    ls = launch.LaunchService(noninteractive=True)

    # Include an empty launch description so the service has something to start with
    ls.include_launch_description(launch.LaunchDescription([]))

    errors = []

    def worker():
        try:
            ld = launch.LaunchDescription([
                launch.actions.ExecuteProcess(
                    cmd=['echo', 'from_service test'],
                    output='both',
                ),
            ])

            with LaunchSession.from_service(ls, ld) as session:
                session.wait_for_output(
                    'from_service test', timeout=10, stream='stdout'
                )
                session.wait_for_shutdown('echo', timeout=10)
        except Exception as e:
            errors.append(e)
        finally:
            ls.shutdown()

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()

    # run() must be called from the main thread
    ls.run(shutdown_when_idle=False)
    thread.join(timeout=5)

    if errors:
        raise errors[0]


def test_run_twice_raises():
    """Verify that calling run() a second time raises RuntimeError."""
    ld = launch.LaunchDescription([
        launch.actions.ExecuteProcess(
            cmd=['echo', 'once'],
            output='both',
        ),
    ])

    session = LaunchSession(ld)
    session.run()

    with pytest.raises(RuntimeError, match='already been called'):
        session.run()


def test_callback_error_propagation():
    """Verify that exceptions from on_ready callbacks are re-raised by run()."""
    ld = launch.LaunchDescription([
        launch.actions.ExecuteProcess(
            cmd=['sleep', '10'],
        ),
    ])

    session = LaunchSession(ld)

    def on_ready(s):
        s.wait_for_startup('sleep', timeout=5)
        raise ValueError('test error from callback')

    with pytest.raises(ValueError, match='test error from callback'):
        session.run(on_ready=on_ready)


# Regression tests for issue #6: run() and borrowed sessions must not hang on
# shutdown, and shutdown() must never wait on a loop that is leaving.


@pytest.mark.hang_limit(20)
@pytest.mark.parametrize('shutdown_when_idle', [False, True])
def test_shutdown_before_run_ends_run(shutdown_when_idle):
    """A shutdown() before run() is remembered and ends the run promptly."""
    ld = launch.LaunchDescription([
        launch.actions.ExecuteProcess(cmd=['sleep', '60']),
    ])
    session = LaunchSession(ld)
    session.shutdown()

    start = time.monotonic()
    session.run(shutdown_when_idle=shutdown_when_idle)
    assert time.monotonic() - start < 10

    # The process may start briefly; whatever started must have been stopped.
    for info in session.proc_info:
        assert isinstance(info, launch.events.process.ProcessExited), info


@pytest.mark.hang_limit(90)
def test_many_short_sessions():
    """Many short-lived sessions in a row all return from run()."""
    for i in range(20):
        text = 'short session {}'.format(i)
        ld = launch.LaunchDescription([
            launch.actions.ExecuteProcess(cmd=['echo', text], output='both'),
        ])
        session = LaunchSession(ld)

        def on_ready(s, text=text):
            s.wait_for_output(text, timeout=10, stream='stdout')

        assert session.run(on_ready=on_ready) == 0


@pytest.mark.hang_limit(20)
def test_shutdown_is_idempotent():
    """shutdown() twice from the callback, and once after run(), is harmless."""
    ld = launch.LaunchDescription([
        launch.actions.ExecuteProcess(cmd=['sleep', '60']),
    ])
    session = LaunchSession(ld)

    def on_ready(s):
        s.wait_for_startup('sleep', timeout=10)
        s.shutdown()
        s.shutdown()

    start = time.monotonic()
    session.run(on_ready=on_ready)
    assert time.monotonic() - start < 10

    start = time.monotonic()
    session.shutdown()
    assert time.monotonic() - start < 0.5


def _counting_on_shutdown(calls):
    """Register an OnShutdown handler that appends each call's reason to ``calls``."""
    return launch.actions.RegisterEventHandler(
        launch.event_handlers.OnShutdown(
            on_shutdown=lambda event, context: calls.append(event.reason)
        )
    )


@pytest.mark.hang_limit(60)
def test_readme_on_ready_pattern_shuts_down_once():
    """The README's on_ready pattern runs user OnShutdown handlers once per run."""
    for _ in range(5):
        calls = []
        ld = launch.LaunchDescription([
            _counting_on_shutdown(calls),
            launch.actions.ExecuteProcess(cmd=['sleep', '60']),
        ])
        session = LaunchSession(ld)

        def on_ready(s):
            s.wait_for_startup('sleep', timeout=10)
            # The README calls shutdown() here; run() calls it again after.
            s.shutdown()

        session.run(on_ready=on_ready)
        assert len(calls) == 1, calls


@pytest.mark.hang_limit(20)
def test_borrowed_sessions_shut_down_once():
    """Two borrowed sessions on one service queue one Shutdown between them."""
    ls = _idle_service()
    calls = []
    ld = launch.LaunchDescription([
        _counting_on_shutdown(calls),
        launch.actions.ExecuteProcess(cmd=['sleep', '60']),
    ])

    def worker():
        with LaunchSession.from_service(ls, ld) as first:
            first.wait_for_startup('sleep', timeout=10)
            second = LaunchSession._create_borrowed(ls)
            first.shutdown(timeout=0)
            second.shutdown(timeout=0)
            first.shutdown()

    _run_service_with_worker(ls, worker)
    assert len(calls) == 1, calls


@pytest.mark.hang_limit(90)
def test_from_service_readme_pattern_repeated():
    """The README's borrowed pattern, ending in ls.shutdown(), never hangs."""
    for i in range(10):
        ls = _idle_service()
        text = 'readme pattern {}'.format(i)
        ld = launch.LaunchDescription([
            launch.actions.ExecuteProcess(cmd=['echo', text], output='both'),
        ])

        def worker(ls=ls, ld=ld):
            try:
                with LaunchSession.from_service(ls, ld) as session:
                    session.wait_for_shutdown('echo', timeout=10)
                session.shutdown()
            finally:
                ls.shutdown()

        _run_service_with_worker(ls, worker)


def test_borrowed_shutdown_service_not_running():
    """shutdown() on a borrowed session whose service is not running returns at once."""
    ls = _idle_service()
    with LaunchSession.from_service(ls, launch.LaunchDescription([])) as session:
        start = time.monotonic()
        session.shutdown()
        assert time.monotonic() - start < 0.5


@pytest.mark.hang_limit(20)
def test_borrowed_shutdown_on_loop_thread():
    """shutdown() called on the service's own loop thread ends the service without waiting."""
    ls = _idle_service()
    sleep_action = launch.actions.ExecuteProcess(cmd=['sleep', '60'])
    ready = threading.Event()
    holder = {}
    calls = []

    def shut_down_from_loop(info, context):
        assert ready.wait(5)
        start = time.monotonic()
        holder['session'].shutdown()
        calls.append((time.monotonic() - start, threading.current_thread()))

    ld = launch.LaunchDescription([
        launch.actions.RegisterEventHandler(
            launch.event_handlers.OnProcessStart(
                target_action=sleep_action, on_start=shut_down_from_loop,
            )
        ),
        sleep_action,
    ])

    def worker():
        with LaunchSession.from_service(ls, ld) as session:
            holder['session'] = session
            ready.set()
            # Only the loop-thread shutdown() stops the sleep.
            session.wait_for_shutdown('sleep', timeout=10)

    _run_service_with_worker(ls, worker)
    assert len(calls) == 1
    elapsed, thread = calls[0]
    assert thread is threading.main_thread()
    assert elapsed < 0.5


@pytest.mark.hang_limit(20)
def test_borrowed_shutdown_stuck_loop_expires(caplog):
    """With the loop blocked, shutdown(timeout=...) gives up after the limit and warns."""
    ls = _idle_service()
    ld = launch.LaunchDescription([
        launch.actions.ExecuteProcess(cmd=['sleep', '60']),
    ])
    result = {}

    def worker():
        with LaunchSession.from_service(ls, ld) as session:
            session.wait_for_startup('sleep', timeout=10)
            # Block the loop after from_service() has returned, so only the
            # shutdown wait meets it.
            ls.event_loop.call_soon_threadsafe(time.sleep, 2.0)
            start = time.monotonic()
            session.shutdown(timeout=0.3)
            result['elapsed'] = time.monotonic() - start

    # launch's loggers do not propagate to the root logger, so listen on ours
    # directly (after LaunchService() has reset launch's logger handlers).
    logger = logging.getLogger('ros2launch_session')
    logger.addHandler(caplog.handler)
    try:
        _run_service_with_worker(ls, worker)
    finally:
        logger.removeHandler(caplog.handler)

    assert 0.3 <= result['elapsed'] < 1.5
    assert any(
        'did not take the shutdown' in record.getMessage()
        for record in caplog.records
    ), [record.getMessage() for record in caplog.records]


def test_borrowed_shutdown_on_closed_loop():
    """shutdown() on a borrowed session whose service loop is closed returns at once."""
    loop = asyncio.new_event_loop()
    loop.close()
    service = types.SimpleNamespace(
        event_loop=loop, context=types.SimpleNamespace(is_shutdown=False),
    )
    session = LaunchSession._create_borrowed(service)

    start = time.monotonic()
    session.shutdown()
    assert time.monotonic() - start < 0.5


@pytest.mark.hang_limit(20)
def test_borrowed_session_with_asyncio_run():
    """A borrowed session works when the caller runs the service under asyncio.run()."""
    ls = _idle_service()
    ld = launch.LaunchDescription([
        launch.actions.ExecuteProcess(
            cmd=['echo', 'asyncio run'], output='both',
        ),
    ])
    loop_closed = threading.Event()

    def worker():
        with LaunchSession.from_service(ls, ld) as session:
            session.wait_for_shutdown('echo', timeout=10)
        assert loop_closed.wait(10)
        start = time.monotonic()
        session.shutdown()
        assert time.monotonic() - start < 0.5

    previous = osrf_pycommon.process_utils.get_loop()

    def run():
        try:
            return asyncio.run(ls.run_async(shutdown_when_idle=False))
        finally:
            loop_closed.set()
            # asyncio.run() leaves no current loop; later tests need one.
            asyncio.set_event_loop(previous)

    assert _run_service_with_worker(ls, worker, run=run) == 0


@pytest.mark.parametrize('bad, error', [
    (-1, ValueError),
    (float('nan'), ValueError),
    (float('inf'), ValueError),
    ('5', TypeError),
    (None, TypeError),
    (True, TypeError),
])
def test_shutdown_timeout_refused(bad, error):
    """A negative, non-finite or non-numeric timeout is refused at the call."""
    session = LaunchSession(launch.LaunchDescription([]))
    with pytest.raises(error):
        session.shutdown(timeout=bad)


class _BareIncludeSession(LaunchSession):
    """A subclass with its own wrapper, shaped like launch_manager_proto's."""

    def _wrap_launch_description(self, launch_description):
        return launch.actions.IncludeLaunchDescription(
            launch.LaunchDescriptionSource(launch_description=launch_description)
        )


@pytest.mark.hang_limit(20)
def test_subclass_with_own_wrapper():
    """A subclass overriding _wrap_launch_description works through from_service()."""
    ls = _idle_service()
    included = threading.Event()
    ld = launch.LaunchDescription([
        launch.actions.ExecuteProcess(cmd=['echo', 'subclass'], output='both'),
        launch.actions.OpaqueFunction(function=lambda context: included.set()),
    ])

    def worker():
        with _BareIncludeSession.from_service(ls, ld) as session:
            assert isinstance(session, _BareIncludeSession)
            assert session.launch_service is ls
            # The subclass tracks no processes; wait until the service runs
            # the description (a shutdown before the loop starts does nothing).
            assert included.wait(10)
            session.shutdown()
        ls.shutdown()

    _run_service_with_worker(ls, worker)
