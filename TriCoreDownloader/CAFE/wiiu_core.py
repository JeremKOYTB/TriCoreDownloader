AUTHENTIC_BUILDS_BY_REGION ={
"EUR":[
('1.0.0','',0 ),
('1.0.1','',17 ),
('1.0.2','',32 ),
('1.0.3','PRE_',49 ),
('1.0.4','PRE_',64 ),
('1.0.5','PRE_',80 ),
('2.0.0','',96 ),
('2.0.1','PRE_',112 ),
('2.0.2','PRE_',128 ),
('2.1.0','',144 ),
('2.1.1','PRE_',160 ),
('2.1.2','PRE_',176 ),
('2.1.3','',178 ),
('2.1.4','PRE_',180 ),
('2.1.5','PRE_',182 ),
('2.2.0','PRE_',184 ),
('3.0.0','',192 ),
('3.0.1','',195 ),
('3.0.2','PRE_',198 ),
('3.0.3','PRE_',201 ),
('3.0.4','PRE_',204 ),
('3.1.0','',208 ),
('3.1.1','PRE_',224 ),
('3.2.0','PRE_',272 ),
('4.0.0','',288 ),
('4.0.2','',320 ),
('4.0.3','',336 ),
('4.1.0','PRE_',336 ),
('4.1.0','',352 ),
('5.0.0','PRE0_',352 ),
('5.0.0','PRE_',352 ),
('5.0.0','',368 ),
('5.1.0','PRE_',368 ),
('5.1.0','',384 ),
('5.1.1','',400 ),
('5.1.2','',432 ),
('5.2.0','PRE_',432 ),
('5.2.0','',448 ),
('5.3.0','PRE_',448 ),
('5.3.0','',464 ),
('5.3.1','',480 ),
('5.3.2','',496 ),
('5.4.0','',512 ),
('5.5.0','',528 ),
('5.5.1','',544 ),
('5.5.2','',560 ),
('5.5.3','',576 ),
('5.5.4','',592 ),
('5.5.5','',608 ),
],
"JPN":[
('1.0.0','',0 ),
('1.0.1','',17 ),
('1.0.3','PRE_',49 ),
('1.0.4','PRE_',64 ),
('1.0.5','PRE_',80 ),
('2.0.1','PRE_',112 ),
('2.0.2','PRE_',128 ),
('2.1.0','',144 ),
('2.1.1','PRE_',160 ),
('2.1.2','PRE_',176 ),
('2.1.3','',178 ),
('2.1.4','PRE_',180 ),
('2.1.5','PRE_',182 ),
('2.2.0','PRE_',184 ),
('3.0.0','',192 ),
('3.0.1','',195 ),
('3.0.2','PRE_',198 ),
('3.0.3','PRE_',201 ),
('3.0.4','PRE_',204 ),
('3.1.0','',208 ),
('3.1.1','PRE_',224 ),
('3.2.0','PRE_',272 ),
('4.0.0','',288 ),
('4.0.1','',304 ),
('4.0.2','',320 ),
('4.0.3','',336 ),
('4.1.0','PRE_',336 ),
('4.1.0','',352 ),
('5.0.0','PRE0_',352 ),
('5.0.0','PRE_',352 ),
('5.0.0','',368 ),
('5.1.0','PRE_',368 ),
('5.1.0','',384 ),
('5.1.1','',400 ),
('5.1.2','',432 ),
('5.2.0','PRE_',432 ),
('5.2.0','',448 ),
('5.3.0','PRE_',448 ),
('5.3.0','',464 ),
('5.3.1','',480 ),
('5.3.2','',496 ),
('5.4.0','',512 ),
('5.5.0','',528 ),
('5.5.1','',544 ),
('5.5.2','',560 ),
('5.5.3','',576 ),
('5.5.5','',608 ),
],
"USA":[
('1.0.0','',0 ),
('1.0.1','',17 ),
('1.0.2','',32 ),
('1.0.3','PRE_',49 ),
('1.0.4','PRE_',64 ),
('1.0.5','PRE_',80 ),
('2.0.0','',96 ),
('2.0.1','PRE_',112 ),
('2.0.2','PRE_',128 ),
('2.1.0','',144 ),
('2.1.1','PRE_',160 ),
('2.1.2','PRE_',176 ),
('2.1.3','',178 ),
('2.1.4','PRE_',180 ),
('2.1.5','PRE_',182 ),
('2.2.0','PRE_',184 ),
('3.0.0','',192 ),
('3.0.1','',195 ),
('3.0.2','PRE_',198 ),
('3.0.3','PRE_',201 ),
('3.0.4','PRE_',204 ),
('3.1.0','',208 ),
('3.1.1','PRE_',224 ),
('3.2.0','PRE_',272 ),
('4.0.0','',288 ),
('4.0.2','',320 ),
('4.0.3','',336 ),
('4.1.0','PRE_',336 ),
('4.1.0','',352 ),
('5.0.0','PRE0_',352 ),
('5.0.0','PRE_',352 ),
('5.0.0','',368 ),
('5.1.0','PRE_',368 ),
('5.1.0','',384 ),
('5.1.1','',400 ),
('5.1.2','',432 ),
('5.2.0','PRE_',432 ),
('5.2.0','',448 ),
('5.3.0','PRE_',448 ),
('5.3.0','',464 ),
('5.3.1','',480 ),
('5.3.2','',496 ),
('5.4.0','',512 ),
('5.5.0','',528 ),
('5.5.1','',544 ),
('5.5.2','',560 ),
('5.5.3','',576 ),
('5.5.5','',608 ),
('5.5.6','',624 ),
],
}

