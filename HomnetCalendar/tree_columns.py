"""목록 열 폭: 글자 폭에 맞게 나누고 창 크기를 따라가며, 사용자가 경계를 끌면 그 비율을 기억한다."""
import tkinter.font as tkfont

import storage


class FitColumns:
    def __init__(self, tree, key, spec, font, head_font):
        """spec: {열 이름: (가장 긴 내용의 예, 남는 폭을 나눠 가질 비율)}.
        비율 0은 폭을 고정하고, 경계를 끌 수도 없다.
        비율 1은 내용 길이가 일정한 칸으로 보고, 창이 좁아져도 내용 폭 아래로 줄이지 않는다."""
        self.tree, self.key = tree, key
        self.columns = [c for c in spec if spec[c][1]]  # 고정 열을 뺀, 폭을 나눠 갖는 열
        self.locked = [c for c in spec if not spec[c][1]]
        self.weight = {c: spec[c][1] for c in self.columns}
        body, head = tkfont.Font(root=tree, font=font), tkfont.Font(root=tree, font=head_font)
        pad = body.measure("가가")
        self.floor = {c: head.measure(c + " ▲") + pad for c in spec}  # 머리글이 잘리지 않는 최소 폭
        self.base = {c: max(body.measure(spec[c][0]) + pad, self.floor[c]) for c in spec}
        self.fixed = sum(self.base[c] for c in self.locked)
        saved = storage.load_config().get("list_columns", {}).get(key)
        # 사용자가 정한 열별 비율 (고정 열이 들어 있던 이전 저장값은 나머지 열의 비율만 쓴다)
        self.share = None
        if saved and set(self.columns) <= set(saved):
            total = sum(saved[c] for c in self.columns)
            self.share = {c: saved[c] / total for c in self.columns}
        self.width = 0  # 고정 열을 뺀 폭
        self.applied = {}
        for c in spec:
            tree.column(c, minwidth=self.floor[c], stretch=False)
        for c in self.locked:
            tree.column(c, width=self.base[c], minwidth=self.base[c])
        tree.bind("<Configure>", self._on_resize, add="+")
        tree.bind("<ButtonRelease-1>", self._on_release, add="+")
        for seq in ("<Motion>", "<Button-1>", "<Double-Button-1>"):
            tree.bind(seq, self._block_locked, add="+")

    def _block_locked(self, event):
        """고정 열의 경계에서는 폭 조절 커서와 끌기를 막는다."""
        if (self.tree.identify_region(event.x, event.y) == "separator"
                and self.tree.column(self.tree.identify_column(event.x), "id") in self.locked):
            return "break"

    def _want(self):
        if self.share:
            return {c: self.share[c] * self.width for c in self.columns}
        spare = self.width - sum(self.base[c] for c in self.columns)
        total = sum(self.weight.values())
        return {c: self.base[c] + max(spare, 0) * self.weight[c] / total for c in self.columns}

    def _apply(self, want, floor):
        """want대로 나누되 최소 폭을 지키고, 넘치는 만큼은 여유가 있는 열에서 비율대로 줄인다."""
        widths = {c: max(want[c], floor[c]) for c in self.columns}
        over = sum(widths.values()) - self.width
        room = sum(widths[c] - floor[c] for c in self.columns)
        if over > 0 and room > 0:
            rate = min(1, over / room)
            widths = {c: widths[c] - (widths[c] - floor[c]) * rate for c in self.columns}
        widths = {c: round(w) for c, w in widths.items()}
        if room >= over:  # 반올림 오차는 가장 넓은 열이 받아서 오른쪽 여백을 남기지 않는다
            top = max(widths, key=widths.get)
            widths[top] += self.width - sum(widths.values())
        for c, w in widths.items():
            self.tree.column(c, width=w)
        self.applied = widths

    def _on_resize(self, event):
        width = event.width - self.fixed
        if event.width > 1 and width != self.width:
            self.width = width
            fixed = {} if self.share else {c: self.base[c] for c in self.columns if self.weight[c] <= 1}
            self._apply(self._want(), {**self.floor, **fixed})

    def _on_release(self, _event):
        moved = [c for c in self.columns if self.tree.column(c, "width") != self.applied.get(c)]
        if not moved or not self.applied:
            return
        col = moved[0]
        others = [c for c in self.columns if c != col]
        new = min(self.tree.column(col, "width"), self.width - sum(self.floor[c] for c in others))
        scale = (self.width - new) / sum(self.applied[c] for c in others)
        want = {c: self.applied[c] * scale for c in others}
        want[col] = new
        self._apply(want, {**self.floor, col: new})  # 끈 열은 그대로 두고 나머지가 맞춰 줄거나 늘어난다
        self.share = {c: self.applied[c] / self.width for c in self.columns}
        saved = storage.load_config().get("list_columns", {})
        storage.save_config(list_columns={**saved, self.key: self.share})
