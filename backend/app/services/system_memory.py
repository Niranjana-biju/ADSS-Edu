"""Lightweight cross-platform system RAM reporter (no psutil dependency required)."""
import ctypes
import logging
import os
from typing import Dict, Any

logger = logging.getLogger(__name__)


def get_memory_info() -> Dict[str, Any]:
    """Return total/free/used system RAM in GB (measurable=False if platform API unavailable)."""
    # Windows via Win32 GlobalMemoryStatusEx
    if os.name == "nt":
        try:
            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            stat = MEMORYSTATUSEX()
            stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
                total_gb = round(stat.ullTotalPhys / (1024 ** 3), 2)
                free_gb = round(stat.ullAvailPhys / (1024 ** 3), 2)
                used_gb = round(total_gb - free_gb, 2)
                return {
                    "measurable": True,
                    "total_gb": total_gb,
                    "free_gb": free_gb,
                    "used_gb": used_gb,
                    "percent_used": int(stat.dwMemoryLoad),
                }
        except Exception as exc:
            logger.debug("Windows RAM query failed: %s", exc)

    # Linux fallback via /proc/meminfo
    if os.path.exists("/proc/meminfo"):
        try:
            info = {}
            with open("/proc/meminfo", "r", encoding="utf-8") as f:
                for line in f:
                    parts = line.split(":")
                    if len(parts) == 2:
                        val = parts[1].strip().split()[0]
                        if val.isdigit():
                            info[parts[0].strip()] = int(val)  # kB
            if "MemTotal" in info and ("MemAvailable" in info or "MemFree" in info):
                total_kb = info["MemTotal"]
                avail_kb = info.get("MemAvailable", info.get("MemFree", 0))
                total_gb = round(total_kb / (1024 ** 2), 2)
                free_gb = round(avail_kb / (1024 ** 2), 2)
                used_gb = round(total_gb - free_gb, 2)
                pct = int(round((used_gb / total_gb) * 100)) if total_gb > 0 else 0
                return {
                    "measurable": True,
                    "total_gb": total_gb,
                    "free_gb": free_gb,
                    "used_gb": used_gb,
                    "percent_used": pct,
                }
        except Exception as exc:
            logger.debug("/proc/meminfo RAM query failed: %s", exc)

    return {
        "measurable": False,
        "total_gb": None,
        "free_gb": None,
        "used_gb": None,
        "percent_used": None,
    }
