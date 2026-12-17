import json
import os
import re
import shutil
import struct
import hashlib
import stat
import threading
import traceback
import zlib
from pathlib import Path

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from ..config import get_title_name

CIA_HEADER_SIZE = 0x2020
PADDING_ALIGNMENT = 64
PAD_ZEROS = b"\x00" * PADDING_ALIGNMENT
IO_BUFFER_SIZE = 4 * 1024 * 1024
HASH_READ_SIZE = 1024 * 1024

STRUCT_BE_I = struct.Struct(">I")
STRUCT_LE_I = struct.Struct("<I")
STRUCT_BE_H = struct.Struct(">H")
STRUCT_BE_HH = struct.Struct(">HH")
STRUCT_BE_Q = struct.Struct(">Q")
STRUCT_LE_CIA_HDR = struct.Struct("<IHHIIIIQ")

SIG_LENS = {
    0x00010000: 0x240,
    0x00010003: 0x240,
    0x00010001: 0x140,
    0x00010004: 0x140,
    0x00010002: 0x080,
    0x00010005: 0x080,
}

NINTENDO_CA_SHA256 = "62690ec04c629d0838bbdf65c5a6b09a54942c870e015573cf7d58f259fe36fa"
RSA_SIG_SIZES = {0x00010003: 0x200, 0x00010004: 0x100}
RSA_KEY_SIZES = {0: 0x200, 1: 0x100}
BOOT9_PROT_SHA256 = "7331f7edece3dd33f2ab4bd0b3a5d607229fd19212c10b734cedcaf78c1a7b98"
BOOT9_PROT_SIZE = 0x8000

_THREAD_LOCAL = threading.local()


class Content:
    __slots__ = ("id_hex", "index", "type", "size", "is_encrypted", "sha256")

    def __init__(self):
        self.id_hex = ""
        self.index = 0
        self.type = 0
        self.size = 0
        self.is_encrypted = False
        self.sha256 = b""


class TMD:
    __slots__ = ("title_id", "title_version", "content_count", "contents")

    def __init__(self):
        self.title_id = 0
        self.title_version = 0
        self.content_count = 0
        self.contents = []


def get_sig_len(sig_type: int) -> int:
    return SIG_LENS.get(sig_type, 0)


def get_cert_len(data: bytes, offset: int) -> int:
    try:
        if offset < 0 or offset + 4 > len(data):
            return 0
        sig_type = STRUCT_BE_I.unpack_from(data, offset)[0]
        sig_len = SIG_LENS.get(sig_type, 0)
        if not sig_len:
            return 0
        key_type_offset = offset + sig_len + 0x40
        if key_type_offset + 4 > len(data):
            return 0
        key_type = STRUCT_BE_I.unpack_from(data, key_type_offset)[0]
        pub_sizes = {0: 0x238, 1: 0x138, 2: 0x78}
        pub_len = pub_sizes.get(key_type, 0)
        if not pub_len:
            return 0
        total = sig_len + 0x88 + pub_len
        return total if offset + total <= len(data) else 0
    except Exception:
        return 0


def _parse_cert(data: bytes, offset: int):
    cert_len = get_cert_len(data, offset)
    if cert_len <= 0:
        raise ValueError("invalid cert")
    sig_type = STRUCT_BE_I.unpack_from(data, offset)[0]
    sig_len = SIG_LENS[sig_type]
    cert = data[offset : offset + cert_len]
    body = cert[sig_len:]
    issuer = body[:0x40].split(b"\x00", 1)[0].decode("ascii", errors="ignore")
    name = body[0x44:0x84].split(b"\x00", 1)[0].decode("ascii", errors="ignore")
    modulus_end = 0x88 + RSA_KEY_SIZES[STRUCT_BE_I.unpack_from(body, 0x40)[0]]
    key = rsa.RSAPublicNumbers(
        int.from_bytes(body[modulus_end : modulus_end + 4], "big"),
        int.from_bytes(body[0x88:modulus_end], "big"),
    ).public_key()
    return cert, cert[4 : 4 + RSA_SIG_SIZES[sig_type]], body, key, issuer, name


def _signed_block(data: bytes, size: int):
    sig_type = STRUCT_BE_I.unpack_from(data, 0)[0]
    sig_len = SIG_LENS[sig_type]
    return data[4 : 4 + RSA_SIG_SIZES[sig_type]], data[sig_len : sig_len + size], sig_len


def signatures_valid(tmd_data: bytes, cetk_data: bytes) -> bool:
    try:
        tmd_sig, tmd_header, tmd_sig_len = _signed_block(tmd_data, 0xC4)
        tik_sig, tik_body, tik_sig_len = _signed_block(cetk_data, 0x210)
        content_count = STRUCT_BE_H.unpack_from(tmd_data, tmd_sig_len + 0x9E)[0]
        cp_offset = tmd_sig_len + 0x9C4 + content_count * 0x30
        cp = _parse_cert(tmd_data, cp_offset)
        ca = _parse_cert(tmd_data, cp_offset + len(cp[0]))
        xs_offset = tik_sig_len + 0x210
        xs = _parse_cert(cetk_data, xs_offset)
        if hashlib.sha256(ca[0]).hexdigest() != NINTENDO_CA_SHA256:
            return False
        if ca[4] != "Root" or ca[5] != "CA00000003":
            return False
        if cp[4] != "Root-CA00000003" or xs[4] != "Root-CA00000003":
            return False
        tmd_issuer = tmd_header[:0x40].split(b"\x00", 1)[0].decode("ascii", errors="ignore")
        tik_issuer = tik_body[:0x40].split(b"\x00", 1)[0].decode("ascii", errors="ignore")
        if tmd_issuer != f"Root-CA00000003-{cp[5]}" or tik_issuer != f"Root-CA00000003-{xs[5]}":
            return False
        tik_ca_offset = xs_offset + len(xs[0])
        if tik_ca_offset < len(cetk_data):
            tik_ca = _parse_cert(cetk_data, tik_ca_offset)
            if hashlib.sha256(tik_ca[0]).hexdigest() != NINTENDO_CA_SHA256:
                return False
        for key, signature, signed in (
            (ca[3], cp[1], cp[2]),
            (ca[3], xs[1], xs[2]),
            (cp[3], tmd_sig, tmd_header),
            (xs[3], tik_sig, tik_body),
        ):
            key.verify(signature, signed, padding.PKCS1v15(), hashes.SHA256())
        return True
    except Exception:
        return False


def tmd_hashes_valid(tmd_data: bytes, sig_len: int, content_count: int) -> bool:
    info_start = sig_len + 0xC4
    chunk_start = sig_len + 0x9C4
    info = tmd_data[info_start : info_start + 0x900]
    if len(info) != 0x900 or hashlib.sha256(info).digest() != tmd_data[sig_len + 0xA4 : sig_len + 0xC4]:
        return False
    covered = 0
    for i in range(64):
        first, count = STRUCT_BE_HH.unpack_from(info, i * 0x24)
        if not count:
            continue
        if first + count > content_count:
            return False
        records = tmd_data[chunk_start + first * 0x30 : chunk_start + (first + count) * 0x30]
        if hashlib.sha256(records).digest() != info[i * 0x24 + 4 : i * 0x24 + 36]:
            return False
        covered += count
    return covered == content_count


