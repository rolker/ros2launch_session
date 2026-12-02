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

"""Managed ROS 2 launch sessions for reliable startup, monitoring, and shutdown."""

import asyncio
import contextlib
import math
import numbers
import threading
import time
import weakref

import launch
import launch.actions
import launch.event_handlers
import launch.events
import launch.logging

from launch_testing.io_handler import ActiveIoHandler
from launch_testing.proc_info_handler import ActiveProcInfoHandler
from launch_testing.tools.process import ProcessProxy

_SHUTDOWN_REASON = 'LaunchSession.shutdown() called'

# Services on which a session has queued a Shutdown event. The set is shared
# by every service and loop in the process, but each entry is read and
# written only on its own service's loop thread, so it needs no lock (one
# set operation at a time, under the GIL). An entry outlives the run and
# stays until the service is collected. That is harmless only because
# upstream never resets ``context.is_shutdown`` either, so a session's
# shutdown() does nothing on a later run anyway (one run per service; see
# LaunchSession.shutdown()).
_SHUTDOWN_QUEUED = weakref.WeakSet()


def _check_timeout(timeout):
    """Return ``timeout`` as a float, or raise if it is not a finite number >= 0."""
    if isinstance(timeout, bool) or not isinstance(timeout, numbers.Real):
        raise TypeError(
            'timeout must be a number of seconds, got {!r}'.format(timeout)
        )
    timeout = float(timeout)
    if not math.isfinite(timeout) or timeout < 0:
        raise ValueError(
            'timeout must be a finite number >= 0, got {!r}'.format(timeout)
        )
    return timeout


def _running_loop():
    """Return the asyncio loop running in this thread, or None."""
    try:
        return asyncio.get_running_loop()
    except RuntimeError:
        return None


