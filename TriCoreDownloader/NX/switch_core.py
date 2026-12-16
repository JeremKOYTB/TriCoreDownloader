import ctypes
import hashlib
import math
import os
import random
import re
import secrets
import shutil
import ssl
import stat
import subprocess
import sys
import tempfile
import time
from struct import pack, unpack

from cryptography import x509
from cryptography.hazmat.backends import default_backend
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.serialization import pkcs12

SUBPROCESS_FLAGS = {"creationflags": 0x08000000} if sys.platform == "win32" or os.name == "nt" else {}
RE_SDK_BYTES = re.compile(rb"NintendoSDK Firmware for NX [0-9.\-]+")
RE_FORBIDDEN_FS = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')
RE_MULTI_SPACE = re.compile(r"\s+")
_WINDOWS_RESERVED_NAMES = frozenset(
    {"CON", "PRN", "AUX", "NUL"}
    | {f"COM{i}" for i in range(1, 10)}
    | {f"LPT{i}" for i in range(1, 10)}
)


def sanitize_nx_folder_name(name, fallback="unknown"):
    cleaned = RE_FORBIDDEN_FS.sub(" ", str(name or ""))
    cleaned = RE_MULTI_SPACE.sub(" ", cleaned).strip(" .")
    if not cleaned or cleaned in (".", ".."):
        cleaned = RE_FORBIDDEN_FS.sub("", str(fallback or "unknown")).strip(" .") or "unknown"
    stem = cleaned.split(".", 1)[0].upper()
    if stem in _WINDOWS_RESERVED_NAMES:
        cleaned = f"_{cleaned}"
    if len(cleaned) > 120:
        cleaned = cleaned[:120].rstrip(" .") or "unknown"
    return cleaned


def _write_bytes_fast(dst_path, data):
    mv = data if isinstance(data, memoryview) else memoryview(data)
    total = len(mv)
    try:
        with open(dst_path, "wb", buffering=0) as f:
            written = 0
            while written < total:
                n = f.write(mv[written:])
                if not n:
                    break
                written += n
    except PermissionError:
        if os.path.exists(dst_path):
            try:
                os.chmod(dst_path, stat.S_IWRITE | stat.S_IREAD)
                os.remove(dst_path)
            except Exception:
                pass
        with open(dst_path, "wb", buffering=0) as f:
            written = 0
            while written < total:
                n = f.write(mv[written:])
                if not n:
                    break
                written += n


HACTOOL_TIMEOUT = 600
_NCA_FIXED_KEY_PREFIX = b"\xbf\xbe\x40\x6c"
_NCA_FIXED_KEY_SHA256 = "f92e8498172caf9c20e3f1f7d3e72c6250a9407ae784e003580785a5680b8033"


def resolve_hactool(configured):
    name = "hactool.exe" if sys.platform == "win32" else "hactool"
    candidate = str(configured or "").strip().strip('"')
    if not candidate:
        try:
            from ..config import HACTOOL_SHA256, detect_hactool_target
            remote_bin, _ = detect_hactool_target()
        except Exception:
            HACTOOL_SHA256, remote_bin = {}, None
        search_roots = []
        if getattr(sys, "frozen", False):
            mei = getattr(sys, "_MEIPASS", None)
            if mei:
                search_roots.append(mei)
            search_roots.append(os.path.dirname(os.path.abspath(sys.executable)))
        search_roots.append(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
        if remote_bin:
            expected_hash = HACTOOL_SHA256.get(remote_bin)
            for root in search_roots:
                bundled = os.path.join(root, "hactool", remote_bin)
                if os.path.isfile(bundled):
                    if expected_hash:
                        try:
                            with open(bundled, "rb") as fh:
                                digest = hashlib.file_digest(fh, "sha256").hexdigest()
                            if digest != expected_hash:
                                continue
                        except OSError:
                            continue
                    candidate = bundled
                    break
        if not candidate:
            folders = [d for d in os.environ.get("PATH", "").split(os.pathsep) if os.path.isabs(d)]
            candidate = next((os.path.join(d, name) for d in folders if os.path.isfile(os.path.join(d, name))), "")
    if not candidate or not os.path.isfile(candidate):
        return ""
    path = os.path.abspath(candidate)
    if sys.platform != "win32" and not os.access(path, os.X_OK):
        try:
            os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR | 0o755)
        except OSError:
            pass
    return path


