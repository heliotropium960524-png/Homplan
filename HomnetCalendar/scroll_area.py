"""세로 영역: 내용이 창보다 길 때만 스크롤바가 나타나고, 남는 높이는 foot 영역이 채운다."""
import tkinter as tk

import customtkinter as ctk

from theme import T

BAR_WIDTH = 14


class ScrollArea(ctk.CTkFrame):
    def __init__(self, master, width):
        """width: 내용 폭. 스크롤바 자리는 내용 오른쪽에 따로 비워 두어 스크롤바가 나타나도 내용이 밀리지 않는다."""
        super().__init__(master, fg_color="transparent", width=width + BAR_WIDTH)
        self.grid_propagate(False)
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)
        self.grid_columnconfigure(1, minsize=int(BAR_WIDTH * ctk.ScalingTracker.get_widget_scaling(self)))
        self.canvas = tk.Canvas(self, bg=T["bg"], highlightthickness=0, bd=0, yscrollincrement=24)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.bar = ctk.CTkScrollbar(self, width=10, command=self.canvas.yview, fg_color="transparent",
                                    button_color=T["border"], button_hover_color=T["muted"])
        self.canvas.configure(yscrollcommand=self.bar.set)
        self.holder = ctk.CTkFrame(self.canvas, fg_color=T["bg"], corner_radius=0)
        self.item = self.canvas.create_window(0, 0, anchor="nw", window=self.holder)
        self.body = ctk.CTkFrame(self.holder, fg_color=T["bg"], corner_radius=0)
        self.body.pack(fill="x")
        self.foot = ctk.CTkFrame(self.holder, fg_color=T["bg"], corner_radius=0, height=0)
        self.foot.pack(fill="both", expand=True)
        self.overflow = False
        for w in (self.canvas, self.body, self.foot):
            w.bind("<Configure>", self._fit, add="+")
        self.winfo_toplevel().bind("<MouseWheel>", self._on_wheel, add="+")

    def _fit(self, _event=None):
        need = self.body.winfo_reqheight() + self.foot.winfo_reqheight()
        view, width = self.canvas.winfo_height(), self.canvas.winfo_width()
        if view <= 1:
            return
        height = max(need, view)
        self.canvas.itemconfigure(self.item, width=width, height=height)
        self.canvas.configure(scrollregion=(0, 0, width, height))
        overflow = need > view
        if overflow != self.overflow:
            self.overflow = overflow
            if overflow:
                self.bar.grid(row=0, column=1, sticky="nse")
            else:
                self.bar.grid_remove()
                self.canvas.yview_moveto(0)

    def _on_wheel(self, event):
        if not self.winfo_exists() or not self.overflow:
            return
        under = self.winfo_containing(event.x_root, event.y_root)
        if under is not None and str(under).startswith(str(self.canvas)):
            self.canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")
