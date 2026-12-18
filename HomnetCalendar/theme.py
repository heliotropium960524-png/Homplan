"""테마(색상)·글꼴·공통 위젯.

화면은 만들 때 T[...]의 현재 값을 읽는다. 테마를 바꾸면 App이 화면을 다시 그린다.
"""
import customtkinter as ctk

# 회사 로고 색: 파랑 #006FB4 · 연두 #8CC63E · 짙은 회색 #36373A
THEMES = {
    "블루": dict(
        desc="로고의 파랑을 중심으로 한 기본 테마", mode="light",
        primary="#006FB4", primary_hover="#005A93", accent="#8CC63E", accent_text="#2F5A0F", on_accent="#1F3D08",
        danger="#E0465E", danger_hover="#C23149",
        bg="#F1F6FA", card="#FFFFFF", text="#23303B", muted="#6B7C8A", border="#D9E5EE",
        header="#006FB4", header_text="#FFFFFF", header_sub="#CFE6F5",
        tab_unsel="#9CC6E3", tab_unsel_hover="#7FB4DA",
        row_sel="#D6EAF7", row_odd="#F7FAFD", row_checked="#FDE8EC",
        status_idle="#2A86C3", status_busy="#F0A33A", chip="#EAF3FA"),
    "그린": dict(
        desc="로고의 연두를 중심으로 한 밝은 테마", mode="light",
        primary="#4C9A2A", primary_hover="#3E8022", accent="#006FB4", accent_text="#004A78", on_accent="#FFFFFF",
        danger="#E0465E", danger_hover="#C23149",
        bg="#F3F8EF", card="#FFFFFF", text="#26331F", muted="#6E7D66", border="#DCE8D2",
        header="#4C9A2A", header_text="#FFFFFF", header_sub="#DDEFD0",
        tab_unsel="#A9CF92", tab_unsel_hover="#94C379",
        row_sel="#E1F0D5", row_odd="#F8FBF5", row_checked="#FDE8EC",
        status_idle="#5FAE3A", status_busy="#F0A33A", chip="#EDF5E6"),
    "네이비": dict(
        desc="짙은 남색 머리글에 연두 포인트, 차분한 업무용", mode="light",
        primary="#1F4E79", primary_hover="#183E61", accent="#8CC63E", accent_text="#2F5A0F", on_accent="#1F3D08",
        danger="#D9415A", danger_hover="#BC2E46",
        bg="#F2F4F8", card="#FFFFFF", text="#1F2733", muted="#6C7787", border="#DADFE8",
        header="#1B2F4B", header_text="#FFFFFF", header_sub="#B9C6D8",
        tab_unsel="#9AAAC2", tab_unsel_hover="#8396B3",
        row_sel="#DCE5F1", row_odd="#F8F9FB", row_checked="#FDE8EC",
        status_idle="#2C5A8A", status_busy="#E39A33", chip="#E8EDF4"),
    "퍼플": dict(
        desc="홈넷 화면과 같은 보라 계열", mode="light",
        primary="#5B3CC4", primary_hover="#4A2FA8", accent="#8CC63E", accent_text="#2F5A0F", on_accent="#1F3D08",
        danger="#E0465E", danger_hover="#C23149",
        bg="#F4F2FA", card="#FFFFFF", text="#2B2540", muted="#7A7391", border="#E3DEF3",
        header="#5B3CC4", header_text="#FFFFFF", header_sub="#DCD3FA",
        tab_unsel="#B9A9EE", tab_unsel_hover="#A693E8",
        row_sel="#E6DFFB", row_odd="#FAF9FE", row_checked="#FDE8EC",
        status_idle="#7A5FD6", status_busy="#F0A33A", chip="#EEEAF9"),
    "차콜": dict(
        desc="어두운 숯색 배경, 눈이 편한 야간용", mode="dark",
        primary="#2D8FD5", primary_hover="#2478B5", accent="#8CC63E", accent_text="#B5E07C", on_accent="#1F3D08",
        danger="#E5536A", danger_hover="#C93C53",
        bg="#16191E", card="#22262D", text="#E6E9ED", muted="#9AA3AD", border="#353B45",
        header="#1C2026", header_text="#FFFFFF", header_sub="#9AA3AD",
        tab_unsel="#3A414B", tab_unsel_hover="#48505B",
        row_sel="#2F4A63", row_odd="#262A31", row_checked="#4A2A32",
        status_idle="#2D8FD5", status_busy="#C98A2E", chip="#2C323A"),
}
DEFAULT_THEME = "블루"
OLD_NAMES = {"공단 블루": "블루", "공단 그린": "그린", "홈넷 퍼플": "퍼플", "다크": "차콜"}  # 이전 버전 설정 호환

T = dict(THEMES[DEFAULT_THEME])
T["name"] = DEFAULT_THEME

FONT = "맑은 고딕"


def set_theme(name):
    name = OLD_NAMES.get(name, name)
    if name not in THEMES:
        name = DEFAULT_THEME
    T.clear()
    T.update(THEMES[name])
    T["name"] = name
    ctk.set_appearance_mode(T["mode"])


def F(size=13, weight="normal"):
    return ctk.CTkFont(family=FONT, size=size, weight=weight)


def chip(master, text, command, width=80, corner_radius=13):
    """옅은 색 둥근 버튼. 좁은 칸에 여러 개 넣을 때는 corner_radius를 줄이면 글자 양옆 여백도 줄어든다."""
    return ctk.CTkButton(master, text=text, width=width, height=26, font=F(11), fg_color=T["chip"],
                         text_color=T["primary"] if T["mode"] == "light" else T["text"],
                         hover_color=T["border"], corner_radius=corner_radius, command=command)


def segmented(master, values, command, **kw):
    """선택된 칸은 테마 색, 나머지는 옅은 색인 버튼 묶음 (글자는 흰색)."""
    return ctk.CTkSegmentedButton(master, values=values, command=command, font=F(12, "bold"),
                                  selected_color=T["primary"], selected_hover_color=T["primary_hover"],
                                  unselected_color=T["tab_unsel"], unselected_hover_color=T["tab_unsel_hover"],
                                  fg_color=T["tab_unsel"], text_color="white", **kw)