class SwitchCore:
    def __init__(
        self, config, device_id, env, user_agent, log_adv_callback, tr_callback
    ):
        self.config = config
        self.device_id = device_id
        self.env = env
        self.user_agent = user_agent
        self.log_adv = log_adv_callback
        self.T = tr_callback
        self.system_update_ver_raw = 0
        self.nca_sizes = {}
        self._backend = default_backend()
        self._hactool_bin = resolve_hactool(self.config.get("hactool", ""))
        self._keys = {}
        self._nca_fixed_pub_key = None
        self._missing_master_key = None
        self._load_nca_keys()

    def _load_nca_keys(self):
        keys_path = self.config.get("prod_keys", "")
        if not keys_path or not os.path.isfile(keys_path):
            return
        try:
            mk_count = 0
            kak_count = 0
            with open(keys_path, "r", encoding="utf-8", errors="ignore") as f:
                for line in f:
                    line = line.strip()
                    if not line or line.startswith("#") or "=" not in line:
                        continue
                    k, v = line.split("=", 1)
                    k_str = k.strip().lower()
                    v_str = v.strip()
                    if (
                        k_str == "header_key"
                        or k_str.startswith("key_area_key_")
                        or k_str.startswith("master_key_")
                        or k_str in ("aes_kek_generation_source", "aes_key_generation_source", "nca_hdr_fixed_key_mod", "nca_header_fixed_key_modulus")
                    ):
                        try:
                            raw_val = bytes.fromhex(v_str)
                            self._keys[k_str] = raw_val
                            if k_str in ("nca_hdr_fixed_key_mod", "nca_header_fixed_key_modulus") and len(raw_val) == 0x100:
                                self._nca_fixed_pub_key = rsa.RSAPublicNumbers(
                                    65537, int.from_bytes(raw_val, "big")
                                ).public_key()
                            if k_str.startswith("master_key_"):
                                mk_count += 1
                            elif k_str.startswith("key_area_key_") and not k_str.endswith("_source"):
                                kak_count += 1
                        except ValueError:
                            pass

            if self._nca_fixed_pub_key is None:
                self._load_nca_fixed_pub_key_from_hactool()

            has_hdr = self.T("lbl_status_ok") if ("header_key" in self._keys and len(self._keys["header_key"]) == 32) else self.T("lbl_status_missing")
            self.log_adv(
                self.T("log_adv_nca_keys_detail").format(has_hdr, mk_count, kak_count)
            )
        except Exception:
            pass

    def _load_nca_fixed_pub_key_from_hactool(self):
        if not self._hactool_bin or not os.path.isfile(self._hactool_bin):
            return
        try:
            with open(self._hactool_bin, "rb") as fh:
                data = fh.read()
            pos = 0
            while True:
                idx = data.find(_NCA_FIXED_KEY_PREFIX, pos)
                if idx < 0 or idx + 0x100 > len(data):
                    break
                candidate = data[idx : idx + 0x100]
                if hashlib.sha256(candidate).hexdigest() == _NCA_FIXED_KEY_SHA256:
                    self._nca_fixed_pub_key = rsa.RSAPublicNumbers(
                        65537, int.from_bytes(candidate, "big")
                    ).public_key()
                    return
                pos = idx + 1
        except Exception:
            pass

    def _ecb_decrypt(self, key, data):
        decryptor = Cipher(algorithms.AES(key), modes.ECB(), backend=self._backend).decryptor()
        return decryptor.update(data) + decryptor.finalize()

    def _get_key_area_key(self, kaek_index, mk_index):
        type_names = {0: "application", 1: "ocean", 2: "system"}
        t_name = type_names.get(kaek_index)
        if not t_name:
            return None

        for fmt in (f"key_area_key_{t_name}_{mk_index:02x}", f"key_area_key_{t_name}_{mk_index:x}"):
            if fmt in self._keys and len(self._keys[fmt]) == 16:
                return self._keys[fmt]

        mk = self._keys.get(f"master_key_{mk_index:02x}") or self._keys.get(f"master_key_{mk_index:x}")
        kek_src = self._keys.get("aes_kek_generation_source")
        key_src = self._keys.get("aes_key_generation_source")
        kak_src = self._keys.get(f"key_area_key_{t_name}_source")

        if mk and kek_src and key_src and kak_src and len(mk) == 16:
            try:
                kek = self._ecb_decrypt(mk, kek_src)
                kak_kek = self._ecb_decrypt(kek, kak_src)
                kak = self._ecb_decrypt(kak_kek, key_src)
                self._keys[f"key_area_key_{t_name}_{mk_index:02x}"] = kak
                self.log_adv(self.T("log_adv_kak_derived").format(t_name, mk_index))
                return kak
            except Exception:
                return None
        return None

    def _decrypt_nca_header(self, nca_path, nca_bytes=None):
        header_key = self._keys.get("header_key")
        if not header_key or len(header_key) != 32:
            return None, None, 0
        if nca_bytes is not None:
            file_total_size = len(nca_bytes)
            if file_total_size < 0xC00:
                return None, None, 0
            raw_hdr = nca_bytes[:0xC00]
        else:
            try:
                file_total_size = os.path.getsize(nca_path)
                if file_total_size < 0xC00:
                    return None, None, 0
                with open(nca_path, "rb") as f:
                    raw_hdr = f.read(0xC00)
                if len(raw_hdr) < 0xC00:
                    return None, None, 0
            except OSError:
                return None, None, 0
        try:
            hdr = bytearray(0xC00)
            for s in range(2):
                off = s * 0x200
                tweak = s.to_bytes(16, "big")
                dec = Cipher(algorithms.AES(header_key), modes.XTS(tweak), backend=self._backend).decryptor()
                hdr[off : off + 0x200] = dec.update(raw_hdr[off : off + 0x200]) + dec.finalize()
            magic = bytes(hdr[0x200:0x204])
            if magic not in (b"NCA3", b"NCA2"):
                return None, None, 0
            for s in range(2, 6):
                off = s * 0x200
                tweak = (0 if magic == b"NCA2" else s).to_bytes(16, "big")
                dec = Cipher(algorithms.AES(header_key), modes.XTS(tweak), backend=self._backend).decryptor()
                hdr[off : off + 0x200] = dec.update(raw_hdr[off : off + 0x200]) + dec.finalize()
            return hdr, magic, file_total_size
        except Exception:
            return None, None, 0

    def inspect_nca_header(self, nca_path, nca_bytes=None):
        hdr, magic, file_total_size = self._decrypt_nca_header(nca_path, nca_bytes=nca_bytes)
        if hdr is None:
            return None
        content_type = hdr[0x205]
        crypto_type = hdr[0x206]
        kaek_index = hdr[0x207]
        crypto_type2 = hdr[0x220]
        mk_index = max(0, max(crypto_type, crypto_type2) - 1)
        has_key = bool(self._get_key_area_key(kaek_index, mk_index))
        program_id = f"{unpack('<Q', hdr[0x210:0x218])[0]:016x}"
        sections = []
        for idx in range(4):
            ent_off = 0x240 + idx * 0x10
            m_start = unpack("<I", hdr[ent_off : ent_off + 4])[0] * 0x200
            m_end = unpack("<I", hdr[ent_off + 4 : ent_off + 8])[0] * 0x200
            if m_start < 0xC00 or m_start >= m_end or m_end > file_total_size:
                continue
            fs_off = 0x400 + idx * 0x200
            hash_off = 0x280 + idx * 0x20
            fs_hdr = bytes(hdr[fs_off : fs_off + 0x200])
            if hashlib.sha256(fs_hdr).digest() != bytes(hdr[hash_off : hash_off + 0x20]):
                continue
            sections.append((idx, fs_hdr[0x02], m_start, m_end))
        return {
            "magic": magic.decode("ascii"),
            "content_type": content_type,
            "program_id": program_id,
            "mk_index": mk_index,
            "kaek_index": kaek_index,
            "has_key": has_key,
            "sections": sections,
        }

    def check_extraction_keys(self, nca_paths):
        if "header_key" not in self._keys or len(self._keys["header_key"]) != 32:
            return False, None, True
        missing_mks = set()
        for nca_path in nca_paths:
            if not nca_path or not os.path.isfile(nca_path):
                continue
            info = self.inspect_nca_header(nca_path)
            if info is None:
                continue
            if not info.get("has_key", False):
                missing_mks.add(info["mk_index"])
        if missing_mks:
            highest = max(missing_mks)
            self._missing_master_key = highest
            return False, highest, False
        return True, None, False

    @staticmethod
    def is_key_error_text(text):
        low = str(text or "").lower()
        if not low:
            return False
        markers = (
            "keys_outdated",
            "failed to decrypt",
            "unable to decrypt",
            "missing key",
            "invalid nca",
            "invalid header",
            "key_area_key",
            "master_key",
            "header_key",
            "unknown key",
            "key generation",
            "corrupt",
        )
        return any(m in low for m in markers)

    @staticmethod
    def verify_extracted_tree(extract_dir):
        if not extract_dir or not os.path.isdir(extract_dir):
            return 0, 0, 0
        valid_dirs = 0
        total_files = 0
        total_bytes = 0
        try:
            top_entries = list(os.scandir(extract_dir))
        except OSError:
            return 0, 0, 0
        for top in top_entries:
            if not top.is_dir(follow_symlinks=False):
                continue
            dir_files = 0
            dir_bytes = 0
            stack = [top.path]
            while stack:
                cur = stack.pop()
                try:
                    with os.scandir(cur) as it:
                        for entry in it:
                            if entry.is_dir(follow_symlinks=False):
                                stack.append(entry.path)
                            elif entry.is_file(follow_symlinks=False):
                                try:
                                    st = entry.stat(follow_symlinks=False)
                                    dir_files += 1
                                    dir_bytes += st.st_size
                                except OSError:
                                    pass
                except OSError:
                    pass
            if dir_files == 0:
                shutil.rmtree(top.path, ignore_errors=True)
            else:
                valid_dirs += 1
                total_files += dir_files
                total_bytes += dir_bytes
        return valid_dirs, total_files, total_bytes

    def verify_nca_rsa_signature(self, nca_path, nca_bytes=None):
        if self._nca_fixed_pub_key is not None:
            hdr, _magic, _sz = self._decrypt_nca_header(nca_path, nca_bytes=nca_bytes)
            if hdr is None:
                self.log_adv(self.T("log_rsa_header").format(os.path.basename(str(nca_path or ''))))
                return False
            try:
                self._nca_fixed_pub_key.verify(
                    bytes(hdr[0x000:0x100]),
                    bytes(hdr[0x200:0x400]),
                    padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=padding.PSS.AUTO),
                    hashes.SHA256(),
                )
                return True
            except Exception as exc:
                self.log_adv(f"[RSA] {os.path.basename(str(nca_path or ''))}: {type(exc).__name__}")
                return False

        if not nca_path or not os.path.isfile(nca_path):
            return False
        keys_path = self.config.get("prod_keys", "")
        if not self._hactool_bin or not os.path.isfile(self._hactool_bin) or not keys_path or not os.path.isfile(keys_path):
            return True
        if getattr(self, "_hactool_verify_unavailable", False):
            hdr, _magic, _sz = self._decrypt_nca_header(nca_path, nca_bytes=nca_bytes)
            return hdr is not None
        cmd = [
            self._hactool_bin,
            "-k",
            os.path.abspath(keys_path),
            "-t",
            "nca",
            "-i",
            "-y",
            os.path.abspath(nca_path),
        ]
        kw = {
            "stdin": subprocess.DEVNULL,
            "stdout": subprocess.PIPE,
            "stderr": subprocess.STDOUT,
            "text": True,
            "errors": "replace",
            "timeout": 60,
        }
        if sys.platform == "win32":
            kw["creationflags"] = 0x08000000
        try:
            proc = subprocess.run(cmd, **kw)
            out = proc.stdout or ""
            if "Fixed-Key Signature (FAIL):" in out:
                self.log_adv(self.T("log_rsa_hactool").format(os.path.basename(str(nca_path or '')), proc.returncode))
                return False
            if "Fixed-Key Signature (GOOD):" in out:
                return True
            self._hactool_verify_unavailable = True
            hdr, _magic, _sz = self._decrypt_nca_header(nca_path, nca_bytes=nca_bytes)
            return hdr is not None
        except Exception:
            self._hactool_verify_unavailable = True
            hdr, _magic, _sz = self._decrypt_nca_header(nca_path, nca_bytes=nca_bytes)
            return hdr is not None

    def _decrypt_nca_section0_in_ram(self, nca_path, nca_bytes=None):
        max_ram_section = 16 * 1024 * 1024
        hdr, _magic, file_total_size = self._decrypt_nca_header(nca_path, nca_bytes=nca_bytes)
        if hdr is None:
            return None, None

        def _read_slice(start_off, end_off):
            if end_off <= start_off or end_off > file_total_size:
                return None
            if (end_off - start_off) > max_ram_section:
                return None
            if nca_bytes is not None:
                return nca_bytes[start_off:end_off]
            with open(nca_path, "rb") as f_src:
                f_src.seek(start_off)
                data = f_src.read(end_off - start_off)
            return data if len(data) == (end_off - start_off) else None

        try:
            if any(hdr[0x230:0x240]):
                return None, None

            if hashlib.sha256(hdr[0x400:0x600]).digest() != bytes(hdr[0x280:0x2A0]):
                return None, None

            crypto_type = hdr[0x206]
            kaek_index = hdr[0x207]
            crypto_type2 = hdr[0x220]
            keygen = max(crypto_type, crypto_type2)
            mk_index = max(0, keygen - 1)

            kak = self._get_key_area_key(kaek_index, mk_index)
            if not kak:
                self._missing_master_key = mk_index
                return None, None

            dec_ka = self._ecb_decrypt(kak, bytes(hdr[0x300:0x340]))
            ctr_key = dec_ka[0x20:0x30]

            media_start = unpack("<I", hdr[0x240:0x244])[0] * 0x200
            media_end = unpack("<I", hdr[0x244:0x248])[0] * 0x200
            if media_start < 0xC00 or media_start >= media_end:
                return None, None

            fs_version = unpack("<H", hdr[0x400:0x402])[0]
            if fs_version != 2:
                return None, None

            fs_type = hdr[0x402]
            hash_type = hdr[0x403]
            crypt_type = hdr[0x404]
            section_ctr_be = bytes(hdr[0x540:0x548])[::-1]

            if fs_type == 1 and hash_type == 2:
                master_hash = bytes(hdr[0x408:0x428])
                block_size, layer_count = unpack("<II", hdr[0x428:0x430])
                ht_offset, ht_size, pfs0_offset, pfs0_size = unpack("<QQQQ", hdr[0x430:0x450])
                if layer_count != 2 or pfs0_size == 0 or ht_size < 0x20 or (ht_size % 0x20) != 0:
                    return None, None
                abs_ht_start = media_start + ht_offset
                abs_ht_end = abs_ht_start + ht_size
                abs_start = media_start + pfs0_offset
                abs_end = abs_start + pfs0_size
                if abs_start >= abs_end or abs_end > file_total_size or abs_ht_end > file_total_size:
                    return None, None

                if crypt_type == 1:
                    ht_bytes = _read_slice(abs_ht_start, abs_ht_end)
                    pfs0_raw = _read_slice(abs_start, abs_end)
                    if ht_bytes is None or pfs0_raw is None:
                        return None, None
                elif crypt_type == 3:
                    full_start = min(abs_ht_start, abs_start) & ~0xF
                    full_end = max(abs_ht_end, abs_end)
                    enc_sec = _read_slice(full_start, full_end)
                    if enc_sec is None:
                        return None, None
                    iv = section_ctr_be + (full_start >> 4).to_bytes(8, "big")
                    dec_ctr = Cipher(algorithms.AES(ctr_key), modes.CTR(iv), backend=self._backend).decryptor()
                    dec_sec = dec_ctr.update(enc_sec) + dec_ctr.finalize()
                    ht_rel = abs_ht_start - full_start
                    pfs0_rel = abs_start - full_start
                    ht_bytes = dec_sec[ht_rel : ht_rel + ht_size]
                    pfs0_raw = dec_sec[pfs0_rel : pfs0_rel + pfs0_size]
                else:
                    return None, None

                if hashlib.sha256(ht_bytes).digest() != master_hash:
                    return None, None
                blk_sz = block_size if block_size > 0 else len(pfs0_raw)
                expected_blocks = (len(pfs0_raw) + blk_sz - 1) // blk_sz
                if expected_blocks * 0x20 > len(ht_bytes):
                    return None, None
                for b_idx in range(expected_blocks):
                    chunk = pfs0_raw[b_idx * blk_sz : (b_idx + 1) * blk_sz]
                    if hashlib.sha256(chunk).digest() != ht_bytes[b_idx * 0x20 : (b_idx + 1) * 0x20]:
                        return None, None
                return fs_type, pfs0_raw

            abs_start = media_start
            abs_end = min(media_end, file_total_size)
            if abs_start >= abs_end:
                return None, None

            if crypt_type == 1:
                raw_sec = _read_slice(abs_start, abs_end)
                return (fs_type, raw_sec) if raw_sec is not None else (None, None)
            if crypt_type != 3:
                return None, None

            aligned_start = abs_start & ~0xF
            pad_head = abs_start - aligned_start
            enc_chunk = _read_slice(aligned_start, abs_end)
            if enc_chunk is None:
                return None, None
            iv = section_ctr_be + (aligned_start >> 4).to_bytes(8, "big")

            dec_ctr = Cipher(algorithms.AES(ctr_key), modes.CTR(iv), backend=self._backend).decryptor()
            decrypted_chunk = dec_ctr.update(enc_chunk) + dec_ctr.finalize()
            return fs_type, decrypted_chunk[pad_head : pad_head + (abs_end - abs_start)]
        except Exception:
            return None, None

    def extract_romfs_identity_in_ram(self, nca_path):
        fs_type, dec_data = self._decrypt_nca_section0_in_ram(nca_path)
        if fs_type != 0 or not dec_data:
            return None, None

        for m in RE_SDK_BYTES.finditer(dec_data):
            sdk_pos = m.start()
            if sdk_pos >= 0x80 and dec_data[sdk_pos - 0x78 : sdk_pos - 0x75] == b"NX\x00":
                sdk_title = dec_data[sdk_pos : sdk_pos + 0x80].split(b"\x00")[0].decode("utf-8", errors="ignore").strip()
                ver_slice = dec_data[sdk_pos - 0x18 : sdk_pos]
                comm_ver = ver_slice.split(b"\x00")[0].decode("utf-8", errors="ignore").strip()
                return comm_ver, sdk_title

        m = RE_SDK_BYTES.search(dec_data)
        if not m:
            return None, None

        sdk_title = m.group(0).decode("utf-8", errors="ignore").strip()
        sdk_pos = m.start()
        comm_ver = ""
        if sdk_pos >= 0x18:
            ver_slice = dec_data[sdk_pos - 0x18 : sdk_pos]
            comm_ver = ver_slice.split(b"\x00")[0].decode("utf-8", errors="ignore").strip()
        return comm_ver, sdk_title

    @staticmethod
    def recover_rsa_private_key(n, e, d, tr_cb=None):
        T = tr_cb or (lambda k, d_val=None: d_val or k)
        k = d * e - 1
        if k <= 0 or k % 2 != 0:
            raise ValueError(T("err_nx_rsa_d_invalid"))

        t = (k & -k).bit_length() - 1
        r = k >> t

        cracked = False
        y = 0
        for _ in range(100):
            g = random.randrange(2, n - 1)
            y = pow(g, r, n)
            if y == 1 or y == n - 1:
                continue

            for _ in range(1, t):
                x = pow(y, 2, n)
                if x == 1:
                    cracked = True
                    break
                if x == n - 1:
                    break
                y = x

            if cracked:
                break

        if not cracked:
            raise RuntimeError(T("err_nx_rsa_factor_fail"))

        p = math.gcd(y - 1, n)
        q = n // p

        if p < q:
            p, q = q, p

        dp = d % (p - 1)
        dq = d % (q - 1)
        iqmp = pow(q, -1, p)

        public_numbers = rsa.RSAPublicNumbers(e, n)
        private_numbers = rsa.RSAPrivateNumbers(
            p=p,
            q=q,
            d=d,
            dmp1=dp,
            dmq1=dq,
            iqmp=iqmp,
            public_numbers=public_numbers,
        )
        return private_numbers.private_key(default_backend())

    @classmethod
    def extract_client_cert_and_key(cls, cal0_data, ssl_rsa_kek, log_cb=None, tr_cb=None):
        T = tr_cb or (lambda k, d_val=None: d_val or k)
        if len(cal0_data) < 0x3BF0:
            raise ValueError(T("err_nx_cal0_truncated"))
        body_size = unpack("<I", cal0_data[0x08:0x0C])[0]
        if 0 < body_size <= len(cal0_data) - 0x40:
            expected_body_hash = cal0_data[0x20:0x40]
            if expected_body_hash != b"\x00" * 32:
                try:
                    if hashlib.sha256(cal0_data[0x40 : 0x40 + body_size]).digest() != expected_body_hash:
                        if log_cb:
                            log_cb("cal0_hash_warn", ())
                except Exception:
                    pass

        cert_size = unpack("<I", cal0_data[0x0AD0:0x0AD4])[0]
        if cert_size == 0 or cert_size > 0x0800:
            raise ValueError(T("err_nx_cal0_cert_size"))

        if len(cal0_data) >= 0x1300:
            cert_block_hash = cal0_data[0x12E0:0x1300]
            if any(cert_block_hash):
                try:
                    if hashlib.sha256(cal0_data[0x0AE0 : 0x0AE0 + cert_size]).digest() != cert_block_hash:
                        if log_cb:
                            log_cb("cert_hash_warn", ())
                except Exception:
                    pass

        cert_data = cal0_data[0x0AE0 : 0x0AE0 + cert_size]
        cert = x509.load_der_x509_certificate(cert_data, default_backend())

        pub_numbers = cert.public_key().public_numbers()
        n = pub_numbers.n
        e = pub_numbers.e

        if log_cb:
            log_cb("cert_der", (cert_size, n.bit_length()))

        ssl_ext_key = cal0_data[0x3AE0 : 0x3AE0 + 0x110]
        iv = ssl_ext_key[:0x10]
        encrypted_d = ssl_ext_key[0x10:]

        if log_cb:
            log_cb("rsa_recover", ())

        keks = ssl_rsa_kek if isinstance(ssl_rsa_kek, list) else [ssl_rsa_kek]
        last_error = None
        backend = default_backend()

        for kek in keks:
            try:
                cipher = Cipher(
                    algorithms.AES(kek), modes.CTR(iv), backend=backend
                )
                decryptor = cipher.decryptor()
                decrypted_d_bytes = decryptor.update(encrypted_d) + decryptor.finalize()

                d = int.from_bytes(decrypted_d_bytes, "big")
                private_key = cls.recover_rsa_private_key(n, e, d, tr_cb=T)

                clean_key = private_key.private_bytes(
                    encoding=serialization.Encoding.PEM,
                    format=serialization.PrivateFormat.TraditionalOpenSSL,
                    encryption_algorithm=serialization.NoEncryption(),
                )
                clean_cert = cert.public_bytes(serialization.Encoding.PEM)

                return clean_cert, clean_key
            except Exception as ex:
                last_error = ex
                continue

        raise ValueError(T("err_nx_rsa_decrypt_fail").format(last_error))

    @staticmethod
    def extract_pfs0_to_dir(pfs0_bytes, dest_dir):
        total_len = len(pfs0_bytes)
        if total_len < 0x10 or pfs0_bytes[:4] != b"PFS0":
            return 0
        num_files, string_table_size = unpack("<II", pfs0_bytes[4:12])
        str_table_start = 0x10 + num_files * 0x18
        header_size = str_table_start + string_table_size
        if total_len < header_size or num_files == 0:
            return 0
        str_table = pfs0_bytes[str_table_start:header_size]
        os.makedirs(dest_dir, exist_ok=True)
        base_abs = os.path.abspath(dest_dir)
        extracted = 0
        for i in range(num_files):
            entry_off = 0x10 + i * 0x18
            offset, size, str_off = unpack("<QQI", pfs0_bytes[entry_off : entry_off + 20])
            if str_off >= string_table_size:
                continue
            null_pos = str_table.find(b"\x00", str_off)
            raw_name = (
                str_table[str_off:null_pos].decode("utf-8", errors="ignore")
                if null_pos != -1
                else str_table[str_off:].decode("utf-8", errors="ignore")
            )
            safe_name = os.path.basename(raw_name.replace("\\", "/")).strip()
            if not safe_name or safe_name in (".", ".."):
                continue
            data_start = header_size + offset
            if data_start + size > total_len:
                continue
            target_path = os.path.abspath(os.path.join(base_abs, safe_name))
            try:
                if os.path.commonpath([base_abs, target_path]) != base_abs:
                    continue
            except ValueError:
                continue
            _write_bytes_fast(target_path, memoryview(pfs0_bytes)[data_start : data_start + size])
            extracted += 1
        return extracted

    @staticmethod
    def read_npdm_name(exefs_dir):
        if not exefs_dir or not os.path.isdir(exefs_dir):
            return ""
        npdm_path = os.path.join(exefs_dir, "main.npdm")
        if not os.path.isfile(npdm_path):
            return ""
        try:
            with open(npdm_path, "rb") as f:
                data = f.read(0x40)
            if len(data) < 0x30 or data[:4] != b"META":
                return ""
            name = data[0x20:0x30].split(b"\x00", 1)[0].decode("utf-8", errors="ignore").strip()
            if not name or name.lower() == "application":
                return ""
            return name
        except OSError:
            return ""

    @staticmethod
    def read_nacp_title(romfs_dir):
        if not romfs_dir or not os.path.isdir(romfs_dir):
            return ""
        candidates = [os.path.join(romfs_dir, "control.nacp")]
        if not os.path.isfile(candidates[0]):
            try:
                with os.scandir(romfs_dir) as it:
                    for entry in it:
                        if entry.is_file() and entry.name.lower().endswith(".nacp"):
                            candidates.append(entry.path)
            except OSError:
                pass
        for nacp_path in candidates:
            if not os.path.isfile(nacp_path):
                continue
            try:
                with open(nacp_path, "rb") as f:
                    data = f.read(0x3000)
                if len(data) < 0x3000:
                    continue
                for idx in range(16):
                    off = idx * 0x300
                    title = data[off : off + 0x200].split(b"\x00", 1)[0].decode("utf-8", errors="ignore").strip()
                    if title:
                        return title
            except OSError:
                continue
        return ""

    def _run_hactool_command(self, args, register_proc=None, unregister_proc=None, is_running_cb=None, timeout=HACTOOL_TIMEOUT):
        if not self._hactool_bin:
            raise RuntimeError(self.T("err_hactool").format("hactool"))
        err_file = tempfile.TemporaryFile()
        proc = None
        try:
            proc = subprocess.Popen(
                [self._hactool_bin, *args],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=err_file,
                **SUBPROCESS_FLAGS,
            )
            if register_proc:
                register_proc(proc)
            deadline = time.monotonic() + (timeout or HACTOOL_TIMEOUT)
            while proc.poll() is None:
                if is_running_cb and not is_running_cb():
                    proc.kill()
                    proc.wait()
                    raise RuntimeError("STOPPED")
                if time.monotonic() > deadline:
                    proc.kill()
                    proc.wait()
                    raise RuntimeError("HACTOOL_TIMEOUT")
                time.sleep(0.05)
            proc.wait()
            err_file.seek(0)
            stderr_bytes = err_file.read(65536)
            return proc.returncode, (stderr_bytes or b"").decode("utf-8", errors="ignore")
        finally:
            if proc is not None:
                if unregister_proc:
                    unregister_proc(proc)
                if proc.poll() is None:
                    try:
                        proc.kill()
                        proc.wait()
                    except OSError:
                        pass
            try:
                err_file.close()
            except OSError:
                pass

    @staticmethod
    def _pick_extract_subdir(dest_dir, base_name, nca_stem):
        candidate = os.path.join(dest_dir, base_name)
        if not os.path.exists(candidate):
            return candidate
        try:
            if not any(os.scandir(candidate)):
                return candidate
        except OSError:
            pass
        return os.path.join(dest_dir, f"{base_name}_{nca_stem[:8]}")

    @staticmethod
    def _count_files_and_prune_empty(dirs):
        total = 0
        for d in dirs:
            if not os.path.isdir(d):
                continue
            count = 0
            stack = [d]
            while stack:
                cur = stack.pop()
                try:
                    with os.scandir(cur) as it:
                        for entry in it:
                            if entry.is_dir(follow_symlinks=False):
                                stack.append(entry.path)
                            else:
                                count += 1
                except OSError:
                    pass
            if count == 0:
                shutil.rmtree(d, ignore_errors=True)
            else:
                total += count
        return total

    def extract_nca(self, nca_path, dest_dir, register_proc=None, unregister_proc=None, is_running_cb=None, timeout=HACTOOL_TIMEOUT):
        if is_running_cb and not is_running_cb():
            raise RuntimeError("STOPPED")
        nca_abs = os.path.abspath(nca_path)
        nca_name = os.path.basename(nca_abs)
        nca_stem = nca_name.split(".", 1)[0]
        info = self.inspect_nca_header(nca_abs)
        content_type = info["content_type"] if info is not None else None
        if info is not None and not info.get("has_key", True):
            return False, 0, "", content_type, f"KEYS_OUTDATED:{info['mk_index']:02x}"
        is_meta = content_type == 1 or nca_name.lower().endswith(".cnmt.nca")
        os.makedirs(dest_dir, exist_ok=True)

        if is_meta:
            meta_dir = self._pick_extract_subdir(dest_dir, "meta", nca_stem)
            fs_type, pfs0_bytes = self._decrypt_nca_section0_in_ram(nca_abs)
            if fs_type == 1 and pfs0_bytes:
                extracted = self.extract_pfs0_to_dir(pfs0_bytes, meta_dir)
                if extracted > 0:
                    return True, extracted, "", 1, ""
            flag_targets = [("--section0dir", meta_dir)]
        elif content_type == 0 and info is not None:
            flag_targets = []
            sec_map = {idx: fs_type for idx, fs_type, _, _ in info["sections"]}
            if sec_map.get(0) == 1:
                flag_targets.append(("--exefsdir", self._pick_extract_subdir(dest_dir, "exefs", nca_stem)))
            elif sec_map.get(0) == 0:
                flag_targets.append(("--romfsdir", self._pick_extract_subdir(dest_dir, "romfs", nca_stem)))
            if 1 in sec_map:
                if sec_map[1] == 0:
                    flag_targets.append(("--romfsdir", self._pick_extract_subdir(dest_dir, "romfs", nca_stem)))
                else:
                    flag_targets.append(("--section1dir", self._pick_extract_subdir(dest_dir, "section1", nca_stem)))
            if 2 in sec_map:
                flag_targets.append(("--section2dir", self._pick_extract_subdir(dest_dir, "logo", nca_stem)))
            if 3 in sec_map:
                flag_targets.append(("--section3dir", self._pick_extract_subdir(dest_dir, "section3", nca_stem)))
            if not flag_targets:
                flag_targets = [
                    ("--exefsdir", self._pick_extract_subdir(dest_dir, "exefs", nca_stem)),
                    ("--romfsdir", self._pick_extract_subdir(dest_dir, "romfs", nca_stem)),
                ]
        elif content_type in (2, 3, 4, 5):
            sub_map = {2: "control", 3: "manual", 4: "romfs", 5: "public_data"}
            flag_targets = [("--romfsdir", self._pick_extract_subdir(dest_dir, sub_map[content_type], nca_stem))]
        else:
            flag_targets = [
                ("--exefsdir", self._pick_extract_subdir(dest_dir, "exefs", nca_stem)),
                ("--romfsdir", self._pick_extract_subdir(dest_dir, "romfs", nca_stem)),
            ]

        keys_abs = os.path.abspath(self.config.get("prod_keys", ""))
        base_args = ["-k", keys_abs, nca_abs] + [f"{flag}={os.path.abspath(d)}" for flag, d in flag_targets]
        rc, stderr_text = self._run_hactool_command(
            ["--disablekeywarns", *base_args],
            register_proc=register_proc,
            unregister_proc=unregister_proc,
            is_running_cb=is_running_cb,
            timeout=timeout,
        )
        if rc != 0 and ("disablekeywarns" in stderr_text.lower() or "unrecognized option" in stderr_text.lower()):
            rc, stderr_text = self._run_hactool_command(
                base_args,
                register_proc=register_proc,
                unregister_proc=unregister_proc,
                is_running_cb=is_running_cb,
                timeout=timeout,
            )

        target_dirs = [d for _, d in flag_targets]
        extracted = self._count_files_and_prune_empty(target_dirs)
        detected_name = ""
        for flag, d in flag_targets:
            if not os.path.isdir(d):
                continue
            if flag == "--exefsdir" and not detected_name:
                detected_name = self.read_npdm_name(d)
            elif flag == "--romfsdir" and not detected_name:
                detected_name = self.read_nacp_title(d)

        if rc != 0:
            err_lines = [
                ln.strip()
                for ln in stderr_text.splitlines()
                if ln.strip() and "[WARN]: Failed to match key" not in ln
            ]
            err_joined = " | ".join(err_lines[:3]) or f"exit {rc}"
            if self.is_key_error_text(stderr_text) or self.is_key_error_text(err_joined):
                err_joined = f"KEYS_OUTDATED:{err_joined}"
            return False, 0, detected_name, content_type, err_joined
        if extracted == 0 and info is not None and info.get("sections"):
            if self.is_key_error_text(stderr_text):
                return False, 0, detected_name, content_type, "KEYS_OUTDATED:empty"
            return False, 0, detected_name, content_type, "EMPTY_EXTRACT"
        return True, extracted, detected_name, content_type, ""

    @staticmethod
    def _extract_cnmt_from_pfs0(pfs0_bytes):
        total_len = len(pfs0_bytes)
        if total_len < 0x10 or pfs0_bytes[:4] != b"PFS0":
            return None

        num_files, string_table_size = unpack("<II", pfs0_bytes[4:12])
        str_table_start = 0x10 + num_files * 0x18
        header_size = str_table_start + string_table_size

        if total_len < header_size:
            return None

        str_table = pfs0_bytes[str_table_start:header_size]

        for i in range(num_files):
            entry_off = 0x10 + i * 0x18
            offset, size, str_off = unpack("<QQI", pfs0_bytes[entry_off : entry_off + 20])
            if str_off < string_table_size:
                null_pos = str_table.find(b"\x00", str_off)
                filename = (
                    str_table[str_off:null_pos].decode("utf-8", errors="ignore")
                    if null_pos != -1
                    else str_table[str_off:].decode("utf-8", errors="ignore")
                )
                if filename.endswith(".cnmt"):
                    data_start = header_size + offset
                    if data_start + size <= total_len:
                        return pfs0_bytes[data_start : data_start + size]
        return None

    def _parse_cnmt_bytes(self, c):
        if len(c) < 0x20:
            return []

        tid_hdr, ver_hdr, c_type, _, ext_hdr_size, content_count, content_meta_count = unpack(
            "<QIBBHHH", c[:0x14]
        )
        self.log_adv(
            self.T("log_val_cnmt_hdr").format(f"{c_type:#04x}", f"{tid_hdr:016x}", ver_hdr)
        )

        entries = []
        if c_type == 0x3:
            self.log_adv(self.T("log_su_meta").format(content_meta_count))
            base = 0x20 + ext_hdr_size + (content_count * 0x38)
            for i in range(content_meta_count):
                entry_off = base + i * 0x10
                if entry_off + 12 > len(c):
                    break
                title_id, version = unpack("<QI", c[entry_off : entry_off + 12])
                entries.append((f"{title_id:016x}", version, None))
        else:
            self.log_adv(self.T("log_co_meta").format(content_count))
            base = 0x20 + ext_hdr_size
            for i in range(content_count):
                entry_off = base + i * 0x38
                if entry_off + 0x38 > len(c):
                    break
                entry_type = c[entry_off + 0x36]
                if entry_type == 6:
                    continue
                h_bytes = c[entry_off : entry_off + 32]
                nid_bytes = c[entry_off + 32 : entry_off + 48]
                nca_sz = int.from_bytes(c[entry_off + 48 : entry_off + 54], "little")
                nid_hex = nid_bytes.hex()
                h_hex = h_bytes.hex()
                if nca_sz > 0:
                    self.nca_sizes[nid_hex] = nca_sz
                entries.append((nid_hex, h_hex, entry_type))

        return entries

    def parse_cnmt(self, nca_path, raw_dir, nca_bytes=None):
        ncaf = os.path.basename(nca_path)
        self.log_adv(self.T("log_parse_cnmt").format(ncaf))

        fs_type, pfs0_bytes = self._decrypt_nca_section0_in_ram(nca_path, nca_bytes=nca_bytes)
        if fs_type == 1 and pfs0_bytes:
            cnmt_bytes = self._extract_cnmt_from_pfs0(pfs0_bytes)
            if cnmt_bytes:
                self.log_adv(self.T("log_adv_nca_ram_ok").format(len(pfs0_bytes), ncaf))
                if len(cnmt_bytes) >= 12:
                    tid, ver = unpack("<QI", cnmt_bytes[0:12])
                    if tid == 0x0100000000000816:
                        self.system_update_ver_raw = ver
                return self._parse_cnmt_bytes(cnmt_bytes)

        self.log_adv(self.T("log_adv_nca_hactool_fb").format(ncaf))
        temp_sec0 = os.path.join(raw_dir, f"_sec0_{ncaf}.tmp")

        cmd = [
            self._hactool_bin,
            "-k",
            os.path.abspath(self.config["prod_keys"]),
            os.path.abspath(nca_path),
            f"--section0={os.path.abspath(temp_sec0)}",
        ]
        self.log_adv(self.T("log_exec_cmd").format(" ".join(cmd)))

        try:
            if not self._hactool_bin:
                raise RuntimeError(self.T("err_hactool").format("hactool"))
            res = subprocess.run(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=HACTOOL_TIMEOUT,
                **SUBPROCESS_FLAGS,
            )

            if not os.path.exists(temp_sec0) or os.path.getsize(temp_sec0) == 0:
                err_msg_raw = (
                    res.stderr.decode(errors="ignore") if res.stderr else ""
                )
                filtered_err_lines = [
                    line
                    for line in err_msg_raw.split("\n")
                    if "[WARN]: Failed to match key" not in line
                ]
                if self._missing_master_key is not None:
                    raise RuntimeError(
                        self.T("err_nx_keys_outdated").format(f"{self._missing_master_key:02x}")
                    )
                raise RuntimeError(
                    self.T("err_hactool").format("\n".join(filtered_err_lines).strip())
                )

            with open(temp_sec0, "rb") as f:
                pfs0_bytes = f.read()

            cnmt_bytes = self._extract_cnmt_from_pfs0(pfs0_bytes)
            if not cnmt_bytes:
                raise RuntimeError(self.T("log_err_cnmt_missing").format(ncaf))

            if len(cnmt_bytes) >= 12:
                tid, ver = unpack("<QI", cnmt_bytes[0:12])
                if tid == 0x0100000000000816:
                    self.system_update_ver_raw = ver

            return self._parse_cnmt_bytes(cnmt_bytes)
        finally:
            if os.path.exists(temp_sec0):
                try:
                    os.remove(temp_sec0)
                except OSError:
                    pass