import os
import re
import struct
import hashlib
import binascii
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.backends import default_backend
DEFAULT_WIIU_COMMON_KEY = binascii.unhexlify("d7b00402659ba2abd2cb0db27fa2b656")
DEFAULT_ESPRESSO_KEY = binascii.unhexlify("30bfc76e7c19afbb23163330ced7c28d")
DEFAULT_WII_COMMON_KEY = binascii.unhexlify("ebe42a225e8593e448d9c5457381aaf7")
STRUCT_Q = struct.Struct(">Q")
STRUCT_I = struct.Struct(">I")
STRUCT_H = struct.Struct(">H")
STRUCT_HH = struct.Struct(">HH")
STRUCT_HHH = struct.Struct(">HHH")
STRUCT_CONTENT = struct.Struct(">IHHQ")
_BACKEND = default_backend()
WIIU_COMMON_KEY_SHA1 = "6a0b87fc98b306ae3366f0e0a88d0b06a2813313"
OTP_COMMON_KEY_OFFSET = 0x0E0
NINTENDO_CA00000003_SHA256 = "62690ec04c629d0838bbdf65c5a6b09a54942c870e015573cf7d58f259fe36fa"
SIG_LENS = {
    0x00010000: 0x240,
    0x00010001: 0x140,
    0x00010002: 0x080,
    0x00010003: 0x240,
    0x00010004: 0x140,
    0x00010005: 0x080,
}
RSA_SIG_INFO = {
    0x00010000: (0x200, hashes.SHA1()),
    0x00010001: (0x100, hashes.SHA1()),
    0x00010003: (0x200, hashes.SHA256()),
    0x00010004: (0x100, hashes.SHA256()),
}
RSA_KEY_SIZES = {0: 0x200, 1: 0x100}
CERT_PUB_SIZES = {0: 0x238, 1: 0x138, 2: 0x78}


def get_sig_len(sig_type: int) -> int:
    return SIG_LENS.get(sig_type, 0)


def get_cert_len(data: bytes, offset: int) -> int:
    if offset < 0 or offset + 4 > len(data):
        return 0
    sig_type = STRUCT_I.unpack_from(data, offset)[0]
    sig_len = SIG_LENS.get(sig_type, 0)
    if not sig_len:
        return 0
    key_type_off = offset + sig_len + 0x40
    if key_type_off + 4 > len(data):
        return 0
    key_type = STRUCT_I.unpack_from(data, key_type_off)[0]
    pub_len = CERT_PUB_SIZES.get(key_type, 0)
    if not pub_len:
        return 0
    total = sig_len + 0x88 + pub_len
    return total if offset + total <= len(data) else 0


def _parse_rsa_cert(data: bytes, offset: int):
    cert_len = get_cert_len(data, offset)
    if cert_len <= 0:
        return None
    sig_type = STRUCT_I.unpack_from(data, offset)[0]
    sig_info = RSA_SIG_INFO.get(sig_type)
    if sig_info is None:
        return None
    sig_size, hash_algo = sig_info
    sig_len = SIG_LENS[sig_type]
    raw = data[offset : offset + cert_len]
    body = raw[sig_len:]
    key_type = STRUCT_I.unpack_from(body, 0x40)[0]
    mod_size = RSA_KEY_SIZES.get(key_type)
    if mod_size is None:
        return None
    issuer = body[:0x40].split(b"\x00", 1)[0].decode("ascii", errors="ignore")
    name = body[0x44:0x84].split(b"\x00", 1)[0].decode("ascii", errors="ignore")
    modulus_end = 0x88 + mod_size
    if modulus_end + 4 > len(body):
        return None
    modulus = int.from_bytes(body[0x88:modulus_end], "big")
    exponent = int.from_bytes(body[modulus_end : modulus_end + 4], "big")
    pub_key = rsa.RSAPublicNumbers(exponent, modulus).public_key()
    return {
        "raw": raw,
        "sig": raw[4 : 4 + sig_size],
        "hash_algo": hash_algo,
        "body": body,
        "issuer": issuer,
        "name": name,
        "key": pub_key,
    }


def _iter_rsa_certs(data: bytes, offset: int):
    pos = offset
    while 0 <= pos < len(data):
        cert = _parse_rsa_cert(data, pos)
        if cert is None:
            break
        yield cert
        pos += len(cert["raw"])


