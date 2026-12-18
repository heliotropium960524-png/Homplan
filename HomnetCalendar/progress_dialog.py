"""작업 진행 팝업: 업로드·조회·삭제 중 화면 정중앙에 진행률(%)을 보여 준다.

제목 표시줄 없는 둥근 카드 모양이고, 업로드 중 앞으로 나오는 Edge 창보다 위에 뜬다.
진행률은 목표값까지 부드럽게 차오르고, 건수를 알 수 있는 단계에서는 남은 시간도 보여 준다.
"""
import ctypes
import time
import tkinter as tk
from ctypes import wintypes

import customtkinter as ctk

from theme import T, F

WIDTH, HEIGHT = 380, 262


class _MonitorInfo(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                ("dwFlags", wintypes.DWORD)]


def _user32():
    """이 파일 전용 user32. ctypes.windll.user32는 프로그램 전체가 같이 쓰는 함수라 다른 곳(달력 팝업 등)에서
    인자 형식을 바꾸면 여기 호출이 실패해 팝업이 왼쪽 위에 뜨던 문제가 있었다."""
    u = ctypes.WinDLL("user32")
    u.MonitorFromWindow.restype = wintypes.HMONITOR
    u.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
    u.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(_MonitorInfo)]
    u.GetParent.restype = wintypes.HWND
    u.GetParent.argtypes = [wintypes.HWND]
    u.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    u.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                               ctypes.c_int, ctypes.c_uint]
    return u


try:
    USER32 = _user32()
except (OSError, AttributeError):
    USER32 = None


def _center_on_monitor(popup, owner):
    """popup 창을 owner 창이 있는 모니터의 정중앙으로 옮긴다. 옮겼으면 True.
    창 크기와 모니터 영역을 둘 다 Windows에서 읽어 같은 좌표로 계산하므로, 화면 배율(125%·150% 등)이나
    CTk가 크기를 늦게 바꾸는 것과 상관없이 정중앙에 온다. (Tk의 화면 크기는 배율로 나눈 값이라 쓰지 않음)"""
    user32 = USER32
    if user32 is None:
        return False
    try:
        hwnd = int(popup.wm_frame(), 16)
        owner_hwnd = user32.GetParent(owner.winfo_id()) or owner.winfo_id()
        info = _MonitorInfo(cbSize=ctypes.sizeof(_MonitorInfo))
        rect = wintypes.RECT()
        if not (user32.GetMonitorInfoW(user32.MonitorFromWindow(owner_hwnd, 2), ctypes.byref(info))  # 2: 가까운 모니터
                and user32.GetWindowRect(hwnd, ctypes.byref(rect))):
            return False
        m = info.rcMonitor
        w, h = rect.right - rect.left, rect.bottom - rect.top
        x, y = m.left + (m.right - m.left - w) // 2, m.top + (m.bottom - m.top - h) // 2
        if (rect.left, rect.top) != (x, y):
            user32.SetWindowPos(hwnd, None, x, y, 0, 0, 0x0001 | 0x0004 | 0x0010)  # 크기·순서 유지, 활성화 안 함
        return True
    except Exception:  # noqa: BLE001
        return False


def _key_color():
    """투명하게 뺄 바탕색 (카드의 둥근 모서리 바깥). 모서리의 부드러운 경계가 이 색과 섞이므로
    테마 바탕색과 거의 같은(파랑 값만 1 다른) 색을 써서 검은 테두리가 비치지 않게 한다."""
    r, g, b = (int(T["bg"][i:i + 2], 16) for i in (1, 3, 5))
    return f"#{r:02x}{g:02x}{b + 1 if b < 255 else b - 1:02x}"