class LaunchSession:
    """
    A managed launch session that provides reliable process lifecycle control.

    Composes existing ``launch`` and ``launch_testing`` APIs to provide:
    - Thread-safe process startup/shutdown monitoring
    - Output capture and pattern matching
    - Clean shutdown via LaunchService's SIGINT/SIGTERM/SIGKILL escalation

    Two usage modes:

    **Standalone mode** — owns the LaunchService, blocks on ``run()``:

    .. code-block:: python

        session = LaunchSession(my_launch_description)
        exit_code = session.run(on_ready=my_callback)

    **External service mode** — borrows an existing LaunchService:

    .. code-block:: python

        with LaunchSession.from_service(launch_service, my_ld) as session:
            session.wait_for_startup('my_node')
            # interact with the system...
    """

    # The default of shutdown()'s ``timeout``: seconds a borrowed session
    # waits for the service to take the shutdown. It is bound when the class
    # is defined, so overriding it later changes nothing; pass ``timeout=``.
    _SHUTDOWN_WAIT = 5.0
    # How often that wait looks (read at each call).
    _SHUTDOWN_POLL = 0.002

    def __init__(self, launch_description, *, noninteractive=True, debug=False):
        """
        Create a managed launch session.

        :param launch_description: The LaunchDescription to manage.
        :param noninteractive: If True (default), disable interactive features.
        :param debug: If True, enable debug output in the LaunchService.
        """
        self._launch_service = launch.LaunchService(
            noninteractive=noninteractive, debug=debug
        )
        self._proc_info = ActiveProcInfoHandler()
        self._proc_output = ActiveIoHandler()
        self._owns_service = True

        self._callback_error = None
        self._has_run = False
        self._init_shutdown_state(started=False)

        self._wrapped_ld = self._wrap_launch_description(launch_description)

    @classmethod
    def _create_borrowed(cls, launch_service):
        """Create a session that borrows an existing LaunchService."""
        session = cls.__new__(cls)
        session._launch_service = launch_service
        session._proc_info = ActiveProcInfoHandler()
        session._proc_output = ActiveIoHandler()
        session._owns_service = False
        session._callback_error = None
        session._has_run = False
        session._init_shutdown_state(started=True)
        session._wrapped_ld = None
        return session

    def _init_shutdown_state(self, *, started):
        """
        Set up the state shutdown() uses.

        ``_shutdown_lock`` guards only the two flags and is never held across a
        call into ``launch``. ``_started`` is True once the owned service's loop
        has started processing (always True for a borrowed session).
        ``_shutdown_requested`` remembers a shutdown() made before that.
        """
        self._shutdown_lock = threading.Lock()
        self._started = started
        self._shutdown_requested = False

    def _wrap_launch_description(self, launch_description):
        """
        Wrap a launch description with process tracking event handlers.

        This is the 4-handler pattern from launch_testing's _RunnerWorker.run().
        """
        return launch.LaunchDescription([
            launch.actions.RegisterEventHandler(
                launch.event_handlers.OnProcessStart(
                    on_start=lambda info, unused: self._proc_info.append(info)
                )
            ),
            launch.actions.RegisterEventHandler(
                launch.event_handlers.OnProcessStart(
                    on_start=lambda info, unused: self._proc_output.track(
                        info.process_name
                    )
                )
            ),
            launch.actions.RegisterEventHandler(
                launch.event_handlers.OnProcessExit(
                    on_exit=lambda info, unused: self._proc_info.append(info)
                )
            ),
            launch.actions.RegisterEventHandler(
                launch.event_handlers.OnProcessIO(
                    on_stdout=self._proc_output.append,
                    on_stderr=self._proc_output.append,
                )
            ),
            launch.actions.IncludeLaunchDescription(
                launch.LaunchDescriptionSource(
                    launch_description=launch_description
                )
            ),
        ])

    def run(self, on_ready=None, *, shutdown_when_idle=True):
        """
        Run the launch session, blocking until completion.

        Must be called from the main thread (LaunchService constraint).

        :param on_ready: Optional callback receiving this session. Called on a
            daemon thread immediately after the launch service starts processing.
            The callback should call ``shutdown()`` when done (a ``finally`` block
            ensures shutdown if the callback raises).
        :param shutdown_when_idle: If True (default), the launch service shuts
            down when all processes have exited.
        :returns: The launch service exit code.

        A ``shutdown()`` made before ``run()`` (or before the service's loop
        starts) is remembered: the run ends as soon as it starts. Processes in
        the description may still start briefly; they are then stopped.
        """
        if not self._owns_service:
            raise RuntimeError(
                'Cannot call run() on a session created with from_service(). '
                'The external LaunchService owns the event loop.'
            )

        if self._has_run:
            raise RuntimeError(
                'run() has already been called on this session. '
                'Create a new LaunchSession to run again.'
            )
        self._has_run = True

        # The start hook comes first, so it runs before the description.
        self._launch_service.include_launch_description(
            launch.LaunchDescription([
                launch.actions.OpaqueFunction(function=self._on_loop_start),
            ])
        )
        self._launch_service.include_launch_description(self._wrapped_ld)

        if on_ready is not None:
            thread = threading.Thread(
                target=self._run_callback, args=(on_ready,), daemon=True
            )
            thread.start()

        exit_code = self._launch_service.run(
            shutdown_when_idle=shutdown_when_idle
        )

        if self._callback_error is not None:
            raise self._callback_error

        return exit_code

    def _run_callback(self, on_ready):
        """Run the on_ready callback, ensuring shutdown on completion."""
        try:
            on_ready(self)
        except Exception as e:
            self._callback_error = e
        finally:
            self.shutdown()

    def _on_loop_start(self, context):
        """
        Start hook of an owned session; runs on the loop thread.

        Marks the session started and, if a shutdown() came before, queues
        the Shutdown event.
        """
        with self._shutdown_lock:
            self._started = True
            requested = self._shutdown_requested
        if requested:
            self._emit_shutdown(self._launch_service.event_loop)
        return None

    def shutdown(self, *, timeout=_SHUTDOWN_WAIT):
        """
        Shut down the launch session.

        Thread-safe and idempotent. Hands a ``Shutdown`` event to the launch
        service's loop, which starts LaunchService's SIGINT → SIGTERM → SIGKILL
        escalation for all managed processes. However often it is called,
        from however many sessions on one service, the sessions queue at most
        one ``Shutdown`` event between them, so these calls alone run the
        ``OnShutdown`` handlers once. Upstream's own shutdown paths do not
        know about that event: if one fires while it is still queued (an
        exception in the launch loop, SIGINT, or a bare
        ``LaunchService.shutdown()``), it queues a second ``Shutdown`` and
        the handlers run twice. It never calls
        ``LaunchService.shutdown()`` and never holds the service's lock, so it
        cannot deadlock against a loop that is leaving.

        **Owned session** (``run()``): returns at once, before the event is
        processed. To know the session has ended, use ``run()``'s return (or
        ``wait_for_shutdown()`` on a process). A shutdown() before the loop
        starts is remembered and ends the run as soon as it starts; processes
        may start briefly and are then stopped. After ``run()`` has returned
        it does nothing. ``timeout`` is ignored.

        **Borrowed session** (``from_service()``): nothing happens if the
        service is not running. Called on the service's loop thread (from an
        event handler or ``OpaqueFunction``), it queues the event and returns
        without waiting. Called from any other thread, it waits up to
        ``timeout`` seconds until the service has taken the shutdown (or its
        run has ended), so a following ``launch_service.shutdown()`` from that
        thread returns without waiting on the loop. If the limit expires
        (the loop is blocked), it logs a warning and returns; unlike the
        ``wait_for_*`` methods it does not raise. The event stays queued and
        is processed when the loop frees up. A thread running its own asyncio
        loop counts as "another thread": that loop is blocked during the wait.

        **One run per service.** A borrowed session works with the service's
        first run only; give each run a new ``LaunchService``. Upstream
        ``launch`` never resets ``context.is_shutdown`` after a run, so on a
        second run of the same service shutdown() sees a service that is
        already shutting down and does nothing (and upstream refuses to start
        processes on such a run anyway).

        :param timeout: Keyword-only. Seconds a borrowed session waits for the
            service to take the shutdown (default 5); ``0`` means do not wait.
            Must be a finite number >= 0.
        :raises TypeError: If ``timeout`` is not a number.
        :raises ValueError: If ``timeout`` is negative or not finite.
        """
        timeout = _check_timeout(timeout)
        service = self._launch_service

        if self._owns_service:
            with self._shutdown_lock:
                if not self._started:
                    self._shutdown_requested = True
                    return
            self._hand_over(service.event_loop)
            return

        loop = service.event_loop
        if loop is None:
            return
        if _running_loop() is loop:
            # On the loop thread: never wait on ourselves.
            self._emit_shutdown(loop)
            return
        if not self._hand_over(loop) or timeout == 0:
            return

        # Wait without any lock until the loop has taken the Shutdown (it sets
        # the service's shutting-down flag, then context.is_shutdown) or the
        # run has ended.
        context = service.context
        deadline = time.monotonic() + timeout
        while not context.is_shutdown and service.event_loop is loop:
            if time.monotonic() >= deadline:
                launch.logging.get_logger('ros2launch_session').warning(
                    'LaunchSession.shutdown(): the launch service did not take '
                    'the shutdown within {} s (is its loop blocked?); returning '
                    'without waiting further'.format(timeout)
                )
                return
            time.sleep(self._SHUTDOWN_POLL)

    def _hand_over(self, loop):
        """
        Schedule ``_emit_shutdown`` on ``loop`` without waiting.

        :returns: False if there is no loop or it is closed, else True.
        """
        if loop is None:
            return False
        try:
            loop.call_soon_threadsafe(self._emit_shutdown, loop)
        except RuntimeError:
            # The loop is closed: the run that used it has ended.
            return False
        return True

    def _emit_shutdown(self, loop):
        """
        Queue a session Shutdown event, one per service; runs on its loop thread.

        Skips when ``loop`` is no longer the service's loop (the run that
        scheduled this call has ended), when the service is already shutting
        down (which also covers a late call landing in a re-run that reuses
        the loop: ``is_shutdown`` stays set after a run, hence one run per
        service), or when a session has already queued a Shutdown on it: that
        event stays in the queue and the loop processes it before it can go
        idle and end, so a second one would only run the OnShutdown handlers
        twice.
        """
        service = self._launch_service
        if (service.event_loop is not loop or service.context.is_shutdown
                or service in _SHUTDOWN_QUEUED):
            return
        service.context.emit_event_sync(
            launch.events.Shutdown(reason=_SHUTDOWN_REASON)
        )
        _SHUTDOWN_QUEUED.add(service)

    def wait_for_startup(self, process, *, timeout=10):
        """
        Block until a process starts.

        :param process: Process name or ExecuteProcess action.
        :param timeout: Seconds to wait before raising AssertionError.
        :raises AssertionError: If the process doesn't start within timeout.
        """
        self._proc_info.assertWaitForStartup(process, timeout=timeout)

    def wait_for_shutdown(self, process, *, timeout=10):
        """
        Block until a process exits.

        :param process: Process name or ExecuteProcess action.
        :param timeout: Seconds to wait before raising AssertionError.
        :raises AssertionError: If the process doesn't exit within timeout.
        """
        self._proc_info.assertWaitForShutdown(process, timeout=timeout)

    def wait_for_output(self, expected, *, process=None, timeout=10,
                        stream='stderr'):
        """
        Block until expected output appears.

        :param expected: Text to search for in process output.
        :param process: Process name to filter by, or None for all processes.
        :param timeout: Seconds to wait before raising AssertionError.
        :param stream: Output stream to search ('stderr' or 'stdout').
        :raises AssertionError: If the output doesn't appear within timeout.
        """
        self._proc_output.assertWaitFor(
            expected, process=process, timeout=timeout, stream=stream
        )

    def get_proxy(self, process_action, **kwargs):
        """
        Get a ProcessProxy for fine-grained process control.

        :param process_action: An ExecuteProcess action to proxy.
        :param kwargs: Additional arguments forwarded to ProcessProxy.
        :returns: A ProcessProxy instance.
        """
        return ProcessProxy(
            process_action, self._proc_info, self._proc_output, **kwargs
        )

    @property
    def proc_info(self):
        """Get the ActiveProcInfoHandler tracking process lifecycle events."""
        return self._proc_info

    @property
    def proc_output(self):
        """Get the ActiveIoHandler capturing process output."""
        return self._proc_output

    @property
    def launch_service(self):
        """Get the underlying LaunchService."""
        return self._launch_service

    @classmethod
    @contextlib.contextmanager
    def from_service(cls, launch_service, launch_description):
        """
        Use within an existing LaunchService context.

        Creates a session that borrows the given LaunchService (does not create
        a new one). The launch description is injected via ``emit_event()`` and
        the session is yielded for interaction.

        On context exit, calls ``shutdown()`` (with its default ``timeout``) if
        the session started any process; that shuts down the whole service.
        When it is called off the loop thread it waits until the service has
        taken the shutdown, so a following ``launch_service.shutdown()`` is
        safe. If the session started no process, nothing is called; call
        ``session.shutdown()`` yourself before ``launch_service.shutdown()``.

        Use a service for one run only (see ``shutdown()``): upstream never
        resets ``context.is_shutdown``, so on a second run of the same service
        the session's shutdown() does nothing and no process starts.

        :param launch_service: A LaunchService instance (caller is responsible
            for running it, typically on another thread).
        :param launch_description: The LaunchDescription to manage.
        :yields: A LaunchSession instance.
        """
        session = cls._create_borrowed(launch_service)
        wrapped_ld = session._wrap_launch_description(launch_description)

        launch_service.emit_event(
            launch.events.IncludeLaunchDescription(
                launch_description=wrapped_ld
            )
        )

        try:
            yield session
        finally:
            process_names = session._proc_info.process_names()
            if process_names:
                session.shutdown()