class NSPRepacker:
    def __init__(
        self, out_path, file_map, log_callback=None, progress_callback=None, tr_callback=None,
        expected_hashes=None,
    ):
        self.path = out_path
        self.file_map = file_map
        self.sorted_files = []
        self.expected_total_size = 0
        self.sha256_hash = ""
        self.log_callback = log_callback
        self.progress_callback = progress_callback
        self.T = tr_callback or (lambda k, d=None: d or k)
        self._file_size_cache = {}
        self.expected_hashes = expected_hashes or {}

    def _get_size(self, filepath):
        if filepath not in self._file_size_cache:
            self._file_size_cache[filepath] = os.path.getsize(filepath)
        return self._file_size_cache[filepath]

    def _sort_pfs0_order(self):
        order_list = []
        seen = set()
        order_keys = ["tik", "cert", "meta_nca", "meta_xml", 3, 1, 2, 4, 5, 6]
        for key in order_keys:
            if key in self.file_map:
                items = self.file_map[key]
                if isinstance(items, list) and items:
                    for item in sorted(items, key=lambda x: os.path.basename(x)):
                        norm = os.path.normcase(os.path.abspath(item))
                        if norm not in seen:
                            seen.add(norm)
                            order_list.append(item)
        for key in self.file_map:
            if key not in order_keys:
                items = self.file_map[key]
                if isinstance(items, list) and items:
                    for item in sorted(items, key=lambda x: os.path.basename(x)):
                        norm = os.path.normcase(os.path.abspath(item))
                        if norm not in seen:
                            seen.add(norm)
                            order_list.append(item)
        self.sorted_files = order_list

    def repack(self):
        self._sort_pfs0_order()
        hd = self._gen_header()
        self.expected_total_size = len(hd) + sum(
            self._get_size(file) for file in self.sorted_files
        )

        if self.log_callback:
            self.log_callback(
                self.T("log_adv_nsp_header").format(
                    len(hd), len(self.sorted_files), self.expected_total_size
                )
            )

        hasher = hashlib.sha256()
        io_buf_sz = 4 * 1024 * 1024
        buf = bytearray(io_buf_sz)
        mv = memoryview(buf)

        with open(self.path, "wb", buffering=io_buf_sz) as outf:
            outf.write(hd)
            hasher.update(hd)
            total_files = len(self.sorted_files)

            for i, file in enumerate(self.sorted_files, 1):
                expected = self.expected_hashes.get(file)
                file_hasher = hashlib.sha256() if expected else None
                with open(file, "rb", buffering=io_buf_sz) as inf:
                    while True:
                        n = inf.readinto(mv)
                        if not n:
                            break
                        chunk = mv[:n]
                        outf.write(chunk)
                        hasher.update(chunk)
                        if file_hasher:
                            file_hasher.update(chunk)
                if file_hasher and file_hasher.hexdigest() != expected.lower():
                    raise RuntimeError(self.T("err_hash_corrupt").format(os.path.basename(file)))
                if self.progress_callback:
                    self.progress_callback(i, total_files)

        self.sha256_hash = hasher.hexdigest()
        return self.path

    def verify_integrity(self):
        try:
            with open(self.path, "rb") as f:
                header_start = f.read(16)
                if len(header_start) < 16 or header_start[:4] != b"PFS0":
                    return False

                file_count, string_table_size, reserved_zero = unpack("<III", header_start[4:16])
                if file_count != len(self.sorted_files) or reserved_zero != 0:
                    return False

                header_size = 0x10 + (file_count * 0x18) + string_table_size

                entries_bytes = f.read(file_count * 0x18)
                if len(entries_bytes) != file_count * 0x18:
                    return False

                expected_offset = 0
                for i in range(file_count):
                    offset, size, str_off = unpack("<QQI", entries_bytes[i * 24 : i * 24 + 20])
                    if offset != expected_offset or str_off >= string_table_size:
                        return False
                    expected_offset += size
                    if (header_size + offset + size) > self.expected_total_size:
                        return False

                if (header_size + expected_offset) != self.expected_total_size:
                    return False

                f.seek(0, 2)
                actual_size = f.tell()
                if actual_size != self.expected_total_size:
                    return False

            if self.log_callback:
                self.log_callback(self.T("log_adv_nsp_verified"))
            return True
        except Exception:
            return False

    def _gen_header(self):
        files_nb = len(self.sorted_files)
        encoded_names = [os.path.basename(f).encode("utf-8") + b"\x00" for f in self.sorted_files]
        string_table = b"".join(encoded_names)

        raw_header_size = 0x10 + files_nb * 0x18 + len(string_table)
        remainder = (0x20 - (raw_header_size % 0x20)) % 0x20
        padded_string_table_size = len(string_table) + remainder

        file_sizes = [self._get_size(file) for file in self.sorted_files]
        file_offsets = []
        current_offset = 0
        for size in file_sizes:
            file_offsets.append(current_offset)
            current_offset += size

        string_table_offsets = []
        current_str_offset = 0
        for name in encoded_names:
            string_table_offsets.append(current_str_offset)
            current_str_offset += len(name)

        header = bytearray(0x10 + files_nb * 0x18)
        header[0:4] = b"PFS0"
        header[4:8] = pack("<I", files_nb)
        header[8:12] = pack("<I", padded_string_table_size)

        for n in range(files_nb):
            entry_start = 0x10 + n * 0x18
            header[entry_start : entry_start + 8] = pack("<Q", file_offsets[n])
            header[entry_start + 8 : entry_start + 16] = pack("<Q", file_sizes[n])
            header[entry_start + 16 : entry_start + 20] = pack("<I", string_table_offsets[n])

        header.extend(string_table)
        if remainder:
            header.extend(b"\x00" * remainder)

        return bytes(header)



