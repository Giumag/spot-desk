"""Native process-tree protection for a worker launched by QProcess.

Development probe: the download controller must handle startup races and
unexpected worker exit separately before using this for real audio jobs.
"""
import os
import signal
import sys

_job_handle = None


def protect_worker():
    """Call before starting any child process; fail closed if protection fails."""
    if sys.platform == "win32":
        _join_windows_job()
    elif sys.platform == "darwin":
        if os.getpgrp() != os.getpid() or os.getsid(0) != os.getpid():
            raise RuntimeError("Worker must run in its own session")
    else:
        raise RuntimeError("Unsupported process-tree platform")


def configure_process(process):
    """Call before starting a fresh worker, which must call protect_worker."""
    if sys.platform == "darwin":
        from PySide6.QtCore import QProcess

        params = QProcess.UnixProcessParameters()
        params.flags = QProcess.UnixProcessFlag.CreateNewSession
        process.setUnixProcessParameters(params)
    elif sys.platform != "win32":
        raise RuntimeError("Unsupported process-tree platform")


def cancel_running_process(process):
    """Force-stop an already running protected worker and its ordinary children."""
    from PySide6.QtCore import QProcess

    if process.state() != QProcess.ProcessState.Running:
        raise RuntimeError("Worker is not running")
    pid = process.processId()
    if pid <= 0:
        raise RuntimeError("Invalid worker PID")
    if sys.platform == "darwin":
        # Verify the group is the worker's own before signalling it.
        try:
            if os.getpgid(pid) != pid:
                raise RuntimeError("Worker does not own its process group")
            os.killpg(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    elif sys.platform == "win32":
        # Closing the worker's only Job Object handle kills its job members.
        process.kill()
    else:
        raise RuntimeError("Unsupported process-tree platform")


def _join_windows_job():
    """Create a non-inheritable kill-on-close Job Object for this worker."""
    global _job_handle
    if _job_handle is not None:
        return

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
    kernel.GetCurrentProcess.argtypes = []
    kernel.GetCurrentProcess.restype = w.HANDLE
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
        if not kernel.AssignProcessToJobObject(handle, kernel.GetCurrentProcess()):
            raise c.WinError(c.get_last_error())
    except BaseException:
        kernel.CloseHandle(handle)
        raise
    # Intentionally keep the only handle until worker process termination.
    _job_handle = handle