def validate_tmd_and_tik(title_id: str, tmd_data: bytes, cetk_data: bytes, T_cb) -> tuple[TMD, bytes, bytes]:
    if not tmd_data or len(tmd_data) < 0x200:
        raise ValueError(T_cb("err_tmd_invalid"))
    if not cetk_data or len(cetk_data) < 0x200:
        raise ValueError(T_cb("err_tmd_invalid"))

    tik_sig_type = STRUCT_BE_I.unpack_from(cetk_data, 0)[0]
    tik_sig_len = get_sig_len(tik_sig_type)
    if not tik_sig_len:
        raise ValueError(T_cb("err_tmd_invalid"))
    tik_chunk_size = tik_sig_len + 0x210
    if len(cetk_data) < tik_chunk_size:
        raise ValueError(T_cb("err_tmd_invalid"))
    tik_chunk = cetk_data[:tik_chunk_size]

    xs_len = get_cert_len(cetk_data, tik_chunk_size)
    xs_cert = cetk_data[tik_chunk_size : tik_chunk_size + xs_len]
    ca_len = get_cert_len(cetk_data, tik_chunk_size + xs_len)
    ca_cert = cetk_data[tik_chunk_size + xs_len : tik_chunk_size + xs_len + ca_len]

    tmd_sig_type = STRUCT_BE_I.unpack_from(tmd_data, 0)[0]
    tmd_sig_len = get_sig_len(tmd_sig_type)
    if not tmd_sig_len or len(tmd_data) < tmd_sig_len + 0x9C4:
        raise ValueError(T_cb("err_tmd_invalid"))
    if tmd_data[tmd_sig_len + 0x40] != 1:
        raise ValueError(T_cb("err_tmd_invalid"))

    tmd_tid = STRUCT_BE_Q.unpack_from(tmd_data, tmd_sig_len + 0x4C)[0]
    tmd_ver, content_count = STRUCT_BE_HH.unpack_from(tmd_data, tmd_sig_len + 0x9C)
    if content_count <= 0:
        raise ValueError(T_cb("err_tmd_invalid"))

    c_offset = tmd_sig_len + 0x9C4
    tmd_chunk_size = c_offset + (content_count * 0x30)
    if len(tmd_data) < tmd_chunk_size:
        raise ValueError(T_cb("err_tmd_invalid"))

    cp_len = get_cert_len(tmd_data, tmd_chunk_size)
    cp_cert = tmd_data[tmd_chunk_size : tmd_chunk_size + cp_len]
    if xs_len <= 0 or ca_len <= 0 or cp_len <= 0:
        raise ValueError(T_cb("err_tmd_invalid"))
    cert_chain = ca_cert + xs_cert + cp_cert

    requested = str(title_id).strip().upper()
    if len(requested) == 16 and f"{tmd_tid:016X}" != requested:
        raise ValueError(T_cb("err_3ds_tid_mismatch").format(requested))
    if cetk_data[tik_sig_len + 0x9C : tik_sig_len + 0xA4] != tmd_data[tmd_sig_len + 0x4C : tmd_sig_len + 0x54]:
        raise ValueError(T_cb("err_3ds_tid_mismatch").format(requested))
    if not tmd_hashes_valid(tmd_data, tmd_sig_len, content_count):
        raise ValueError(T_cb("err_3ds_tmd_hash").format(requested))

    tmd_obj = TMD()
    tmd_obj.title_id = tmd_tid
    tmd_obj.title_version = tmd_ver
    tmd_obj.content_count = content_count

    for i in range(content_count):
        off = c_offset + (i * 0x30)
        c = Content()
        c.id_hex = tmd_data[off : off + 4].hex().lower()
        c.index, c.type = STRUCT_BE_HH.unpack_from(tmd_data, off + 4)
        c.is_encrypted = bool(c.type & 0x0001)
        c.size = STRUCT_BE_Q.unpack_from(tmd_data, off + 8)[0]
        c.sha256 = tmd_data[off + 0x10 : off + 0x30]
        tmd_obj.contents.append(c)

    return tmd_obj, tik_chunk, cert_chain


def pad_64(f):
    rem = f.tell() & (PADDING_ALIGNMENT - 1)
    if rem:
        f.write(PAD_ZEROS[: PADDING_ALIGNMENT - rem])


def _rmtree_onerror(func, path, *args):
    try:
        os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
        func(path)
    except Exception:
        pass


def check_boot9(boot9_path) -> str:
    clean = str(boot9_path or "").strip().strip("\"'")
    if not clean or not os.path.isfile(clean):
        return "missing"
    try:
        size = os.path.getsize(clean)
        if size not in (BOOT9_PROT_SIZE, BOOT9_PROT_SIZE * 2):
            return "invalid"
        with open(clean, "rb") as f:
            f.seek(size - BOOT9_PROT_SIZE)
            data = f.read(BOOT9_PROT_SIZE)
    except OSError:
        return "invalid"
    return "ok" if hashlib.sha256(data).hexdigest() == BOOT9_PROT_SHA256 else "invalid"


def _get_thread_crypto_engine(boot9_path, T_cb, log_cb=None):
    from pyctr.crypto import CryptoEngine
    from pyctr.crypto.engine import BootromNotFoundError

    b9_clean = str(boot9_path).strip("\"'") if boot9_path else ""
    if b9_clean and b9_clean.lower() != "none":
        b9_resolved = str(Path(b9_clean).resolve())
        if not os.path.isfile(b9_resolved):
            if log_cb:
                log_cb(T_cb("err_boot9_missing").format(b9_resolved))
            return None
    else:
        b9_resolved = None

    cached_b9 = getattr(_THREAD_LOCAL, "boot9_path", "__UNSET__")
    cached_engine = getattr(_THREAD_LOCAL, "crypto_engine", None)
    if cached_engine is not None and cached_b9 == b9_resolved:
        return cached_engine

    try:
        engine = CryptoEngine(boot9=b9_resolved) if b9_resolved else CryptoEngine()
        _THREAD_LOCAL.boot9_path = b9_resolved
        _THREAD_LOCAL.crypto_engine = engine
        return engine
    except BootromNotFoundError:
        if log_cb:
            log_cb(T_cb("err_boot9_missing_fatal"))
        return None
    except Exception as e:
        if log_cb:
            log_cb(T_cb("log_3ds_err_pyctr").format(e))
        return None