def verify_tmd_tik_signatures(raw_tmd: bytes, raw_tik: bytes, default_xs_cert: bytes = b"") -> bool:
    try:
        if len(raw_tmd) < 0x200 or len(raw_tik) < 0x200:
            return False
        tmd_sig_type = STRUCT_I.unpack_from(raw_tmd, 0)[0]
        tik_sig_type = STRUCT_I.unpack_from(raw_tik, 0)[0]
        tmd_sig_info = RSA_SIG_INFO.get(tmd_sig_type)
        tik_sig_info = RSA_SIG_INFO.get(tik_sig_type)
        if tmd_sig_info is None or tik_sig_info is None:
            return False
        tmd_sig_len = SIG_LENS[tmd_sig_type]
        tik_sig_len = SIG_LENS[tik_sig_type]
        if len(raw_tmd) < tmd_sig_len + 0xA4:
            return False
        tmd_version = raw_tmd[tmd_sig_len + 0x40]
        title_id = STRUCT_Q.unpack_from(raw_tmd, tmd_sig_len + 0x4C)[0]
        content_count = STRUCT_H.unpack_from(raw_tmd, tmd_sig_len + 0x9E)[0]
        if content_count <= 0:
            return False
        is_wii = (tmd_version != 1) or ((title_id >> 40) != 0x000500) or (len(raw_tmd) < tmd_sig_len + 0x9C4)
        if is_wii:
            cert_offset = tmd_sig_len + 0xA4 + content_count * 0x24
            if len(raw_tmd) < cert_offset:
                return False
            tmd_signed = raw_tmd[tmd_sig_len:cert_offset]
            tik_body_len = 0x164
        else:
            cert_offset = tmd_sig_len + 0x9C4 + content_count * 0x30
            if len(raw_tmd) < cert_offset:
                return False
            tmd_signed = raw_tmd[tmd_sig_len : tmd_sig_len + 0xC4]
            tik_version = raw_tik[tik_sig_len + 0x7C] if len(raw_tik) > tik_sig_len + 0x7C else 0
            if tik_version == 0:
                tik_body_len = 0x164
            else:
                tik_body_len = 0x210
                if len(raw_tik) >= tik_sig_len + 0x16C:
                    v1_tik_size = STRUCT_I.unpack_from(raw_tik, tik_sig_len + 0x168)[0]
                    if v1_tik_size >= 0x14 and tik_sig_len + 0x164 + v1_tik_size <= len(raw_tik):
                        tik_body_len = 0x164 + v1_tik_size
        if len(raw_tik) < tik_sig_len + tik_body_len:
            return False
        tmd_issuer = raw_tmd[tmd_sig_len : tmd_sig_len + 0x40].split(b"\x00", 1)[0].decode("ascii", errors="ignore")
        tik_issuer = raw_tik[tik_sig_len : tik_sig_len + 0x40].split(b"\x00", 1)[0].decode("ascii", errors="ignore")
        tmd_certs = list(_iter_rsa_certs(raw_tmd, cert_offset))
        xs_start = tik_sig_len + tik_body_len
        tik_certs = list(_iter_rsa_certs(raw_tik, xs_start)) if len(raw_tik) > xs_start else []
        fallback_certs = list(_iter_rsa_certs(default_xs_cert, 0)) if default_xs_cert else []
        all_certs = tmd_certs + tik_certs + fallback_certs
        cp = next((c for c in tmd_certs if c["name"].startswith("CP")), None)
        xs = next((c for c in tik_certs if c["name"].startswith("XS")), None)
        if xs is None:
            xs = next((c for c in fallback_certs if c["name"].startswith("XS")), None)
        ca = next((c for c in all_certs if c["name"].startswith("CA")), None)
        if cp is None or xs is None or ca is None:
            return False
        if ca["issuer"] != "Root":
            return False
        expected_parent = f"Root-{ca['name']}"
        if cp["issuer"] != expected_parent or xs["issuer"] != expected_parent:
            return False
        if tmd_issuer != f"{expected_parent}-{cp['name']}" or tik_issuer != f"{expected_parent}-{xs['name']}":
            return False
        if ca["name"] == "CA00000003":
            if hashlib.sha256(ca["raw"]).hexdigest() != NINTENDO_CA00000003_SHA256:
                return False
        for c in tik_certs:
            if c["name"] == ca["name"] and c["raw"] != ca["raw"]:
                return False
        tmd_sig = raw_tmd[4 : 4 + tmd_sig_info[0]]
        tik_sig = raw_tik[4 : 4 + tik_sig_info[0]]
        tik_signed = raw_tik[tik_sig_len : tik_sig_len + tik_body_len]
        for pub_key, sig_bytes, signed_data, hash_algo in (
            (ca["key"], cp["sig"], cp["body"], cp["hash_algo"]),
            (ca["key"], xs["sig"], xs["body"], xs["hash_algo"]),
            (cp["key"], tmd_sig, tmd_signed, tmd_sig_info[1]),
            (xs["key"], tik_sig, tik_signed, tik_sig_info[1]),
        ):
            pub_key.verify(sig_bytes, signed_data, padding.PKCS1v15(), hash_algo)
        return True
    except Exception:
        return False
@dataclass (slots =True )
class Content :
    id :int =0
    index :int =0
    type :int =0
    size :int =0
    hash :bytes =b""
