"""Shared process runner for the benchmark scripts.

Measures peak RSS by polling `/proc/<pid>/status` VmHWM after the target has
exec'd (comm matches the binary name). Linux `ru_maxrss` from `wait4` is not
used as the primary metric because a child inherits the Python parent's RSS at
fork, inflating short-lived processes by the interpreter's ~12-20 MiB.
"""
import os
import subprocess
import tempfile
import time


def run_proc(cmd, timeout=180, env=None, poll_interval=0.0005):
    e = dict(os.environ)
    e["NO_COLOR"] = "1"
    if env:
        e.update(env)
    comm_prefix = os.path.basename(cmd[0])[:15]
    out = tempfile.TemporaryFile()
    err = tempfile.TemporaryFile()
    t0 = time.perf_counter()
    p = subprocess.Popen(cmd, stdout=out, stderr=err, env=e)
    timed_out = False
    ru = None
    status = 0
    peak = 0
    samples = 0
    while True:
        try:
            with open("/proc/%d/comm" % p.pid) as cf:
                comm = cf.read().strip()
            if comm.startswith(comm_prefix):
                with open("/proc/%d/status" % p.pid) as sf:
                    for line in sf:
                        if line.startswith("VmHWM:"):
                            v = int(line.split()[1])
                            if v > peak:
                                peak = v
                            samples += 1
                            break
        except (FileNotFoundError, ProcessLookupError):
            pass
        pid, st, rusage = os.wait4(p.pid, os.WNOHANG)
        if pid != 0:
            status = st
            ru = rusage
            break
        if time.perf_counter() - t0 > timeout:
            timed_out = True
            p.kill()
            pid, status, ru = os.wait4(p.pid, 0)
            break
        time.sleep(poll_interval)
    wall_ms = (time.perf_counter() - t0) * 1000.0
    p.returncode = os.waitstatus_to_exitcode(status) if not timed_out else -1
    out.seek(0)
    err.seek(0)
    stdout = out.read().decode("utf-8", "replace")
    stderr = err.read().decode("utf-8", "replace")
    out.close()
    err.close()
    peak_kb = peak if samples > 0 else None
    return {
        "wall_ms": round(wall_ms, 2),
        "peak_rss_kb": peak_kb,
        "rss_samples": samples,
        "ru_maxrss_kb": int(ru.ru_maxrss) if ru is not None else None,
        "exit": -1 if timed_out else os.waitstatus_to_exitcode(status),
        "stdout_bytes": len(stdout.encode("utf-8", "replace")),
        "stdout_lines": len([ln for ln in stdout.splitlines() if ln.strip()]),
        "stdout_head": stdout[:300],
        "stdout_tail": stdout[-300:],
        "stderr_tail": stderr[-400:],
    }