class ProgressDialog(ctk.CTkToplevel):
    def __init__(self, master, title, icon="⏳"):
        super().__init__(master)
        self.withdraw()
        self.overrideredirect(True)
        key = _key_color()
        self.configure(fg_color=key)
        try:
            self.attributes("-transparentcolor", key)
        except tk.TclError:
            pass
        self.attributes("-topmost", True)
        self.shown = 0.0  # 화면에 그린 값
        self.target = 0.0  # 받은 진행률
        self.count_start = None  # 건수 단계 시작 (시각, 진행률) — 남은 시간 계산용
        self.closed = False

        card = ctk.CTkFrame(self, fg_color=T["card"], corner_radius=22, border_width=1, border_color=T["border"],
                            bg_color=key, width=WIDTH, height=HEIGHT)
        card.pack()
        card.pack_propagate(False)
        badge = ctk.CTkFrame(card, width=56, height=56, corner_radius=28, fg_color=T["chip"])  # 아이콘 원
        badge.pack(pady=(24, 8))
        badge.pack_propagate(False)
        ctk.CTkLabel(badge, text=icon, font=F(22), fg_color="transparent", text_color=T["primary"]).place(
            relx=0.5, rely=0.5, anchor="center")
        ctk.CTkLabel(card, text=title, font=F(15, "bold"), text_color=T["text"]).pack()
        self.pct = ctk.CTkLabel(card, text="0%", font=F(30, "bold"), text_color=T["primary"]
                                if T["mode"] == "light" else T["text"])
        self.pct.pack(pady=(6, 4))
        self.bar = ctk.CTkProgressBar(card, width=WIDTH - 64, height=10, corner_radius=5, fg_color=T["border"],
                                      progress_color=T["primary"])
        self.bar.set(0)
        self.bar.pack()
        self.step = ctk.CTkLabel(card, text="준비 중…", font=F(12), text_color=T["text"])
        self.step.pack(pady=(12, 0))
        self.detail = ctk.CTkLabel(card, text="", font=F(11), text_color=T["muted"])
        self.detail.pack(pady=(2, 0))

        self.owner = master
        self.geometry(f"{WIDTH}x{HEIGHT}")
        self._set_alpha(0)  # 정중앙에 놓기 전에는 보이지 않게 (자리를 옮기는 모습이 보이지 않도록)
        self.deiconify()
        self.update_idletasks()
        self._place(0)
        self._tick()

    def _place(self, n):
        """정중앙에 놓고 보이게 한다. 창이 아직 화면에 올라오지 않았거나 CTk가 크기를 늦게 바꾸는 경우를 위해
        몇 번 더 맞춘다 (이미 가운데면 움직이지 않음)."""
        if self.closed:
            return
        if _center_on_monitor(self, self.owner) or n >= 3:
            self._set_alpha(1)
            self.lift()
        if n < 5:
            self.after(30 if n == 0 else 100, lambda: self._place(n + 1))

    def _set_alpha(self, value):
        try:
            self.attributes("-alpha", value)
        except tk.TclError:
            pass

    def set(self, value, text=None, count=None, wait=False):
        """value: 0~1 진행률, text: 지금 하는 일, count: (끝낸 건수, 전체 건수), wait: 사용자가 할 일이 있음
        (로그인 등 — 그동안은 Edge 창을 가리지 않도록 맨 위에 두지 않는다)."""
        if self.closed:
            return
        if value is not None:
            self.target = max(self.target, min(1.0, value))
        if text:
            self.step.configure(text=text, text_color=T["danger"] if wait else T["text"])
        self.attributes("-topmost", not wait)
        if not wait:
            self.lift()
        if count:
            done, total = count
            if self.count_start is None:
                self.count_start = (time.time(), done)
            info = f"{done} / {total}건"
            t0, d0 = self.count_start
            if done - d0 >= 3 and done < total:  # 몇 건 처리한 뒤부터 남은 시간을 어림한다
                left = (time.time() - t0) / (done - d0) * (total - done)
                info += f"  ·  남은 시간 약 {self._fmt(left)}"
            self.detail.configure(text=info)
        elif text:
            self.detail.configure(text="창을 닫지 말고 잠시 기다려 주세요." if not wait else "")

    @staticmethod
    def _fmt(sec):
        sec = max(1, int(sec + 0.5))
        return f"{sec}초" if sec < 60 else f"{sec // 60}분 {sec % 60:02d}초"

    def _tick(self):
        """목표값까지 조금씩 다가가며 그린다."""
        if self.closed:
            return
        gap = self.target - self.shown
        if gap > 0.0005:
            self.shown += max(gap * 0.25, 0.004)
            self.shown = min(self.shown, self.target)
            self.bar.set(self.shown)
            self.pct.configure(text=f"{int(self.shown * 100 + 0.0001)}%")
        self.after(30, self._tick)

    def finish(self, then=None, ok=True):
        """100%를 잠깐 보여 준 뒤 닫고 then()을 부른다. 실패면 바로 닫는다."""
        if self.closed:
            return
        if not ok:
            self.close()
            if then:
                then()
            return
        self.target = 1.0
        self.step.configure(text="완료", text_color=T["text"])
        self.detail.configure(text="")

        def wait_full():
            if self.shown < 0.999:
                self.after(30, wait_full)
                return
            self.after(250, lambda: (self.close(), then and then()))

        wait_full()

    def close(self):
        if not self.closed:
            self.closed = True
            self.destroy()
