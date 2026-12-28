"""Conservative tree estimate, not a filesystem quota or a reservation.
Caller must hold admission and bound every concurrent writer separately.
Uncooperative writers, hidden usage and filesystem semantics can invalidate it.
"""
import os
import shutil
import stat
from pathlib import Path

class CapacityExceeded(Exception):
    pass

def measure_tree(root):
    root = Path(root)
    info = root.lstat()
    if not stat.S_ISDIR(info.st_mode):
        raise ValueError("Storage root must be a real directory.")
    device = info.st_dev
    def walk(directory):
        total = 4096
        with os.scandir(directory) as entries:
            for entry in entries:
                item = entry.stat(follow_symlinks=False)
                if item.st_dev != device:
                    raise ValueError("Nested filesystem in storage root.")
                if stat.S_ISDIR(item.st_mode):
                    total += walk(entry.path)
                elif stat.S_ISREG(item.st_mode):
                    allocated = getattr(item, "st_blocks", 0) * 512
                    size = max(item.st_size, allocated)
                    total += ((size + 4095) // 4096) * 4096 + 4096
                else:
                    raise ValueError("Unsupported entry in storage root.")
        return total
    return walk(root)

def check_capacity(root, quota, reserve, peak_growth):
    if any(type(n) is not int or n < 0 for n in (quota, reserve, peak_growth)) or quota == 0:
        raise ValueError("Capacity values must be non-negative integer bytes.")
    used = measure_tree(root)
    required = reserve + peak_growth
    if used + required > quota or shutil.disk_usage(root).free < required:
        raise CapacityExceeded("Insufficient storage headroom.")
    return used
