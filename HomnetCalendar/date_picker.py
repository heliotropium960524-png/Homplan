"""날짜 선택칸과 달력 팝업.

칸마다 위젯을 만들면 느리므로 캔버스 하나에 그린다. 둥근 도형은 캔버스 기본 도형의 계단 현상을 피해
PIL로 크게 그려 줄인 이미지를 쓴다.
"""
import ctypes
import datetime as dt
import tkinter as tk
from ctypes import wintypes

import customtkinter as ctk
from PIL import Image, ImageDraw, ImageTk

from repeat_rule import WEEKDAYS, sun_idx
from theme import FONT, T, F

CELL_W, CELL_H = 50, 46
PAD = 18
HEAD_H, WEEK_H, FOOT_H = 58, 34, 58
WIDTH = PAD * 2 + CELL_W * 7
HEIGHT = PAD + HEAD_H + WEEK_H + CELL_H * 6 + FOOT_H
SATURDAY = "#3F7BD9"


class DatePicker(ctk.CTkButton):
    """누르면 달력이 열리는 날짜 칸."""

    def __init__(self, master, value):
        super().__init__(master, width=108, height=34, corner_radius=8, border_width=1, font=F(13),
                         fg_color=T["card"], hover_color=T["chip"], border_color=T["border"], text_color=T["text"],
                         command=self._open)
        self._listeners = []
        self.set_date(value)

    def get_date(self):
        return self._date

    def set_date(self, value):
        self._date = value
        self.configure(text=f"{value:%Y-%m-%d}  ▾")

    def on_change(self, fn):
        """사용자가 달력에서 날짜를 고르면 fn()을 부른다."""
        self._listeners.append(fn)

    def _open(self):
        CalendarPopup(self)

    def _picked(self, value):
        self.set_date(value)
        for fn in self._listeners:
            fn()


def date_entry(master, value):
    return DatePicker(master, value)


def _work_area(x, y):
    """(x, y)가 있는 모니터의 작업 영역 (왼쪽, 위, 오른쪽, 아래)."""

    class MonitorInfo(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                    ("dwFlags", wintypes.DWORD)]

    user32 = ctypes.WinDLL("user32")  # 전용 사본: 프로그램 전체가 같이 쓰는 windll의 인자 형식을 바꾸지 않게
    user32.MonitorFromPoint.restype = wintypes.HMONITOR
    user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
    user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(MonitorInfo)]
    info = MonitorInfo(cbSize=ctypes.sizeof(MonitorInfo))
    user32.GetMonitorInfoW(user32.MonitorFromPoint(wintypes.POINT(x, y), 2), ctypes.byref(info))
    r = info.rcWork
    return r.left, r.top, r.right, r.bottom


def round_corners(top):
    """Windows 11이면 창 모서리를 둥글게 한다."""
    try:
        hwnd = ctypes.windll.user32.GetParent(top.winfo_id()) or top.winfo_id()
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(ctypes.c_int(2)), 4)
    except (OSError, AttributeError):
        pass