def get_title_key(cetk_data: bytes, boot9_path, T_cb, log_cb=None):
    crypto = _get_thread_crypto_engine(boot9_path, T_cb, log_cb)
    if crypto is None:
        return None
    from pyctr.crypto import Keyslot

    sig_len = get_sig_len(STRUCT_BE_I.unpack_from(cetk_data, 0)[0])
    crypto.load_from_ticket(cetk_data[: sig_len + 0x210])
    return crypto.key_normal[Keyslot.DecryptedTitlekey]


def hash_content_file(path: Path, title_key: bytes, index: int, encrypted: bool, is_stopped_cb=None):
    sha = hashlib.sha256()
    decryptor = None
    if encrypted:
        iv = STRUCT_BE_H.pack(index) + bytes(14)
        decryptor = Cipher(algorithms.AES(title_key), modes.CBC(iv)).decryptor()
    buf = bytearray(HASH_READ_SIZE)
    view = memoryview(buf)
    out = bytearray(HASH_READ_SIZE + 15) if decryptor is not None else None
    out_view = memoryview(out) if out is not None else None
    with open(path, "rb", buffering=0) as f:
        while True:
            if is_stopped_cb and is_stopped_cb():
                return None
            n = f.readinto(view)
            if not n:
                break
            if decryptor is not None:
                written = decryptor.update_into(view[:n], out)
                sha.update(out_view[:written])
            else:
                sha.update(view[:n])
    if decryptor is not None:
        sha.update(decryptor.finalize())
    return sha.digest()


def _hash_range(f, offset: int, size: int) -> bytes:
    sha = hashlib.sha256()
    f.seek(offset)
    remaining = size
    while remaining > 0:
        chunk = f.read(min(IO_BUFFER_SIZE, remaining))
        if not chunk:
            break
        sha.update(chunk)
        remaining -= len(chunk)
    return sha.digest() if remaining == 0 else b""


def check_decrypted_ncch(f, base: int, T_cb=None) -> list:
    _lbl = (lambda k, fb: T_cb(k) if callable(T_cb) else fb)
    f.seek(base)
    header = f.read(0x200)
    if len(header) != 0x200 or header[0x100:0x104] != b"NCCH":
        return [_lbl("err_ctr_ncch_header", "header")]

    def u32(off):
        return STRUCT_LE_I.unpack_from(header, off)[0]

    bad = []
    exheader_size = u32(0x180)
    if exheader_size and _hash_range(f, base + 0x200, exheader_size) != header[0x160:0x180]:
        bad.append(_lbl("err_ctr_ncch_exheader", "exheader"))
    logo_offset, logo_size = u32(0x198) * 0x200, u32(0x19C) * 0x200
    if logo_size and _hash_range(f, base + logo_offset, logo_size) != header[0x130:0x150]:
        bad.append(_lbl("err_ctr_ncch_logo", "logo"))
    exefs_offset, exefs_size = u32(0x1A0) * 0x200, u32(0x1A4) * 0x200
    exefs_region = u32(0x1A8) * 0x200
    if exefs_size and exefs_region:
        if _hash_range(f, base + exefs_offset, exefs_region) != header[0x1C0:0x1E0]:
            bad.append(_lbl("err_ctr_ncch_exefs", "ExeFS"))
        f.seek(base + exefs_offset)
        exefs_header = f.read(0x200)
        for n in range(10):
            entry = exefs_header[n * 0x10 : n * 0x10 + 0x10]
            if len(entry) != 0x10 or entry == bytes(0x10):
                continue
            file_offset = STRUCT_LE_I.unpack_from(entry, 8)[0]
            file_size = STRUCT_LE_I.unpack_from(entry, 12)[0]
            expected = exefs_header[0x1E0 - n * 0x20 : 0x200 - n * 0x20]
            if _hash_range(f, base + exefs_offset + 0x200 + file_offset, file_size) != expected:
                bad.append(_lbl("err_ctr_ncch_exefs", "ExeFS") + ":" + entry[:8].rstrip(bytes(1)).decode("ascii", "replace"))
    romfs_offset, romfs_size = u32(0x1B0) * 0x200, u32(0x1B4) * 0x200
    romfs_region = u32(0x1B8) * 0x200
    if romfs_size and romfs_region and not header[0x18F] & 0x02:
        if _hash_range(f, base + romfs_offset, romfs_region) != header[0x1E0:0x200]:
            bad.append(_lbl("err_ctr_ncch_romfs", "RomFS"))
    return bad


