"""캘린더 미리보기 (월간 달력).

일정(dict): date, title, time('09:00~10:00' / '종일'), cal(캘린더 이름), kind('plan'=업로드 예정 / 'site'=홈넷 등록됨)
업로드 예정 일정은 오른쪽 목록이나 달력 칸에서 끌어 다른 날짜에 놓으면 on_move(일정, 날짜)를 부른다.
"""
import calendar
import datetime as dt
import tkinter as tk

import customtkinter as ctk

import workday
from theme import FONT, T, F

MAX_CHIPS = 4  # 칸이 크면 일정을 이만큼까지 보여 준다 (실제로는 칸 높이에 들어가는 만큼만)
DAY_H, DAY_PAD = 20, 2  # 날짜 글자 높이와 위 여백
CHIP_H, CHIP_GAP = 17, 1  # 일정 칩 높이와 칩 사이 간격
MORE_H = 14  # '+N건 더보기' 높이
WEEK_HEAD = "일월화수목금토"
SAT_BLUE = "#3F7BD9"
DRAG_START = 6  # 이만큼(px) 움직여야 끌기로 본다 (그냥 누르면 클릭)


class CalendarView(ctk.CTkFrame):
    def __init__(self, master, on_month=None, on_move=None, on_restore=None, **kw):
        super().__init__(master, fg_color="transparent", **kw)
        self.on_month = on_month  # 달이 바뀔 때 호출 (홈넷 일정 다시 불러오기용)
        self.on_move = on_move  # 업로드 예정 일정을 다른 날짜에 놓았을 때 (일정, 날짜)
        self.on_restore = on_restore  # 옮긴 일정의 [원래대로]를 눌렀을 때 (일정)
        self._drag = None
        self._side_key = None  # 오른쪽 목록에 지금 그려 둔 내용 (같으면 다시 만들지 않음)
        self.font_day, self.font_day_out = F(12, "bold"), F(11)
        self.events = []
        self.year, self.month = dt.date.today().year, dt.date.today().month
        self.selected = dt.date.today()

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)

        cal = ctk.CTkFrame(self, fg_color=T["card"], corner_radius=14, border_width=1, border_color=T["border"])
        cal.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        self._month_bar(cal)

        head = ctk.CTkFrame(cal, fg_color="transparent")
        head.pack(fill="x", padx=14)
        for i, d in enumerate(WEEK_HEAD):
            head.grid_columnconfigure(i, weight=1, uniform="c")
            color = T["danger"] if i == 0 else (SAT_BLUE if i == 6 else T["muted"])
            ctk.CTkLabel(head, text=d, font=F(12, "bold"), text_color=color, height=28).grid(row=0, column=i)

        self.grid_frame = ctk.CTkFrame(cal, fg_color=T["border"], corner_radius=0)
        self.grid_frame.pack(fill="both", expand=True, padx=14, pady=(0, 14))
        self.cells = []
        for r in range(6):
            self.grid_frame.grid_rowconfigure(r, weight=1, uniform="r")
            for c in range(7):
                self.grid_frame.grid_columnconfigure(c, weight=1, uniform="c")
                self.cells.append(self._make_cell(r, c))

        self._side_panel()
        self._fit = None  # 마지막으로 그린 칸 크기 (창 크기가 바뀌면 들어가는 일정 수를 다시 계산)
        self._fit_job = None
        self.grid_frame.bind("<Configure>", self._on_grid_resize, add="+")
        self.render()

    def _on_grid_resize(self, _event):
        """창 크기가 바뀌면 잠시 뒤 한 번만 다시 그린다 (끄는 동안 계속 그리면 느림)."""
        if self._fit_job:
            self.after_cancel(self._fit_job)
        self._fit_job = self.after(120, self._refit)

    def _refit(self):
        self._fit_job = None
        scale = ctk.ScalingTracker.get_window_scaling(self)
        size = (round(self.grid_frame.winfo_width() / 7), round(self.grid_frame.winfo_height() / 6 / scale))
        if size != self._fit:
            self.render()

    # ---------- 구성 ----------
    def _month_bar(self, master):
        bar = ctk.CTkFrame(master, fg_color="transparent")
        bar.pack(fill="x", padx=14, pady=(12, 6))
        nav = dict(width=32, height=32, corner_radius=16, font=F(14, "bold"), fg_color=T["chip"],
                   text_color=T["text"], hover_color=T["border"])
        ctk.CTkButton(bar, text="‹", command=lambda: self.move(-1), **nav).pack(side="left")
        self.title = ctk.CTkLabel(bar, text="", font=F(18, "bold"), text_color=T["text"], width=150)
        self.title.pack(side="left", padx=6)
        ctk.CTkButton(bar, text="›", command=lambda: self.move(1), **nav).pack(side="left")
        ctk.CTkButton(bar, text="오늘", width=56, height=30, corner_radius=15, font=F(12, "bold"), fg_color=T["chip"],
                      text_color=T["primary"] if T["mode"] == "light" else T["text"], hover_color=T["border"],
                      command=self.go_today).pack(side="left", padx=(10, 0))
        legend = ctk.CTkFrame(bar, fg_color="transparent")
        legend.pack(side="right")
        self.legend_plan = self._legend(legend, T["primary"], "업로드 예정")
        self.legend_site = self._legend(legend, T["accent"], "홈넷 등록됨")

    def _legend(self, master, color, text):
        f = ctk.CTkFrame(master, fg_color="transparent")
        f.pack(side="left", padx=(12, 0))
        ctk.CTkFrame(f, width=12, height=12, corner_radius=3, fg_color=color).pack(side="left", padx=(0, 5))
        lbl = ctk.CTkLabel(f, text=text, font=F(12), text_color=T["muted"])
        lbl.pack(side="left")
        return lbl

    def _make_cell(self, r, c):
        cell = ctk.CTkFrame(self.grid_frame, fg_color=T["card"], corner_radius=0)
        cell.grid(row=r, column=c, sticky="nsew", padx=(0 if c == 0 else 1, 0), pady=(0 if r == 0 else 1, 0))
        cell.grid_propagate(False)
        cell.pack_propagate(False)
        day = ctk.CTkLabel(cell, text="", font=F(12, "bold"), width=26, height=DAY_H, corner_radius=DAY_H // 2)
        day.pack(anchor="nw", padx=4, pady=(DAY_PAD, 0))
        holiday = ctk.CTkLabel(cell, text="", font=F(9), height=16, fg_color="transparent")  # 날짜 오른쪽 공휴일 이름
        chips = []
        for _ in range(MAX_CHIPS):
            chip = ctk.CTkLabel(cell, text="", font=F(10), height=CHIP_H, corner_radius=4, anchor="w", padx=4)
            chips.append(chip)
        more = ctk.CTkLabel(cell, text="", font=F(10, "bold"), height=MORE_H, text_color=T["muted"], anchor="w")
        info = {"frame": cell, "day": day, "holiday": holiday, "chips": chips, "more": more, "date": None,
                "chip_events": [None] * MAX_CHIPS}
        for w in [cell, day, holiday, more]:
            w.bind("<Button-1>", lambda e, i=info: self.select(i["date"]))
            w.configure(cursor="hand2")
        for k, chip in enumerate(chips):  # 일정 칩: 누르면 날짜 선택, 끌면 옮기기
            self._bind_drag(chip, lambda i=info, k=k: i["chip_events"][k], lambda i=info: self.select(i["date"]))
        return info

    # ---------- 끌어서 옮기기 ----------
    def _bind_drag(self, widget, get_event, on_click=None, raw=False):
        """raw=False는 CTk 위젯 전체(안쪽 그림·글자 포함), True는 그 Tk 위젯 하나에만 건다."""
        bind = (lambda seq, fn: tk.Misc.bind(widget, seq, fn, "+")) if raw else \
            (lambda seq, fn: widget.bind(seq, fn, add="+"))
        bind("<ButtonPress-1>", lambda e: self._drag_press(e, get_event(), on_click))
        bind("<B1-Motion>", self._drag_motion)
        bind("<ButtonRelease-1>", self._drag_release)

    @staticmethod
    def _movable(ev):
        return bool(ev and ev["kind"] == "plan" and "row" in ev)

    def _drag_press(self, e, ev, on_click):
        self._drag = {"ev": ev if self._movable(ev) and self.on_move else None, "x": e.x_root, "y": e.y_root,
                      "click": on_click, "ghost": None, "cell": None}

    def _drag_motion(self, e):
        d = self._drag
        if not d or not d["ev"]:
            return
        if not d["ghost"]:
            if abs(e.x_root - d["x"]) + abs(e.y_root - d["y"]) < DRAG_START:
                return
            d["ghost"] = g = tk.Toplevel(self)  # 마우스를 따라다니는 일정 이름
            g.overrideredirect(True)
            g.attributes("-topmost", True)
            try:
                g.attributes("-alpha", 0.92)
            except tk.TclError:
                pass
            tk.Label(g, text=f"📅 {d['ev']['title']}", bg=T["primary"], fg="white", font=(FONT, 11, "bold"),
                     padx=10, pady=4).pack()
            self.winfo_toplevel().configure(cursor="fleur")
        d["ghost"].geometry(f"+{e.x_root + 14}+{e.y_root + 12}")
        cell = self._cell_at(e.x_root, e.y_root)
        if cell is not d["cell"]:
            if d["cell"]:
                d["cell"]["frame"].configure(border_width=0, fg_color=d["cell"]["bg"])
            if cell:  # 놓을 칸 강조
                cell["frame"].configure(border_width=2, border_color=T["primary"], fg_color=T["chip"])
            d["cell"] = cell

    def _drag_release(self, e):
        d, self._drag = self._drag, None
        if not d:
            return
        if not d["ghost"]:  # 끌지 않고 뗐으면 클릭
            if d["click"]:
                d["click"]()
            return
        d["ghost"].destroy()
        self.winfo_toplevel().configure(cursor="")
        if d["cell"]:
            d["cell"]["frame"].configure(border_width=0, fg_color=d["cell"]["bg"])
            target = d["cell"]["date"]
            self.after_idle(lambda: self.on_move(d["ev"], target))  # 화면을 다시 그리므로 이벤트 처리가 끝난 뒤에

    def _cell_at(self, x, y):
        """화면 좌표 아래에 있는 달력 칸"""
        w = self.winfo_containing(x, y)
        path = str(w) if w else ""
        for cell in self.cells:
            p = str(cell["frame"])
            if path == p or path.startswith(p + "."):
                return cell
        return None

    def _side_panel(self):
        side = ctk.CTkFrame(self, fg_color=T["card"], corner_radius=14, border_width=1, border_color=T["border"],
                            width=270)
        side.grid(row=0, column=1, sticky="ns")
        side.grid_propagate(False)
        side.pack_propagate(False)
        self.side_title = ctk.CTkLabel(side, text="", font=F(15, "bold"), text_color=T["text"], anchor="w")
        self.side_title.pack(fill="x", padx=16, pady=(16, 0))
        self.side_sub = ctk.CTkLabel(side, text="", font=F(11), text_color=T["muted"], anchor="w")
        self.side_sub.pack(fill="x", padx=16)
        self.side_list = ctk.CTkScrollableFrame(side, fg_color="transparent", scrollbar_button_color=T["border"],
                                                scrollbar_button_hover_color=T["muted"])
        self.side_hint = ctk.CTkLabel(side, text="", font=F(11), text_color=T["muted"], anchor="w", justify="left",
                                      wraplength=236)
        self.side_hint.pack(side="bottom", fill="x", padx=16, pady=(0, 12))
        self.side_list.pack(fill="both", expand=True, padx=6, pady=8)

    # ---------- 데이터 ----------
    def set_events(self, events):
        self.events = events
        self.render()

    def first_day(self):
        """달력 첫 칸(일요일)의 날짜"""
        first = dt.date(self.year, self.month, 1)
        return first - dt.timedelta(days=(first.weekday() + 1) % 7)

    def grid_range(self):
        start = self.first_day()
        return start, start + dt.timedelta(days=41)

    def show_month(self, year, month, notify=True):
        self.year, self.month = year, month
        if notify and self.on_month:
            self.on_month()  # 바깥에서 그 달 일정을 넣고 다시 그린다 (여기서 먼저 그리면 두 번 그리게 됨)
        else:
            self.render()

    def move(self, n):
        m = self.month - 1 + n
        self.show_month(self.year + m // 12, m % 12 + 1)

    def go_today(self):
        t = dt.date.today()
        self.selected = t
        self.show_month(t.year, t.month)

    def select(self, d):
        if d is None:
            return
        self.selected = d
        if (d.year, d.month) != (self.year, self.month):
            self.show_month(d.year, d.month)
        else:
            self.render()

    # ---------- 그리기 ----------
    def _by_date(self):
        out = {}
        for e in self.events:
            out.setdefault(e["date"], []).append(e)
        for lst in out.values():
            lst.sort(key=lambda e: (e["kind"] != "plan", e["time"] != "종일", e["time"], e["title"]))  # 업로드 예정 먼저
        return out

    @staticmethod
    def _cfg(widget, **kw):
        """바뀐 값만 configure한다. CTk 위젯은 configure할 때마다 다시 그려서, 달을 넘길 때 느려지는 주원인이다."""
        last = widget.__dict__.setdefault("_hc_last", {})
        new = {k: v for k, v in kw.items() if k not in last or last[k] != v}
        if new:
            widget.configure(**new)
            last.update(new)

    def render(self):
        self._cfg(self.title, text=f"{self.year}년 {self.month}월")
        by_date = self._by_date()
        start, end = self.grid_range()
        n_plan = sum(1 for e in self.events if e["kind"] == "plan" and start <= e["date"] <= end)
        n_site = sum(1 for e in self.events if e["kind"] == "site" and start <= e["date"] <= end)
        self._cfg(self.legend_plan, text=f"업로드 예정 {n_plan}")
        self._cfg(self.legend_site, text=f"홈넷 등록됨 {n_site}")

        today = dt.date.today()
        width = self.grid_frame.winfo_width() / 7 if self.grid_frame.winfo_width() > 50 else 120
        scale = ctk.ScalingTracker.get_window_scaling(self)
        max_chars = max(4, int(width / (13 * scale)))
        # 칸 높이에 온전히 들어가는 일정 수 (잘린 칩이 보이지 않게). 넘치면 마지막 자리에 '+N건 더보기'
        cell_h = self.grid_frame.winfo_height() / 6 / scale if self.grid_frame.winfo_height() > 50 else 80
        room = cell_h - 1 - DAY_PAD - DAY_H - 2  # 칸 사이 선, 날짜, 아래 여백을 뺀 높이
        self._fit = (round(width), round(cell_h))
        fit_all = max(0, min(MAX_CHIPS, int(room // (CHIP_H + CHIP_GAP))))
        fit_more = max(0, min(MAX_CHIPS, int((room - MORE_H) // (CHIP_H + CHIP_GAP))))
        cfg = self._cfg
        for i, cell in enumerate(self.cells):
            d = start + dt.timedelta(days=i)
            cell["date"] = d
            inside = d.month == self.month
            col = i % 7
            color = T["danger"] if col == 0 or workday.holiday_name(d) else (SAT_BLUE if col == 6 else T["text"])
            if not inside:
                color = T["muted"]
            is_today, is_sel = d == today, d == self.selected
            # 전월·다음 달은 첫 칸에 '12/1'처럼 월을 붙이고, 글자·배경·일정을 흐리게 해 이번 달과 구분한다
            text = f"{d.month}/{d.day}" if not inside and (i == 0 or d.day == 1) else str(d.day)
            cfg(cell["day"], text=text, text_color="white" if is_today else color, width=26 if len(text) < 3 else 44,
                font=self.font_day if inside else self.font_day_out,
                fg_color=T["primary"] if is_today else "transparent")
            cell["bg"] = T["row_sel"] if is_sel else (T["card"] if inside else T["bg"])
            cfg(cell["frame"], fg_color=cell["bg"], border_width=0)
            name = (workday.holiday_name(d) or "").replace(" 대체 휴일", "(대체)")
            if name:
                # 날짜 자리를 뺀 폭에 들어가는 글자 수 (9pt 한글은 약 7.5px)
                room = max(3, int((width / scale - (46 if len(text) < 3 else 64)) / 7.5))
                cfg(cell["holiday"], text=name if len(name) <= room else name[:room - 1] + "…",
                    text_color=T["danger"] if inside else T["muted"])
                if not cell["holiday"].winfo_manager():
                    cell["holiday"].place(relx=1, x=-6, y=6, anchor="ne")
            elif cell["holiday"].winfo_manager():
                cell["holiday"].place_forget()
            evs = by_date.get(d, [])
            n_chips = len(evs) if len(evs) <= fit_all else fit_more
            hidden = len(evs) - n_chips
            for k, chip in enumerate(cell["chips"]):
                if k < n_chips:
                    e = evs[k]
                    cell["chip_events"][k] = e
                    text = e["title"] if e["time"] == "종일" else f"{e['time'][:5]} {e['title']}"
                    if e.get("moved"):  # 캘린더에서 옮긴 회차: 좁은 칸에서도 제목이 보이도록 시간 대신 표시
                        text = "✎ " + e["title"]
                    if len(text) > max_chars:
                        text = text[:max_chars - 1] + "…"
                    plan = e["kind"] == "plan"
                    if inside:
                        fg, tc = (T["primary"], "white") if plan else (T["accent"], T["on_accent"])
                    else:
                        fg = T["border"]
                        tc = (T["primary"] if T["mode"] == "light" else T["text"]) if plan else T["accent_text"]
                    cfg(chip, text=text, fg_color=fg, text_color=tc,
                        cursor="fleur" if self._movable(e) and self.on_move else "hand2")
                else:
                    cell["chip_events"][k] = None
            if hidden > 0:
                cfg(cell["more"], text=f"  +{hidden}건 더보기")
            layout = (n_chips, hidden > 0)  # 보이는 칩 수가 바뀔 때만 다시 배치한다 (순서를 지키려고 모두 다시)
            if cell.get("layout") != layout:
                for w in cell["chips"] + [cell["more"]]:
                    w.pack_forget()
                for chip in cell["chips"][:n_chips]:
                    chip.pack(fill="x", padx=4, pady=(0, CHIP_GAP))
                if hidden > 0:
                    cell["more"].pack(fill="x", padx=4)
                cell["layout"] = layout
        self._render_side(by_date.get(self.selected, []))

    def _render_side(self, evs):
        d = self.selected
        self.side_title.configure(text=f"{d.month}월 {d.day}일 ({WEEK_HEAD[(d.weekday() + 1) % 7]})")
        holiday = f" · {workday.holiday_name(d)}" if workday.holiday_name(d) else ""
        self.side_sub.configure(text=(f"일정 {len(evs)}건" if evs else "일정이 없습니다.") + holiday)
        # 같은 날짜·같은 일정이면 목록을 다시 만들지 않는다 (카드마다 위젯이 많아 다시 만들면 느림)
        key = (d, tuple((e["kind"], e["title"], e["time"], e["cal"], e.get("row"), e.get("orig"), e.get("start"),
                         e.get("moved")) for e in evs))
        if key == self._side_key:
            return
        self._side_key = key
        for w in self.side_list.winfo_children():
            w.destroy()
        site_keys = {(e["title"], e["time"]) for e in evs if e["kind"] == "site"}
        n_movable = 0
        for e in evs:
            plan = e["kind"] == "plan"
            movable = self._movable(e) and self.on_move
            n_movable += bool(movable)
            box = ctk.CTkFrame(self.side_list, fg_color=T["bg"], corner_radius=10,
                               border_width=1 if movable else 0, border_color=T["border"])
            box.pack(fill="x", pady=4, padx=4)
            ctk.CTkFrame(box, width=5, height=10, fg_color=T["primary"] if plan else T["accent"],
                         corner_radius=3).pack(side="left", fill="y", padx=(6, 0), pady=8)
            if movable:  # 끌 수 있다는 표시
                ctk.CTkLabel(box, text="⠿", font=F(16), text_color=T["muted"], width=16).pack(side="right", padx=(0, 8))
            body = ctk.CTkFrame(box, fg_color="transparent")
            body.pack(side="left", fill="x", expand=True, padx=10, pady=8)
            ctk.CTkLabel(body, text=e["title"], font=F(12, "bold"), text_color=T["text"], anchor="w",
                         justify="left", wraplength=170).pack(fill="x")
            meta = f"{e['time']} · {e['cal'] or '-'}"
            ctk.CTkLabel(body, text=meta, font=F(11), text_color=T["muted"], anchor="w", justify="left",
                         wraplength=170).pack(fill="x")
            tag = "업로드 예정" if plan else "홈넷 등록됨 (옮길 수 없음)" if self.on_move else "홈넷 등록됨"
            if plan and (e["title"], e["time"]) in site_keys:
                tag = "⚠ 이미 같은 일정이 등록되어 있음"
            ctk.CTkLabel(body, text=tag, font=F(10, "bold"),
                         text_color=T["danger"] if tag.startswith("⚠") else (T["primary"] if plan else T["accent_text"]),
                         anchor="w").pack(fill="x")
            if e.get("moved"):  # 옮긴 회차: 원래 날짜와 되돌리기
                row = ctk.CTkFrame(body, fg_color="transparent")
                row.pack(fill="x", pady=(2, 0))
                ctk.CTkLabel(row, text=f"✎ {e['orig'].month}/{e['orig'].day}에서 옮김", font=F(10),
                             text_color=T["muted"], anchor="w").pack(side="left")
                if self.on_restore:
                    ctk.CTkButton(row, text="원래대로", width=58, height=20, corner_radius=10, font=F(10),
                                  fg_color=T["chip"], text_color=T["primary"] if T["mode"] == "light" else T["text"],
                                  hover_color=T["border"],
                                  command=lambda ev=e: self.on_restore(ev)).pack(side="right")
            if movable:  # 카드 안 어디를 잡아도 끌 수 있게 (CTk 위젯 안쪽의 실제 Tk 위젯마다 한 번씩)
                for w in self._descendants(box):
                    if not self._inside_button(w):
                        self._bind_drag(w, lambda ev=e: ev, raw=True)
                        tk.Misc.configure(w, cursor="fleur")
        self.side_hint.configure(text="⠿ 표시된 일정을 끌어 달력의 다른 날짜에 놓으면 그 날짜로 옮겨집니다."
                                 if n_movable else "")

    @staticmethod
    def _descendants(w):
        out = [w]
        for c in w.winfo_children():
            out += CalendarView._descendants(c)
        return out

    @staticmethod
    def _inside_button(w):
        while w is not None:
            if isinstance(w, ctk.CTkButton):
                return True
            w = getattr(w, "master", None)
        return False