@dataclass (slots =True )
class TMD :
    title_id :int =0
    title_id_bin :bytes =b""
    version :int =0
    system_version :int =0
    title_type :int =0
    group_id :int =0
    access_rights :int =0
    title_version :int =0
    content_count :int =0
    boot_index :int =0
    contents :List [Content ]=field (default_factory =list )
def _is_log_active (log_cb )->bool :
    return bool (log_cb and getattr (log_cb ,"_is_enabled",True ))
def parse_tmd(data: bytes, T_cb=None, log_cb=None) -> TMD:
    if T_cb is None:
        from ..config import _T
        T_cb = _T
    data_len = len(data)
    log_active = _is_log_active(log_cb)
    if log_active:
        log_cb(T_cb("log_core_tmd_bytes").format(data_len))
    if data_len < 0x200:
        if log_active:
            log_cb(T_cb("err_core_tmd_short").format(data_len))
        raise ValueError(T_cb("err_tmd_invalid"))
    sig_type = STRUCT_I.unpack_from(data, 0)[0]
    sig_len = get_sig_len(sig_type)
    if not sig_len or data_len < sig_len + 0xA4:
        raise ValueError(T_cb("err_tmd_invalid"))
    version = data[sig_len + 0x40]
    system_version = STRUCT_Q.unpack_from(data, sig_len + 0x44)[0]
    title_id_bin = data[sig_len + 0x4C : sig_len + 0x54]
    title_id = STRUCT_Q.unpack_from(data, sig_len + 0x4C)[0]
    title_type = STRUCT_I.unpack_from(data, sig_len + 0x54)[0]
    group_id = STRUCT_H.unpack_from(data, sig_len + 0x58)[0]
    access_rights = STRUCT_I.unpack_from(data, sig_len + 0x98)[0]
    title_version, content_count, boot_index = STRUCT_HHH.unpack_from(data, sig_len + 0x9C)
    if content_count <= 0:
        raise ValueError(T_cb("err_tmd_invalid"))
    is_wii = (version != 1) or ((title_id >> 40) != 0x000500) or (data_len < sig_len + 0x9C4)
    content_offset = (sig_len + 0xA4) if is_wii else (sig_len + 0x9C4)
    entry_size = 0x24 if is_wii else 0x30
    if data_len < content_offset + (content_count * entry_size):
        if log_active:
            log_cb(T_cb("err_core_tmd_eof"))
        raise ValueError(T_cb("err_tmd_invalid"))
    tmd = TMD(
        title_id=title_id,
        title_id_bin=title_id_bin,
        version=version,
        system_version=system_version,
        title_type=title_type,
        group_id=group_id,
        access_rights=access_rights,
        title_version=title_version,
        content_count=content_count,
        boot_index=boot_index,
    )
    if log_active:
        log_cb(T_cb("log_core_tmd_parsed").format(f"{title_id:016X}", title_version, content_count))
    unpack_content = STRUCT_CONTENT.unpack_from
    contents_list = tmd.contents
    Content_cls = Content
    dbg_template = T_cb("log_debug_content") if log_active else ""
    mode_h3 = T_cb("cafe_mode_h3") if log_active else ""
    mode_linear = T_cb("cafe_mode_linear") if log_active else ""
    for i in range(content_count):
        off = content_offset + (i * entry_size)
        c_id, c_index, c_type, c_size = unpack_content(data, off)
        c_hash = data[off + 16 : off + 36]
        contents_list.append(Content_cls(c_id, c_index, c_type, c_size, c_hash))
        if log_active:
            mode_label = mode_h3 if (c_type & 0x02) else mode_linear
            hash_short = binascii.hexlify(c_hash[:8]).decode("ascii")
            log_cb(dbg_template.format(c_id, c_index, c_type, c_size, mode_label, hash_short))
    return tmd
def aes_cbc_decrypt (key :bytes ,iv :bytes ,data :bytes ,aes_algo =None )->bytes :
    if len (data )%16 !=0 :
        pad_len =16 -(len (data )%16 )
        data =data +(b"\x00"*pad_len )
    algo =aes_algo if aes_algo is not None else algorithms .AES (key )
    decryptor =Cipher (algo ,modes .CBC (iv ),backend =_BACKEND ).decryptor ()
    return decryptor .update (data )+decryptor .finalize ()
def parse_key_input (key_input )->Optional [bytes ]:
    if not key_input :
        return None
    if isinstance (key_input ,bytes ):
        if len (key_input )==16 :
            return key_input
        if len (key_input )==32 :
            try :
                return binascii .unhexlify (key_input )
            except (binascii .Error ,ValueError ):
                pass
    if isinstance (key_input ,str ):
        clean =key_input .strip ().strip ('"').strip ("'")
        if len (clean )==32 :
            try :
                return binascii .unhexlify (clean )
            except (binascii .Error ,ValueError ):
                pass
        if os .path .isfile (clean ):
            try :
                file_size =os .path .getsize (clean )
                with open (clean ,"rb")as f :
                    if file_size ==16 :
                        return f .read (16 )
                    if file_size >=OTP_COMMON_KEY_OFFSET +0x10 :
                        f .seek (OTP_COMMON_KEY_OFFSET )
                        k =f .read (0x10 )
                        if len (k )==0x10 :
                            return k
                    f .seek (0 )
                    raw_text =f .read ().decode ("ascii",errors ="ignore")
                    clean_text ="".join (c for c in raw_text if c in "0123456789abcdefABCDEF")
                    if len (clean_text )>=32 :
                        return binascii .unhexlify (clean_text [:32 ])
            except Exception :
                pass
    return None