_CSIDL_APPDATA = 26
_TOKEN_QUERY = 0x0008
_TOKEN_USER = 1
_DACL_SECURITY_INFORMATION = 0x00000004
_PROTECTED_DACL_SECURITY_INFORMATION = 0x80000000


def _current_user_sid(advapi32, kernel32):
    from ctypes import wintypes

    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    advapi32.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
    advapi32.GetTokenInformation.argtypes = [
        wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)
    ]
    advapi32.ConvertSidToStringSidW.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]

    token = wintypes.HANDLE()
    if not advapi32.OpenProcessToken(kernel32.GetCurrentProcess(), _TOKEN_QUERY, ctypes.byref(token)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        needed = wintypes.DWORD()
        advapi32.GetTokenInformation(token, _TOKEN_USER, None, 0, ctypes.byref(needed))
        info = ctypes.create_string_buffer(needed.value)
        if not advapi32.GetTokenInformation(token, _TOKEN_USER, info, needed, ctypes.byref(needed)):
            raise ctypes.WinError(ctypes.get_last_error())
        sid = ctypes.cast(info, ctypes.POINTER(ctypes.c_void_p))[0]
        text = ctypes.c_void_p()
        if not advapi32.ConvertSidToStringSidW(sid, ctypes.byref(text)):
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            return ctypes.wstring_at(text)
        finally:
            kernel32.LocalFree(text)
    finally:
        kernel32.CloseHandle(token)


def restrict_to_current_user(path):
    if sys.platform != "win32":
        os.chmod(path, 0o700 if os.path.isdir(path) else 0o600)
        return

    from ctypes import wintypes

    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p
    ]
    advapi32.SetFileSecurityW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_void_p]

    inherit = "OICI" if os.path.isdir(path) else ""
    rule = f"D:P(A;{inherit};FA;;;{_current_user_sid(advapi32, kernel32)})"
    descriptor = ctypes.c_void_p()
    if not advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW(rule, 1, ctypes.byref(descriptor), None):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        flags = _DACL_SECURITY_INFORMATION | _PROTECTED_DACL_SECURITY_INFORMATION
        if not advapi32.SetFileSecurityW(str(path), flags, descriptor):
            raise ctypes.WinError(ctypes.get_last_error())
    finally:
        kernel32.LocalFree(descriptor)


