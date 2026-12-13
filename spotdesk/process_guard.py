"""Native process-tree protection for a worker launched by QProcess.

The worker must wait for the parent's permission before spawning children.
"""
import os
import signal
import sys


def configure_worker_subprocesses():
    """Prevent Windows console creation by subprocesses in a dedicated worker.

    Install before importing spotDL/yt-dlp: spotDL's FFmpeg helpers call
    subprocess.Popen without flags and yt-dlp subclasses it. Keep the
    class interface and all caller flags, pipes and job inheritance.
    Never call this in the GUI process.
    """
    if sys.platform != "win32":
        return
    import subprocess

    base = subprocess.Popen
    if getattr(base, "_spotdesk_consoleless", False):
        return

    class ConsolelessPopen(base):
        _spotdesk_consoleless = True

        def __init__(self, *args, **kwargs):
            # creationflags is the 14th positional parameter in Python's
            # public Popen signature. Preserve positional and keyword calls.
            if len(args) > 13:
                args = (*args[:13], args[13] | subprocess.CREATE_NO_WINDOW, *args[14:])
            else:
                kwargs["creationflags"] = kwargs.get("creationflags", 0) | subprocess.CREATE_NO_WINDOW
            super().__init__(*args, **kwargs)

    subprocess.Popen = ConsolelessPopen


def protect_worker():
    """Wait for parent authorization before starting any child process."""
    if sys.platform == "darwin":
        if os.getpgrp() != os.getpid() or os.getsid(0) != os.getpid():
            raise RuntimeError("Worker must run in its own session")
    elif sys.platform != "win32":
        raise RuntimeError("Unsupported process-tree platform")
    if sys.stdin.buffer.readline() != b"GO\n":
        raise RuntimeError("Worker was not authorized to start")
    configure_worker_subprocesses()


class ProcessGuard:
    """Own the native job for one QProcess; release explicitly after use."""

    def __init__(self, process):
        self.process = process
        self._job = None
        self._released = False
        self._authorized = False
        if sys.platform == "darwin":
            from PySide6.QtCore import QProcess

            params = QProcess.UnixProcessParameters()
            params.flags = QProcess.UnixProcessFlag.CreateNewSession
            process.setUnixProcessParameters(params)
        elif sys.platform != "win32":
            raise RuntimeError("Unsupported process-tree platform")

    def authorize(self, payload=b""):
        """Assign the running worker before allowing it to start children."""
        if self._released or self._authorized:
            raise RuntimeError("Guard already used")
        pid = self.process.processId()
        if pid <= 0:
            raise RuntimeError("Invalid worker PID")
        if sys.platform == "win32":
            self._job = _create_windows_job(pid)
        elif os.getpgid(pid) != pid or os.getsid(pid) != pid:
            raise RuntimeError("Worker does not own its session")
        message = b"GO\n" + payload
        if self.process.write(message) != len(message):
            raise RuntimeError("Could not authorize worker")
        self.process.closeWriteChannel()
        self._authorized = True

    def cancel(self):
        """Terminate the protected tree. Before authorization, no child can run."""
        if self._job is not None:
            import ctypes as c

            kernel, handle = self._job
            if not kernel.TerminateJobObject(handle, 1):
                raise c.WinError(c.get_last_error())
        elif sys.platform == "darwin" and self._authorized:
            pid = self.process.processId()
            if pid <= 0:
                raise RuntimeError("Worker already exited")
            try:
                if os.getpgid(pid) != pid:
                    raise RuntimeError("Worker does not own its process group")
                os.killpg(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        else:
            self.process.kill()

    def close(self):
        """Close the parent-owned job handle, killing any remaining Windows members."""
        if self._job is not None:
            kernel, handle = self._job
            if not kernel.CloseHandle(handle):
                import ctypes as c

                raise c.WinError(c.get_last_error())
            self._job = None
        self._released = True


def _create_windows_job(pid):
    """Create a non-inheritable kill-on-close job and assign the worker."""
    import ctypes as c
    from ctypes import wintypes as w

    class BasicLimits(c.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", c.c_longlong),
            ("PerJobUserTimeLimit", c.c_longlong),
            ("LimitFlags", w.DWORD),
            ("MinimumWorkingSetSize", c.c_size_t),
            ("MaximumWorkingSetSize", c.c_size_t),
            ("ActiveProcessLimit", w.DWORD),
            ("Affinity", c.c_size_t),
            ("PriorityClass", w.DWORD),
            ("SchedulingClass", w.DWORD),
        ]

    class IoCounters(c.Structure):
        _fields_ = [(name, c.c_ulonglong) for name in (
            "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
            "ReadTransferCount", "WriteTransferCount", "OtherTransferCount",
        )]

    class ExtendedLimits(c.Structure):
        _fields_ = [
            ("BasicLimitInformation", BasicLimits),
            ("IoInfo", IoCounters),
            ("ProcessMemoryLimit", c.c_size_t),
            ("JobMemoryLimit", c.c_size_t),
            ("PeakProcessMemoryUsed", c.c_size_t),
            ("PeakJobMemoryUsed", c.c_size_t),
        ]

    kernel = c.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.argtypes = [c.c_void_p, w.LPCWSTR]
    kernel.CreateJobObjectW.restype = w.HANDLE
    kernel.SetInformationJobObject.argtypes = [
        w.HANDLE, c.c_int, c.c_void_p, w.DWORD,
    ]
    kernel.SetInformationJobObject.restype = w.BOOL
    kernel.AssignProcessToJobObject.argtypes = [w.HANDLE, w.HANDLE]
    kernel.AssignProcessToJobObject.restype = w.BOOL
    kernel.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
    kernel.OpenProcess.restype = w.HANDLE
    kernel.TerminateJobObject.argtypes = [w.HANDLE, w.UINT]
    kernel.TerminateJobObject.restype = w.BOOL
    kernel.CloseHandle.argtypes = [w.HANDLE]
    kernel.CloseHandle.restype = w.BOOL

    handle = kernel.CreateJobObjectW(None, None)
    if not handle:
        raise c.WinError(c.get_last_error())
    limits = ExtendedLimits()
    limits.BasicLimitInformation.LimitFlags = 0x2000  # KILL_ON_JOB_CLOSE
    try:
        # JobObjectExtendedLimitInformation = 9.
        if not kernel.SetInformationJobObject(handle, 9, c.byref(limits), c.sizeof(limits)):
            raise c.WinError(c.get_last_error())
        # PROCESS_SET_QUOTA | PROCESS_TERMINATE
        worker = kernel.OpenProcess(0x0100 | 0x0001, False, pid)
        if not worker:
            raise c.WinError(c.get_last_error())
        try:
            if not kernel.AssignProcessToJobObject(handle, worker):
                raise c.WinError(c.get_last_error())
        finally:
            kernel.CloseHandle(worker)
    except BaseException:
        kernel.CloseHandle(handle)
        raise
    return kernel, handle
