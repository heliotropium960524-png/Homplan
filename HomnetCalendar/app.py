"""홈플랜(Homplan) — GUI."""
import calendar
import ctypes
import datetime as dt
import os
import queue
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import customtkinter as ctk
from PIL import Image

try:
    from tkinterdnd2 import DND_FILES, TkinterDnD
except ImportError:  # 드래그 앤 드롭 없이도 동작
    TkinterDnD = None

import excel_io
import repeat_rule
import storage
import theme
import workday
from automation import HomnetBot
from calendar_view import CalendarView
from date_picker import date_entry
from progress_dialog import ProgressDialog
from repeat_dialog import RepeatDialog
from scroll_area import ScrollArea
from settings_dialog import SettingsDialog
from theme import FONT, T, F, chip
from title_bar import TitleBar
from tree_columns import FitColumns
from version import APP_VERSION

APP_TITLE = "홈플랜(Homplan)"
PAGES = (("upload", "📤  일정 업로드"), ("preview", "📅  캘린더 미리보기"), ("delete", "🗑  일정 삭제"))
LIST_FONT = (FONT, 13)
LIST_HEAD_FONT = (FONT, 12, "bold")
# 열 이름: (가장 긴 내용의 예, 남는 폭을 나눠 가질 비율 — 0이면 폭 고정)
UP_COLUMNS = {"선택": ("☑", 0), "시작일": ("2026-12-31", 1), "시간": ("00:00~00:00", 1), "제목": ("가" * 14, 6),
              "캘린더": ("임직원", 2), "주기": ("12개월", 1), "반복": ("매분기 31일 · 기간 끝까지", 3), "등록": ("999건", 1)}
DEL_COLUMNS = {"선택": ("☑", 0), "날짜": ("2026-12-31", 1), "시간": ("00:00~00:00", 1), "제목": ("가" * 14, 6),
               "캘린더": ("임직원", 2), "주기": ("12개월", 1), "반복": ("반복", 1)}
LEFT_FULL = 640  # 왼쪽 열 전체가 들어가는 높이. 이보다 낮으면 파일 칸을 줄이고 미리보기 버튼을 뺀다
LEFT_COMPACT = 552  # 줄인 왼쪽 열과 로고가 함께 들어가는 높이. 이보다 낮으면 로고를 뺀다
_DnDBase = TkinterDnD.DnDWrapper if TkinterDnD else object


class Card(ctk.CTkFrame):
    def __init__(self, master, step=None, title="", sub=None, **kw):
        super().__init__(master, fg_color=T["card"], corner_radius=14, border_width=1, border_color=T["border"], **kw)
        head = ctk.CTkFrame(self, fg_color="transparent")
        head.pack(fill="x", padx=18, pady=(14, 8))
        if step:
            ctk.CTkLabel(head, text=str(step), width=24, height=24, corner_radius=12, fg_color=T["accent"],
                         text_color=T["on_accent"], font=F(12, "bold")).pack(side="left", padx=(0, 10))
        ctk.CTkLabel(head, text=title, font=F(15, "bold"), text_color=T["text"]).pack(side="left")
        if sub:
            ctk.CTkLabel(head, text=sub, font=F(11), text_color=T["muted"]).pack(side="left", padx=(10, 0))
        self.head = head
        self.body = ctk.CTkFrame(self, fg_color="transparent")
        self.body.pack(fill="both", expand=True, padx=18, pady=(0, 16))


def auto_wrap(label):
    """라벨 폭이 바뀌면 줄바꿈 폭도 맞춰서 글자가 잘리지 않게 한다."""
    def fit(event):
        wrap = max(60, int(event.width / ctk.ScalingTracker.get_widget_scaling(label)) - 8)
        if wrap != label.cget("wraplength"):
            label.configure(wraplength=wrap)
    tk.Misc.bind(label, "<Configure>", fit, add="+")


def make_tree(master, columns, height=5, selectmode="browse"):
    frame =ctk.CTkFrame(master, fg_color=T["card"], corner_radius=10, border_width=1, border_color=T["border"])
    tree = ttk.Treeview(frame, columns=columns, show="headings", height=height, style="H.Treeview",
                        selectmode=selectmode)
    for c in columns:
        tree.heading(c, text=c)
        tree.column(c, anchor="w" if c == "제목" else "center")
    sb =ctk.CTkScrollbar(frame, command=tree.yview, button_color=T["border"], button_hover_color=T["muted"])
    tree.configure(yscrollcommand=sb.set)
    sb.pack(side="right", fill="y", pady=4, padx=(0, 2))  # 열 폭 합계만큼 넓어지는 목록보다 먼저 자리를 잡는다
    tree.pack(side="left", fill="both", expand=True, padx=(4, 0), pady=4)
    tree.tag_configure("odd", background=T["row_odd"])
    tree.tag_configure("checked", background=T["row_checked"])
    return frame, tree


