"""반복 설정 창."""
import datetime as dt
import tkinter as tk

import customtkinter as ctk

import repeat_rule
from date_picker import date_entry
from theme import T, F, segmented

CYCLES = ["없음", "매일", "매주", "매월", "분기", "반기", "직접입력"]
CYCLE_RULES = repeat_rule.CYCLES
UNITS = {"일": "day", "주": "week", "개월": "month"}


class RepeatDialog(ctk.CTkToplevel):
    """선택한 일정들에 적용할 반복 규칙을 고른다. 결과: self.result (규칙 dict / None=반복 없음 / 'cancel')."""

    def __init__(self, master, items, current=None):
        super().__init__(master)
        self.title("반복 설정")
        self.configure(fg_color=T["bg"])
        self.resizable(False, False)
        self.items = items
        self.first = items[0]["시작일"]
        self.result = "cancel"

        wrap = ctk.CTkFrame(self, fg_color=T["card"], corner_radius=14, border_width=1, border_color=T["border"])
        wrap.pack(fill="both", expand=True, padx=16, pady=16)
        head = f"🔁  반복 설정 — {items[0]['제목']}" + (f" 외 {len(items) - 1}건" if len(items) > 1 else "")
        ctk.CTkLabel(wrap, text=head, font=F(15, "bold"), text_color=T["text"]).pack(anchor="w", padx=20, pady=(16, 2))
        ctk.CTkLabel(wrap, text="반복 일정은 회차별 일정으로 나누어 홈넷에 등록됩니다.", font=F(11),
                     text_color=T["muted"]).pack(anchor="w", padx=20)

        body = ctk.CTkFrame(wrap, fg_color="transparent")
        body.pack(fill="x", padx=20, pady=(12, 0))
        body.grid_columnconfigure(1, weight=1)

        # 주기
        self._label(body, "반복 주기", 0)
        self.cycle = segmented(body, CYCLES, lambda _: self._refresh(), height=32)
        self.cycle.grid(row=0, column=1, sticky="w", pady=6)

        # 직접입력: N 일/주/개월 마다
        self.custom_row = ctk.CTkFrame(body, fg_color="transparent")
        self.every = tk.StringVar(value="2")
        ctk.CTkEntry(self.custom_row, textvariable=self.every, width=56, font=F(12), justify="center",
                     fg_color=T["card"], text_color=T["text"], border_color=T["border"]).pack(side="left")
        self.unit = ctk.CTkOptionMenu(self.custom_row, values=list(UNITS), width=80, font=F(12),
                                      fg_color=T["primary"], button_color=T["primary_hover"], command=lambda _: self._refresh())
        self.unit.pack(side="left", padx=6)
        ctk.CTkLabel(self.custom_row, text="마다", font=F(12), text_color=T["text"]).pack(side="left")
        self.every.trace_add("write", lambda *_: self._refresh())

        # 요일
        self.dow_row = ctk.CTkFrame(body, fg_color="transparent")
        self.dows = []
        for i, name in enumerate(repeat_rule.WEEKDAYS):
            v = tk.BooleanVar(value=False)
            color = T["danger"] if i == 0 else ("#3F7BD9" if i == 6 else T["text"])
            ctk.CTkCheckBox(self.dow_row, text=name, variable=v, width=48, font=F(12, "bold"), text_color=color,
                            fg_color=T["primary"], hover_color=T["primary_hover"], border_color=T["border"],
                            checkbox_width=20, checkbox_height=20, command=self._refresh).pack(side="left")
            self.dows.append(v)
        self.dow_hint = ctk.CTkLabel(body, text="선택하지 않으면 각 일정의 시작 요일에 반복합니다.", font=F(11),
                                     text_color=T["muted"])

        # 매월 기준
        self.mm_row = ctk.CTkFrame(body, fg_color="transparent")
        self.month_mode = tk.StringVar(value="date")
        wd = repeat_rule.WEEKDAYS[repeat_rule.sun_idx(self.first)]
        nth = "첫둘셋넷다"[(self.first.day - 1) // 7]
        for val, txt in (("date", f"같은 날짜 (예: {self.first.day}일)"), ("nth", f"같은 순서 요일 (예: {nth}째 {wd}요일)")):
            ctk.CTkRadioButton(self.mm_row, text=txt, variable=self.month_mode, value=val, font=F(12),
                               text_color=T["text"], fg_color=T["primary"], hover_color=T["primary_hover"],
                               command=self._refresh).pack(side="left", padx=(0, 14))

        # 종료
        self.end_row = ctk.CTkFrame(body, fg_color="transparent")
        self.end_mode = tk.StringVar(value="count")
        ctk.CTkRadioButton(self.end_row, text="", variable=self.end_mode, value="count", width=24,
                           fg_color=T["primary"], hover_color=T["primary_hover"], command=self._refresh).pack(side="left")
        self.count = tk.StringVar(value="4")
        ctk.CTkEntry(self.end_row, textvariable=self.count, width=56, font=F(12), justify="center",
                     fg_color=T["card"], text_color=T["text"], border_color=T["border"]).pack(side="left")
        ctk.CTkLabel(self.end_row, text="회 반복", font=F(12), text_color=T["text"]).pack(side="left", padx=(6, 22))
        self.count.trace_add("write", lambda *_: self._refresh())
        ctk.CTkRadioButton(self.end_row, text="", variable=self.end_mode, value="until", width=24,
                           fg_color=T["primary"], hover_color=T["primary_hover"], command=self._refresh).pack(side="left")
        self.until = date_entry(self.end_row, self.first + dt.timedelta(days=30))
        self.until.pack(side="left")
        self.until.on_change(lambda: (self.end_mode.set("until"), self._refresh()))
        ctk.CTkLabel(self.end_row, text="까지", font=F(12), text_color=T["text"]).pack(side="left", padx=6)

        self.body = body
        self.preview = ctk.CTkLabel(wrap, text="", font=F(12), text_color=T["primary"], justify="left", anchor="w",
                                    wraplength=520, fg_color=T["bg"], corner_radius=8)
        self.preview.pack(fill="x", padx=20, pady=(12, 0), ipady=8, ipadx=8)

        btns = ctk.CTkFrame(wrap, fg_color="transparent")
        btns.pack(fill="x", padx=20, pady=16)
        ctk.CTkButton(btns, text="적용", width=110, height=36, font=F(13, "bold"), fg_color=T["primary"],
                      hover_color=T["primary_hover"], command=self._apply).pack(side="right")
        ctk.CTkButton(btns, text="취소", width=90, height=36, font=F(13), fg_color=T["chip"], text_color=T["text"],
                      hover_color=T["border"], command=self.destroy).pack(side="right", padx=8)

        self._load(current)
        self._refresh()
        self.transient(master)
        self.after(50, self._center)
        self.grab_set()

    def _label(self, master, text, row):
        lbl = ctk.CTkLabel(master, text=text, font=F(12, "bold"), text_color=T["muted"], width=80, anchor="w")
        lbl.grid(row=row, column=0, sticky="w", pady=6)
        return lbl

    def _center(self):
        self.update_idletasks()
        m = self.master
        x = m.winfo_rootx() + (m.winfo_width() - self.winfo_width()) // 2
        y = m.winfo_rooty() + (m.winfo_height() - self.winfo_height()) // 3
        self.geometry(f"+{max(x, 0)}+{max(y, 0)}")
        self.focus_force()

    def _load(self, rule):
        """기존 규칙을 화면에 채운다."""
        if not rule:
            self.cycle.set("매주")  # 반복을 설정하려고 연 창이므로 가장 흔한 '매주'로 시작
            return
        every, unit = int(rule.get("every") or 1), rule["unit"]
        simple = {v: k for k, v in CYCLE_RULES.items()}.get((unit, every))
        if simple:
            self.cycle.set(simple)
        else:
            self.cycle.set("직접입력")
            self.every.set(str(every))
            self.unit.set({v: k for k, v in UNITS.items()}[unit])
        for i, v in enumerate(self.dows):
            v.set(i in (rule.get("weekdays") or []))
        self.month_mode.set(rule.get("month_mode") or "date")
        if rule.get("until"):
            self.end_mode.set("until")
            self.until.set_date(rule["until"])
        elif rule.get("count"):
            self.end_mode.set("count")
            self.count.set(str(rule["count"]))

    def _rule(self):
        """화면 값 → 규칙. 입력 오류면 문자열(오류 메시지)."""
        c = self.cycle.get()
        if c == "없음":
            return None
        if c == "직접입력":
            try:
                every = int(self.every.get())
                assert 1 <= every <= 365
            except (ValueError, AssertionError):
                return "반복 간격은 1~365 사이 숫자로 입력하세요."
            unit = UNITS[self.unit.get()]
        else:
            unit, every = CYCLE_RULES[c]
        rule = {"unit": unit, "every": every, "count": None, "until": None,
                "weekdays": [i for i, v in enumerate(self.dows) if v.get()] if unit == "week" else [],
                "month_mode": self.month_mode.get() if unit == "month" else None}
        if self.end_mode.get() == "count":
            try:
                rule["count"] = int(self.count.get())
                assert 1 <= rule["count"] <= repeat_rule.MAX_OCCURRENCES
            except (ValueError, AssertionError):
                return f"반복 횟수는 1~{repeat_rule.MAX_OCCURRENCES} 사이 숫자로 입력하세요."
        else:
            rule["until"] = self.until.get_date()
            if rule["until"] < self.first:
                return "종료일이 일정 시작일보다 빠릅니다."
        return rule

    def _refresh(self):
        c = self.cycle.get()
        unit = UNITS.get(self.unit.get()) if c == "직접입력" else CYCLE_RULES.get(c, (None,))[0]
        rows = [(self.custom_row, c == "직접입력", "간격"), (self.dow_row, unit == "week", "요일"),
                (self.mm_row, unit == "month", "기준"), (self.end_row, c != "없음", "종료")]
        for w in self.body.grid_slaves():
            if int(w.grid_info()["row"]) > 0:
                w.grid_forget()
        r = 1
        for w, show, label in rows:
            if show:
                self._label(self.body, label, r)
                w.grid(row=r, column=1, sticky="w", pady=6)
                r += 1
                if w is self.dow_row:
                    self.dow_hint.grid(row=r, column=1, sticky="w", pady=(0, 4))
                    r += 1

        rule = self._rule()
        if isinstance(rule, str):
            self.preview.configure(text="⚠ " + rule, text_color=T["danger"])
            return
        if rule is None:
            self.preview.configure(text="반복하지 않습니다. (일정 1건 그대로 등록)", text_color=T["muted"])
            return
        dates = repeat_rule.expand(self.first, rule, None)
        shown = ", ".join(f"{d:%m/%d}({repeat_rule.WEEKDAYS[repeat_rule.sun_idx(d)]})" for d in dates[:8])
        more = f" … 외 {len(dates) - 8}회" if len(dates) > 8 else ""
        cap = f"\n※ 최대 {repeat_rule.MAX_OCCURRENCES}회까지만 등록됩니다." if len(dates) >= repeat_rule.MAX_OCCURRENCES else ""
        self.preview.configure(text=f"{repeat_rule.describe(rule, self.first)}  →  총 {len(dates)}회\n{shown}{more}{cap}",
                               text_color=T["primary"])

    def _apply(self):
        rule = self._rule()
        if isinstance(rule, str):
            return
        self.result = rule
        self.destroy()