def _decrypt_cia_with_pyctr(
    input_cia_path: Path,
    output_cia_path: Path,
    T_cb,
    boot9_path=None,
    log_cb=None,
    advanced_logs: bool = False,
    is_stopped_cb=None,
) -> bool:
    try:
        from pyctr.type.cia import CIAReader, CIASection
        from pyctr.type.ncch import NCCHSection

        crypto = _get_thread_crypto_engine(boot9_path, T_cb, log_cb)
        if crypto is None:
            return False

        with CIAReader(str(input_cia_path), crypto=crypto) as reader:
            with reader.open_raw_section(CIASection.CertificateChain) as c:
                cert_chain = c.read()
            with reader.open_raw_section(CIASection.Ticket) as c:
                ticket = bytearray(c.read())
            with reader.open_raw_section(CIASection.TitleMetadata) as c:
                tmd_data = bytearray(c.read())

            tmd_sig_type = STRUCT_BE_I.unpack_from(tmd_data, 0)[0]
            tmd_sig_len = get_sig_len(tmd_sig_type)
            tmd_title_ver, content_count = STRUCT_BE_HH.unpack_from(
                tmd_data, tmd_sig_len + 0x9C
            )
            c_offset = tmd_sig_len + 0x9C4

            if log_cb and advanced_logs:
                log_cb(T_cb("log_3ds_crypt_proc").format(reader.tmd.title_id.upper(), tmd_title_ver))

            tik_sig_type = STRUCT_BE_I.unpack_from(ticket, 0)[0]
            tik_sig_len = get_sig_len(tik_sig_type)
            tk_offset = tik_sig_len + 0x7F
            ck_idx_offset = tik_sig_len + 0xB1

            if tk_offset + 16 <= len(ticket):
                if log_cb and advanced_logs:
                    enc_tk_hex = ticket[tk_offset : tk_offset + 16].hex().upper()
                    ck_index = ticket[ck_idx_offset] if ck_idx_offset < len(ticket) else 0
                    log_cb(T_cb("log_3ds_title_key").format(ck_index, enc_tk_hex, T_cb("lbl_status_ok")))

            new_hashes = {}
            ncch_offsets = []
            content_size_total = 0
            content_index = bytearray(0x2000)
            header = bytearray(CIA_HEADER_SIZE)

            with open(output_cia_path, "wb", buffering=IO_BUFFER_SIZE) as f_out:
                f_out.write(header)
                pad_64(f_out)
                f_out.write(cert_chain)
                pad_64(f_out)
                f_out.write(ticket)
                pad_64(f_out)
                tmd_file_offset = f_out.tell()
                f_out.write(tmd_data)
                pad_64(f_out)

                for record in reader.content_info:
                    if is_stopped_cb and is_stopped_cb():
                        return False

                    idx = record.cindex
                    is_ncch = idx in reader.contents
                    original = hashlib.sha256()
                    original_head = b""
                    with reader.open_raw_section(idx) as f_in:
                        while True:
                            if is_stopped_cb and is_stopped_cb():
                                return False
                            chunk = f_in.read(IO_BUFFER_SIZE)
                            if not chunk:
                                break
                            if not original_head:
                                original_head = bytes(chunk[:0x200])
                            original.update(chunk)
                    if original.digest() != record.hash:
                        raise ValueError(T_cb("err_3ds_content_hash").format(idx))

                    sha = hashlib.sha256()
                    bytes_written = 0
                    content_start = f_out.tell()

                    if is_ncch:
                        content_reader = reader.contents[idx]
                        flags_7_val = ((original_head[0x18F] | 0x04) & ~0x21) & 0xFF
                        with content_reader.open_raw_section(NCCHSection.FullDecrypted) as f_in:
                            header_chunk = bytearray(f_in.read(0x200))
                            if len(header_chunk) != 0x200 or header_chunk[0x100:0x104] != b"NCCH":
                                raise ValueError(T_cb("err_3ds_ncch_check").format(idx, T_cb("err_ctr_ncch_header")))
                            header_chunk[0x18F] = flags_7_val
                            header_chunk[0x18B] = 0x00

                            f_out.write(header_chunk)
                            sha.update(header_chunk)
                            bytes_written += len(header_chunk)

                            while True:
                                if is_stopped_cb and is_stopped_cb():
                                    return False
                                chunk = f_in.read(IO_BUFFER_SIZE)
                                if not chunk:
                                    break
                                f_out.write(chunk)
                                sha.update(chunk)
                                bytes_written += len(chunk)

                        if bytes_written != content_reader.content_size:
                            raise ValueError(T_cb("err_3ds_ncch_check").format(idx, T_cb("err_ctr_ncch_size")))
                        ncch_offsets.append((idx, content_start))
                        digest = sha.digest()
                        if log_cb and advanced_logs:
                            log_cb(
                                T_cb("log_3ds_ncch_dec").format(
                                    idx, flags_7_val, bytes_written, digest[:8].hex().upper()
                                )
                            )
                    else:
                        with reader.open_raw_section(idx) as f_in:
                            while True:
                                if is_stopped_cb and is_stopped_cb():
                                    return False
                                chunk = f_in.read(IO_BUFFER_SIZE)
                                if not chunk:
                                    break
                                f_out.write(chunk)
                                sha.update(chunk)
                                bytes_written += len(chunk)

                        if bytes_written != record.size:
                            raise ValueError(T_cb("err_3ds_content_hash").format(idx))
                        digest = sha.digest()
                        if log_cb and advanced_logs:
                            log_cb(
                                T_cb("log_3ds_twl_raw").format(
                                    idx, bytes_written, digest[:8].hex().upper()
                                )
                            )

                    new_hashes[idx] = (digest, bytes_written)
                    content_size_total += bytes_written
                    content_index[idx >> 3] |= 0x80 >> (idx & 7)

                pad_64(f_out)

                for i in range(content_count):
                    off = c_offset + (i * 0x30)
                    idx, ctype = STRUCT_BE_HH.unpack_from(tmd_data, off + 4)

                    if idx in new_hashes:
                        ctype &= ~0x0001
                        STRUCT_BE_H.pack_into(tmd_data, off + 6, ctype)
                        STRUCT_BE_Q.pack_into(tmd_data, off + 8, new_hashes[idx][1])
                        tmd_data[off + 0x10 : off + 0x30] = new_hashes[idx][0]

                info_records_offset = tmd_sig_len + 0xC4
                for i in range(64):
                    info_off = info_records_offset + (i * 0x24)
                    cmd_index_offset, cmd_count = STRUCT_BE_HH.unpack_from(tmd_data, info_off)
                    if cmd_count > 0:
                        chunk_start = c_offset + (cmd_index_offset * 0x30)
                        chunk_end = chunk_start + (cmd_count * 0x30)
                        tmd_data[info_off + 4 : info_off + 36] = hashlib.sha256(
                            tmd_data[chunk_start:chunk_end]
                        ).digest()

                info_records_data = tmd_data[info_records_offset : info_records_offset + 0x900]
                tmd_data[tmd_sig_len + 0xA4 : tmd_sig_len + 0xC4] = hashlib.sha256(
                    info_records_data
                ).digest()

                STRUCT_LE_CIA_HDR.pack_into(
                    header,
                    0,
                    CIA_HEADER_SIZE,
                    0,
                    0,
                    len(cert_chain),
                    len(ticket),
                    len(tmd_data),
                    0,
                    content_size_total,
                )
                header[0x20:CIA_HEADER_SIZE] = content_index

                f_out.seek(0)
                f_out.write(header)
                f_out.seek(tmd_file_offset)
                f_out.write(tmd_data)

        with open(output_cia_path, "rb") as f_check:
            for idx, offset in ncch_offsets:
                bad = check_decrypted_ncch(f_check, offset, T_cb=T_cb)
                if bad:
                    raise ValueError(T_cb("err_3ds_ncch_check").format(idx, ", ".join(bad)))

        if log_cb and advanced_logs:
            try:
                log_cb(
                    T_cb("log_3ds_tmd_rehashed").format(
                        content_count, output_cia_path.name
                    )
                )
            except IndexError:
                pass

        return True

    except Exception as e:
        if log_cb:
            msg = T_cb("log_3ds_err_pyctr").format(str(e))
            if advanced_logs:
                msg += "\n" + traceback.format_exc()
            log_cb(msg)
        return False


