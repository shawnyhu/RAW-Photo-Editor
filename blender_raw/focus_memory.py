# SPDX-License-Identifier: GPL-3.0-or-later
"""Check headroom before the optional one-shot read of a large Viewer."""

import ctypes as ct
import os
import sys


_MIB = 1 << 20


def _windows():
    class Status(ct.Structure):
        _fields_ = [('length', ct.c_uint32), ('load', ct.c_uint32)] + [
            (field, ct.c_uint64) for field in ('total', 'available', 'commit', 'free_commit',
                                               'address', 'free_address', 'extended')]

    status = Status()
    status.length = ct.sizeof(status)
    query = ct.WinDLL('kernel32').GlobalMemoryStatusEx
    query.argtypes = [ct.POINTER(Status)]
    query.restype = ct.c_int
    if not query(ct.byref(status)):
        return 0
    return min(status.available, status.free_commit, status.free_address)


def _mac():
    system = ct.CDLL(None)
    # The pressure level can already be elevated even with inactive pages.
    pressure, length = ct.c_int(), ct.c_size_t(ct.sizeof(ct.c_int))
    if (system.sysctlbyname(b'kern.memorystatus_vm_pressure_level', ct.byref(pressure),
                            ct.byref(length), None, 0) == 0 and pressure.value > 1):
        return 0
    # HOST_VM_INFO (mach/vm_statistics.h). Only use free and inactive
    # pages. Do not add speculative pages twice or count swap as headroom.
    host = system.mach_host_self()
    task = ct.c_uint32.in_dll(system, 'mach_task_self_').value
    try:
        stats = (ct.c_uint32 * 15)()
        count = ct.c_uint32(len(stats))
        if system.host_statistics(host, 2, stats, ct.byref(count)) or count.value < 3:
            return 0
        return (stats[0] + stats[2]) * os.sysconf('SC_PAGE_SIZE')
    finally:
        system.mach_port_deallocate(task, host)


def available():
    try:
        if sys.platform == 'darwin':
            return _mac()
        if sys.platform == 'win32':
            return _windows()
        return os.sysconf('SC_AVPHYS_PAGES') * os.sysconf('SC_PAGE_SIZE')
    except (AttributeError, OSError, TypeError, ValueError, OverflowError):
        return 0


def permits(size):
    required = size[0] * size[1] * 16
    return (0 < required <= 1024 * _MIB
            and available() >= required + max(512 * _MIB, required))