def get_common_key (otp_input :str ,T_cb ,log_cb =None )->bytes :
    log_active =_is_log_active (log_cb )
    if log_active :
        log_cb (T_cb ("log_core_key_extract"))
    parsed =parse_key_input (otp_input )
    if parsed and len (parsed )==16 :
        if log_active :
            log_cb (T_cb ("log_core_key_hex_shape"))
        return parsed
    return DEFAULT_WIIU_COMMON_KEY
RE_FW_TUPLE =re .compile (r"(\d+)\.(\d+)\.?(\d+)?")
RE_CAFE_TARGET_FW =re .compile (r"^(PRE0_|PRE_)?(\d+\.\d+\.\d+)([EUJ])?$",re .IGNORECASE )
VERSION_DATA_TIDS ={
"JPN":"0005001010041000",
"USA":"0005001010041100",
"EUR":"0005001010041200",
}
_REGION_INDEX_MAP ={"JPN":"0","USA":"1","EUR":"2"}
_VWII_REGION_SUFFIX ={"JPN":"4a","USA":"45","EUR":"50"}


def parse_cafe_target_fw (target_fw :str )->Tuple [str ,str ,str ]:
    raw =str (target_fw or "").strip ().upper ()
    m =RE_CAFE_TARGET_FW .match (raw )
    if not m :
        return raw ,"", ""
    return m .group (2 ),(m .group (1 )or "").upper (),(m .group (3 )or "").upper ()


def is_authentic_cafe_build (region :str ,fw_str :str ,pre_prefix :str ="")->bool :
    reg_up =str (region or "").upper ()
    pre_up =str (pre_prefix or "").upper ()
    try :
        target =parse_fw_tuple (fw_str )
    except ValueError :
        return False
    for b_fw ,b_pre ,_ in AUTHENTIC_BUILDS_BY_REGION .get (reg_up ,[]):
        if b_pre .upper ()==pre_up and parse_fw_tuple (b_fw )==target :
            return True
    return False


def is_known_cafe_build_any_region (fw_str :str ,pre_prefix :str ="")->bool :
    pre_up =str (pre_prefix or "").upper ()
    try :
        target =parse_fw_tuple (fw_str )
    except ValueError :
        return False
    for builds in AUTHENTIC_BUILDS_BY_REGION .values ():
        for b_fw ,b_pre ,_ in builds :
            if b_pre .upper ()==pre_up and parse_fw_tuple (b_fw )==target :
                return True
    return False


def _build_pre_200_exact_versions (region_upper :str )->Dict [str ,int ]:
    r =_REGION_INDEX_MAP .get (region_upper ,"2")
    res :Dict [str ,int ]={
    "0005001010000100":8296 ,
    "0005001010000200":5127 ,
    "0005001010000400":517 ,
    "0005001010004000":0 ,
    "0005001010004009":1006 ,
    "00050010100040ff":771 ,
    f"0005001010043{r }00":5126 ,
    f"0005001010044{r }00":4864 ,
    f"0005001b10059{r }00":0 ,
    f"0005003010011{r }ff":0 ,
    "0005001b10042300":0 ,"0005001b10042400":0 ,"0005001b1004f000":0 ,
    "0005001b10050000":0 ,"0005001b10051000":0 ,"0005001b10052000":0 ,
    "0005001b10053000":0 ,"0005001b10054000":0 ,"0005001b10056000":1 ,
    "0005001b10057000":0 ,"0005001b10058000":0 ,"0005001b1005c000":0 ,
    }
    for p in ("40","41","45","47","48","49","4a","4c","4d","4e"):
        res [f"00050010100{p }{r }00"]=0
    for s in ("10","11","17"):
        res [f"00050030100{s }{r }09"]=0
    return res