class CalendarPopup:
    def __init__(self, picker):
        self.picker = picker
        self.scale = ctk.ScalingTracker.get_window_scaling(picker)
        self.selected = picker.get_date()
        self.view = self.selected.replace(day=1)  # 보고 있는 달
        self.months = False  # True면 월 선택 화면
        self.hits = []  # (x0, y0, x1, y1, 동작, 마우스를 올렸을 때 이미지)
        self.hover = None
        self.images = {}
        try:
            self.prev_grab = picker.grab_current()  # 반복 설정 창처럼 입력을 잡고 있는 창
        except KeyError:
            self.prev_grab = None

        self.top = top = tk.Toplevel(picker)
        top.withdraw()
        top.overrideredirect(True)
        top.configure(bg=T["border"])
        top.attributes("-topmost", True)
        self.cv = tk.Canvas(top, width=self.px(WIDTH), height=self.px(HEIGHT), bg=T["card"], highlightthickness=0)
        self.cv.pack(padx=1, pady=1)
        self.cv.bind("<Motion>", self._motion)
        self.cv.bind("<Leave>", lambda e: self._set_hover(None))
        top.bind("<Button-1>", self._click)
        top.bind("<MouseWheel>", lambda e: self._step(-1 if e.delta > 0 else 1))
        top.bind("<Escape>", lambda e: self.close())
        top.bind("<FocusOut>", lambda e: top.after(50, self._check_focus))

        self._draw()
        self._place()
        top.deiconify()
        top.update_idletasks()
        round_corners(top)
        top.grab_set()
        top.focus_force()

    def px(self, v):
        return int(v * self.scale)

    def _place(self):
        w, h = self.px(WIDTH) + 2, self.px(HEIGHT) + 2
        p = self.picker
        x, y = p.winfo_rootx(), p.winfo_rooty()
        gap = self.px(6)
        try:
            left, top, right, bottom = _work_area(x, y)
        except (OSError, AttributeError):
            left, top, right, bottom = 0, 0, p.winfo_screenwidth(), p.winfo_screenheight()
        ny = y + p.winfo_height() + gap
        if ny + h > bottom:  # 아래 공간이 모자라면 위로 연다
            ny = y - h - gap
        self.top.geometry(f"+{max(left, min(x, right - w))}+{max(top, ny)}")

    def close(self):
        if self.top is None:
            return
        top, self.top = self.top, None
        top.grab_release()
        top.destroy()
        if self.prev_grab is not None and self.prev_grab.winfo_exists():
            self.prev_grab.grab_set()

    def _check_focus(self):
        if self.top is not None and self.top.focus_displayof() is None:  # 다른 프로그램으로 전환
            self.close()

    # ---------- 그리기 ----------
    def _shape(self, w, h, r, fill=None, outline=None):
        """둥근 사각형 이미지. r이 절반이면 원/알약 모양."""
        key = (w, h, r, fill, outline)
        if key not in self.images:
            ss = 4
            s = (self.px(w) * ss, self.px(h) * ss)
            img = Image.new("RGBA", s, (0, 0, 0, 0))
            ImageDraw.Draw(img).rounded_rectangle((0, 0, s[0] - 1, s[1] - 1), self.px(r) * ss, fill=fill, outline=outline,
                                                  width=max(1, self.px(2)) * ss if outline else 0)
            self.images[key] = ImageTk.PhotoImage(img.resize((self.px(w), self.px(h)), Image.LANCZOS))
        return self.images[key]

    def _text(self, x, y, text, size=14, color=None, bold=False, anchor="center"):
        self.cv.create_text(self.px(x), self.px(y), text=text, anchor=anchor, fill=color or T["text"],
                            font=(FONT, -self.px(size), "bold" if bold else "normal"))

    def _image(self, x, y, img):
        self.cv.create_image(self.px(x), self.px(y), image=img)

    def _hit(self, cx, cy, w, h, action, img):
        self.hits.append((self.px(cx - w / 2), self.px(cy - h / 2), self.px(cx + w / 2), self.px(cy + h / 2),
                          action, img, self.px(cx), self.px(cy)))

    def _nav_button(self, cx, text, action):
        cy = PAD + HEAD_H / 2 - 8
        self._text(cx, cy, text, 19, T["muted"])
        self._hit(cx, cy, 36, 36, action, self._shape(36, 36, 18, T["chip"]))

    def _draw(self):
        self.cv.delete("all")
        self.hits = []
        self.hover = None
        y = PAD + HEAD_H / 2 - 8
        if self.months:
            self._nav_button(PAD + 18, "‹", lambda: self._step(-12))
            self._nav_button(WIDTH - PAD - 18, "›", lambda: self._step(12))
            title = f"{self.view.year}년"
            action = self._to_days
        else:
            self._nav_button(PAD + 18, "«", lambda: self._step(-12))
            self._nav_button(PAD + 56, "‹", lambda: self._step(-1))
            self._nav_button(WIDTH - PAD - 56, "›", lambda: self._step(1))
            self._nav_button(WIDTH - PAD - 18, "»", lambda: self._step(12))
            title = f"{self.view.year}년 {self.view.month}월"
            action = self._to_months
        self._text(WIDTH / 2, y, title, 18, bold=True)
        self._hit(WIDTH / 2, y, 150, 40, action, self._shape(150, 40, 10, T["chip"]))
        if self.months:
            self._draw_months()
        else:
            self._draw_days()
        self._draw_footer()

    def _draw_days(self):
        top = PAD + HEAD_H
        for i, name in enumerate(WEEKDAYS):
            color = T["danger"] if i == 0 else SATURDAY if i == 6 else T["muted"]
            self._text(PAD + CELL_W * (i + 0.5), top + WEEK_H / 2 - 2, name, 13, color, bold=True)
        today = dt.date.today()
        d0 = self.view - dt.timedelta(days=sun_idx(self.view))
        size = min(CELL_W, CELL_H) - 4
        for n in range(42):
            d = d0 + dt.timedelta(days=n)
            cx = PAD + CELL_W * (n % 7 + 0.5)
            cy = top + WEEK_H + CELL_H * (n // 7 + 0.5)
            same_month = d.month == self.view.month
            color = T["danger"] if n % 7 == 0 else SATURDAY if n % 7 == 6 else T["text"]
            if not same_month:
                color = T["muted"]
            chosen = d == self.selected
            if chosen:
                self._image(cx, cy, self._shape(size, size, size // 2, T["primary"]))
            elif d == today:
                self._image(cx, cy, self._shape(size, size, size // 2, None, T["accent"]))
            self._text(cx, cy, str(d.day), 15, "#FFFFFF" if chosen else color, bold=chosen or d == today)
            hover = None if chosen else self._shape(size, size, size // 2, T["chip"])
            self._hit(cx, cy, CELL_W, CELL_H, lambda v=d: self._choose(v), hover)

    def _draw_months(self):
        top = PAD + HEAD_H
        area = WEEK_H + CELL_H * 6
        w, h = (WIDTH - PAD * 2) / 3, area / 4
        sel = self.selected
        for n in range(12):
            cx, cy = PAD + w * (n % 3 + 0.5), top + h * (n // 3 + 0.5)
            chosen = (sel.year, sel.month) == (self.view.year, n + 1)
            pw, ph = int(w) - 12, int(h) - 18
            if chosen:
                self._image(cx, cy, self._shape(pw, ph, 12, T["primary"]))
            self._text(cx, cy, f"{n + 1}월", 15, "#FFFFFF" if chosen else None, bold=chosen)
            self._hit(cx, cy, w, h, lambda m=n + 1: self._pick_month(m),
                      None if chosen else self._shape(pw, ph, 12, T["chip"]))

    def _draw_footer(self):
        cy = HEIGHT - FOOT_H / 2 - 4
        today = dt.date.today()
        self._text(PAD + 6, cy, f"선택: {self.selected:%Y-%m-%d}", 13, T["muted"], anchor="w")
        cx = WIDTH - PAD - 44
        self._image(cx, cy, self._shape(88, 36, 18, T["chip"]))
        self._text(cx, cy, "오늘", 13, T["primary"] if T["mode"] == "light" else T["text"], bold=True)
        self._hit(cx, cy, 88, 36, lambda: self._choose(today), None)

    # ---------- 동작 ----------
    def _step(self, months):
        m = self.view.year * 12 + self.view.month - 1 + months
        self.view = dt.date(m // 12, m % 12 + 1, 1)
        self._draw()
        return "break"

    def _to_months(self):
        self.months = True
        self._draw()

    def _to_days(self):
        self.months = False
        self._draw()

    def _pick_month(self, month):
        self.view = self.view.replace(month=month)
        self._to_days()

    def _choose(self, value):
        picker = self.picker
        self.close()
        picker._picked(value)

    def _find(self, x, y):
        for hit in self.hits:
            if hit[0] <= x < hit[2] and hit[1] <= y < hit[3]:
                return hit
        return None

    def _set_hover(self, hit):
        if hit is self.hover:
            return
        self.hover = hit
        self.cv.delete("hover")
        self.cv.configure(cursor="hand2" if hit else "")
        if hit and hit[5]:
            self.cv.create_image(hit[6], hit[7], image=hit[5], tags="hover")
            self.cv.tag_lower("hover")

    def _motion(self, e):
        self._set_hover(self._find(e.x, e.y))

    def _click(self, e):
        x, y = e.x_root - self.cv.winfo_rootx(), e.y_root - self.cv.winfo_rooty()
        if not (0 <= x < self.cv.winfo_width() and 0 <= y < self.cv.winfo_height()):
            self.close()  # 달력 바깥을 누르면 닫는다
            return
        hit = self._find(x, y)
        if hit:
            hit[4]()
            if self.top is not None:
                self._set_hover(self._find(x, y))