def _assemble_cia(
    title_id: str,
    tmd_data: bytes,
    cetk_data: bytes,
    app_folder: Path,
    target_path: Path,
    T_cb,
    is_stopped_cb=None,
    log_cb=None,
    advanced_logs: bool = False,
) -> bool:
    tmd, tik_chunk, cert_chain = validate_tmd_and_tik(title_id, tmd_data, cetk_data, T_cb)

    tmd_sig_type = STRUCT_BE_I.unpack_from(tmd_data, 0)[0]
    tmd_sig_len = get_sig_len(tmd_sig_type)
    tmd_chunk_size = tmd_sig_len + 0x9C4 + (tmd.content_count * 0x30)
    tmd_mutable = tmd_data[:tmd_chunk_size]

    content_index = bytearray(0x2000)
    content_size = 0
    valid_contents = []

    for c in tmd.contents:
        app_path = app_folder / c.id_hex
        try:
            st_size = app_path.stat().st_size
        except OSError:
            if c.type & 0x4000:
                continue
            raise ValueError(T_cb("err_3ds_content_missing").format(c.id_hex))
        if st_size != c.size:
            raise ValueError(T_cb("err_3ds_content_missing").format(c.id_hex))
        content_index[c.index >> 3] |= 0x80 >> (c.index & 7)
        content_size += st_size
        valid_contents.append((c, app_path))

    if not valid_contents:
        return False

    header = bytearray(CIA_HEADER_SIZE)
    STRUCT_LE_CIA_HDR.pack_into(
        header,
        0,
        CIA_HEADER_SIZE,
        0,
        0,
        len(cert_chain),
        len(tik_chunk),
        len(tmd_mutable),
        0,
        content_size,
    )
    header[0x20:CIA_HEADER_SIZE] = content_index

    if log_cb and advanced_logs:
        log_cb(
            T_cb("log_3ds_assembling_enc").format(
                target_path.name,
                len(cert_chain),
                len(tik_chunk),
                len(tmd_mutable),
                len(valid_contents),
                content_size,
            )
        )

    buf = bytearray(IO_BUFFER_SIZE)
    mv = memoryview(buf)

    with open(target_path, "wb", buffering=IO_BUFFER_SIZE) as f_out:
        f_out.write(header)
        pad_64(f_out)
        f_out.write(cert_chain)
        pad_64(f_out)
        f_out.write(tik_chunk)
        pad_64(f_out)
        f_out.write(tmd_mutable)
        pad_64(f_out)

        for _, app_path in valid_contents:
            with open(app_path, "rb", buffering=IO_BUFFER_SIZE) as f_app:
                while True:
                    if is_stopped_cb and is_stopped_cb():
                        return False
                    n_read = f_app.readinto(mv)
                    if not n_read:
                        break
                    f_out.write(mv[:n_read])
        pad_64(f_out)
    return True


def build_cia(
    title_id: str,
    tmd_data: bytes,
    cetk_data: bytes,
    app_folder: Path,
    out_cia_path: Path,
    T_cb,
    decrypt: bool = False,
    boot9_path=None,
    is_stopped_cb=None,
    log_cb=None,
    advanced_logs: bool = False,
) -> bool:
    output_part = out_cia_path.with_name(out_cia_path.name + ".part")
    source_part = out_cia_path.with_name(out_cia_path.name + ".src.part")

    try:
        source = None
        if decrypt and out_cia_path.is_file() and out_cia_path.stat().st_size > CIA_HEADER_SIZE:
            source = out_cia_path

        if source is None:
            target = source_part if decrypt else output_part
            if not _assemble_cia(
                title_id, tmd_data, cetk_data, app_folder, target, T_cb,
                is_stopped_cb, log_cb, advanced_logs,
            ):
                return False
            source = target

        if decrypt:
            if log_cb and advanced_logs:
                log_cb(T_cb("log_3ds_start_decrypt"))
            if not _decrypt_cia_with_pyctr(
                input_cia_path=source,
                output_cia_path=output_part,
                T_cb=T_cb,
                boot9_path=boot9_path,
                log_cb=log_cb,
                advanced_logs=advanced_logs,
                is_stopped_cb=is_stopped_cb,
            ):
                return False

        os.replace(output_part, out_cia_path)
        return True

    except Exception as e:
        if log_cb:
            msg = T_cb("log_3ds_crash_build").format(str(e))
            if advanced_logs:
                msg += "\n" + traceback.format_exc()
            log_cb(msg)
        return False

    finally:
        for leftover in (output_part, source_part):
            if leftover.exists():
                try:
                    leftover.unlink()
                except OSError as cleanup_error:
                    if log_cb:
                        log_cb(T_cb("log_3ds_err_purge").format(str(cleanup_error)))


def verify_built_cia(
    cia_path: Path, T_cb, log_cb=None, advanced_logs: bool = False
) -> tuple[bool, str]:
    if not cia_path.exists():
        return False, T_cb("err_cia_not_found_core")
    try:
        actual_file_size = cia_path.stat().st_size
        with open(cia_path, "rb") as f:
            header = f.read(CIA_HEADER_SIZE)

        if len(header) < CIA_HEADER_SIZE:
            return False, T_cb("err_incomplete_header_core")

        (
            header_size,
            _,
            _,
            cert_chain_size,
            ticket_size,
            tmd_size,
            meta_size,
            content_size,
        ) = STRUCT_LE_CIA_HDR.unpack_from(header, 0)

        if header_size != CIA_HEADER_SIZE:
            return False, T_cb("err_header_size_core")

        def pad_size(size: int) -> int:
            return (size + 63) & ~63

        expected_total_size = (
            pad_size(header_size)
            + pad_size(cert_chain_size)
            + pad_size(ticket_size)
            + pad_size(tmd_size)
            + pad_size(meta_size)
            + pad_size(content_size)
        )

        if expected_total_size != actual_file_size:
            return (
                False,
                T_cb("err_size_mismatch_core").format(
                    actual_file_size, expected_total_size
                ),
            )

        return True, T_cb("msg_valid_structure_core")
    except Exception as e:
        return False, T_cb("err_read_fail_core").format(str(e))



INVALID_NAME_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
RESERVED_NAMES = {"CON", "PRN", "AUX", "NUL"} | {f"{p}{i}" for p in ("COM", "LPT") for i in range(1, 10)}
EXEFS_FILE_NAMES = {".code": "code.bin"}
NCCH_CONTENT_FOLDERS = {0x08: "manual", 0x0C: "download_play"}
MAX_TITLE_NAME = 60
NDS_BANNER_SIZES = {0x0001: 0x840, 0x0002: 0x940, 0x0003: 0xA40, 0x0103: 0x23C0}
SMDH_SIZE = 0x36C0
SMDH_LANGUAGES = ("ja", "en", "fr", "de", "it", "es", "zh-CN", "ko", "nl", "pt", "ru", "zh-TW")
NDS_LANGUAGES = ("ja", "en", "fr", "de", "it", "es", "zh-CN", "ko")
NDS_LANGUAGE_COUNTS = {0x0001: 6, 0x0002: 7, 0x0003: 8, 0x0103: 8}
SMDH_TILE_ORDER = tuple(
    (
        (i & 1) | ((i >> 1) & 2) | ((i >> 2) & 4),
        ((i >> 1) & 1) | ((i >> 2) & 2) | ((i >> 3) & 4),
    )
    for i in range(64)
)


class ExtractionStopped(Exception):
    pass


def _long_path(path) -> str:
    absolute = os.path.abspath(path)
    if os.name == "nt" and not absolute.startswith("\\\\"):
        return "\\\\?\\" + absolute
    return absolute


def _safe_name(name: str, used: set) -> str:
    clean = INVALID_NAME_CHARS.sub("_", name).rstrip(" .") or "_"
    if clean.split(".")[0].upper() in RESERVED_NAMES:
        clean = "_" + clean
    candidate = clean
    counter = 1
    while candidate.lower() in used:
        candidate = f"{clean}~{counter}"
        counter += 1
    used.add(candidate.lower())
    return candidate


