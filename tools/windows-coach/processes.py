"""Own every subprocess of an operator operation, including nested workers."""
import ctypes
import os
import signal
import subprocess
import sys
from pathlib import Path

# Wait for the parent to bind the bootstrap to its Windows Job before spawning
# anything. One unbuffered handshake byte leaves subsequent stdin for the tool.
BOOTSTRAP = """
import subprocess, sys
if sys.stdin.buffer.raw.read(1) != b'!':
    sys.exit(1)
sys.exit(subprocess.call(sys.argv[1:], stdin=sys.stdin, stdout=sys.stdout, stderr=sys.stderr,
                         creationflags=subprocess.CREATE_NO_WINDOW))
"""


def python_console():
    path = Path(sys.executable)
    if path.name.casefold() == "pythonw.exe":
        path = path.with_name("python.exe")
    return str(path)


class WindowsJob:
    def __init__(self):
        from ctypes import wintypes

        class Basic(ctypes.Structure):
            _fields_ = [("per_process", ctypes.c_int64), ("per_job", ctypes.c_int64),
                        ("flags", wintypes.DWORD), ("minimum", ctypes.c_size_t), ("maximum", ctypes.c_size_t),
                        ("active", wintypes.DWORD), ("affinity", ctypes.c_size_t),
                        ("priority", wintypes.DWORD), ("scheduling", wintypes.DWORD)]

        class Extended(ctypes.Structure):
            _fields_ = [("basic", Basic), ("io", ctypes.c_uint64 * 6), ("memory", ctypes.c_size_t * 4)]

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateJobObjectW.argtypes = (ctypes.c_void_p, wintypes.LPCWSTR)
        kernel.CreateJobObjectW.restype = wintypes.HANDLE
        kernel.SetInformationJobObject.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD)
        kernel.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
        kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
        self.kernel = kernel
        self.handle = kernel.CreateJobObjectW(None, None)
        if not self.handle:
            raise ctypes.WinError(ctypes.get_last_error())
        info = Extended()
        info.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not kernel.SetInformationJobObject(self.handle, 9, ctypes.byref(info), ctypes.sizeof(info)):
            error = ctypes.WinError(ctypes.get_last_error())
            self.close()
            raise error

    def bind(self, process):
        if not self.kernel.AssignProcessToJobObject(self.handle, int(process._handle)):
            raise ctypes.WinError(ctypes.get_last_error())

    def close(self):
        if self.handle:
            self.kernel.CloseHandle(self.handle)
            self.handle = None


class ProcessGroup:
    def __init__(self):
        self.job = WindowsJob() if os.name == "nt" else None
        self.processes = []

    def launch(self, command, log, *, env, stdin=b""):
        args = [str(part) for part in command]
        if self.job:
            args = [python_console(), "-B", "-c", BOOTSTRAP, *args]
        with log.open("ab") as output:
            process = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=output, stderr=subprocess.STDOUT,
                                       env=env, start_new_session=self.job is None,
                                       creationflags=subprocess.CREATE_NO_WINDOW if self.job else 0)
        self.processes.append(process)
        try:
            if self.job:
                self.job.bind(process)
                stdin = b"!" + stdin
            if stdin:
                process.stdin.write(stdin)
        finally:
            process.stdin.close()
        return process

    def close(self):
        if self.job:
            self.job.close()
        else:
            for process in self.processes:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
        for process in self.processes:
            if process.poll() is None:
                process.kill()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired as error:
                raise TimeoutError("tiến trình con chưa thoát") from error
