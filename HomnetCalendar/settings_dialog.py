"""환경설정 팝업 (테마 / 홈넷 자동 로그인). 달력처럼 ⚙ 버튼 아래에 열리고, 바깥을 누르면 닫힌다."""
import os
import tkinter as tk

import customtkinter as ctk

import storage
from date_picker import _work_area, round_corners
from theme import THEMES, T, F, segmented

TAB_THEME, TAB_LOGIN = "🎨 테마", "🔑 홈넷 로그인"


class SettingsDialog(tk.Toplevel):
    def __init__(self, master, on_theme, anchor, tab=TAB_THEME):
        super().__init__(master)
        self.withdraw()
        self.overrideredirect(True)
        self.configure(bg=T["border"])
        self.attributes("-topmost", True)
        self.on_theme = on_theme
        self.anchor = anchor

        wrap = ctk.CTkFrame(self, fg_color=T["card"], corner_radius=0)
        wrap.pack(fill="both", expand=True, padx=1, pady=1)
        top = ctk.CTkFrame(wrap, fg_color="transparent")
        top.pack(fill="x", padx=20, pady=(16, 10))
        ctk.CTkLabel(top, text="⚙  환경설정", font=F(16, "bold"), text_color=T["text"]).pack(side="left")
        self.tabs = segmented(top, [TAB_THEME, TAB_LOGIN], self._show_tab, height=30)
        self.tabs.pack(side="right")

        self.body = ctk.CTkFrame(wrap, fg_color="transparent", width=496, height=380)
        self.body.pack(padx=20)
        self.body.pack_propagate(False)
        self.pages = {TAB_THEME: self._theme_page(self.body), TAB_LOGIN: self._login_page(self.body)}
        self.tabs.set(tab)
        self._show_tab(tab)

        foot = ctk.CTkFrame(wrap, fg_color="transparent")
        foot.pack(fill="x", padx=20, pady=(10, 16))
        ctk.CTkButton(foot, text="📁 데이터 폴더 열기", width=130, height=30, font=F(11), fg_color=T["chip"],
                      text_color=T["text"], hover_color=T["border"],
                      command=lambda: os.startfile(storage.DATA_DIR)).pack(side="left")
        ctk.CTkButton(foot, text="닫기", width=90, height=30, font=F(12, "bold"), fg_color=T["primary"],
                      hover_color=T["primary_hover"], text_color="white", command=self.close).pack(side="right")

        self.bind("<Button-1>", self._click)
        self.bind("<Escape>", lambda e: self.close())
        self.bind("<FocusOut>", lambda e: self.after(50, self._check_focus))
        self._place()
        self.deiconify()
        self.update_idletasks()
        round_corners(self)
        self.grab_set()
        self.focus_force()

    def _place(self):
        """⚙ 버튼 아래, 오른쪽 끝을 맞춰 연다. 화면을 벗어나면 안쪽으로 옮긴다."""
        self.update_idletasks()
        w, h = self.winfo_reqwidth(), self.winfo_reqheight()
        a = self.anchor
        x, y = a.winfo_rootx() + a.winfo_width() - w, a.winfo_rooty() + a.winfo_height() + 6
        try:
            left, top, right, bottom = _work_area(a.winfo_rootx(), a.winfo_rooty())
        except (OSError, AttributeError):
            left, top, right, bottom = 0, 0, a.winfo_screenwidth(), a.winfo_screenheight()
        self.geometry(f"+{max(left, min(x, right - w))}+{max(top, min(y, bottom - h))}")

    def close(self):
        if self.winfo_exists():
            self.grab_release()
            self.destroy()

    def _click(self, e):
        x, y = e.x_root - self.winfo_rootx(), e.y_root - self.winfo_rooty()
        if not (0 <= x < self.winfo_width() and 0 <= y < self.winfo_height()):
            self.close()

    def _check_focus(self):
        if self.winfo_exists() and self.focus_displayof() is None:  # 다른 프로그램으로 전환
            self.close()

    def _show_tab(self, tab):
        for name, page in self.pages.items():
            page.pack_forget()
        self.pages[tab].pack(fill="both", expand=True)

    # ---------- 테마 ----------
    def _theme_page(self, master):
        page = ctk.CTkFrame(master, fg_color="transparent")
        ctk.CTkLabel(page, text="테마를 누르면 바로 적용되고, 다음 실행 때도 유지됩니다.", font=F(11),
                     text_color=T["muted"]).pack(anchor="w", pady=(0, 6))
        grid = ctk.CTkFrame(page, fg_color="transparent")
        grid.pack(anchor="w")
        for i, (name, th) in enumerate(THEMES.items()):
            self._theme_card(grid, name, th).grid(row=i // 2, column=i % 2, padx=(0, 12), pady=6, sticky="nsew")
        return page

    # ---------- 홈넷 자동 로그인 ----------
    def _login_page(self, master):
        page = ctk.CTkFrame(master, fg_color="transparent")
        uid, has_pw, auto = storage.load_login()
        ctk.CTkLabel(page, text="홈넷 로그인 화면이 나오면 저장한 사번·비밀번호로 자동 로그인합니다.", font=F(11),
                     text_color=T["muted"]).pack(anchor="w", pady=(0, 12))

        form = ctk.CTkFrame(page, fg_color=T["bg"], corner_radius=12)
        form.pack(fill="x")
        form.grid_columnconfigure(1, weight=1)
        entry = dict(height=34, font=F(13), fg_color=T["card"], text_color=T["text"], border_color=T["border"],
                     placeholder_text_color=T["muted"])
        ctk.CTkLabel(form, text="사번 (ID)", font=F(12, "bold"), text_color=T["text"]).grid(
            row=0, column=0, sticky="w", padx=(16, 12), pady=(16, 6))
        self.uid = ctk.CTkEntry(form, placeholder_text="사번 입력", **entry)
        self.uid.grid(row=0, column=1, columnspan=2, sticky="ew", padx=(0, 16), pady=(16, 6))
        if uid:
            self.uid.insert(0, uid)
        ctk.CTkLabel(form, text="비밀번호", font=F(12, "bold"), text_color=T["text"]).grid(
            row=1, column=0, sticky="w", padx=(16, 12), pady=6)
        self.pw = ctk.CTkEntry(form, show="•",
                               placeholder_text="저장된 비밀번호 있음 (바꿀 때만 입력)" if has_pw else "비밀번호 입력",
                               **entry)
        self.pw.grid(row=1, column=1, sticky="ew", pady=6)
        self.pw_shown = False
        self.eye = ctk.CTkButton(form, text="👁", width=34, height=34, corner_radius=8, font=F(13), fg_color=T["card"],
                                 text_color=T["text"], hover_color=T["border"], border_width=1,
                                 border_color=T["border"], command=self._toggle_pw)
        self.eye.grid(row=1, column=2, padx=(6, 16), pady=6)
        self.auto = tk.BooleanVar(value=auto)
        ctk.CTkCheckBox(form, text="홈넷 자동 로그인 사용", variable=self.auto, font=F(13, "bold"),
                        text_color=T["text"], fg_color=T["primary"], hover_color=T["primary_hover"],
                        border_color=T["muted"], checkbox_width=22, checkbox_height=22).grid(
            row=2, column=0, columnspan=3, sticky="w", padx=16, pady=(8, 16))

        btns = ctk.CTkFrame(page, fg_color="transparent")
        btns.pack(fill="x", pady=(12, 0))
        ctk.CTkButton(btns, text="💾 저장", width=110, height=34, font=F(13, "bold"), fg_color=T["primary"],
                      hover_color=T["primary_hover"], text_color="white", command=self._save_login).pack(side="left")
        ctk.CTkButton(btns, text="저장 정보 삭제", width=110, height=34, font=F(12), fg_color=T["chip"],
                      text_color=T["danger"], hover_color=T["border"], command=self._clear_login).pack(side="left",
                                                                                                    padx=8)
        self.login_msg = ctk.CTkLabel(btns, text="", font=F(12, "bold"), text_color=T["primary"])
        self.login_msg.pack(side="left", padx=6)

        note = ("🔒 비밀번호는 이 PC의 Windows 계정으로 암호화해 저장합니다. 다른 PC나 다른 Windows 사용자는 읽을 수 없습니다.\n"
                "⚠ 자동 로그인에 실패하면 계정 잠김을 막기 위해 다시 시도하지 않고, 열린 창에서 직접 로그인하도록 안내합니다.")
        ctk.CTkLabel(page, text=note, font=F(11), text_color=T["muted"], justify="left", anchor="w",
                     wraplength=490).pack(fill="x", pady=(16, 0))
        return page

    def _toggle_pw(self):
        self.pw_shown = not self.pw_shown
        self.pw.configure(show="" if self.pw_shown else "•")

    def _save_login(self):
        uid, pw = self.uid.get().strip(), self.pw.get()
        _, has_pw, _ = storage.load_login()
        if self.auto.get() and (not uid or not (pw or has_pw)):
            self.login_msg.configure(text="사번과 비밀번호를 입력하세요.", text_color=T["danger"])
            return
        try:
            storage.save_login(uid, pw if pw else None, self.auto.get())
        except OSError as e:
            self.login_msg.configure(text=str(e), text_color=T["danger"])
            return
        self.pw.delete(0, "end")
        self.pw.configure(placeholder_text="저장된 비밀번호 있음 (바꿀 때만 입력)" if (pw or has_pw) else "비밀번호 입력")
        self.focus_set()
        state = "자동 로그인 켜짐" if self.auto.get() else "자동 로그인 꺼짐"
        self.login_msg.configure(text=f"✓ 저장했습니다 ({state})", text_color=T["primary"] if T["mode"] == "light"
                                 else T["accent_text"])
        if hasattr(self.master, "log"):
            self.master.log(f"홈넷 로그인 정보 저장 ({state})")

    def _clear_login(self):
        storage.clear_login()
        self.uid.delete(0, "end")
        self.pw.delete(0, "end")
        self.auto.set(False)
        self.pw.configure(placeholder_text="비밀번호 입력")
        self.focus_set()
        self.login_msg.configure(text="저장된 로그인 정보를 삭제했습니다.", text_color=T["muted"])
        if hasattr(self.master, "log"):
            self.master.log("홈넷 로그인 정보 삭제")

    def _theme_card(self, master, name, th):
        current = name == T["name"]
        card = ctk.CTkFrame(master, fg_color=th["card"], corner_radius=12, width=230, height=96,
                            border_width=3 if current else 1,
                            border_color=T["primary"] if current else T["border"])
        card.grid_propagate(False)
        # 미리보기: 머리글 색 띠 + 포인트 색 줄
        bar = ctk.CTkFrame(card, fg_color=th["header"], corner_radius=8, width=210, height=26)
        bar.place(x=10, y=10)
        ctk.CTkLabel(bar, text=name, font=F(12, "bold"), text_color=th["header_text"], height=26).place(x=10, y=0)
        ctk.CTkFrame(card, fg_color=th["accent"], width=210, height=4, corner_radius=2).place(x=10, y=38)
        dots = ctk.CTkFrame(card, fg_color="transparent")
        dots.place(x=10, y=50)
        for key in ("primary", "accent", "bg", "text"):
            ctk.CTkFrame(dots, width=16, height=16, corner_radius=8, fg_color=th[key], border_width=1,
                         border_color=th["border"]).pack(side="left", padx=(0, 4))
        ctk.CTkLabel(card, text="✓ 사용 중" if current else "", font=F(11, "bold"), text_color=T["primary"],
                     height=16).place(relx=1, x=-12, y=50, anchor="ne")
        ctk.CTkLabel(card, text=th["desc"], font=F(10), text_color=th["muted"], height=16).place(x=10, y=72)

        def pick(_e=None):
            if not current:  # 이 팝업도 다시 만들어지므로 클릭 처리가 끝난 뒤에 바꾼다
                self.master.after_idle(self.on_theme, name)

        for w in [card, bar, dots] + list(card.winfo_children()) + list(dots.winfo_children()) + list(bar.winfo_children()):
            w.bind("<Button-1>", pick)
            w.configure(cursor="hand2")
        return card