def write_private_file(path, data):
    shred_file(path)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
    descriptor = os.open(path, flags, 0o600)
    try:
        with os.fdopen(descriptor, "wb") as private_file:
            restrict_to_current_user(path)
            private_file.write(data)
    except BaseException:
        shred_file(path)
        raise


def shred_file(path, attempts=10):
    for _ in range(attempts):
        try:
            size = os.path.getsize(path)
            with open(path, "r+b", buffering=0) as handle:
                handle.write(os.urandom(size))
                os.fsync(handle.fileno())
            os.remove(path)
            return True
        except FileNotFoundError:
            return True
        except OSError:
            time.sleep(0.1)
    try:
        os.remove(path)
    except OSError:
        pass
    return not os.path.exists(path)


def pkcs12_bundle(cert_pem, key_pem):
    return pkcs12.serialize_key_and_certificates(
        None,
        serialization.load_pem_private_key(key_pem, None),
        x509.load_pem_x509_certificate(cert_pem),
        None,
        serialization.NoEncryption(),
    )


def key_store_files():
    if sys.platform != "win32":
        return set()
    buffer = ctypes.create_unicode_buffer(260)
    known = ctypes.windll.shell32.SHGetFolderPathW(None, _CSIDL_APPDATA, None, 0, buffer) == 0
    roaming = buffer.value if known else os.environ.get("APPDATA", "")
    if not roaming:
        return set()
    found = set()
    for store in ("RSA", "Keys"):
        for root, _, names in os.walk(os.path.join(roaming, "Microsoft", "Crypto", store)):
            found.update(os.path.join(root, name) for name in names)
    return found