class _Writer:
    def __init__(self, is_stopped_cb):
        self.is_stopped_cb = is_stopped_cb
        self.files = 0

    def check_stop(self):
        if self.is_stopped_cb and self.is_stopped_cb():
            raise ExtractionStopped()

    def stream(self, source, dest: str, size: int) -> bytes:
        sha = hashlib.sha256()
        remaining = size
        with open(_long_path(dest), "wb") as out:
            while remaining > 0:
                self.check_stop()
                chunk = source.read(min(IO_BUFFER_SIZE, remaining))
                if not chunk:
                    break
                out.write(chunk)
                sha.update(chunk)
                remaining -= len(chunk)
        if remaining:
            raise ValueError(f"{os.path.basename(dest)}: -{remaining} bytes")
        self.files += 1
        return sha.digest()

    def data(self, data: bytes, dest: str):
        self.check_stop()
        with open(_long_path(dest), "wb") as out:
            out.write(data)
        self.files += 1


def _mkdir(path: str):
    os.makedirs(_long_path(path), exist_ok=True)


def _png(width: int, height: int, pixels: bytes) -> bytes:
    def chunk(kind, data):
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    stride = width * 4
    rows = b"".join(bytes(1) + pixels[y * stride : (y + 1) * stride] for y in range(height))
    return (
        bytes((0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A))
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(rows, 9))
        + chunk(b"IEND", b"")
    )


def _utf16(data: bytes) -> str:
    return data.decode("utf-16le", "replace").split(chr(0))[0].strip()


def parse_smdh(data: bytes):
    if len(data) < SMDH_SIZE or data[:4] != b"SMDH":
        return None, None
    titles = {}
    for n, language in enumerate(SMDH_LANGUAGES):
        base = 8 + n * 0x200
        entry = {
            "short": _utf16(data[base : base + 0x80]),
            "long": _utf16(data[base + 0x80 : base + 0x180]),
            "publisher": _utf16(data[base + 0x180 : base + 0x200]),
        }
        if any(entry.values()):
            titles[language] = entry

    size = 48
    pixels = bytearray(size * size * 4)
    position = 0x24C0
    for tile_y in range(0, size, 8):
        for tile_x in range(0, size, 8):
            for dx, dy in SMDH_TILE_ORDER:
                value = data[position] | (data[position + 1] << 8)
                position += 2
                r, g, b = value >> 11, (value >> 5) & 0x3F, value & 0x1F
                out = ((tile_y + dy) * size + tile_x + dx) * 4
                pixels[out : out + 4] = ((r << 3) | (r >> 2), (g << 2) | (g >> 4), (b << 3) | (b >> 2), 255)
    return titles, _png(size, size, bytes(pixels))