JPN_200_EXACT_FALLBACK :Dict [str ,int ]={
"0005001010000100":8325 ,"0005001010000200":5382 ,"0005001010000400":517 ,
"0005001010004000":0 ,"0005001010004009":1006 ,"000500101000400a":3733 ,
"00050010100040ff":1054 ,"0005001010040000":24 ,"0005001010043000":5382 ,
"0005001010044000":4864 ,"0005001010045000":22 ,"0005001010047000":24 ,
"0005001010048000":24 ,"0005001010049000":24 ,"000500101004a000":22 ,
"000500101004b000":6 ,"000500101004c000":24 ,"000500101004d000":24 ,
"000500101004e000":25 ,"000500101005a000":9 ,"0005001b10059000":18 ,
"0005003010010009":0 ,"000500301001000a":24 ,"0005003010011009":0 ,
"000500301001100a":16 ,"00050030100110ff":0 ,"000500301001200a":8 ,
"000500301001300a":8 ,"000500301001400a":10 ,"000500301001500a":8 ,
"000500301001600a":9 ,"0005003010017009":16 ,"000500301001700a":23 ,
"000500301001800a":6 ,"000500301001900a":9 ,"0005001b10042300":0 ,
"0005001b10042400":0 ,"0005001b1004f000":16 ,"0005001b10050000":0 ,
"0005001b10051000":17 ,"0005001b10052000":16 ,"0005001b10053000":0 ,
"0005001b10054000":5 ,"0005001b10056000":1 ,"0005001b10057000":0 ,
"0005001b10058000":21 ,"0005001b1005c000":0 ,"0005001b1005f000":0 ,
}
VWII_STATIC_VERSIONS :Dict [str ,int ]={
"0000000700000009":1290 ,"000000070000000c":782 ,"000000070000000d":1288 ,
"000000070000000e":1288 ,"000000070000000f":1288 ,"0000000700000011":1288 ,
"0000000700000015":1295 ,"0000000700000016":1550 ,"000000070000001c":2063 ,
"000000070000001f":3864 ,"0000000700000021":3864 ,"0000000700000022":3864 ,
"0000000700000023":3864 ,"0000000700000024":3864 ,"0000000700000025":5919 ,
"0000000700000026":4380 ,"0000000700000029":3863 ,"000000070000002b":3863 ,
"000000070000002d":3863 ,"000000070000002e":3863 ,"0000000700000030":4380 ,
"0000000700000035":5919 ,"0000000700000037":5919 ,"0000000700000038":5918 ,
"0000000700000039":6175 ,"000000070000003a":6432 ,"0000000700000050":7200 ,
"0000000700000201":1 ,"0007000248414241":21 ,"0007000248414341":6 ,
"0007000248435641":0 ,"0007000848414c45":2 ,"0007000848414c4a":2 ,
"0007000848414c50":2 ,
}
def parse_fw_tuple(fw_version: str, T_cb=None) -> Tuple[int, int, int]:
    match = RE_FW_TUPLE.search(fw_version)
    if not match:
        if T_cb is not None:
            raise ValueError(T_cb("err_fw_format_invalid").format(fw_version))
        raise ValueError(fw_version)
    return (int(match.group(1)), int(match.group(2)), int(match.group(3)) if match.group(3) else 0)
def resolve_vwii_versions (region :str ,target_tuple :Tuple [int ,int ,int ],include_vwii_in_1x :bool =True )->Dict [str ,int ]:
    reg =region .upper ()
    if target_tuple <(2 ,0 ,0 ):
        if not include_vwii_in_1x :
            return {}
        fw =(2 ,0 ,0 )
    else :
        fw =target_tuple
    vwii_map =dict (VWII_STATIC_VERSIONS )
    reg_sfx =_VWII_REGION_SUFFIX .get (reg ,"50")
    for sfx in ("4a","45","50"):
        if sfx !=reg_sfx :
            vwii_map .pop (f"0007000848414c{sfx }",None )
    if reg =="JPN":
        vwii_map ["0000000700000002"]=512 if fw <(4 ,0 ,0 )else (544 if fw <(5 ,2 ,0 )else 608 )
    elif reg =="USA":
        vwii_map ["0000000700000002"]=513 if fw <(4 ,0 ,0 )else (545 if fw <(5 ,2 ,0 )else 609 )
    else :
        vwii_map ["0000000700000002"]=514 if fw <(4 ,0 ,0 )else (546 if fw <(5 ,2 ,0 )else 610 )
    vwii_map ["0000000700000200"]=6 if target_tuple <(1 ,0 ,2 )else 7
    vwii_map ["000000070000003b"]=7201 if fw <(4 ,0 ,0 )else (8737 if fw <(4 ,0 ,3 )else 9249 )
    vwii_map ["000000070000003e"]=6430 if fw <(5 ,1 ,0 )else 6942
    if target_tuple <(2 ,0 ,0 ):man_ju ,man_eur =0 ,0
    elif fw <(2 ,1 ,0 ):man_ju ,man_eur =1 ,1
    elif fw <(4 ,0 ,0 ):man_ju ,man_eur =2 ,2
    elif fw <(5 ,0 ,0 ):man_ju ,man_eur =3 ,4
    else :man_ju ,man_eur =5 ,5
    vwii_map [f"00070002484355{reg_sfx }"]=man_eur if reg =="EUR"else man_ju
    if target_tuple >=(5 ,1 ,0 ):
        vwii_map [f"0007000848435a{reg_sfx }"]=31
    return vwii_map
