"""제목별 일괄 선택 줄: '☐ 테스트 (3건)'을 누르면 같은 제목의 일정이 모두 선택/해제된다.
검색 칸에 글자를 넣으면 그 글자가 들어간 제목만 보여준다.
제목 칸은 가벼운 Tk 글자(☐/☑)로 만든다. CTk 체크박스는 하나 만드는 데 20ms쯤 걸려 파일을 바꿀 때 느렸다."""
import tkinter as tk
import tkinter.font as tkfont

import customtkinter as ctk

from theme import FONT, T, F

MAX_SHOWN = 30

class TitleBar(ctk.CTkFrame):
    def __init__(self, master, on_toggle, **kw):
        """on_toggle(title, on): 그 제목의 일정을 모두 선택(on=True) 또는 해제"""
        super().__init__(master, fg_color=T["bg"], corner_radius=10, **kw)
        self.on_toggle = on_toggle
        self.counts, self.selected = {}, {}
        self._shown = None
        self._layout, self._boxes = None, {}  # 지금 만들어 둔 제목 칸 {제목: (글자 위젯, 보이는 글자)}
        scale = ctk.ScalingTracker.get_widget_scaling(self)
        self._font = tkfont.Font(family=FONT, size=-round(12 * scale))  # CTk 글자와 같은 크기 (음수 = 픽셀)

        ctk.CTkLabel(self, text="제목으로 선택", font=F(11, "bold"), text_color=T["muted"]).pack(
            side="left", padx=(12, 8), pady=6)
        # (CTkEntry는 textvariable을 쓰면 안내 문구가 안 보여서 입력값을 직접 읽는다)
        self.search = ctk.CTkEntry(self, width=170, height=30, corner_radius=15,
                                   placeholder_text="🔍 제목 검색", font=F(12), fg_color=T["card"],
                                   text_color=T["text"], border_color=T["border"],
                                   placeholder_text_color=T["muted"])
        self.search.pack(side="left", pady=6)
        self.search.bind("<KeyRelease>", lambda e: self._render())
        self.clear_btn = ctk.CTkButton(self, text="✕", width=26, height=26, corner_radius=13, font=F(11),
                                       fg_color="transparent", text_color=T["muted"], hover_color=T["border"],
                                       command=self.clear)
        self.strip = ctk.CTkScrollableFrame(self, orientation="horizontal", fg_color="transparent", height=30,
                                            scrollbar_button_color=T["border"],
                                            scrollbar_button_hover_color=T["muted"])
        self.strip.pack(side="right", fill="x", expand=True, padx=(8, 6), pady=2)

    def update_titles(self, counts, selected_counts):
        """counts: {제목: 전체 건수}, selected_counts: {제목: 선택된 건수}"""
        self.counts, self.selected = counts, selected_counts
        self._render()

    def text(self):
        return self.search.get().strip()

    def set_text(self, value):
        if self.search.get():  # 비어 있을 때 지우면 안내 문구까지 사라진다
            self.search.delete(0, "end")
        if value:
            self.search.insert(0, value)
        self._render()

    def clear(self):
        self.set_text("")
        self.focus_set()  # 포커스를 빼야 안내 문구가 다시 보인다

    def _render(self):
        q = self.text().lower()
        if q:
            self.clear_btn.pack(side="left", padx=(2, 0), after=self.search)
        else:
            self.clear_btn.pack_forget()
        items = [(t, n) for t, n in self.counts.items() if q in t.lower()]
        shown = (q, tuple((t, n, self.selected.get(t, 0)) for t, n in items), bool(self.counts))
        if shown == self._shown:
            return
        layout = (q, tuple(items), bool(self.counts))  # 보이는 제목이 그대로면 선택 표시만 고친다 (다시 만들면 느림)
        if self._boxes and layout == self._layout:
            self._shown = shown
            for title, n in items[:MAX_SHOWN]:
                box, label = self._boxes[title]
                sel = self.selected.get(title, 0)
                new = self._label(title, n, sel)
                if new != label:
                    box.configure(text=new, fg=self._color(sel, n))
                    self._boxes[title] = (box, new)
            return
        self._shown, self._layout, self._boxes = shown, layout, {}
        for w in self.strip.winfo_children():
            w.destroy()
        if not self.counts:
            msg = "목록에 일정이 표시되면 제목별로 한 번에 선택할 수 있습니다."
        elif not items:
            msg = f"'{self.text()}'이(가) 들어간 제목이 없습니다."
        else:
            msg = None
        if msg:
            ctk.CTkLabel(self.strip, text=msg, font=F(11), text_color=T["muted"]).pack(side="left")
            return
        if len(items) > MAX_SHOWN:  # 체크박스는 만들기 무거워서 제목이 많으면 앞부분만 만든다
            ctk.CTkLabel(self.strip, text=f"제목 {len(items)}개 중 {MAX_SHOWN}개 표시 · 검색으로 좁히세요", font=F(11),
                         text_color=T["muted"]).pack(side="left", padx=(0, 14))
        for title, n in items[:MAX_SHOWN]:
            sel = self.selected.get(title, 0)
            label = self._label(title, n, sel)
            box = tk.Label(self.strip, text=label, font=self._font, bg=T["bg"], fg=self._color(sel, n),
                           cursor="hand2", bd=0, padx=0, pady=2)
            box.bind("<Button-1>", lambda e, t=title: self.on_toggle(t, self.selected.get(t, 0) != self.counts.get(t)))
            box.pack(side="left", padx=(0, 16))
            self._boxes[title] = (box, label)

    @staticmethod
    def _label(title, n, sel):
        mark = "☑" if sel == n else "☐"
        return f"{mark} {title} ({n}건)" if sel in (0, n) else f"{mark} {title} ({sel}/{n}건)"

    @staticmethod
    def _color(sel, n):
        """모두 선택한 제목은 테마 색, 일부만 선택했거나 안 한 제목은 보통 글자색."""
        return (T["primary"] if T["mode"] == "light" else T["accent_text"]) if sel == n else T["text"]