def parse_nds_banner(data: bytes):
    if len(data) < 0x840:
        return None, None
    version = struct.unpack_from("<H", data, 0)[0]
    titles = {}
    for n, language in enumerate(NDS_LANGUAGES[: NDS_LANGUAGE_COUNTS.get(version, 0)]):
        text = _utf16(data[0x240 + n * 0x100 : 0x340 + n * 0x100])
        if text:
            titles[language] = text

    palette = struct.unpack_from("<16H", data, 0x220)
    size = 32
    pixels = bytearray(size * size * 4)
    position = 0x20
    for tile_y in range(0, size, 8):
        for tile_x in range(0, size, 8):
            for i in range(64):
                color_index = (data[position] >> (4 * (i & 1))) & 0xF
                position += i & 1
                if not color_index:
                    continue
                value = palette[color_index]
                r, g, b = value & 0x1F, (value >> 5) & 0x1F, (value >> 10) & 0x1F
                out = ((tile_y + i // 8) * size + tile_x + i % 8) * 4
                pixels[out : out + 4] = ((r << 3) | (r >> 2), (g << 3) | (g >> 2), (b << 3) | (b >> 2), 255)
    return titles, _png(size, size, bytes(pixels))


def _write_info(writer, target: str, info: dict, titles, icon):
    if titles:
        info["titles"] = titles
    if icon:
        writer.data(icon, os.path.join(target, "icon.png"))
    writer.data(
        json.dumps(info, ensure_ascii=False, indent=2).encode("utf-8"),
        os.path.join(target, "info.json"),
    )


def _extract_romfs_tree(romfs, writer: _Writer, target: str):
    pending = [("/", target)]
    while pending:
        source_dir, dest_dir = pending.pop()
        _mkdir(dest_dir)
        used = set()
        for name in romfs.get_info_from_path(source_dir).contents:
            source = source_dir.rstrip("/") + "/" + name
            dest = os.path.join(dest_dir, _safe_name(name, used))
            info = romfs.get_info_from_path(source)
            if info.type == "dir":
                pending.append((source, dest))
            else:
                with romfs.open(source) as f:
                    writer.stream(f, dest, info.size)


def _extract_ncch(stream, writer: _Writer, target: str, T_cb, index: int, info: dict):
    from pyctr.type.exefs import decompress_code
    from pyctr.type.ncch import NCCHReader, NCCHSection

    with NCCHReader(stream, closefd=False, case_insensitive=False) as ncch:
        sections = (
            (NCCHSection.ExtendedHeader, "exheader.bin"),
            (NCCHSection.Logo, "logo.bin"),
            (NCCHSection.Plain, "plain.bin"),
            (NCCHSection.ExeFS, "exefs.bin"),
            (NCCHSection.RomFS, "romfs.bin"),
        )
        for section, filename in sections:
            if section not in ncch.sections:
                continue
            if section == NCCHSection.RomFS and ncch.flags.no_romfs:
                continue
            with ncch.open_raw_section(section) as f:
                writer.stream(f, os.path.join(target, filename), ncch.sections[section].size)

        compressed_code = False
        if NCCHSection.ExtendedHeader in ncch.sections:
            with ncch.open_raw_section(NCCHSection.ExtendedHeader) as f:
                exheader = f.read(0x10)
            compressed_code = len(exheader) == 0x10 and bool(exheader[0xD] & 0x01)
            info["process_name"] = exheader[:8].split(bytes(1))[0].decode("ascii", "replace")

        titles = icon = None
        if ncch.exefs is not None:
            exefs_dir = os.path.join(target, "exefs")
            _mkdir(exefs_dir)
            used = set()
            for name, entry in list(ncch.exefs.entries.items()):
                with ncch.exefs.open(name, normalize=False) as f:
                    data = f.read(entry.size)
                if len(data) != entry.size or hashlib.sha256(data).digest() != entry.hash:
                    raise ValueError(T_cb("err_3ds_ncch_check").format(index, "exefs:" + name))
                filename = _safe_name(EXEFS_FILE_NAMES.get(name, name + ".bin"), used)
                writer.data(data, os.path.join(exefs_dir, filename))
                if name == "icon":
                    titles, icon = parse_smdh(data)
                if name == ".code" and compressed_code:
                    writer.data(decompress_code(data), os.path.join(exefs_dir, "code.decompressed.bin"))

        if ncch.romfs is not None:
            _extract_romfs_tree(ncch.romfs, writer, os.path.join(target, "romfs"))

        info.update(type="NCCH", product_code=ncch.product_code, program_id=ncch.program_id.upper())
        _write_info(writer, target, info, titles, icon)


def _crc16(data: bytes) -> int:
    crc = 0xFFFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
    return crc


def is_srl_header(header: bytes) -> bool:
    return len(header) >= 0x160 and _crc16(header[:0x15E]) == struct.unpack_from("<H", header, 0x15E)[0]


def modcrypt(data: bytes, rom_offset: int, header: bytes) -> bytes:
    from pyctr.crypto import CryptoEngine

    if header[0x1C] & 0x04 or header[0x1BF] & 0x80:
        key = header[:16][::-1]
    else:
        key_x = b"Nintendo" + header[0x0C:0x10] + header[0x0C:0x10][::-1]
        key = CryptoEngine.keygen_twl_manual(
            int.from_bytes(key_x, "little"), int.from_bytes(header[0x350:0x360], "little")
        )
    result = bytearray(data)
    for field, iv_offset in ((0x220, 0x300), (0x228, 0x314)):
        area_start, area_size = struct.unpack_from("<II", header, field)
        start = max(area_start, rom_offset)
        end = min(area_start + area_size, rom_offset + len(data))
        if not area_size or start >= end:
            continue
        skip = (start - area_start) % 16
        counter = int.from_bytes(header[iv_offset : iv_offset + 16], "little") + (start - area_start) // 16
        blocks = (skip + end - start + 15) // 16
        encryptor = Cipher(algorithms.AES(key), modes.CTR((counter % (1 << 128)).to_bytes(16, "big"))).encryptor()
        raw = encryptor.update(bytes(blocks * 16))
        keystream = b"".join(raw[i : i + 16][::-1] for i in range(0, len(raw), 16))[skip : skip + end - start]
        first = start - rom_offset
        last = end - rom_offset
        mixed = int.from_bytes(result[first:last], "little") ^ int.from_bytes(keystream, "little")
        result[first:last] = mixed.to_bytes(last - first, "little")
    return bytes(result)


def _ctr_err(key: str, code: str) -> str:
    try:
        from ..config import _T
        return _T(key).format(code)
    except Exception:
        return code


def _walk_nitrofs(source, writer: _Writer, fnt: bytes, fat: bytes, base: int, limit: int, target: str) -> set:
    named = set()
    pending = [(0xF000, target)]
    visited = set()
    while pending:
        dir_id, dest_dir = pending.pop()
        if dir_id in visited:
            continue
        visited.add(dir_id)
        main = (dir_id & 0x0FFF) * 8
        if main + 8 > len(fnt):
            raise ValueError(_ctr_err("err_ctr_nitrofs", "dir_oob"))
        position, file_id = struct.unpack_from("<IH", fnt, main)
        used = set()
        while position < len(fnt):
            kind = fnt[position]
            position += 1
            if kind in (0x00, 0x80):
                break
            length = kind & 0x7F
            name = fnt[position : position + length].decode("shift_jis", "replace")
            position += length
            dest = os.path.join(dest_dir, _safe_name(name, used))
            if kind & 0x80:
                if position + 2 > len(fnt):
                    raise ValueError(_ctr_err("err_ctr_nitrofs", "entry_oob"))
                pending.append((struct.unpack_from("<H", fnt, position)[0], dest))
                position += 2
            else:
                if file_id * 8 + 8 > len(fat):
                    raise ValueError(_ctr_err("err_ctr_nitrofs", "file_id_oob"))
                start, end = struct.unpack_from("<II", fat, file_id * 8)
                if end < start or base + end > limit:
                    raise ValueError(_ctr_err("err_ctr_nitrofs", "file_oob"))
                _mkdir(dest_dir)
                source.seek(base + start)
                writer.stream(source, dest, end - start)
                named.add(file_id)
                file_id += 1
    return named


def _extract_unnamed(source, writer: _Writer, fat: bytes, base: int, limit: int, named: set, names: dict, target: str):
    for file_id in range(len(fat) // 8):
        if file_id in named:
            continue
        start, end = struct.unpack_from("<II", fat, file_id * 8)
        if end <= start or base + end > limit:
            continue
        _mkdir(target)
        source.seek(base + start)
        writer.stream(source, os.path.join(target, names.get(file_id, f"file_{file_id:04d}.bin")), end - start)


def _read_at(source, offset: int, size: int, limit: int) -> bytes:
    if offset < 0 or size < 0 or offset + size > limit:
        raise ValueError(_ctr_err("err_ctr_nitrofs", "table_oob"))
    source.seek(offset)
    return source.read(size)


def _extract_nitrofs(rom, writer: _Writer, rom_size: int, header: bytes, target: str):
    fnt_offset, fnt_size, fat_offset, fat_size = struct.unpack_from("<IIII", header, 0x40)
    if fat_size < 8:
        return
    fat = _read_at(rom, fat_offset, fat_size, rom_size)
    named = set()
    if fnt_size >= 8:
        fnt = _read_at(rom, fnt_offset, fnt_size, rom_size)
        named = _walk_nitrofs(rom, writer, fnt, fat, 0, rom_size, os.path.join(target, "nitrofs"))
    overlays = {}
    for cpu, field in (("9", 0x50), ("7", 0x58)):
        offset, size = struct.unpack_from("<II", header, field)
        if size and offset + size <= rom_size:
            table = _read_at(rom, offset, size, rom_size)
            for position in range(0, len(table) - 0x1F, 0x20):
                overlay_id = struct.unpack_from("<I", table, position)[0]
                file_id = struct.unpack_from("<I", table, position + 0x18)[0]
                overlays[file_id] = f"overlay{cpu}_{overlay_id:04d}.bin"
    _extract_unnamed(rom, writer, fat, 0, rom_size, named, overlays, os.path.join(target, "overlays"))


def _extract_narc(source, writer: _Writer, base: int, limit: int, target: str):
    header = _read_at(source, base, 0x10, limit)
    position = base + struct.unpack_from("<H", header, 0x0C)[0]
    chunks = {}
    for _ in range(struct.unpack_from("<H", header, 0x0E)[0]):
        magic, size = struct.unpack("<4sI", _read_at(source, position, 8, limit))
        if size < 8:
            raise ValueError(_ctr_err("err_ctr_narc", "chunk_oob"))
        chunks[magic] = (position + 8, min(size - 8, limit - position - 8))
        position += size
    if not {b"BTAF", b"BTNF", b"GMIF"} <= set(chunks):
        raise ValueError(_ctr_err("err_ctr_narc", "chunks_missing"))
    table = _read_at(source, *chunks[b"BTAF"], limit)
    fat = table[4 : 4 + struct.unpack_from("<H", table, 0)[0] * 8]
    fnt = _read_at(source, *chunks[b"BTNF"], limit)
    data_start = chunks[b"GMIF"][0]
    named = set()
    if len(fnt) >= 8:
        named = _walk_nitrofs(source, writer, fnt, fat, data_start, limit, target)
    _extract_unnamed(source, writer, fat, data_start, limit, named, {}, target)


def _extract_twl_data(stream, size: int, writer: _Writer, target: str, info: dict):
    data_path = os.path.join(target, "content.bin")
    writer.stream(stream, data_path, size)
    info["type"] = "DATA"
    with open(_long_path(data_path), "rb") as data:
        for offset in (0, 0x80):
            data.seek(offset)
            if data.read(4) == b"NARC":
                _extract_narc(data, writer, offset, size, os.path.join(target, "narc"))
                info["narc_offset"] = offset
                break
    _write_info(writer, target, info, None, None)


def _extract_srl(stream, size: int, writer: _Writer, target: str, info: dict):
    rom_path = os.path.join(target, "rom.nds")
    writer.stream(stream, rom_path, size)
    with open(_long_path(rom_path), "rb") as rom:
        header = rom.read(0x1000)

        def u32(offset):
            return struct.unpack_from("<I", header, offset)[0]

        writer.data(header, os.path.join(target, "header.bin"))
        is_twl = len(header) >= 0x400 and bool(header[0x12] & 0x02)
        modcrypted = len(header) >= 0x400 and bool(header[0x1C] & 0x02)
        regions = [
            ("arm9.bin", u32(0x20), u32(0x2C)),
            ("arm7.bin", u32(0x30), u32(0x3C)),
            ("arm9_overlay_table.bin", u32(0x50), u32(0x54)),
            ("arm7_overlay_table.bin", u32(0x58), u32(0x5C)),
        ]
        if is_twl:
            regions.append(("arm9i.bin", u32(0x1C0), u32(0x1CC)))
            regions.append(("arm7i.bin", u32(0x1D0), u32(0x1DC)))
        banner_offset = u32(0x68)
        if 0 < banner_offset <= size - 2:
            rom.seek(banner_offset)
            version = struct.unpack("<H", rom.read(2))[0]
            regions.append(("banner.bin", banner_offset, NDS_BANNER_SIZES.get(version, 0x840)))
        for filename, offset, length in regions:
            if length <= 0 or offset <= 0 or offset + length > size:
                continue
            rom.seek(offset)
            data = rom.read(length)
            if modcrypted:
                data = modcrypt(data, offset, header)
            writer.data(data, os.path.join(target, filename))
        _extract_nitrofs(rom, writer, size, header, target)

        titles = icon = None
        if 0 < banner_offset <= size - 0x840:
            rom.seek(banner_offset)
            titles, icon = parse_nds_banner(rom.read(0x23C0))
        info.update(
            type="SRL",
            game_title=header[:12].split(bytes(1))[0].decode("ascii", "replace"),
            game_code=header[12:16].decode("ascii", "replace"),
            modcrypt=modcrypted,
        )
        _write_info(writer, target, info, titles, icon)


def _icon_name(titles) -> str:
    if not titles:
        return ""
    entry = titles.get("en") or next(iter(titles.values()))
    if isinstance(entry, dict):
        text = entry["short"] or entry["long"]
    else:
        lines = entry.split(chr(10))
        text = " ".join(lines[:-1] or lines)
    text = " ".join(text.split())
    return text if text.strip("? ") else ""


def title_folder_name(title_id: str, version: int, info: dict) -> str:
    name = (
        _icon_name(info.get("titles"))
        or get_title_name("CTR", title_id)
        or info.get("process_name", "")
    )
    name = " ".join(INVALID_NAME_CHARS.sub(" ", name.replace(": ", " - ")).split())
    name = name[:MAX_TITLE_NAME].rstrip(" .")
    label = f"{title_id.upper()} {name}" if name else title_id.upper()
    return f"{label} (v{version})"


def extract_cia(
    cia_path: Path,
    out_root: Path,
    T_cb,
    boot9_path=None,
    is_stopped_cb=None,
    log_cb=None,
    advanced_logs: bool = False,
) -> bool:
    out_root = Path(out_root)
    label = Path(cia_path).stem
    part_dir = out_root / (label + ".part")
    try:
        from pyctr.type.cia import CIAReader

        crypto = _get_thread_crypto_engine(boot9_path, T_cb, log_cb)
        if crypto is None:
            return False

        shutil.rmtree(_long_path(part_dir), ignore_errors=True)
        _mkdir(str(part_dir))
        writer = _Writer(is_stopped_cb)

        with CIAReader(str(cia_path), crypto=crypto, load_contents=False) as reader:
            title_id = reader.tmd.title_id.upper()
            version = int(reader.tmd.title_version)
            is_twl = title_id[3:5] == "48"
            records = sorted(reader.content_info, key=lambda item: item.cindex)
            main_info = {}
            used = set()
            for record in records:
                writer.check_stop()
                info = {
                    "title_id": title_id,
                    "title_version": version,
                    "content_index": record.cindex,
                    "content_id": record.id,
                }
                with reader.open_raw_section(record.cindex) as stream:
                    head = stream.read(0x200)
                    magic = head[0x100:0x104]
                    stream.seek(0)
                    target = str(part_dir)
                    if record is not records[0]:
                        kind = head[0x18D] & 0x1C if magic == b"NCCH" else None
                        folder = NCCH_CONTENT_FOLDERS.get(kind, f"content_{record.cindex:04x}")
                        target = os.path.join(target, _safe_name(folder, used))
                        _mkdir(target)
                    else:
                        main_info = info
                    if is_twl and record.cindex == 0 and is_srl_header(head):
                        _extract_srl(stream, record.size, writer, target, info)
                    elif is_twl and record.cindex == 0:
                        _extract_twl_data(stream, record.size, writer, target, info)
                    elif magic == b"NCCH":
                        _extract_ncch(stream, writer, target, T_cb, record.cindex, info)
                    else:
                        writer.stream(stream, os.path.join(target, "content.bin"), record.size)

        out_dir = out_root / title_folder_name(title_id, version, main_info)
        if os.path.exists(_long_path(out_dir)):
            shutil.rmtree(_long_path(out_dir))
        os.replace(_long_path(part_dir), _long_path(out_dir))
        if log_cb and advanced_logs:
            log_cb(T_cb("log_ctr_extracted").format(out_dir.name, writer.files))
        return True

    except ExtractionStopped:
        return False

    except Exception as e:
        if log_cb:
            message = T_cb("err_ctr_extract").format(label, str(e) or type(e).__name__)
            if advanced_logs:
                message += "\n" + traceback.format_exc()
            log_cb(message)
        return False

    finally:
        if os.path.exists(_long_path(part_dir)):
            shutil.rmtree(_long_path(part_dir), ignore_errors=True)
