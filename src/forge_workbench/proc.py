"""Portable, timeout-safe subprocess execution for explicitly approved commands.

* ``argv[0]`` is resolved with :func:`shutil.which` so Windows launchers such as
  ``npm.cmd``/``npx.cmd`` work without ``shell=True``; ``.cmd``/``.bat`` files are
  run through ``%COMSPEC% /d /s /c`` with every argument quoted.
* On timeout (or Ctrl+C) the whole process tree is killed: a Job Object plus
  ``taskkill /T /F`` on Windows, a new session + ``os.killpg`` on POSIX.
* Output goes to temporary files instead of pipes, so grandchildren that inherit
  the handles cannot keep the caller blocked after the timeout.
"""
from __future__ import annotations

import os
import shutil
import signal
import subprocess
import tempfile
from pathlib import Path

MAX_CAPTURE_BYTES = 2 * 1024 * 1024
_CMD_META = set(' \t&|<>^()%!"\',;=')


def resolve_argv(argv, cwd=None):
    """Return ``argv`` with ``argv[0]`` resolved against PATH (and PATHEXT on Windows)."""
    argv = [str(a) for a in argv]
    if not argv:
        raise ValueError('Command must not be empty')
    exe = argv[0]
    candidate = exe
    if cwd is not None and (os.sep in exe or (os.altsep and os.altsep in exe)) and not os.path.isabs(exe):
        candidate = str(Path(cwd) / exe)
    found = shutil.which(candidate)
    if found:
        argv[0] = found
    return argv


def _quote_cmd_arg(arg):
    if any(ch in arg for ch in '\r\n\x00'):
        raise ValueError('Batch command arguments must not contain CR, LF or NUL characters')
    if '%' in arg:
        # cmd.exe always expands %VAR% inside double quotes (CVE-2024-24576). When no
        # delimiter/metacharacter requires quoting, caret-escaping % keeps it literal;
        # otherwise refuse rather than silently expanding environment variables.
        if not any(ch in _CMD_META - {'%'} for ch in arg):
            return arg.replace('%', '^%')
        raise ValueError('Batch command argument cannot safely combine "%" with shell metacharacters or spaces')
    if arg and not any(ch in _CMD_META for ch in arg):
        return arg
    # MSVCRT quoting (as list2cmdline) but always wrapped in quotes so cmd.exe
    # metacharacters such as & | < > ^ stay literal.
    out, backslashes = ['"'], 0
    for ch in arg:
        if ch == '\\':
            backslashes += 1
            continue
        if ch == '"':
            out.append('\\' * (backslashes * 2 + 1) + '"')
        else:
            out.append('\\' * backslashes + ch)
        backslashes = 0
    out.append('\\' * (backslashes * 2) + '"')
    return ''.join(out)


def build_command(argv):
    """Return what to pass to ``Popen``: the argv list, or a cmd.exe command line for batch files."""
    if os.name == 'nt' and Path(argv[0]).suffix.lower() in ('.cmd', '.bat'):
        comspec = os.environ.get('COMSPEC') or 'cmd.exe'
        inner = ' '.join(_quote_cmd_arg(a) for a in argv)
        return f'"{comspec}" /d /s /c "{inner}"'
    return argv


