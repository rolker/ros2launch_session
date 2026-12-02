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

"""
Hang guard for this package's tests.

A test that runs longer than its limit gets every thread's Python stack
dumped to the real stderr, and the test process ends. The stacks reach the
real stderr because the guard writes to a copy of file descriptor 2 taken
while pytest's capture is suspended (with the default ``file`` the dump
would go into pytest's capture file and be lost when the process exits).

The default limit is ``HANG_LIMIT`` seconds per test. A test can set its own
with ``@pytest.mark.hang_limit(seconds)``.

Tests marked ``linter`` (copyright, flake8, pep257) get no guard, as before
the guard existed. The guard's watchdog is a thread, and flake8 forks its
workers, so with the guard armed Python warns that a multi-threaded process
uses ``fork()``. That warning is not a real risk here (the watchdog holds
nothing a forked child needs), but the linters do not need the guard either.

Under ``colcon test`` a guard exit shows up as "[ with test failures ]",
``colcon test-result`` reports ``pytest.missing_result`` rather than the
hung test's name, the stacks are in ``log/latest_test/<pkg>/stderr.log``,
and the tests after the hung one do not run.
"""

import faulthandler
import os

import pytest

HANG_LIMIT = 30.0


def pytest_configure(config):
    """Register the ``hang_limit`` marker."""
    config.addinivalue_line(
        'markers',
        'hang_limit(seconds): per-test limit for the hang guard '
        '(default {} s)'.format(HANG_LIMIT),
    )


@pytest.fixture(scope='session')
def _real_stderr_fd(request):
    """Duplicate the real stderr once, with pytest's capture suspended."""
    capman = request.config.pluginmanager.getplugin('capturemanager')
    if capman is not None:
        with capman.global_and_fixture_disabled():
            fd = os.dup(2)
    else:
        fd = os.dup(2)
    yield fd
    os.close(fd)


@pytest.fixture(autouse=True)
def _hang_guard(request, _real_stderr_fd):
    """Dump all stacks to the real stderr and exit if the test hangs."""
    if request.node.get_closest_marker('linter') is not None:
        yield
        return
    marker = request.node.get_closest_marker('hang_limit')
    limit = float(marker.args[0]) if marker is not None else HANG_LIMIT
    faulthandler.dump_traceback_later(limit, exit=True, file=_real_stderr_fd)
    try:
        yield
    finally:
        faulthandler.cancel_dump_traceback_later()
