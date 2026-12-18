"""프로그램 데이터 폴더 (%APPDATA%\\HomnetCalendar)와 설정."""
import base64
import ctypes
import json
import os
from ctypes import wintypes

DATA_DIR = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "HomnetCalendar")
PROFILE_DIR = os.path.join(DATA_DIR, "edge-profile")  # 프로그램 전용 Edge 프로필
UPLOAD_DIR = os.path.join(DATA_DIR, "uploads")  # 기간별로 추려 홈넷에 올린 엑셀 사본
CONFIG = os.path.join(DATA_DIR, "config.json")

for d in (DATA_DIR, PROFILE_DIR, UPLOAD_DIR):
    os.makedirs(d, exist_ok=True)


def load_config():
    try:
        with open(CONFIG, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_config(**changes):
    cfg = load_config()
    cfg.update(changes)
    tmp = CONFIG + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=1)
    os.replace(tmp, CONFIG)


# ---------- 홈넷 로그인 정보 (비밀번호는 Windows DPAPI로 암호화: 이 PC·이 Windows 계정에서만 복호화) ----------
class _Blob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _dpapi(data, protect):
    buf = ctypes.create_string_buffer(data, len(data))
    blob_in = _Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    blob_out = _Blob()
    crypt32 = ctypes.windll.crypt32
    ui_forbidden = 0x1
    if protect:
        ok = crypt32.CryptProtectData(ctypes.byref(blob_in), ctypes.c_wchar_p("HomnetCalendar"), None, None, None,
                                      ui_forbidden, ctypes.byref(blob_out))
    else:
        ok = crypt32.CryptUnprotectData(ctypes.byref(blob_in), None, None, None, None, ui_forbidden,
                                        ctypes.byref(blob_out))
    if not ok:
        raise OSError("비밀번호 암호화/복호화에 실패했습니다.")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(blob_out.pbData)


def save_login(user_id, password, auto):
    """password가 None이면 저장된 비밀번호를 그대로 둔다."""
    changes = {"login_id": user_id.strip(), "auto_login": bool(auto)}
    if password is not None:
        changes["login_pw"] = base64.b64encode(_dpapi(password.encode("utf-8"), True)).decode() if password else ""
    save_config(**changes)


def clear_login():
    save_config(login_id="", login_pw="", auto_login=False)


def load_login():
    """(사번, 비밀번호 저장 여부, 자동 로그인 여부)"""
    cfg = load_config()
    return cfg.get("login_id", ""), bool(cfg.get("login_pw")), bool(cfg.get("auto_login"))


def get_auto_login():
    """자동 로그인이 켜져 있고 정보가 모두 있으면 (사번, 비밀번호), 아니면 None."""
    cfg = load_config()
    if not (cfg.get("auto_login") and cfg.get("login_id") and cfg.get("login_pw")):
        return None
    try:
        pw = _dpapi(base64.b64decode(cfg["login_pw"]), False).decode("utf-8")
    except (OSError, ValueError):
        return None
    return cfg["login_id"], pw