def apply_pre_intermediate_overrides (
title_versions :Dict [str ,int ],
region_upper :str ,
target_tuple :Tuple [int ,int ,int ],
pre_prefix :str ="PRE_",
)->None :
    reg_idx ={"JPN":"0","USA":"1","EUR":"2"}[region_upper ]
    if target_tuple in ((1 ,0 ,3 ),(1 ,0 ,4 ),(1 ,0 ,5 )):
        title_versions ["0005001010000200"]=5128
    elif target_tuple ==(2 ,1 ,2 ):
        title_versions ["000500101000400a"]=3904
        title_versions ["00050010100040ff"]=1064
    elif target_tuple ==(2 ,2 ,0 ):
        title_versions ["000500101000400a"]=4825
    elif target_tuple ==(3 ,0 ,3 ):
        title_versions ["000500101000400a"]=5039
    elif target_tuple ==(3 ,0 ,4 ):
        title_versions ["000500101000400a"]=5059
    elif target_tuple ==(3 ,2 ,0 ):
        title_versions ["000500101000400a"]=5614
        title_versions [f"0005001010040{reg_idx }00"]=116
        title_versions [f"0005001010047{reg_idx }00"]=116
        title_versions [f"0005001010048{reg_idx }00"]=100
        title_versions [f"0005001010049{reg_idx }00"]=100
        title_versions [f"000500101004d{reg_idx }00"]=84
        title_versions [f"000500101005a{reg_idx }00"]=51
        title_versions [f"0005001b10059{reg_idx }00"]=67
        title_versions [f"0005003010010{reg_idx }0a"]=116
        title_versions [f"0005003010012{reg_idx }0a"]=84
        title_versions [f"0005003010014{reg_idx }0a"]=83
        title_versions [f"0005003010015{reg_idx }0a"]=84
        title_versions [f"0005003010016{reg_idx }0a"]=83
    elif target_tuple ==(4 ,1 ,0 ):
        title_versions ["000500101000400a"]=5867
        title_versions [f"0005003010012{reg_idx }0a"]=100
        title_versions [f"0005003010019{reg_idx }0a"]=85
    elif target_tuple ==(5 ,0 ,0 )and pre_prefix =="PRE0_":
        title_versions ["000500101000400a"]=8076
        title_versions ["00050010100040ff"]=2054
    elif target_tuple ==(5 ,0 ,0 ):
        title_versions ["000500101000400a"]=8156
        title_versions ["00050010100040ff"]=2072
        title_versions [f"0005001010040{reg_idx }00"]=151
        title_versions [f"0005001010047{reg_idx }00"]=135
        title_versions [f"0005001010048{reg_idx }00"]=119
        title_versions [f"000500101004e{reg_idx }00"]=112
        title_versions ["0005001010066000"]=12
        title_versions ["0005001b10063000"]=20
        title_versions [f"0005003010010{reg_idx }0a"]=151
        title_versions [f"0005003010015{reg_idx }0a"]=103
        title_versions [f"0005003010016{reg_idx }0a"]=103
        title_versions [f"0005003010019{reg_idx }0a"]=100
    elif target_tuple ==(5 ,1 ,0 ):
        title_versions ["000500101000400a"]=8760
        title_versions [f"000500101004b{reg_idx }00"]=64
        if region_upper in ("EUR","JPN"):
            title_versions [f"000500101004e{reg_idx }00"]=128
        title_versions [f"0005001010062{reg_idx }00"]=12
        title_versions [f"0005001b10059{reg_idx }00"]=112
        title_versions [f"0005003010013{reg_idx }0a"]=80
        title_versions [f"0005003010014{reg_idx }0a"]=99
        title_versions [f"0005003010016{reg_idx }0a"]=112
        title_versions ["000500301001a10a"]=8
    elif target_tuple ==(5 ,2 ,0 ):
        title_versions ["000500101000400a"]=9764
        title_versions [f"0005001010040{reg_idx }00"]=169
        if region_upper =="USA":
            title_versions ["000500101004e100"]=128
        title_versions ["0005001b10068000"]=3
        title_versions [f"0005003010011{reg_idx }0a"]=98
    elif target_tuple ==(5 ,3 ,0 ):
        title_versions ["000500101000400a"]=11310
        title_versions [f"0005001010040{reg_idx }00"]=176
        title_versions [f"0005001010047{reg_idx }00"]=163
        if region_upper in ("EUR","USA"):
            title_versions [f"0005001010062{reg_idx }00"]=40
        title_versions [f"000500301006d{reg_idx }0a"]=23
VERSION_DATA_1X_MAP ={
(1 ,0 ,0 ):0 ,
(1 ,0 ,1 ):17 ,
(1 ,0 ,2 ):32 ,
(1 ,0 ,3 ):49 ,
(1 ,0 ,4 ):64 ,
(1 ,0 ,5 ):80 ,
}
def _table_version_data (region_upper :str ,fw_version :str ,pre_prefix :str )->Optional [int ]:
    target =parse_fw_tuple (fw_version )
    for fw_str ,pre ,vdata in AUTHENTIC_BUILDS_BY_REGION .get (region_upper ,[]):
        if pre ==pre_prefix and parse_fw_tuple (fw_str )==target :
            return vdata
    return None
