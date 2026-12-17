import os
import shutil
import struct
from concurrent.futures import ThreadPoolExecutor

SAFETY_MARGIN = 100 * 1024 * 1024
HASHED_BLOCK = 0x10000
H3_ENTRIES_PER_GROUP = 16 * 16 * 16
H3_ENTRY_SIZE = 0x20

_SIG_HEADER_LEN = {
    0x10000: 0x240,
    0x10001: 0x140,
    0x10002: 0x80,
    0x10003: 0x240,
    0x10004: 0x140,
    0x10005: 0x80,
}


def tmd_download_size(raw_tmd, hashed_contents_have_h3=True):
    try:
        sig_type = struct.unpack_from(">I", raw_tmd, 0)[0]
        header = _SIG_HEADER_LEN.get(sig_type, 0)
        if not header:
            return 0
        version = raw_tmd[header + 0x40]
        if version == 1:
            base, stride = header + 0x9C4, 0x30
        elif version == 0:
            base, stride = header + 0xA4, 0x24
        else:
            return 0
        count = struct.unpack_from(">H", raw_tmd, header + 0x9E)[0]
        if count <= 0 or len(raw_tmd) < base + count * stride:
            return 0
        total = 0
        for i in range(count):
            off = base + i * stride
            ctype = struct.unpack_from(">H", raw_tmd, off + 6)[0]
            size = struct.unpack_from(">Q", raw_tmd, off + 8)[0]
            if version == 1 and ctype & 0x02:
                total += size
                if hashed_contents_have_h3:
                    blocks = (size + HASHED_BLOCK - 1) // HASHED_BLOCK
                    groups = (blocks + H3_ENTRIES_PER_GROUP - 1) // H3_ENTRIES_PER_GROUP
                    total += groups * H3_ENTRY_SIZE
            else:
                total += (size + 15) & ~15
        return total
    except (struct.error, IndexError):
        return 0


def estimate_total_size(items, fetch_tmd, max_workers=8, is_cancelled=lambda: False, stats=None):
    items = list(items)
    if not items:
        return 0, 0

    def one(item):
        if is_cancelled():
            return 0, 0
        try:
            data = fetch_tmd(item)
        except Exception:
            return 0, 0
        if not data:
            return 0, 0
        return tmd_download_size(data), tmd_download_size(data, False)

    with ThreadPoolExecutor(max_workers=max(1, min(max_workers, len(items)))) as pool:
        pairs = list(pool.map(one, items))
    sizes = [p[0] for p in pairs]
    if stats is not None:
        stats["content"] = sum(p[1] for p in pairs)
        stats["items"] = pairs
    return sum(sizes), sum(1 for s in sizes if s <= 0)


def free_bytes(path):
    probe = os.path.abspath(str(path))
    while probe and not os.path.exists(probe):
        parent = os.path.dirname(probe)
        if parent == probe:
            break
        probe = parent
    return shutil.disk_usage(probe).free


def required_bytes(download_size, extra_copies=0):
    return int(download_size) * (1 + max(0, int(extra_copies))) + SAFETY_MARGIN


def ensure_free_space(path, needed, translate):
    free = free_bytes(path)
    if free < needed:
        raise RuntimeError(
            translate("err_disk_space").format(f"{needed / 1024 ** 3:.1f}", f"{free / 1024 ** 3:.1f}")
        )
    return free