class App(ctk.CTk, _DnDBase):
    def __init__(self):
        theme.set_theme(storage.load_config().get("theme"))
        super().__init__()
        self.dnd = False
        if TkinterDnD:
            try:
                self.TkdndVersion = TkinterDnD._require(self)
                self.dnd = True
            except Exception:  # noqa: BLE001
                pass
        self.title(f"{APP_TITLE} v{APP_VERSION}")
        self.geometry("1180x840")
        self.minsize(1100, 700)
        self.icon_path = excel_io.resource_path("assets", "app.ico")
        if not os.path.exists(self.icon_path):
            self.icon_path = None
        if self.icon_path:
            self.after(250, self._set_icon)  # CTk가 기본 아이콘을 덮어쓴 뒤에 설정

        self.events = queue.Queue()
        self.bot = HomnetBot(storage.PROFILE_DIR, self._log_threadsafe, storage.get_auto_login,
                             progress=lambda *a, **k: self.events.put(("progress", (a, k))))
        self.progress_dlg = None
        self.busy = False
        self.excel_path = None
        self.preview = []
        self.rules = {}  # 엑셀 행 번호 → 프로그램에서 정한 반복 규칙 (None = 반복 없음)
        self.up_checked = set()  # 업로드 목록에서 체크한 엑셀 행 번호 (반복 설정·선택 삭제 대상)
        self.excluded = set()  # 업로드 목록에서 뺀 엑셀 행 번호 (업로드하지 않음)
        self.moves = {}  # 엑셀 행 번호 → {원래 날짜: 캘린더 미리보기에서 옮긴 날짜}
        self.move_history = []  # 되돌리기용: 한 번에 옮긴 회차들 [(행, 원래 날짜, 옮기기 전 날짜 또는 None), ...]
        self.cal_msg = ""  # 캘린더 미리보기의 마지막 옮기기 결과
        self.site_index = None  # 중복 확인용 홈넷 내 일정 {제목: {시작일}} (엑셀을 불러올 때 조회, 미리보기에는 안 씀)
        self.site_range = None  # 그 일정을 조회한 범위
        self.site_state = "idle"  # idle / loading / ready / failed
        self.n_hidden = 0  # 모든 회차가 중복이라 목록에서 숨긴 일정 수
        self.dups = []  # 업로드에서 뺀 중복 회차 [(날짜, 제목, 이유)]
        self._dup_notified = None
        self.holiday_trims = []  # 휴일을 빼고 나눠 올리는 여러 날 회차 [(제목, 시작일, 종료일, 영업일 구간)]
        self._holiday_notified = None
        self.up_sort = None  # 업로드 목록 정렬 (열 이름, 내림차순 여부)
        self.del_sort = None  # 삭제 목록 정렬
        self.del_items = []
        self.checked = set()
        self.log_lines = []
        self.log_open = False
        self.page = "upload"
        self.cal_month = None  # 미리보기 달력에서 보고 있던 달
        self.site_rows = None  # 캘린더 미리보기용 홈넷 내 일정 (넓은 범위를 한 번에 불러 둠)
        self.site_loaded = None  # 그 일정을 불러온 범위 (시작일, 종료일)
        self.site_failed = False  # 불러오기 실패 (달을 넘길 때마다 다시 시도하지 않음)
        self.show_site = False

        self._build()
        self.after(100, self._pump)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _set_icon(self):
        """Tk는 작은 그림을 늘려 쓰므로 큰 아이콘(작업 표시줄)과 작은 아이콘(제목 표시줄)을 직접 지정한다."""
        self.iconbitmap(self.icon_path)
        user32 = ctypes.WinDLL("user32")
        user32.GetParent.restype = user32.LoadImageW.restype = ctypes.c_void_p
        user32.GetParent.argtypes = [ctypes.c_void_p]
        user32.LoadImageW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_uint, ctypes.c_int, ctypes.c_int,
                                      ctypes.c_uint]
        user32.SendMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p]
        hwnd = user32.GetParent(self.winfo_id())
        for kind, metric in ((1, 11), (0, 49)):  # ICON_BIG·SM_CXICON, ICON_SMALL·SM_CXSMICON
            size = user32.GetSystemMetrics(metric)
            icon = user32.LoadImageW(None, self.icon_path, 1, size, size, 0x10)  # IMAGE_ICON, LR_LOADFROMFILE
            user32.SendMessageW(hwnd, 0x80, kind, icon)  # WM_SETICON

    # ---------- 레이아웃 ----------
    def _build(self):
        self.content = None
        # 캘린더·삭제 화면은 처음 열 때 만든다 (시작과 테마 변경이 빨라짐). 만들기 전에는 None
        self.calendar = self.site_btn = self.del_btn = self.search_btn = None
        self.configure(fg_color=T["bg"])
        self._style()
        self._header()
        self._nav()
        self._log_bar()  # 하단 고정
        self.content = ctk.CTkFrame(self, fg_color="transparent")
        self.content.pack(fill="both", expand=True, padx=22, pady=(16, 10))
        self.content.grid_rowconfigure(0, weight=1)
        self.content.grid_columnconfigure(0, weight=1)
        self.pages, self.builders = {}, {}
        for key, builder in (("upload", self._upload_page), ("preview", self._preview_page),
                             ("delete", self._delete_page)):
            f = ctk.CTkFrame(self.content, fg_color="transparent")
            f.grid(row=0, column=0, sticky="nsew")
            self.pages[key] = f
            self.builders[key] = builder
        self._ensure_page("upload")
        self.refresh_preview()
        self.show_page(self.page)
        if self.dnd:
            self.after(200, self._register_drop)
        # 첫 화면을 먼저 보여 주고, 나머지 화면은 잠시 뒤 미리 만들어 처음 열 때 기다리지 않게 한다
        self.after(700, lambda: self._ensure_page("preview"))
        self.after(1100, lambda: self._ensure_page("delete"))

    def _ensure_page(self, key):
        """화면을 아직 만들지 않았으면 만든다."""
        if not self.pages[key].winfo_exists():  # 테마 변경으로 지운 화면 (예약해 둔 미리 만들기)
            return
        builder = self.builders.pop(key, None)
        if not builder:
            return
        builder(self.pages[key])
        if key == "delete":
            pending = getattr(self, "_pending_delete", None)  # 테마를 바꾸기 전 삭제 화면 상태
            if pending:
                for w, d in zip((self.del_from, self.del_to), pending["dates"]):
                    w.set_date(d)
                self.repeat_all.set(pending["repeat_all"])
                self.del_titles.set_text(pending["del_q"])
                self._pending_delete = None
            if self.del_items:
                self._render_del()
        if self.busy:
            self._set_busy(True, self.status.cget("text").lstrip("● ").strip())
        if self.dnd and "upload" not in self.builders:
            self.after(50, lambda: self._register_drop(self.pages[key]))

    def _style(self):
        st = ttk.Style(self)
        st.theme_use("clam")
        scale = ctk.ScalingTracker.get_window_scaling(self)
        st.configure("H.Treeview", font=LIST_FONT, rowheight=int(34 * scale), background=T["card"],
                     fieldbackground=T["card"], foreground=T["text"], borderwidth=0,
                     bordercolor=T["card"], lightcolor=T["card"], darkcolor=T["card"])
        st.configure("H.Treeview.Heading", font=LIST_HEAD_FONT, background=T["bg"], foreground=T["muted"],
                     relief="flat", padding=int(7 * scale), bordercolor=T["bg"], lightcolor=T["bg"],
                     darkcolor=T["bg"])
        st.map("H.Treeview", background=[("selected", T["row_sel"])], foreground=[("selected", T["text"])])
        st.map("H.Treeview.Heading", background=[("active", T["border"])])
        st.layout("H.Treeview", [("Treeview.treearea", {"sticky": "nswe"})])  # 바깥 테두리 없앰

    def _header(self):
        bar = ctk.CTkFrame(self, fg_color=T["header"], corner_radius=0, height=72)
        bar.pack(fill="x")
        bar.pack_propagate(False)
        icon_path = excel_io.resource_path("assets", "app_icon.png")
        if os.path.exists(icon_path):
            img = Image.open(icon_path)
            self._app_icon = ctk.CTkImage(light_image=img, dark_image=img, size=(50, 50))
            ctk.CTkLabel(bar, image=self._app_icon, text="").pack(side="left", padx=(22, 14))
        left = ctk.CTkFrame(bar, fg_color="transparent")
        left.pack(side="left")
        ctk.CTkLabel(left, text=APP_TITLE, font=F(19, "bold"), text_color=T["header_text"], height=26).pack(anchor="w")
        ctk.CTkLabel(left, text="홈넷(homnet) 임직원 일정 통합관리 프로그램", font=F(12),
                     text_color=T["header_sub"], height=18).pack(anchor="w")
        self.settings_btn = ctk.CTkButton(bar, text="⚙", width=36, height=36, corner_radius=18, font=F(18),
                                          fg_color="transparent", hover_color=T["primary_hover"],
                                          text_color=T["header_text"], command=self.open_settings)
        self.settings_btn.pack(side="right", padx=(4, 18))
        self.status = ctk.CTkLabel(bar, text="●  대기 중", font=F(12, "bold"), text_color="white",
                                   fg_color=T["status_idle"], corner_radius=14, width=118, height=30)
        self.status.pack(side="right", padx=4)

    def _nav(self):
        """상단 메뉴 (일정 업로드 / 캘린더 미리보기 / 일정 삭제)"""
        bar = ctk.CTkFrame(self, fg_color=T["card"], corner_radius=0, height=50)
        bar.pack(fill="x")
        bar.pack_propagate(False)
        ctk.CTkFrame(self, fg_color=T["border"], corner_radius=0, height=1).pack(fill="x")
        self.nav_btns = {}
        for key, label in PAGES:
            wrap = ctk.CTkFrame(bar, fg_color="transparent")
            wrap.pack(side="left", padx=(22 if key == "upload" else 4, 0), fill="y")
            b = ctk.CTkButton(wrap, text=label, height=38, corner_radius=8, font=F(14, "bold"), fg_color="transparent",
                              hover_color=T["chip"], command=lambda k=key: self.show_page(k))
            b.pack(side="top", pady=(6, 0), padx=2)
            line = ctk.CTkFrame(wrap, height=3, corner_radius=2, fg_color="transparent")
            line.pack(side="bottom", fill="x", padx=6)
            self.nav_btns[key] = (b, line)
        self.nav_hint = ctk.CTkLabel(bar, text="", font=F(11), text_color=T["muted"])
        self.nav_hint.pack(side="right", padx=22)

    def show_page(self, key):
        self._ensure_page(key)
        self.page = key
        for k, (b, line) in self.nav_btns.items():
            on = k == key
            b.configure(text_color=(T["primary"] if T["mode"] == "light" else T["text"]) if on else T["muted"])
            line.configure(fg_color=T["primary"] if on else "transparent")
        self.pages[key].tkraise()
        hints = {"upload": "엑셀 파일을 창으로 끌어다 놓아도 됩니다" if self.dnd else "",
                 "preview": "업로드할 일정을 달력으로 미리 확인합니다",
                 "delete": "홈넷에서 내가 작성한 일정만 찾아 지웁니다"}
        self.nav_hint.configure(text=hints[key])
        if key == "preview":
            self.refresh_calendar(jump=self.cal_month is None)

    # ----- 업로드 화면 -----
    def _upload_page(self, page):
        page.grid_columnconfigure(1, weight=1)
        page.grid_rowconfigure(0, weight=1)
        area = self.left_area = ScrollArea(page, width=280)
        area.grid(row=0, column=0, sticky="ns", padx=(0, 2))
        left = area.body

        c1 = Card(left, 1, "엑셀 파일")
        c1.pack(fill="x", pady=(0, 12))
        self.drop = ctk.CTkFrame(c1.body, fg_color=T["chip"], corner_radius=12, border_width=2,
                                 border_color=T["border"], height=112)
        self.drop.pack(fill="x")
        self.drop.pack_propagate(False)
        self.drop_icon = ctk.CTkLabel(self.drop, text="📂", font=F(28))
        self.drop_icon.pack(pady=(8, 0))
        self.drop_title = ctk.CTkLabel(self.drop, text="", font=F(13, "bold"), text_color=T["text"])
        self.drop_title.pack()
        self.drop_sub = ctk.CTkLabel(self.drop, text="", font=F(11), text_color=T["muted"])
        self.drop_sub.pack()
        for w in (self.drop, self.drop_icon, self.drop_title, self.drop_sub):
            w.bind("<Button-1>", lambda e: self.pick_file())
            w.configure(cursor="hand2")
        self.file_del_btn = ctk.CTkButton(self.drop, text="🗑 파일 삭제", width=86, height=26, corner_radius=13,
                                          font=F(11, "bold"), fg_color=T["row_checked"], text_color=T["danger"],
                                          hover_color=T["border"], command=self.remove_file)
        self._show_file()
        row = ctk.CTkFrame(c1.body, fg_color="transparent")
        row.pack(fill="x", pady=(10, 0))
        ctk.CTkLabel(row, text="양식이 없나요?", font=F(12), text_color=T["muted"]).pack(side="left")
        self._btn(row, "📥 양식 다운로드", self.download_template, outline=True, height=30, size=12,
                  width=130).pack(side="right")

        c2 = Card(left, 2, "업로드 기간", sub="시작일 기준")
        c2.pack(fill="x", pady=(0, 12))
        row = ctk.CTkFrame(c2.body, fg_color="transparent")
        row.pack(fill="x")
        today = dt.date.today()
        self.up_from = date_entry(row, today.replace(month=1, day=1))
        self.up_from.pack(side="left")
        ctk.CTkLabel(row, text=" ~ ", font=F(13, "bold"), text_color=T["muted"]).pack(side="left", padx=4)
        self.up_to = date_entry(row, today.replace(month=12, day=31))
        self.up_to.pack(side="left")
        for w in (self.up_from, self.up_to):
            w.on_change(self._period_changed)
        quick = ctk.CTkFrame(c2.body, fg_color="transparent")
        quick.pack(fill="x", pady=(10, 0))
        quick_btns = (("이번 달", self._this_month), ("다음 달", self._next_month),
                      ("이번 해", lambda: self._year(0)), ("다음 해", lambda: self._year(1)))
        for i, (label, fn) in enumerate(quick_btns):  # 네 버튼이 줄 폭을 똑같이 나눠 쓴다 (왼쪽 열이 좁아 잘리지 않게)
            quick.grid_columnconfigure(i, weight=1, uniform="q")
            chip(quick, label, fn, width=20, corner_radius=8).grid(row=0, column=i, sticky="ew",
                                                                  padx=(0 if i == 0 else 4, 0))

        c3 = Card(left, 3, "업로드")
        c3.pack(fill="x")
        self.up_summary = ctk.CTkLabel(c3.body, text="", font=F(12), text_color=T["muted"], anchor="w",
                                       justify="left", wraplength=240)
        self.up_summary.pack(fill="x", pady=(0, 10))
        self.up_btn = self._btn(c3.body, "▶   업로드 실행", self.run_upload, height=46, size=15)
        self.up_btn.pack(fill="x")
        self.up_cal_btn = self._btn(c3.body, "📅  캘린더로 미리보기", lambda: self.show_page("preview"), outline=True,
                                    height=34, size=12)
        self.up_cal_btn.pack(fill="x", pady=(8, 0))
        self.logo_band = self._company_logo(area.foot)
        self.left_compact, self.left_logo = False, True
        area.canvas.bind("<Configure>", self._fit_left, add="+")

        right = Card(page, None, "업로드할 일정")
        right.grid(row=0, column=1, sticky="nsew")
        ctk.CTkButton(right.head, text="🔁 반복 설정", width=104, height=30, font=F(12, "bold"), fg_color=T["primary"],
                      hover_color=T["primary_hover"], text_color="white", corner_radius=15,
                      command=self.edit_repeat).pack(side="right")
        chip(right.head, "반복 해제", self.clear_repeat).pack(side="right", padx=6)
        info = ctk.CTkFrame(right.body, fg_color="transparent")
        info.pack(fill="x", pady=(0, 8))
        ctk.CTkButton(info, text="🗑 선택 삭제", width=96, height=26, corner_radius=13, font=F(11, "bold"),
                      fg_color=T["row_checked"], text_color=T["danger"], hover_color=T["border"],
                      command=self.exclude_checked).pack(side="right")
        chip(info, "선택 해제", lambda: self._up_check_all(False)).pack(side="right", padx=6)
        chip(info, "전체 선택", lambda: self._up_check_all(True)).pack(side="right")
        self.restore_btn = chip(info, "", self.restore_excluded, width=110)
        self.year_btn = chip(info, "", self._fit_file_years, width=130)
        self.preview_info = ctk.CTkLabel(info, text="", font=F(12), text_color=T["muted"], anchor="w", justify="left")
        self.preview_info.pack(side="left", fill="x", expand=True, padx=(0, 8))  # 버튼을 먼저 놓아 좁아져도 버튼은 잘리지 않는다
        auto_wrap(self.preview_info)
        self.up_titles = TitleBar(right.body, self._up_check_title)
        self.up_titles.pack(fill="x", pady=(0, 8))
        hint = ctk.CTkLabel(right.body, text="💡 행을 클릭하거나 제목으로 일정을 선택한 뒤 [반복 설정]으로 반복을 넣거나 [선택 삭제]로 "
                                             "업로드에서 뺄 수 있어요. 업로드는 목록에 남은 일정을 모두 올립니다.\n"
                                             "머리글을 더블클릭하면 정렬되고, 머리글 경계를 끌면 열 폭이 바뀝니다.",
                            font=F(11), text_color=T["muted"], anchor="w", justify="left")
        hint.pack(side="bottom", fill="x", pady=(8, 0))  # 창이 낮아지면 안내문 대신 목록이 줄어든다
        auto_wrap(hint)
        frame, self.up_tree = make_tree(right.body, tuple(UP_COLUMNS), selectmode="none")
        frame.pack(fill="both", expand=True)
        self.up_tree.tag_configure("repeat", foreground=T["primary"] if T["mode"] == "light" else T["accent_text"])
        self.up_tree.tag_configure("checked_up", background=T["row_sel"])
        self.up_tree.bind("<ButtonRelease-1>", self._up_toggle_row)
        self.up_tree.bind("<Double-Button-1>", self._up_sort_by)
        FitColumns(self.up_tree, "upload", UP_COLUMNS, LIST_FONT, LIST_HEAD_FONT)

    def _company_logo(self, master):
        """회사 로고. 글자가 검은색이라 어두운 테마에서도 보이도록 흰 바탕에 올린다."""
        logo_path = excel_io.resource_path("assets", "logo.png")
        if not os.path.exists(logo_path):
            return None
        img = Image.open(logo_path)
        h = 30
        self._logo = ctk.CTkImage(light_image=img, dark_image=img, size=(int(img.width * h / img.height), h))
        band = ctk.CTkFrame(master, fg_color="#FFFFFF", corner_radius=14, border_width=1, border_color=T["border"])
        band.pack(side="bottom", fill="x", pady=(12, 0))
        ctk.CTkLabel(band, image=self._logo, text="").pack(pady=7)
        return band

    def _fit_left(self, event):
        """창이 낮으면 왼쪽 열을 줄여 업로드 실행 버튼까지 한 화면에 보이게 한다. 더 낮으면 스크롤바가 나타난다."""
        height = event.height / ctk.ScalingTracker.get_widget_scaling(self)
        compact, logo = height < LEFT_FULL, height >= LEFT_COMPACT
        if (compact, logo) != (self.left_compact, self.left_logo):
            self.after(30, self.left_area._fit)  # 높이가 바뀐 뒤 내용 영역을 다시 맞춘다 (로고가 아래로 밀리지 않게)
        if compact != self.left_compact:
            self.left_compact = compact
            self.drop.configure(height=72 if compact else 112)
            self.drop_title.pack_configure(pady=(10, 0) if compact else 0)
            if compact:
                self.drop_icon.pack_forget()
                self.up_cal_btn.pack_forget()
            else:
                self.drop_icon.pack(pady=(8, 0), before=self.drop_title)
                self.up_cal_btn.pack(fill="x", pady=(8, 0))
        if logo != self.left_logo and self.logo_band:
            self.left_logo = logo
            if logo:
                self.logo_band.pack(side="bottom", fill="x", pady=(12, 0))
            else:
                self.logo_band.pack_forget()
                self.left_area.foot.configure(height=1)  # 자식이 없어져도 Tk는 높이를 스스로 줄이지 않는다

    # ----- 미리보기 화면 -----
    def _preview_page(self, page):
        top = ctk.CTkFrame(page, fg_color="transparent")
        top.pack(fill="x", pady=(0, 10))
        self.cal_info = ctk.CTkLabel(top, text="", font=F(13, "bold"), text_color=T["text"])
        self.cal_info.pack(side="left")
        self.site_var = tk.BooleanVar(value=self.show_site)
        self.site_btn = self._btn(top, "↻ 새로고침", self.reload_site, outline=True, height=30, size=12, width=96)
        self.site_btn.pack(side="right")
        ctk.CTkSwitch(top, text="홈넷에 등록된 내 일정도 함께 보기", variable=self.site_var, font=F(12),
                      text_color=T["text"], progress_color=T["accent"], button_color=T["card"],
                      button_hover_color=T["chip"], fg_color=T["border"],
                      command=self._toggle_site).pack(side="right", padx=12)
        bar = ctk.CTkFrame(page, fg_color="transparent")  # 끌어서 옮긴 결과와 되돌리기
        bar.pack(fill="x", pady=(0, 8))
        self.cal_msg_label = ctk.CTkLabel(bar, text="", font=F(12), text_color=T["primary"], anchor="w")
        self.cal_msg_label.pack(side="left", fill="x", expand=True)
        self.reset_moves_btn = chip(bar, "", self._reset_moves, width=150)
        self.undo_move_btn = chip(bar, "↩ 되돌리기", self._undo_move, width=96)
        self.calendar = CalendarView(page, on_month=self._on_cal_month, on_move=self._move_plan,
                                     on_restore=self._restore_plan)
        self.calendar.pack(fill="both", expand=True)

    # ----- 삭제 화면 -----
    def _delete_page(self, page):
        page.grid_columnconfigure(0, weight=1)
        page.grid_rowconfigure(1, weight=1)
        top = Card(page, 1, "삭제할 기간 조회")
        top.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        row = ctk.CTkFrame(top.body, fg_color="transparent")
        row.pack(fill="x")
        today = dt.date.today()
        self.del_from = date_entry(row, today.replace(day=1))
        self.del_from.pack(side="left")
        ctk.CTkLabel(row, text=" ~ ", font=F(13, "bold"), text_color=T["muted"]).pack(side="left", padx=4)
        self.del_to = date_entry(row, today + dt.timedelta(days=60))
        self.del_to.pack(side="left")
        self.search_btn = self._btn(row, "🔍  내가 등록한 일정 조회", self.search_deletable, width=210)
        self.search_btn.pack(side="left", padx=(16, 0))
        self.repeat_all = tk.BooleanVar(value=False)
        ctk.CTkCheckBox(row, text="반복 일정은 반복 전체 삭제", variable=self.repeat_all, font=F(12),
                        text_color=T["text"], fg_color=T["danger"], hover_color=T["danger_hover"],
                        border_color=T["border"], checkbox_width=20, checkbox_height=20).pack(side="right")

        lst = Card(page, 2, "삭제할 일정 선택")
        lst.grid(row=1, column=0, sticky="nsew")
        chip(lst.head, "선택 해제", lambda: self._check_all(False)).pack(side="right")
        chip(lst.head, "전체 선택", lambda: self._check_all(True)).pack(side="right", padx=6)
        self.del_info = ctk.CTkLabel(lst.body, text="기간을 정하고 조회하세요. 행을 클릭하면 선택/해제됩니다.",
                                     font=F(12), text_color=T["muted"], anchor="w")
        self.del_info.pack(fill="x", pady=(0, 8))
        self.del_titles = TitleBar(lst.body, self._del_check_title)
        self.del_titles.pack(fill="x", pady=(0, 8))
        self.del_btn = self._btn(lst.body, "🗑   선택한 일정 삭제", self.run_delete, height=46, size=15, danger=True)
        self.del_btn.pack(side="bottom", fill="x", pady=(12, 0))
        frame, self.del_tree = make_tree(lst.body, tuple(DEL_COLUMNS))
        frame.pack(fill="both", expand=True)
        self.del_tree.bind("<ButtonRelease-1>", self._toggle_row)
        self.del_tree.bind("<Double-Button-1>", self._del_sort_by)
        FitColumns(self.del_tree, "delete", DEL_COLUMNS, LIST_FONT, LIST_HEAD_FONT)

    # ----- 하단 진행 기록 -----
    def _log_bar(self):
        bar = ctk.CTkFrame(self, fg_color=T["card"], corner_radius=0, height=36)
        bar.pack(side="bottom", fill="x")
        bar.pack_propagate(False)
        ctk.CTkFrame(self, fg_color=T["border"], corner_radius=0, height=1).pack(side="bottom", fill="x")
        self.log_last = ctk.CTkLabel(bar, text="", font=F(11), text_color=T["muted"], anchor="w")
        self.log_last.pack(side="left", fill="x", expand=True, padx=22)
        self.log_toggle = ctk.CTkButton(bar, text="", width=120, height=26, corner_radius=13, font=F(11, "bold"),
                                        fg_color=T["chip"], text_color=T["text"], hover_color=T["border"],
                                        command=self._toggle_log)
        self.log_toggle.pack(side="right", padx=18)
        self.log_drawer = ctk.CTkFrame(self, fg_color=T["card"], corner_radius=0)
        self.log_box = ctk.CTkTextbox(self.log_drawer, height=130, font=F(11), fg_color=T["bg"], text_color=T["text"],
                                      border_width=0, corner_radius=8)
        self.log_box.pack(fill="both", expand=True, padx=22, pady=(10, 8))
        self.log_box.insert("end", "".join(line + "\n" for line in self.log_lines))
        self.log_box.see("end")
        self.log_box.configure(state="disabled")
        self._update_log_bar()

    def _toggle_log(self):
        self.log_open = not self.log_open
        self._update_log_bar()

    def _update_log_bar(self):
        last = self.log_lines[-1] if self.log_lines else "준비되었습니다."
        self.log_last.configure(text="●  " + (last if len(last) <= 110 else last[:108] + "…"))
        self.log_toggle.configure(text=("▾ 진행 기록 닫기" if self.log_open else f"▴ 진행 기록 {len(self.log_lines)}"))
        if self.log_open:
            self.log_drawer.pack(side="bottom", fill="x", before=self.content)
        else:
            self.log_drawer.pack_forget()

    def _btn(self, master, text, cmd, outline=False, danger=False, height=36, size=13, width=None):
        kw = dict(text=text, command=cmd, height=height, corner_radius=10, font=F(size, "bold"))
        if width:
            kw["width"] = width
        if outline:
            kw.update(fg_color=T["card"], text_color=T["primary"] if T["mode"] == "light" else T["text"],
                      border_width=2, border_color=T["primary"], hover_color=T["chip"])
        elif danger:
            kw.update(fg_color=T["danger"], hover_color=T["danger_hover"], text_color="white")
        else:
            kw.update(fg_color=T["primary"], hover_color=T["primary_hover"], text_color="white")
        return ctk.CTkButton(master, **kw)

    # ---------- 드래그 앤 드롭 ----------
    def _register_drop(self, root=None):
        """창 안 어디에 엑셀을 놓아도 받도록 모든 위젯을 드롭 대상으로 등록한다. (나중에 만든 화면은 root만)"""
        if root is not None and not root.winfo_exists():
            return
        def walk(w):
            try:
                w.drop_target_register(DND_FILES)
                w.dnd_bind("<<DropEnter>>", self._drop_enter)
                w.dnd_bind("<<DropLeave>>", self._drop_leave)
                w.dnd_bind("<<Drop>>", self._on_drop)
            except Exception:  # noqa: BLE001
                pass
            for c in w.winfo_children():
                walk(c)
        walk(root or self)

    def _drop_enter(self, event):
        self.drop.configure(border_color=T["primary"], fg_color=T["row_sel"])
        return event.action

    def _drop_leave(self, event):
        self.drop.configure(border_color=T["border"], fg_color=T["chip"])
        return event.action

    def _on_drop(self, event):
        self._drop_leave(event)
        files = [f for f in self.tk.splitlist(event.data) if f.lower().endswith(".xlsx")]
        if not files:
            messagebox.showwarning(APP_TITLE, "엑셀 파일(.xlsx)만 놓을 수 있습니다.")
            return event.action
        self.show_page("upload")
        self.load_file(files[0])
        return event.action

    # ---------- 환경설정 / 테마 ----------
    def open_settings(self):
        SettingsDialog(self, self.apply_theme, self.settings_btn)

    def apply_theme(self, name):
        """테마를 바꾸고 화면을 다시 그린다. 선택한 파일·반복 설정·조회 결과·기간·진행 기록은 그대로 유지."""
        if self.busy:
            messagebox.showinfo(APP_TITLE, "작업이 끝난 뒤에 테마를 바꿀 수 있습니다.")
            return
        keep = dict(up_q=self.up_titles.text(), dates=[self.up_from.get_date(), self.up_to.get_date()])
        if self.del_btn:  # 삭제 화면을 연 적이 있으면 그 상태를 새 화면에 옮긴다
            self._pending_delete = dict(repeat_all=self.repeat_all.get(), del_q=self.del_titles.text(),
                                        dates=[self.del_from.get_date(), self.del_to.get_date()])
        if self.calendar:
            self.cal_month = (self.calendar.year, self.calendar.month, self.calendar.selected)
        for w in self.winfo_children():
            w.destroy()
        theme.set_theme(name)
        storage.save_config(theme=name)
        self._build()

        for w, d in zip((self.up_from, self.up_to), keep["dates"]):
            w.set_date(d)
        self.up_titles.set_text(keep["up_q"])
        if self.excel_path:
            self._show_file()
        self.refresh_preview()
        if self.page != "upload":
            self.show_page(self.page)  # 보고 있던 화면은 바로 만든다
        self.log(f"테마 변경: {name}")
        self.after(80, self.open_settings)  # 다른 테마도 바로 비교해 볼 수 있게 다시 열기

    # ---------- 공통 ----------
    def log(self, msg):
        """진행 기록에 한 줄(또는 여러 줄 — msg가 리스트면 한 번에 써서 빠름)을 남긴다."""
        now = f"{dt.datetime.now():%H:%M:%S}"
        lines = [f"[{now}] {m}" for m in (msg if isinstance(msg, list) else [msg])]
        if not lines:
            return
        self.log_lines.extend(lines)
        self.log_box.configure(state="normal")
        self.log_box.insert("end", "\n".join(lines) + "\n")
        self.log_box.see("end")
        self.log_box.configure(state="disabled")
        self._update_log_bar()

    def _log_threadsafe(self, msg):
        self.events.put(("log", msg))

    def _pump(self):
        try:
            while True:
                kind, val = self.events.get_nowait()
                if kind == "log":
                    self.log(val)
                elif kind == "progress":
                    if self.progress_dlg:
                        self.progress_dlg.set(*val[0], **val[1])
                elif kind == "call":
                    val()
        except queue.Empty:
            pass
        self.after(100, self._pump)

    def _set_busy(self, busy, text=None):
        self.busy = busy
        state = "disabled" if busy else "normal"
        for b in (self.up_btn, self.del_btn, self.search_btn, self.site_btn):
            if b:  # 아직 만들지 않은 화면의 버튼은 None
                b.configure(state=state)
        if busy:
            self.status.configure(text="●  " + (text or "작업 중"), fg_color=T["status_busy"])
        else:
            self.status.configure(text="●  대기 중", fg_color=T["status_idle"])

    def _background(self, label, work, done, popup=None):
        """work()를 브라우저 스레드에서 실행하고, 결과로 done(result, error)를 GUI 스레드에서 호출.
        popup=(제목, 아이콘)이면 화면 정중앙에 진행 팝업을 띄우고, 100%를 보여 준 뒤 닫고 done을 부른다."""
        self._set_busy(True, label)
        if popup:
            if self.progress_dlg:
                self.progress_dlg.close()
            self.progress_dlg = ProgressDialog(self, *popup)

        def finish(res, err):
            dlg, self.progress_dlg = self.progress_dlg, None
            end = lambda: (self._set_busy(False), done(res, err), self._run_pending_site_check())
            if dlg:
                dlg.finish(end, ok=err is None)
            else:
                end()

        def runner():
            try:
                res, err = work(), None
            except Exception as e:  # noqa: BLE001
                res, err = None, e
            self.events.put(("call", lambda: finish(res, err)))

        self.bot.submit(runner)

    def _range(self, a, b):
        d1, d2 = a.get_date(), b.get_date()
        if d1 > d2:
            messagebox.showwarning(APP_TITLE, "시작 날짜가 종료 날짜보다 늦습니다.")
            return None
        return d1, d2

    # ---------- 업로드 ----------
    def download_template(self):
        path = filedialog.asksaveasfilename(title="양식 저장", defaultextension=".xlsx",
                                            initialfile="홈넷_일정_업로드_양식.xlsx",
                                            filetypes=[("Excel 파일", "*.xlsx")])
        if not path:
            return
        try:
            excel_io.save_template(path)
        except OSError as e:
            messagebox.showerror(APP_TITLE, f"저장하지 못했습니다.\n{e}")
            return
        self.log(f"양식을 저장했습니다: {path}")
        if messagebox.askyesno(APP_TITLE, "양식을 저장했습니다. 지금 열어볼까요?"):
            os.startfile(path)

    def pick_file(self):
        path = filedialog.askopenfilename(title="작성한 엑셀 선택", filetypes=[("Excel 파일", "*.xlsx")])
        if path:
            self.load_file(path)

    def load_file(self, path):
        errors = []
        try:
            items = excel_io.read_schedules(path, errors)
        except Exception as e:  # noqa: BLE001
            messagebox.showerror(APP_TITLE, f"엑셀을 읽지 못했습니다.\n{e}")
            return
        self._set_file(path)
        self._show_file(len(items))
        self.log(f"파일 선택: {path} (일정 {len(items)}건)")
        if not workday.holidays:
            self.log("⚠ 공휴일 정보를 불러오지 못해 주말만 피해서 등록합니다.")
        self.refresh_preview()
        if errors:
            self.log([f"⚠ 엑셀 오류 {e}" for e in errors])
            messagebox.showwarning(APP_TITLE, f"오류가 있는 {len(errors)}행은 빼고 불러왔습니다.\n(행 번호와 이유는 진행 기록)")
        self._notify_holidays()
        self._check_site_for_file(force=True)  # 엑셀을 불러오면 바로 홈넷 일정을 조회해 중복을 뺀다

    def _set_file(self, path):
        """현재 파일을 바꾸고 이전 파일에 대해 정한 내용(반복·선택·제외·옮긴 날짜)은 지운다."""
        self.excel_path = path
        self.rules = {}
        self.moves, self.move_history, self.cal_msg = {}, [], ""
        self.site_index, self.site_range, self.site_state = None, None, "idle"  # 새 파일은 다시 조회한다
        self.up_checked = set()
        self.excluded = set()
        self.cal_month = None

    def remove_file(self):
        """불러온 엑셀을 프로그램에서 빼고 업로드할 일정도 함께 비운다. PC의 원본 파일은 지우지 않는다."""
        if self.busy:
            messagebox.showinfo(APP_TITLE, "작업이 끝난 뒤에 파일을 삭제할 수 있습니다.")
            return
        name = os.path.basename(self.excel_path)
        if not messagebox.askyesno(APP_TITLE, f"'{name}' 파일을 프로그램에서 삭제할까요?\n\n업로드할 일정과 설정한 반복도 함께 "
                                              "사라집니다.\n(PC에 있는 원본 파일은 지워지지 않습니다.)"):
            return
        self._set_file(None)
        self.up_titles.clear()
        self._show_file()
        self.refresh_preview()
        self.log(f"파일 삭제: {name} (업로드할 일정 비움)")

    def _show_file(self, count=None):
        if not self.excel_path:
            self.file_del_btn.place_forget()
            self.drop_icon.configure(text="📂")
            self.drop_title.configure(text="엑셀 파일을 끌어다 놓으세요" if self.dnd else "엑셀 파일을 선택하세요")
            self.drop_sub.configure(text="또는 여기를 눌러 파일 선택" if self.dnd else "여기를 눌러 파일 선택")
            return
        self.file_del_btn.place(relx=1, x=-8, y=8, anchor="ne")
        if count is None:
            try:
                count = len(excel_io.read_schedules(self.excel_path, []))
            except Exception:  # noqa: BLE001
                count = "?"
        name = os.path.basename(self.excel_path)
        self.drop_icon.configure(text="📄")
        self.drop_title.configure(text=name if len(name) <= 26 else name[:24] + "…")
        self.drop_sub.configure(text=f"일정 {count}건  ·  눌러서 다른 파일 선택")

    def _this_month(self):
        t = dt.date.today().replace(day=1)
        self.up_from.set_date(t)
        self.up_to.set_date((t + dt.timedelta(days=32)).replace(day=1) - dt.timedelta(days=1))
        self._period_changed()

    def _next_month(self):
        t = (dt.date.today().replace(day=1) + dt.timedelta(days=32)).replace(day=1)
        self.up_from.set_date(t)
        self.up_to.set_date((t + dt.timedelta(days=32)).replace(day=1) - dt.timedelta(days=1))
        self._period_changed()

    def _year(self, offset):
        """업로드 기간을 이번 해(0) 또는 다음 해(1)의 1/1~12/31로."""
        y = dt.date.today().year + offset
        self.up_from.set_date(dt.date(y, 1, 1))
        self.up_to.set_date(dt.date(y, 12, 31))
        self._period_changed()

    def _fit_file_years(self):
        """기간을 파일 일정이 있는 해의 1/1~12/31로. 주기 일정은 기간 끝까지 등록되므로 연 단위로 맞춘다."""
        self.up_from.set_date(dt.date(self.file_years[0], 1, 1))
        self.up_to.set_date(dt.date(self.file_years[1], 12, 31))
        self._period_changed()

    def _period_changed(self):
        """업로드 기간을 바꾸면 목록을 다시 그리고, 중복 확인용 홈넷 일정을 불러온 범위 밖이면 그 범위를 불러온다."""
        self.refresh_preview()
        self._notify_holidays()
        if self.excel_path and self.site_state == "ready":
            self._check_site_for_file()
            if self.site_state == "ready":  # 다시 조회하지 않았으면 바뀐 기간에서 새로 보이는 중복을 알린다
                self._notify_dups()

    def _up_sort_by(self, event):
        """머리글을 더블클릭하면 그 열로 정렬하고, 같은 열을 다시 더블클릭하면 순서를 뒤집는다."""
        if self.up_tree.identify_region(event.x, event.y) != "heading":
            return
        col = self.up_tree.column(self.up_tree.identify_column(event.x), "id")
        self.up_sort = (col, self.up_sort == (col, False))
        self.refresh_preview()

    def _up_sort_key(self, col, it, n, first):
        rule = it["rule"]
        return {"선택": it["row"] not in self.up_checked, "시작일": (first, it["시작시간"]),
                "시간": (it["시작시간"], it["종료시간"]), "제목": it["제목"], "캘린더": it["캘린더"],
                "주기": repeat_rule.cycle_span(rule), "반복": repeat_rule.describe(rule, it["시작일"]), "등록": n}[col]

    @staticmethod
    def _sort_headings(tree, columns, sort):
        col, rev = sort or (None, False)
        for c in columns:
            tree.heading(c, text=c + (" ▼" if rev else " ▲") if c == col else c)

    def refresh_preview(self):
        self.up_tree.delete(*self.up_tree.get_children())
        self._sort_headings(self.up_tree, UP_COLUMNS, self.up_sort)
        self.preview = []
        if not self.excel_path:
            self.restore_btn.pack_forget()
            self.year_btn.pack_forget()
            self._update_titles(self.up_titles, [], [])
            self.preview_info.configure(text="엑셀 파일을 선택하면 기간에 해당하는 일정이 여기에 표시됩니다.",
                                        text_color=T["muted"])
            self.up_summary.configure(text="엑셀 파일과 기간을 정하면 등록할 건수가 표시됩니다.",
                                      text_color=T["muted"])
            return
        d1, d2 = self.up_from.get_date(), self.up_to.get_date()
        errors = []
        try:
            items = excel_io.read_schedules(self.excel_path, errors)
        except Exception as e:  # noqa: BLE001
            self.preview_info.configure(text=f"엑셀 읽기 오류: {e}", text_color=T["danger"])
            return
        self.up_errors = len(errors)
        in_period = [it for it in items if excel_io.in_range(it, d1, d2)]
        self.preview = [it for it in in_period if it["row"] not in self.excluded]
        n_excluded = len(in_period) - len(self.preview)
        self.up_checked &= {it["row"] for it in self.preview}  # 목록에서 빠진 일정은 선택 해제
        if n_excluded:
            self.restore_btn.configure(text=f"↩ 제외 복원 ({n_excluded})")
            self.restore_btn.pack(side="right", padx=6, before=self.preview_info)
        else:
            self.restore_btn.pack_forget()
        n_outside = len(items) - len(in_period)
        days = [it["시작일"] for it in items]
        if n_outside:  # 기간 밖 일정이 있으면 파일이 있는 해로 바로 맞출 수 있게 한다
            self.file_years = (min(days).year, max(days).year)
            y1, y2 = self.file_years
            self.year_label = f"{y1}년" if y1 == y2 else f"{y1}~{y2}년"
            self.year_btn.configure(text=f"📅 {self.year_label}으로 맞추기")
            self.year_btn.pack(side="right", padx=6, before=self.preview_info)
        else:
            self.year_btn.pack_forget()
        rows = []
        stats = {"shifted": 0}  # 주말·공휴일이라 영업일로 옮긴 회차
        self.dups, seen = [], set()  # 올리지 않는 중복 회차 [(날짜, 제목, 이유)], 엑셀에서 이미 나온 (제목, 날짜)
        for it in self.preview:  # 엑셀 순서: 엑셀 안에서 겹치면 먼저 나온 일정을 남긴다
            if it["row"] in self.rules:  # 프로그램에서 정한 반복이 엑셀 반복 열보다 우선
                it["rule"] = self.rules[it["row"]]
            it["moves"] = self.moves.get(it["row"])  # 캘린더 미리보기에서 옮긴 회차
            occ = self._dup_dates(it, d2, seen, stats)  # 회차 계산은 한 번만 (일정이 많으면 느려서)
            rows.append((it, len(occ), occ[0][0] if occ else it["시작일"]))
        # 모든 회차가 중복인 일정은 목록에서도 숨긴다 (일부만 중복이면 남기고 등록 건수만 줄어든다)
        hidden = {it["row"] for it, n, _ in rows if n == 0 and it["skip"]}
        if hidden:
            rows = [r for r in rows if r[0]["row"] not in hidden]
            self.preview = [it for it in self.preview if it["row"] not in hidden]
            self.up_checked -= hidden
        self.n_hidden = len(hidden)
        self.holiday_trims = [h for h in stats.get("holiday", []) if h[0] in {it["제목"] for it in self.preview}]
        n_moved = stats["shifted"]
        total = sum(n for _, n, _ in rows)
        if self.up_sort:  # 화면 순서만 바꾼다 (업로드 순서는 엑셀 순서 그대로)
            col, rev = self.up_sort
            rows.sort(key=lambda r: self._up_sort_key(col, *r), reverse=rev)
        for i, (it, n, first) in enumerate(rows):
            t = f"{it['시작시간']}~{it['종료시간']}" if it["시작시간"] else "종일"
            on = it["row"] in self.up_checked
            tags = ["checked_up"] if on else (["odd"] if i % 2 else [])
            if it["rule"]:
                tags.append("repeat")
            self.up_tree.insert("", "end", iid=str(it["row"]), tags=tags,
                                values=("☑" if on else "☐", first.isoformat() + ("*" if first != it["시작일"] else ""),
                                        t, it["제목"], it["캘린더"],
                                        repeat_rule.cycle_label(it["rule"]),
                                        repeat_rule.describe(it["rule"], it["시작일"]), f"{n}건"))
        sel = f" · 선택 {len(self.up_checked)}건" if self.up_checked else ""
        exc = f" · 제외 {n_excluded}건" if n_excluded else ""
        exc += f" · 오류 {len(errors)}행 빠짐" if errors else ""
        exc += f" · 기간 밖 {n_outside}건" if n_outside else ""
        exc += f" · 주말·공휴일 → 영업일 {n_moved}회 (* 표시)" if n_moved else ""
        exc += f" · 기간 중 휴일 빼고 등록 {len(self.holiday_trims)}회" if self.holiday_trims else ""
        n_hand = sum(len(self.moves.get(it["row"]) or {}) for it in self.preview)
        exc += f" · 캘린더에서 옮김 {n_hand}회" if n_hand else ""
        exc += self._dup_text()
        self.preview_info.configure(
            text=f"{d1} ~ {d2} · 일정 {len(self.preview)}건 (파일 {len(items)}건){exc}{sel}",
            text_color=T["text"] if self.preview else T["danger"] if n_outside else T["muted"])
        self._update_titles(self.up_titles, [it["제목"] for it in self.preview],
                            [it["제목"] for it in self.preview if it["row"] in self.up_checked])
        if self.preview:
            rep = (f"\n반복·휴일로 나눈 일정을 포함해 실제로 {total}건이 등록됩니다."
                   if total != len(self.preview) else "")
            self.up_summary.configure(text=f"일정 {len(self.preview)}건을 홈넷에 등록합니다.{rep}", text_color=T["text"])
        elif not items:
            self.up_summary.configure(text="파일에서 일정을 찾지 못했습니다. 제목 칸이 비어 있거나, 수식 결과가 저장되지 않은 "
                                           "파일인지 확인하세요.", text_color=T["danger"])
        elif not in_period:
            self.up_summary.configure(text=f"파일의 일정은 {min(days)} ~ {max(days)}로 기간 밖입니다. 목록 위의 "
                                           f"[{self.year_label}으로 맞추기]를 누르세요.", text_color=T["danger"])
        else:
            self.up_summary.configure(text="선택한 기간에 해당하는 일정이 없습니다.", text_color=T["muted"])

    # ---------- 중복 일정 ----------
    def _dup_dates(self, it, until, seen, stats=None):
        """올리지 않을 회차(it['skip']에 넣음)를 정하고, 올릴 회차 [(시작일, 종료일)]을 돌려준다.
        올리지 않는 회차: 홈넷에 같은 날짜·같은 제목이 이미 있거나, 엑셀 안에서 앞 행과 겹치는 회차."""
        it["skip"] = None
        key = excel_io.title_key(it["제목"])
        on_site = (self.site_index or {}).get(key, ())
        skip, keep = set(), []
        for _, start, end, _ in excel_io.occurrence_plan(it, until, stats):
            if start in on_site:
                skip.add(start)
                self.dups.append((start, it["제목"], "홈넷에 이미 있음"))
            elif (key, start) in seen:
                skip.add(start)
                self.dups.append((start, it["제목"], "엑셀에 같은 일정이 있음"))
            else:
                seen.add((key, start))
                keep.append((start, end))
        it["skip"] = skip  # 캘린더 미리보기·업로드 파일도 이 회차를 뺀다
        return keep

    def _dup_text(self):
        n_site = sum(1 for d in self.dups if d[2].startswith("홈넷"))
        n_file = len(self.dups) - n_site
        text = f" · 홈넷에 이미 있는 일정 {n_site}회 뺌" if n_site else ""
        text += f" · 엑셀 안 중복 {n_file}회 뺌" if n_file else ""
        text += f" (전부 중복인 일정 {self.n_hidden}건 숨김)" if self.n_hidden else ""
        if self.site_state == "loading":
            text += " · 홈넷 중복 확인 중…"
        elif self.site_state in ("failed", "idle"):
            text += " · 홈넷 중복 확인 못 함(엑셀을 다시 불러오면 확인)"
        return text

    def _notify_dups(self, force=False):
        """뺀 중복 일정을 알린다. 같은 내용은 한 번만 (목록을 다시 그릴 때마다 뜨지 않게)."""
        key = (self.excel_path, tuple(self.dups))
        if not self.dups or (key == self._dup_notified and not force):
            return
        self._dup_notified = key
        self.log([f"중복이라 업로드에서 뺌: {d} {title} ({why})" for d, title, why in self.dups])  # 자세한 목록은 기록에만
        messagebox.showinfo(APP_TITLE, f"중복 일정 {len(self.dups)}건은 업로드에서 뺐습니다.\n(목록은 진행 기록)")

    def _notify_holidays(self):
        """여러 날 일정에 주말·공휴일이 끼어 있으면 휴일을 빼고 영업일만 올린다고 알린다(기간이 모두 휴일이면 올리지 않음).
        같은 내용은 한 번만."""
        key = (self.excel_path, tuple((t, s, e) for t, s, e, _ in self.holiday_trims))
        if not self.holiday_trims or key == self._holiday_notified:
            return
        self._holiday_notified = key
        days = lambda s, e: f"{s:%m/%d}" if s == e else f"{s:%m/%d}~{e:%m/%d}"
        lines = [f"{days(s, e)} {title} → " + (", ".join(days(a, b) for a, b in runs) if runs else "등록 안 함")
                 for title, s, e, runs in self.holiday_trims]
        self.log([f"휴일 빼고 등록: {line}" for line in lines])
        n_none = sum(1 for *_, runs in self.holiday_trims if not runs)
        none = f"\n(기간이 모두 휴일인 {n_none}건은 등록하지 않습니다)" if n_none else ""
        more = f"\n외 {len(lines) - 5}건" if len(lines) > 5 else ""
        messagebox.showinfo(APP_TITLE, f"주말·공휴일이 포함된 일정 {len(lines)}건은 휴일을 빼고 영업일만 등록합니다.{none}\n\n"
                                       + "\n".join(lines[:5]) + more + "\n\n(전체 목록은 진행 기록)")

    def _site_range_for_file(self):
        """엑셀을 불러올 때 조회할 범위: 파일 일정·업로드 기간·올릴 회차가 걸친 해 전체 (앞뒤 2주 여유).
        해 단위로 넓게 불러와 기간을 바꿔도 대개 다시 조회하지 않게 한다."""
        days = [self.up_from.get_date(), self.up_to.get_date()]
        try:
            days += [it["시작일"] for it in excel_io.read_schedules(self.excel_path, [])]
        except Exception:  # noqa: BLE001
            pass
        for it in self.preview:  # 반복 회차 (횟수로 정한 반복은 기간 뒤로 넘어갈 수 있음)
            days += [s for _, s, _, _ in excel_io.occurrence_plan(dict(it, skip=None), self.up_to.get_date())]
        edge = dt.timedelta(days=14)
        return dt.date(min(days).year, 1, 1) - edge, dt.date(max(days).year, 12, 31) + edge

    def _run_pending_site_check(self):
        """작업 중에 엑셀을 불러와 미뤄 둔 중복 확인을 이어서 한다."""
        if getattr(self, "_site_check_pending", False) and not self.busy and self.excel_path:
            self._site_check_pending = False
            self._check_site_for_file(force=True)

    def _check_site_for_file(self, force=False):
        """불러온 엑셀과 비교할 홈넷 내 일정을 조회한다. force=False면 이미 불러온 범위 안일 때는 다시 조회하지 않는다."""
        if not self.excel_path:
            return
        rng = self._site_range_for_file()
        covered = (self.site_state == "ready" and self.site_range
                   and self.site_range[0] <= rng[0] and rng[1] <= self.site_range[1])
        if covered and not force:
            return
        if self.busy:  # 다른 작업 중이면 그 작업이 끝난 뒤 이어서 확인한다
            self.site_index, self.site_range, self.site_state = None, None, "loading"
            self._site_check_pending = True
            self.refresh_preview()
            return

        def then(ok):
            if not ok:
                messagebox.showwarning(APP_TITLE, "홈넷 일정을 불러오지 못해 중복을 확인하지 못했습니다.\n"
                                                  "(엑셀을 다시 불러오면 다시 확인)")
            self._notify_dups(force=True)

        self._load_site_index(rng, then)

    def _load_site_index(self, rng, then):
        """홈넷 내 일정을 불러와 중복 확인에 쓴다 (미리보기에는 표시하지 않음).
        then(성공 여부)는 다 불러온 뒤 화면 스레드에서 부른다."""
        self.site_state = "loading"
        self.refresh_preview()

        def done(rows, err):
            if err:
                self.site_index, self.site_range, self.site_state = None, None, "failed"  # 예전 정보로 숨기지 않음
                self.log(f"⚠ 중복 확인용 홈넷 일정 불러오기 실패: {str(err).splitlines()[0]}")
            else:
                index = {}
                for r in rows:
                    d = dt.date(int(r["start"][:4]), int(r["start"][4:6]), int(r["start"][6:]))
                    index.setdefault(excel_io.title_key(r["title"]), set()).add(d)
                self.site_index, self.site_range, self.site_state = index, rng, "ready"
                self.log(f"중복 확인용 홈넷 일정 {len(rows)}건 불러옴 ({rng[0]} ~ {rng[1]})")
            self.refresh_preview()
            then(not err)

        self._background("중복 확인 중", lambda: self.bot.find_mine(*rng, cycles=False), done,
                         popup=("홈넷 중복 일정 확인", "🔍"))

    def _mark_uploaded(self, items, until):
        """방금 올린 회차를 중복 목록에 더한다 (목록에서 바로 빠지고, 다시 올려도 겹치지 않게)."""
        index = self.site_index if self.site_index is not None else {}
        for it in items:
            for start, _ in excel_io.occurrences(it, until):
                index.setdefault(excel_io.title_key(it["제목"]), set()).add(start)
        self.site_index, self.site_state = index, "ready"

    @staticmethod
    def _update_titles(bar, titles, selected_titles):
        counts, sel = {}, {}
        for t in titles:
            counts[t] = counts.get(t, 0) + 1
        for t in selected_titles:
            sel[t] = sel.get(t, 0) + 1
        bar.update_titles(counts, sel)

    def _up_toggle_row(self, event):
        iid = self.up_tree.identify_row(event.y)
        if iid:
            self.up_checked.symmetric_difference_update({int(iid)})
            self.refresh_preview()

    def _up_check_all(self, on):
        self.up_checked = {it["row"] for it in self.preview} if on else set()
        self.refresh_preview()

    def _up_check_title(self, title, on):
        rows = {it["row"] for it in self.preview if it["제목"] == title}
        self.up_checked = (self.up_checked | rows) if on else (self.up_checked - rows)
        self.refresh_preview()

    def exclude_checked(self):
        """체크한 일정을 업로드 목록에서 뺀다 (업로드·미리보기에서 제외, [제외 복원]으로 되돌림)."""
        sel = [it for it in self.preview if it["row"] in self.up_checked]
        if not sel:
            messagebox.showinfo(APP_TITLE, "목록에서 뺄 일정을 선택하세요.\n(행을 클릭하거나 '제목으로 선택'을 사용)")
            return
        self.excluded |= {it["row"] for it in sel}
        self.up_checked -= {it["row"] for it in sel}
        self.log(f"업로드 목록에서 {len(sel)}건 제외: " + ", ".join(sorted({it['제목'] for it in sel}))[:80])
        self.refresh_preview()

    def restore_excluded(self):
        n = len(self.excluded)
        self.excluded = set()
        self.log(f"제외했던 일정 {n}건을 업로드 목록에 되돌림")
        self.refresh_preview()

    def _selected_preview(self):
        sel = [it for it in self.preview if it["row"] in self.up_checked]
        if not sel:
            messagebox.showinfo(APP_TITLE, "목록에서 반복을 설정할 일정을 선택하세요.\n(행을 클릭하거나 '제목으로 선택'을 사용)")
        return sel

    def edit_repeat(self):
        sel = self._selected_preview()
        if not sel:
            return
        dlg = RepeatDialog(self, sel, sel[0]["rule"])
        self.wait_window(dlg)
        if dlg.result == "cancel":
            return
        for it in sel:
            self.rules[it["row"]] = dlg.result
            self.moves.pop(it["row"], None)  # 회차가 바뀌므로 캘린더에서 옮긴 날짜는 지운다
        self.log(f"반복 설정: {len(sel)}건 → {repeat_rule.describe(dlg.result, sel[0]['시작일'])}")
        self.refresh_preview()

    def clear_repeat(self):
        sel = self._selected_preview()
        if not sel:
            return
        for it in sel:
            self.rules[it["row"]] = None
            self.moves.pop(it["row"], None)
        self.refresh_preview()

    def run_upload(self):
        """엑셀을 불러올 때 조회해 둔 홈넷 일정으로 중복을 뺀 목록을 확인받고 업로드한다 (여기서는 조회하지 않음)."""
        if self.busy:
            return
        if not self.excel_path:
            messagebox.showinfo(APP_TITLE, "먼저 작성한 엑셀 파일을 선택하세요.")
            return
        rng = self._range(self.up_from, self.up_to)
        if not rng:
            return
        self.refresh_preview()
        total = sum(len(excel_io.occurrences(it, rng[1])) for it in self.preview)
        if not total:
            messagebox.showinfo(APP_TITLE, "모두 이미 등록된 일정이라 올릴 일정이 없습니다." if self.dups else
                                "선택한 기간에 해당하는 일정이 없습니다.")
            return
        if self.site_state != "ready" and not messagebox.askyesno(
                APP_TITLE, "홈넷 중복을 확인하지 못했습니다. 그대로 업로드할까요?\n(엑셀을 다시 불러오면 다시 확인)"):
            return
        left_out = [f"중복 {len(self.dups)}건"] * bool(self.dups) + [f"오류 {self.up_errors}행"] * bool(self.up_errors)
        note = f"\n({' · '.join(left_out)} 제외)" if left_out else ""
        if not messagebox.askyesno(APP_TITLE, f"일정 {total}건을 업로드할까요?{note}"):
            return
        stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
        out = os.path.join(storage.UPLOAD_DIR, f"upload_{stamp}.xlsx")
        try:
            n = excel_io.export_items(self.preview, out, rng[1])
        except Exception as e:  # noqa: BLE001
            messagebox.showerror(APP_TITLE, f"업로드 파일을 만들지 못했습니다.\n{e}")
            return
        self.log(f"업로드 파일 생성: {n}건")
        uploaded = [dict(it) for it in self.preview]  # 올린 회차 (끝난 뒤 목록에서 빼려고 지금 상태를 기억)

        def done(res, err):
            if err:
                self.log(f"❌ 업로드 실패: {err}")
                messagebox.showerror(APP_TITLE, f"업로드하지 못했습니다.\n{str(err).splitlines()[0][:120]}")
                return
            self._forget_site()  # 홈넷 일정이 바뀌었으므로 캘린더 미리보기용은 다음에 볼 때 새로 불러온다
            self._mark_uploaded(uploaded, rng[1])  # 방금 올린 회차는 목록에서 빠지고 다시 올려도 겹치지 않게
            self._dup_notified = None
            self.refresh_preview()
            self._dup_notified = (self.excel_path, tuple(self.dups))  # 방금 올린 것을 '중복'이라 알리지 않음
            ok, fail, bad = res
            if ok is None:
                messagebox.showinfo(APP_TITLE, "업로드를 마쳤습니다.")
                return
            self.log(f"✅ 업로드 완료: 성공 {ok} / 실패 {fail} / 잘못된 양식 {bad}")
            if fail or bad:
                self.log("   '잘못된 양식'은 날짜·시간 형식과 캘린더 이름(홈넷 캘린더 이름과 똑같아야 함)을 확인하세요.")
                messagebox.showwarning(APP_TITLE, f"업로드 완료: 성공 {ok}건 · 실패 {fail + bad}건\n(실패 사유는 진행 기록)")
            else:
                messagebox.showinfo(APP_TITLE, f"업로드 완료: {ok}건")

        self._background("업로드 중", lambda: self.bot.upload(out, n), done, popup=(f"일정 {n}건 업로드", "📤"))

    # ---------- 캘린더 미리보기 ----------
    def _plan_events(self):
        """업로드 예정 일정 (반복·여러 날 일정은 날짜별로 펼침)"""
        if not self.preview:
            return []
        until = self.up_to.get_date()
        out = []
        for it in self.preview:
            t = f"{it['시작시간']}~{it['종료시간']}" if it["시작시간"] else "종일"
            moves = it.get("moves") or {}
            for orig, s, e, base in excel_io.occurrence_plan(it, until):
                d = s
                while d <= e:  # 끌어서 옮길 때 쓰는 정보: 엑셀 행, 원래 날짜, 이 회차의 시작일(휴일로 나누기 전)
                    out.append({"date": d, "title": it["제목"], "time": t, "cal": it["캘린더"], "kind": "plan",
                                "row": it["row"], "orig": orig, "start": base, "moved": orig in moves})
                    d += dt.timedelta(days=1)
        return out

    def _move_plan(self, ev, target):
        """캘린더에서 업로드 예정 일정을 다른 날짜에 놓았을 때. 여러 날 일정은 잡은 날짜만큼 통째로 옮긴다.
        반복 일정이면 이후 회차도 같이 옮긴다 (_follow_moves). 한 번에 옮긴 회차는 되돌리기 한 번으로 함께 돌아간다."""
        new = ev["start"] + (target - ev["date"])
        if new == ev["start"]:
            return
        moves = self.moves.setdefault(ev["row"], {})
        changes = {ev["orig"]: new, **self._follow_moves(ev, new)}  # 원래 날짜 → 옮길 날짜
        self.move_history.append([(ev["row"], orig, moves.get(orig)) for orig in changes])
        for orig, day in changes.items():
            if day == orig:
                moves.pop(orig, None)
            else:
                moves[orig] = day
        notes = []
        if len(changes) > 1:
            notes.append(f"이후 {len(changes) - 1}회도 " + (f"{new.day}일로" if self._by_day(ev) else "같이"))
        if not workday.is_workday(new):
            notes.append(workday.holiday_name(new) or "주말")
        if not self.up_from.get_date() <= new <= self.up_to.get_date():
            notes.append("업로드 기간 밖")
        note = f" ({', '.join(notes)})" if notes else ""
        self.log(f"캘린더에서 옮김: {ev['title']} {ev['start']:%m/%d} → {new:%m/%d}{note}")
        self.cal_msg = f"✔ '{ev['title']}'  {ev['start']:%m/%d} → {new:%m/%d}{note}"
        self.calendar.selected = target
        self.cal_month = (target.year, target.month, target)
        self.refresh_calendar()

    def _item(self, row):
        return next((it for it in self.preview if it["row"] == row), None)

    def _by_day(self, ev):
        """매월·분기·반기·매년처럼 '같은 날짜'로 반복하는 일정인지 (이후 회차를 같은 일자로 맞춘다)."""
        rule = (self._item(ev["row"]) or {}).get("rule")
        return bool(rule and rule["unit"] == "month" and rule.get("month_mode") != "nth")

    def _follow_moves(self, ev, new):
        """반복 일정의 이후 회차를 같이 옮길 날짜 {원래 날짜: 새 날짜}.
        같은 날짜 반복(매월·분기·반기·매년)은 이후 회차도 같은 일자로(그 달에 없으면 말일), 그 밖(매일·매주·
        요일 기준 매월)은 옮긴 날 수만큼. 끈 회차는 고른 날짜 그대로, 이후 회차는 주말·공휴일이면 영업일로 맞춘다."""
        it = self._item(ev["row"])
        if not it or not it.get("rule"):
            return {}
        # 영업일로 보정하기 전 반복 날짜 기준으로 계산한다 (공휴일이라 이미 옮겨진 회차도 제 요일·일자로 맞도록)
        raw = repeat_rule.expand(it["시작일"], it["rule"], self.up_to.get_date())
        pairs = [(workday.adjust(d), d) for d in raw]  # (원래 날짜 = 보정한 날짜, 보정 전 날짜)
        dragged = next((d for orig, d in pairs if orig == ev["orig"]), ev["orig"])
        shift = new - dragged
        out = {}
        for orig, d in pairs:
            if orig <= ev["orig"] or orig in out:
                continue
            if self._by_day(ev):
                d = dt.date(d.year, d.month, min(new.day, calendar.monthrange(d.year, d.month)[1]))
            else:
                d = d + shift
            out[orig] = workday.adjust(d)
        return out

    def _restore_plan(self, ev):
        """옮긴 회차 하나를 원래 날짜로."""
        moves = self.moves.get(ev["row"], {})
        if ev["orig"] in moves:
            self.move_history.append([(ev["row"], ev["orig"], moves.pop(ev["orig"]))])
            self.cal_msg = f"↩ '{ev['title']}'  {ev['orig']:%m/%d}로 되돌림"
            self.calendar.selected = ev["orig"]
            self.cal_month = (ev["orig"].year, ev["orig"].month, ev["orig"])
            self.refresh_calendar()

    def _undo_move(self):
        if not self.move_history:
            return
        for row, orig, prev in self.move_history.pop():  # 한 번에 옮긴 회차(반복 일정의 이후 회차 포함)를 함께
            moves = self.moves.setdefault(row, {})
            if prev is None:
                moves.pop(orig, None)
            else:
                moves[orig] = prev
        self.cal_msg = "↩ 마지막으로 옮긴 일정을 되돌렸습니다"
        self.refresh_calendar()

    def _reset_moves(self):
        n = sum(len(m) for m in self.moves.values())
        if n and messagebox.askyesno(APP_TITLE, f"캘린더에서 옮긴 일정 {n}회를 모두 원래 날짜로 되돌릴까요?"):
            self.moves, self.move_history = {}, []
            self.cal_msg = f"↩ 옮긴 일정 {n}회를 모두 원래 날짜로 되돌렸습니다"
            self.refresh_calendar()

    def _site_events(self):
        """보고 있는 달력 칸(6주)에 걸치는 홈넷 내 일정. 넓게 한 번 불러온 것에서 골라낸다."""
        g1, g2 = (d.strftime("%Y%m%d") for d in self.calendar.grid_range())
        out = []
        for r in self.site_rows or []:
            if r["start"] > g2 or (r.get("end") or r["start"]) < g1:
                continue
            fmt = lambda s: f"{s[:2]}:{s[2:]}" if s else ""
            t = "종일" if r["allday"] or not r["stime"] else f"{fmt(r['stime'])}~{fmt(r['etime'])}"
            d = dt.date(int(r["start"][:4]), int(r["start"][4:6]), int(r["start"][6:]))
            end = dt.date(int(r["end"][:4]), int(r["end"][4:6]), int(r["end"][6:])) if r.get("end") else d
            while d <= end:
                out.append({"date": d, "title": r["title"], "time": t, "cal": r["lbl"], "kind": "site"})
                d += dt.timedelta(days=1)
        return out

    def refresh_calendar(self, jump=False, data=True):
        """data=False는 달만 넘길 때: 업로드 목록은 그대로이므로 다시 계산하지 않는다."""
        if data:
            self.refresh_preview()
        plan = self._plan_events()
        if self.cal_month and not jump:
            y, m, sel = self.cal_month
            self.calendar.selected = sel
            self.calendar.year, self.calendar.month = y, m
        elif plan:
            first = min(e["date"] for e in plan)
            self.calendar.selected = first
            self.calendar.year, self.calendar.month = first.year, first.month
        self.cal_month = (self.calendar.year, self.calendar.month, self.calendar.selected)
        self.calendar.set_events(plan + (self._site_events() if self.show_site else []))  # 여기서 한 번만 그린다
        if not self.excel_path:
            self.cal_info.configure(text="📂 업로드 화면에서 엑셀 파일을 선택하면 업로드할 일정이 달력에 표시됩니다.",
                                    text_color=T["muted"])
        else:
            self.cal_info.configure(text=f"📄 {os.path.basename(self.excel_path)} · 업로드 예정 {len(plan)}건 "
                                         f"({self.up_from.get_date()} ~ {self.up_to.get_date()} 기간, 주말·공휴일은 영업일로)",
                                    text_color=T["text"])
        n_moves = sum(len(m) for m in self.moves.values())
        hint = "💡 오른쪽 목록이나 달력의 업로드 예정 일정을 끌어 다른 날짜에 놓으면 그 날짜로 옮겨 올립니다. (엑셀 원본은 그대로)"
        self.cal_msg_label.configure(text=self.cal_msg or (hint if plan else ""),
                                     text_color=T["primary"] if self.cal_msg else T["muted"])
        self.reset_moves_btn.pack_forget()
        self.undo_move_btn.pack_forget()
        if n_moves:  # 오른쪽부터 [모두 원래대로] [되돌리기]
            self.reset_moves_btn.configure(text=f"모두 원래대로 ({n_moves})")
            self.reset_moves_btn.pack(side="right")
        if self.move_history:
            self.undo_move_btn.pack(side="right", padx=6)
        if self.show_site and not self.site_failed and not self._site_has(*self.calendar.grid_range()):
            self.reload_site(auto=True)  # 불러온 범위를 벗어난 달로 갔을 때만 (그 안에서는 다시 조회하지 않음)

    def _site_has(self, d1, d2):
        return bool(self.site_loaded) and self.site_loaded[0] <= d1 and d2 <= self.site_loaded[1]

    def _site_wanted(self):
        """한 번에 불러올 범위: 보고 있는 달, 업로드 기간, 이번 해·다음 해를 모두 덮는다.
        이미 불러온 범위 밖으로 가면 그쪽으로 1년을 더 넓혀 달을 넘길 때마다 조회하지 않게 한다."""
        g1, g2 = self.calendar.grid_range()
        y = dt.date.today().year
        edge = dt.timedelta(days=14)  # 달력 첫·마지막 줄에 앞뒤 달 날짜가 보이므로 2주 여유
        d1 = min(g1, self.up_from.get_date(), dt.date(y, 1, 1)) - edge
        d2 = max(g2, self.up_to.get_date(), dt.date(y + 1, 12, 31)) + edge
        if self.site_loaded:
            if g1 < self.site_loaded[0]:
                d1 = min(d1, g1 - dt.timedelta(days=365))
            if g2 > self.site_loaded[1]:
                d2 = max(d2, g2 + dt.timedelta(days=365))
            d1, d2 = min(d1, self.site_loaded[0]), max(d2, self.site_loaded[1])
        return d1, d2

    def _forget_site(self):
        """홈넷 일정이 바뀌었을 때 (업로드·삭제 뒤): 달력에서 다음에 볼 때 새로 불러온다."""
        self.site_rows, self.site_loaded, self.site_failed = None, None, False

    def _on_cal_month(self):
        self.cal_month = (self.calendar.year, self.calendar.month, self.calendar.selected)
        self.refresh_calendar(data=False)

    def _toggle_site(self):
        self.show_site = self.site_var.get()
        self.site_failed = False  # 다시 켜면 실패했어도 한 번 더 시도
        self.refresh_calendar(data=False)

    def reload_site(self, auto=False):
        """홈넷 내 일정을 넓은 범위로 한 번에 불러온다. [새로고침]은 그 범위를 새로 불러온다."""
        if self.busy:
            return
        if not self.show_site:
            self.site_var.set(True)
            self.show_site = True
        rng = self._site_wanted() if auto or not self.site_loaded else self.site_loaded

        def done(rows, err):
            if err:
                self.site_failed = True  # 달을 넘길 때마다 실패 안내가 반복되지 않게 ([새로고침]으로 다시 시도)
                self.log(f"❌ 홈넷 일정 불러오기 실패: {err}")
                messagebox.showerror(APP_TITLE, f"홈넷 일정을 불러오지 못했습니다.\n{str(err).splitlines()[0][:120]}")
                return
            self.site_rows, self.site_loaded, self.site_failed = rows, rng, False
            self.log(f"홈넷 내 일정 {len(rows)}건 불러옴 ({rng[0]} ~ {rng[1]}, 달을 넘겨도 다시 조회하지 않음)")
            if self.page == "preview":
                self.refresh_calendar(data=False)

        # 달력에는 주기가 필요 없으므로 앞뒤 1년 조회는 하지 않는다
        self._background("불러오는 중", lambda: self.bot.find_mine(*rng, cycles=False), done,
                         popup=("홈넷 일정 불러오기", "📅"))

    # ---------- 삭제 ----------
    def search_deletable(self):
        if self.busy:
            return
        rng = self._range(self.del_from, self.del_to)
        if not rng:
            return

        def done(rows, err):
            if err:
                self.log(f"❌ 조회 실패: {err}")
                messagebox.showerror(APP_TITLE, f"조회 중 문제가 발생했습니다.\n{err}")
                return
            self.del_items = rows
            self.checked = set()
            self._render_del()

        self._background("조회 중", lambda: self.bot.find_mine(*rng), done, popup=("내가 등록한 일정 조회", "🔍"))

    def _key(self, it):
        return f"{it['id']}_{it['start']}"

    def _del_sort_by(self, event):
        """업로드 목록처럼 머리글 더블클릭으로 정렬하고, 다시 더블클릭하면 순서를 뒤집는다."""
        if self.del_tree.identify_region(event.x, event.y) != "heading":
            return
        col = self.del_tree.column(self.del_tree.identify_column(event.x), "id")
        self.del_sort = (col, self.del_sort == (col, False))
        self._render_del()

    def _del_sort_key(self, col, it):
        return {"선택": self._key(it) not in self.checked, "날짜": (it["start"], it["stime"] or ""),
                "시간": (it["stime"] or "", it["etime"] or ""), "제목": it["title"], "캘린더": it["lbl"] or "",
                "주기": repeat_rule.label_span(it.get("cycle", "-")), "반복": bool(it["repeat"])}[col]

    def _render_del(self):
        self.del_tree.delete(*self.del_tree.get_children())
        self._sort_headings(self.del_tree, DEL_COLUMNS, self.del_sort)
        rows = list(self.del_items)
        if self.del_sort:  # 화면 순서만 바꾼다
            col, rev = self.del_sort
            rows.sort(key=lambda it: self._del_sort_key(col, it), reverse=rev)
        for i, it in enumerate(rows):
            fmt = lambda s: f"{s[:2]}:{s[2:]}" if s else ""
            t = "종일" if it["allday"] or not it["stime"] else f"{fmt(it['stime'])}~{fmt(it['etime'])}"
            d = f"{it['start'][:4]}-{it['start'][4:6]}-{it['start'][6:]}"
            on = self._key(it) in self.checked
            tags = ("checked",) if on else (("odd",) if i % 2 else ())
            self.del_tree.insert("", "end", iid=self._key(it), tags=tags,
                                 values=("☑" if on else "☐", d, t, it["title"], it["lbl"], it.get("cycle", "-"),
                                         "반복" if it["repeat"] else "-"))
        n = len(self.del_items)
        self.del_info.configure(text=f"조회 {n}건 · 선택 {len(self.checked)}건" if n else "해당 기간에 등록한 일정이 없습니다.",
                                text_color=T["text"] if n else T["muted"])
        self._update_titles(self.del_titles, [it["title"] for it in self.del_items],
                            [it["title"] for it in self.del_items if self._key(it) in self.checked])

    def _del_check_title(self, title, on):
        keys = {self._key(it) for it in self.del_items if it["title"] == title}
        self.checked = (self.checked | keys) if on else (self.checked - keys)
        self._render_del()

    def _toggle_row(self, event):
        iid = self.del_tree.identify_row(event.y)
        if not iid:
            return
        self.checked.symmetric_difference_update({iid})
        self._render_del()

    def _check_all(self, on):
        self.checked = {self._key(it) for it in self.del_items} if on else set()
        self._render_del()

    def run_delete(self):
        if self.busy:
            return
        targets = [it for it in self.del_items if self._key(it) in self.checked]
        if not targets:
            messagebox.showinfo(APP_TITLE, "삭제할 일정을 선택하세요.")
            return
        # 같은 반복 일정의 여러 회차를 골라도 한 번만 삭제 요청
        uniq = {}
        for it in targets:
            uniq.setdefault(it["id"], it)
        targets = list(uniq.values())
        repeat_all = self.repeat_all.get()
        extra = ""
        if any(it["repeat"] for it in targets):
            extra = "\n\n※ 반복 일정은 " + ("반복 전체가 삭제됩니다." if repeat_all else "선택한 회차만 삭제됩니다.")
        if not messagebox.askyesno(APP_TITLE, f"선택한 일정 {len(targets)}건을 홈넷에서 삭제합니다.\n"
                                              f"삭제한 일정은 되돌릴 수 없습니다. 진행할까요?{extra}", icon="warning"):
            return

        def done(result, err):
            deleted, failed = result or ([], [])
            self._forget_site()
            if deleted and self.site_index is not None:  # 지운 일정은 중복 확인에서 빼서 다시 올릴 수 있게
                gone = [it for it in targets if it["id"] in set(deleted)]
                if any(it["repeat"] and repeat_all for it in gone):  # 반복 전체 삭제는 어느 날짜가 지워졌는지 모름
                    self.site_index, self.site_range, self.site_state = None, None, "idle"
                else:
                    for it in gone:
                        d = dt.date(int(it["start"][:4]), int(it["start"][4:6]), int(it["start"][6:]))
                        self.site_index.get(excel_io.title_key(it["title"]), set()).discard(d)
                if self.excel_path:
                    self.refresh_preview()
            if err:
                self.log(f"❌ 삭제 중 오류: {err}")
                messagebox.showerror(APP_TITLE, f"삭제 중 문제가 발생했습니다.\n{err}")
            elif failed:
                self.log(f"⚠ 삭제 완료: {len(deleted)}/{len(targets)}건")
                shown = "\n".join(f"· {label} ({reason})" for label, reason in failed[:10])
                more = f"\n… 외 {len(failed) - 10}건" if len(failed) > 10 else ""
                messagebox.showwarning(APP_TITLE, f"{len(deleted)}건을 삭제했습니다.\n"
                                                  f"삭제하지 못한 일정 {len(failed)}건:\n{shown}{more}\n\n"
                                                  "다시 조회한 뒤 한 번 더 시도해 주세요.")
            else:
                self.log(f"✅ 삭제 완료: {len(deleted)}/{len(targets)}건")
                messagebox.showinfo(APP_TITLE, f"{len(deleted)}건을 삭제했습니다.")
            self.search_deletable()

        self._background("삭제 중", lambda: self.bot.delete(targets, repeat_all), done,
                         popup=(f"일정 {len(targets)}건 삭제", "🗑"))

    def _on_close(self):
        if self.busy and not messagebox.askyesno(APP_TITLE, "작업이 진행 중입니다. 종료할까요?"):
            return
        self.bot.shutdown()
        self.destroy()


if __name__ == "__main__":
    App().mainloop()
