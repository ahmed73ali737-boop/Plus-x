"""Never hide dependency, download or launch failures in the browser gate."""
import subprocess

import pytest

from tools import ci_chromium as ci


@pytest.fixture
def calls(monkeypatch):
    commands = []
    def capture(args, *, check):
        assert check and args[:3] == [ci.sys.executable, '-m', 'playwright']
        commands.append(args[3:])
    monkeypatch.setattr(ci.subprocess, 'run', capture)
    return commands


def test_ready_runner_does_not_require_apt(calls, monkeypatch):
    monkeypatch.setattr(ci, 'probe', lambda: calls.append('rendered'))
    ci.install()
    assert calls == [['install', 'chromium'], 'rendered']


def test_missing_library_requires_successful_reprobe(calls, monkeypatch):
    def browser():
        calls.append('probe')
        if len(calls) == 2:
            raise ci.Error('Host system is missing dependencies to run browsers.')
    monkeypatch.setattr(ci, 'probe', browser)
    ci.install()
    assert calls == [['install', 'chromium'], 'probe', ['install-deps', 'chromium'], 'probe']


@pytest.mark.parametrize('message', ['error while loading shared libraries', 'unrelated crash'])
def test_unresolved_launch_error_propagates(calls, monkeypatch, message):
    def broken():
        raise ci.Error(message)
    monkeypatch.setattr(ci, 'probe', broken)
    with pytest.raises(ci.Error, match=message):
        ci.install()
    assert len(calls) == (2 if message.startswith('error') else 1)


def test_download_failure_stops_before_probe(monkeypatch):
    def offline(args, *, check):
        raise subprocess.CalledProcessError(1, args)
    monkeypatch.setattr(ci.subprocess, 'run', offline)
    monkeypatch.setattr(ci, 'probe', lambda: pytest.fail('unexpected probe'))
    with pytest.raises(subprocess.CalledProcessError):
        ci.install()