def remove_key_store_copies(cert_pem, existing_before):
    modulus = x509.load_pem_x509_certificate(cert_pem).public_key().public_numbers().n
    marker = modulus.to_bytes((modulus.bit_length() + 7) // 8, "little")
    survivors = []
    for path in key_store_files() - existing_before:
        try:
            with open(path, "rb") as handle:
                data = handle.read(65536)
        except OSError:
            continue
        if marker in data and not shred_file(path):
            survivors.append(path)
    return survivors


def shred_folder(folder):
    survivors = []
    if not os.path.isdir(folder):
        return survivors
    for root, _, names in os.walk(folder):
        for name in names:
            path = os.path.join(root, name)
            if not shred_file(path):
                survivors.append(path)
    shutil.rmtree(folder, ignore_errors=True)
    return survivors



NINTENDO_CDN_CA = """-----BEGIN CERTIFICATE-----
MIIErDCCA5SgAwIBAgIBATANBgkqhkiG9w0BAQsFADCBmjELMAkGA1UEBhMCVVMx
EzARBgNVBAgTCldhc2hpbmd0b24xIjAgBgNVBAoTGU5pbnRlbmRvIG9mIEFtZXJp
Y2EsIEluYy4xCzAJBgNVBAsTAklTMSEwHwYDVQQDExhOaW50ZW5kbyBDbGFzcyAy
IENBIC0gRzMxIjAgBgkqhkiG9w0BCQEWE2NhQG5vYS5uaW50ZW5kby5jb20wHhcN
MTAwNDI5MTU1OTE4WhcNNDkxMjI4MTIwMDAwWjCBmjELMAkGA1UEBhMCVVMxEzAR
BgNVBAgTCldhc2hpbmd0b24xIjAgBgNVBAoTGU5pbnRlbmRvIG9mIEFtZXJpY2Es
IEluYy4xCzAJBgNVBAsTAklTMSEwHwYDVQQDExhOaW50ZW5kbyBDbGFzcyAyIENB
IC0gRzMxIjAgBgkqhkiG9w0BCQEWE2NhQG5vYS5uaW50ZW5kby5jb20wggEiMA0G
CSqGSIb3DQEBAQUAA4IBDwAwggEKAoIBAQDR0JlLuTabiKUVeaW1znP7dJ3m2vcu
SQk3QKAJf6inQREJIMG8LknTvdvX5Lmiwxd2P5hiSzmCzQyxMWN38zpQKzlW92es
FdwBnuUH9pXMDZBCcBEiwg2PxqNw4WdxlmRZ92R4g0Keenwh2GiETA2Ml2rasCCW
39TYNW7i8W0YQw7u1ZaMQ1GetWrvblt9UhmC7ZbI0pqJcBOZzR0tNbl79QT2WF8r
bRsSANlRi/H4LnjkMxrKrRYybLEfjDGBBfubhENKPRjUBEmp55gE2v0sVkLNLh2H
awCuSl+dpEG0D6BB/6/wZxxQdSbGVT6ahQRlHOVn0GZm4QC+Sc5yFYthAgMBAAGj
gfowgfcwHQYDVR0OBBYEFPfGCnxyfCzEvJMoQeTucPADoLu3MIHHBgNVHSMEgb8w
gbyAFPfGCnxyfCzEvJMoQeTucPADoLu3oYGgpIGdMIGaMQswCQYDVQQGEwJVUzET
MBEGA1UECBMKV2FzaGluZ3RvbjEiMCAGA1UEChMZTmludGVuZG8gb2YgQW1lcmlj
YSwgSW5jLjELMAkGA1UECxMCSVMxITAfBgNVBAMTGE5pbnRlbmRvIENsYXNzIDIg
Q0EgLSBHMzEiMCAGCSqGSIb3DQEJARYTY2FAbm9hLm5pbnRlbmRvLmNvbYIBATAM
BgNVHRMEBTADAQH/MA0GCSqGSIb3DQEBCwUAA4IBAQBE8V5A4HX/B3D2pbterUv8
P1hYXvF+qXXRLzEEmYSYDEC6eC/6biw1GmU1xamiuwzZC/1Llqv/9tUOsRiqbCcZ
y6PoplpfuoJpmoQltuP+hibDk6jSadEH1eK94P/6EnNpRHrgk5z4QVuXLmTi8iM6
7T5cVtqgXGhTOka6/AquzjrnJZA7q6OjH7soy+Ap4GW5iO3oNbfMcYWT25qVzhgV
cmm6niKF7yQY59H/XOaPOsL/fZlCRkp+UUxg/yj3bo+A34VSW8xlCu87HlVkKwlJ
4k5aF4MhHCbunoBTYwGhRC0hIlyvzIzG+Ky56UOimnZwztfJxA91uZzKPkWy5s43
-----END CERTIFICATE-----
"""


def nintendo_context():
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_verify_locations(cadata=NINTENDO_CDN_CA)
    return context


def unverified_context():
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    return context


def load_client_identity(context, cert_pem, key_pem, folder):
    if hasattr(os, "memfd_create"):
        with os.fdopen(os.memfd_create("tcd_identity"), "wb") as memory:
            memory.write(cert_pem + b"\n" + key_pem)
            memory.flush()
            context.load_cert_chain(f"/proc/self/fd/{memory.fileno()}")
        return

    password = secrets.token_hex(32).encode("ascii")
    sealed_key = serialization.load_pem_private_key(key_pem, password=None).private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.BestAvailableEncryption(password),
    )
    os.makedirs(folder, exist_ok=True)
    restrict_to_current_user(folder)
    handle, path = tempfile.mkstemp(suffix=".pem", dir=folder)
    try:
        with os.fdopen(handle, "wb") as sealed_file:
            sealed_file.write(cert_pem + b"\n" + sealed_key)
        restrict_to_current_user(path)
        context.load_cert_chain(path, password=password)
    finally:
        shred_file(path)