def resolve_authentic_build_versions (
region :str ,
fw_version :str ,
pre_prefix :str ="",
yls8_csv_text :str ="",
include_vwii_in_1x :bool =True ,
vwii_csv_text :str ="",
)->Dict [str ,int ]:
    target_tuple =parse_fw_tuple (fw_version )
    region_upper =region .upper ()
    vdata_tid =VERSION_DATA_TIDS .get (region_upper ,VERSION_DATA_TIDS ["EUR"])
    is_pre_special =bool (pre_prefix )
    if is_pre_special and target_tuple >=(4 ,1 ,0 ):
        base_cutoff =(
        (target_tuple [0 ],target_tuple [1 ],target_tuple [2 ]-1 )
        if target_tuple [2 ]>0
        else (
        (target_tuple [0 ],target_tuple [1 ]-1 ,99 )
        if target_tuple [1 ]>0
        else (target_tuple [0 ]-1 ,99 ,99 )
        )
        )
    else :
        base_cutoff =target_tuple
    if base_cutoff [0 ]<2 :
        reg_idx =_REGION_INDEX_MAP .get (region_upper ,"2")
        title_versions =_build_pre_200_exact_versions (region_upper )
        if base_cutoff <=(1 ,0 ,1 ):
            title_versions ["0005001010004009"]=1005
            title_versions [f"0005003010017{reg_idx }09"]=0
        else :
            title_versions ["0005001010004009"]=1006
            title_versions ["0005001010000200"]=5128
            title_versions ["000500101000400a"]=1099
            title_versions [f"0005003010017{reg_idx }09"]=16
            title_versions [f"0005003010010{reg_idx }0a"]=0
            title_versions [f"0005003010011{reg_idx }0a"]=0
            title_versions [f"0005003010017{reg_idx }0a"]=0
        if include_vwii_in_1x :
            title_versions .update (resolve_vwii_versions (region_upper ,base_cutoff ,include_vwii_in_1x =True ))
        exp_vdata_ver =VERSION_DATA_1X_MAP .get (base_cutoff ,0 )
        title_versions [vdata_tid ]=exp_vdata_ver
        apply_pre_intermediate_overrides (title_versions ,region_upper ,target_tuple ,pre_prefix =pre_prefix )
    else :
        title_versions ={}
        lines =yls8_csv_text .strip ().replace ("\r","").split ("\n")
        for line in lines [1 :]:
            parts =line .split (",")
            if len (parts )>=4 :
                tid =parts [0 ].strip ().lower ()
                csv_region =parts [1 ].strip ().upper ()
                if csv_region in (region_upper ,"ALL",""):
                    t_vers =parts [2 ].strip ().split (" ")
                    u_vers =parts [3 ].strip ().split (" ")
                    best_ver =None
                    for tv ,uv in zip (t_vers ,u_vers ):
                        uv_match =RE_FW_TUPLE .search (uv )
                        if uv_match :
                            uv_tuple =(
                            int (uv_match .group (1 )),
                            int (uv_match .group (2 )),
                            int (uv_match .group (3 ))if uv_match .group (3 )else 0 ,
                            )
                        else :
                            uv_tuple =(4 ,0 ,1 )if "10-07-13"in uv else (0 ,0 ,0 )
                        if uv_tuple <=base_cutoff :
                            best_ver =tv .replace ("v","")
                        else :
                            break
                    if best_ver and best_ver .isdigit ():
                        title_versions [tid ]=int (best_ver )
        if region_upper =="JPN"and base_cutoff <(2 ,1 ,0 ):
            for jpn_tid ,jpn_ver in JPN_200_EXACT_FALLBACK .items ():
                if jpn_tid not in title_versions :
                    title_versions [jpn_tid ]=jpn_ver
        vwii_versions =resolve_vwii_versions (region_upper ,base_cutoff ,include_vwii_in_1x =include_vwii_in_1x )
        if vwii_csv_text :
            for vline in vwii_csv_text .strip ().replace ("\r","").split ("\n")[1 :]:
                vparts =vline .split (",")
                if len (vparts )>=4 :
                    vtid =vparts [0 ].strip ().lower ()
                    vcsv_reg =vparts [1 ].strip ().upper ()
                    if vcsv_reg in (region_upper ,"ALL",""):
                        vt_vers =vparts [2 ].strip ().split (" ")
                        vu_vers =vparts [3 ].strip ().split (" ")
                        vbest =None
                        for vtv ,vuv in zip (vt_vers ,vu_vers ):
                            vm =RE_FW_TUPLE .search (vuv )
                            if vm :
                                vtup =(int (vm .group (1 )),int (vm .group (2 )),int (vm .group (3 ))if vm .group (3 )else 0 )
                            else :
                                vtup =(2 ,0 ,0 )
                            if vtup <=base_cutoff :
                                vbest =vtv .replace ("v","")
                            else :
                                break
                        if vbest and vbest .isdigit ():
                            vwii_versions [vtid ]=int (vbest )
        for vwii_tid ,vwii_ver in vwii_versions .items ():
            if vwii_tid not in title_versions :
                title_versions [vwii_tid ]=vwii_ver
    table_vdata =_table_version_data (region_upper ,fw_version ,pre_prefix )
    if table_vdata is not None :
        title_versions [vdata_tid ]=table_vdata
    if is_pre_special :
        apply_pre_intermediate_overrides (title_versions ,region_upper ,target_tuple ,pre_prefix =pre_prefix )
    return title_versions