class _WindowsJob:
    """Best-effort Job Object wrapper with KILL_ON_JOB_CLOSE so the full tree is terminated."""

    def __init__(self):
        self.handle = None
        try:
            import ctypes
            from ctypes import wintypes

            class _IoCounters(ctypes.Structure):
                _fields_ = [(n, ctypes.c_uint64) for n in (
                    'ReadOperationCount', 'WriteOperationCount', 'OtherOperationCount',
                    'ReadTransferCount', 'WriteTransferCount', 'OtherTransferCount')]

            class _BasicLimit(ctypes.Structure):
                _fields_ = [
                    ('PerProcessUserTimeLimit', ctypes.c_int64),
                    ('PerJobUserTimeLimit', ctypes.c_int64),
                    ('LimitFlags', wintypes.DWORD),
                    ('MinimumWorkingSetSize', ctypes.c_size_t),
                    ('MaximumWorkingSetSize', ctypes.c_size_t),
                    ('ActiveProcessLimit', wintypes.DWORD),
                    ('Affinity', ctypes.c_size_t),
                    ('PriorityClass', wintypes.DWORD),
                    ('SchedulingClass', wintypes.DWORD),
                ]

            class _ExtendedLimit(ctypes.Structure):
                _fields_ = [
                    ('BasicLimitInformation', _BasicLimit),
                    ('IoInfo', _IoCounters),
                    ('ProcessMemoryLimit', ctypes.c_size_t),
                    ('JobMemoryLimit', ctypes.c_size_t),
                    ('PeakProcessMemoryUsed', ctypes.c_size_t),
                    ('PeakJobMemoryUsed', ctypes.c_size_t),
                ]

            k32 = ctypes.WinDLL('kernel32', use_last_error=True)
            k32.CreateJobObjectW.restype = wintypes.HANDLE
            k32.CreateJobObjectW.argtypes = (ctypes.c_void_p, wintypes.LPCWSTR)
            k32.SetInformationJobObject.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD)
            k32.SetInformationJobObject.restype = wintypes.BOOL
            k32.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
            k32.AssignProcessToJobObject.restype = wintypes.BOOL
            k32.TerminateJobObject.argtypes = (wintypes.HANDLE, wintypes.UINT)
            k32.TerminateJobObject.restype = wintypes.BOOL
            k32.CloseHandle.argtypes = (wintypes.HANDLE,)
            k32.CloseHandle.restype = wintypes.BOOL
            self._k32 = k32
            handle = k32.CreateJobObjectW(None, None) or None
            if handle:
                info = _ExtendedLimit()
                info.BasicLimitInformation.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
                k32.SetInformationJobObject(handle, 9, ctypes.byref(info), ctypes.sizeof(info))
            self.handle = handle
        except (OSError, AttributeError, ImportError):
            self.handle = None

    def assign(self, proc):
        if not self.handle:
            return False
        try:
            return bool(self._k32.AssignProcessToJobObject(self.handle, int(proc._handle)))
        except (OSError, AttributeError, ValueError):
            return False

    def terminate(self):
        if self.handle:
            return bool(self._k32.TerminateJobObject(self.handle, 1))
        return False

    def close(self):
        if self.handle:
            self._k32.CloseHandle(self.handle)
            self.handle = None


def _kill_tree(proc, job=None):
    if proc.poll() is not None and job is None:
        return
    if os.name == 'nt':
        terminated = job.terminate() if job is not None else False
        try:
            proc.kill()
        except OSError:
            pass
        if not terminated:
            try:
                subprocess.run(['taskkill', '/T', '/F', '/PID', str(proc.pid)],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=3, check=False)
            except (OSError, subprocess.SubprocessError):
                pass
    else:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except (OSError, AttributeError):
            pass
        try:
            proc.kill()
        except OSError:
            pass


def _read_capture(handle):
    handle.flush()
    handle.seek(0, os.SEEK_END)
    size = handle.tell()
    if size <= MAX_CAPTURE_BYTES:
        handle.seek(0)
        data = handle.read()
    else:
        half = MAX_CAPTURE_BYTES // 2
        handle.seek(0)
        head = handle.read(half)
        handle.seek(size - half)
        data = head + b'\n... [output truncated] ...\n' + handle.read(half)
    return data.decode('utf-8', errors='replace')


def run_command(argv, *, cwd=None, timeout=None):
    """Run ``argv`` without a shell; kill the whole tree on timeout.

    Returns ``{'returncode', 'stdout', 'stderr', 'timed_out'}``. Raises ``OSError``
    if the program cannot be launched; ``KeyboardInterrupt`` is re-raised after cleanup.
    """
    argv = resolve_argv(argv, cwd)
    command = build_command(argv)
    kwargs = {}
    if os.name == 'nt':
        kwargs['creationflags'] = getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0)
    else:
        kwargs['start_new_session'] = True
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        proc = subprocess.Popen(command, cwd=cwd, stdin=subprocess.DEVNULL, stdout=out, stderr=err,
                                shell=False, **kwargs)
        job = None
        if os.name == 'nt':
            job = _WindowsJob()
            if not job.assign(proc):
                job.close()
                job = None
        timed_out = False
        try:
            try:
                proc.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                timed_out = True
                _kill_tree(proc, job)
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    pass
        except BaseException:
            _kill_tree(proc, job)
            raise
        finally:
            if job is not None:
                job.close()
        return {
            'returncode': None if timed_out else proc.returncode,
            'stdout': _read_capture(out),
            'stderr': _read_capture(err),
            'timed_out': timed_out,
        }
