"""홈넷 자동화 (Playwright + Microsoft Edge).

브라우저는 전용 스레드 하나에서만 다룬다(Playwright sync API 제약).
프로그램이 켜져 있는 동안 Edge 창을 유지해서, 로그인은 한 번만 하면 된다.
"""
import json
import queue
import re
import threading
import time
from datetime import datetime, timedelta

import excel_io
import repeat_rule

BASE ="https://homnet.kohom.or.kr"
CAL_URL = BASE + "/sch/?scheType=emp"  # 메인 화면의 '임직원 일정'과 같은 주소
LOGIN_TIMEOUT = 600  # 로그인 대기 최대 10분
FORM_TIMEOUT = 20  # [일정 등록]을 누른 뒤 등록 화면(업로드 칸·캘린더 목록)을 기다리는 시간(초)
DELETE_TRIES = 3  # 홈넷이 가끔 오류 페이지를 돌려주므로 삭제 요청은 다시 시도한다
DELETE_PARALLEL = 4  # 삭제 요청을 동시에 보내는 수 (하나씩 보내면 건수가 많을 때 느림)
DELETE_FAIL_REASONS = {0: "네트워크 오류", 403: "삭제 권한 없음", 404: "홈넷에 없는 일정"}
CYCLE_MARGIN = timedelta(days=366)  # 주기 추정용으로 조회 기간 앞뒤를 더 본다 (분기·반기·매년은 기간 안에 1건뿐일 수 있음)


class HomnetError(Exception):
    pass


class HomnetBot:
    def __init__(self, profile_dir, log, get_login=None, progress=None):
        """get_login(): 자동 로그인 정보 (사번, 비밀번호) 또는 None — 로그인 화면을 만날 때마다 새로 읽는다.
        progress(진행률 0~1 또는 None, 할 일, count=(끝낸 건수, 전체), wait=사용자가 할 일 있음): 진행 팝업용."""
        self.profile_dir = profile_dir
        self.log = log
        self.get_login = get_login
        self.progress = progress or (lambda *a, **k: None)
        self._failed_login = None  # 실패한 로그인 정보 (같은 정보로 반복 시도해 계정이 잠기지 않게)
        self.jobs = queue.Queue()
        self._pw = None
        self._ctx = None
        self._page = None
        threading.Thread(target=self._loop, daemon=True).start()

    # ---------- 스레드 ----------
    def submit(self, fn):
        self.jobs.put(fn)

    def shutdown(self):
        self.jobs.put(None)

    def _loop(self):
        while True:
            fn = self.jobs.get()
            if fn is None:
                break
            fn()
        try:
            if self._ctx:
                self._ctx.close()
            if self._pw:
                self._pw.stop()
        except Exception:  # noqa: BLE001
            pass

    # ---------- 브라우저 ----------
    def _alive(self):
        try:
            return self._page is not None and not self._page.is_closed() and bool(self._ctx.pages)
        except Exception:  # noqa: BLE001
            return False

    def _browser(self):
        if self._alive():
            return self._page
        from playwright.sync_api import sync_playwright
        if self._pw is None:
            self._pw = sync_playwright().start()
        if self._ctx is not None:
            try:
                self._ctx.close()
            except Exception:  # noqa: BLE001
                pass
        self.log("Edge 브라우저를 여는 중... (최소화한 채로 작업)")
        try:
            # 화면 밖에서 열고 바로 최소화한다 (작업하는 동안 Edge 창이 앞을 가리지 않게)
            self._ctx = self._pw.chromium.launch_persistent_context(
                self.profile_dir, channel="msedge", headless=False, no_viewport=True,
                args=["--window-position=-32000,-32000"], ignore_default_args=["--no-sandbox", "--enable-automation"])
        except Exception as e:  # noqa: BLE001
            raise HomnetError("Edge를 열지 못했습니다. 이 프로그램이 띄운 Edge 창이 남아 있다면 닫고 다시 시도하세요.\n"
                              f"({str(e).splitlines()[0]})")
        self._page = self._ctx.pages[0] if self._ctx.pages else self._ctx.new_page()
        self._window(self._page, "minimized")
        return self._page

    def _window(self, pg, state):
        """Edge 창을 최소화(minimized)하거나, 로그인처럼 사용자가 봐야 할 때 화면에 띄운다(normal).
        최소화한 창에서도 페이지 이동·입력·클릭·업로드·조회가 되는 것을 확인함 (클릭만 1~2초 느려짐)."""
        try:
            cdp = self._ctx.new_cdp_session(pg)
            wid = cdp.send("Browser.getWindowForTarget")["windowId"]
            cdp.send("Browser.setWindowBounds", {"windowId": wid, "bounds": {"windowState": state}})
            if state == "normal":  # 처음에 화면 밖에서 열었으므로 화면 안으로 옮긴다
                cdp.send("Browser.setWindowBounds",
                         {"windowId": wid, "bounds": {"left": 80, "top": 60, "width": 1280, "height": 900}})
                pg.bring_to_front()
            cdp.detach()
        except Exception as e:  # noqa: BLE001
            self.log(f"⚠ Edge 창 {'최소화' if state == 'minimized' else '표시'} 실패: {str(e).splitlines()[0]}")

    @staticmethod
    def _call_js(pg, fn, *args):
        """페이지에서 async 함수 fn(*args)를 실행하고 결과를 돌려준다.
        홈넷이 전역 Map을 덮어써서 Playwright의 인자/결과 직렬화가 깨지므로 JSON 문자열로 주고받는다."""
        code = f"async () => JSON.stringify(await ({fn})(...{json.dumps(list(args))}))"
        return json.loads(pg.evaluate(code))

    @staticmethod
    def _wait_js(pg, expr, timeout, what):
        """expr이 참이 될 때까지 기다린다.
        (홈넷 스크립트가 전역 Map을 덮어써서 Playwright의 wait_for_function은 쓸 수 없다)"""
        t0 = time.time()
        while time.time() - t0 < timeout:
            try:
                if pg.evaluate(expr):
                    return
            except Exception:  # noqa: BLE001  (페이지 이동 중)
                pass
            pg.wait_for_timeout(300)
        raise HomnetError(f"{what} 대기 시간이 지났습니다. 다시 시도해 주세요.")

    def _auto_login(self, pg):
        """저장된 사번·비밀번호로 로그인한다. 성공하면 True. 실패하면 직접 로그인하도록 False."""
        cred = self.get_login() if self.get_login else None
        if not cred:
            return False
        if cred == self._failed_login:
            self.log("⚠ 저장된 로그인 정보로 이미 실패했습니다. 환경설정에서 사번/비밀번호를 확인하세요.")
            return False
        uid, pw = cred
        self.log(f"🔑 저장된 정보로 홈넷 자동 로그인 중... (사번 {uid})")
        alerts = []

        def on_dialog(d):
            alerts.append(d.message)
            d.accept()

        pg.on("dialog", on_dialog)
        try:
            # 로그인 화면에 같은 id의 입력칸이 숨은 채로 하나 더 있어서 보이는 칸만 쓴다
            pg.locator("#userId:visible").first.fill(uid)
            pg.locator("#password:visible").first.fill(pw)
            pg.locator("#btnLogin:visible").first.click()
            t0 = time.time()
            while "/login" in pg.url and time.time() - t0 < 15:
                pg.wait_for_timeout(500)
        except Exception as e:  # noqa: BLE001
            alerts.append(str(e).splitlines()[0])
        finally:
            pg.remove_listener("dialog", on_dialog)
        if "/login" in pg.url:
            self._failed_login = cred
            self.log("⚠ 자동 로그인 실패" + (f" ({alerts[0]})" if alerts else "")
                     + " — 사번/비밀번호를 확인하세요. 이번에는 열린 창에서 직접 로그인해 주세요.")
            return False
        self._failed_login = None
        self.log("자동 로그인 완료")
        return True

    def _open_calendar(self):
        """임직원 일정 화면을 연다. Edge 창이 닫혀 있으면 새로 열어 한 번 더 시도한다.
        창이 닫힌 사실은 Playwright를 호출해야 드러나므로 _alive()만으로는 미리 알 수 없다."""
        try:
            return self._enter_calendar()
        except HomnetError:
            raise
        except Exception as e:  # noqa: BLE001
            if "has been closed" not in str(e):
                raise
        self.log("Edge 창이 닫혀 있어 다시 엽니다.")
        self._page = None
        return self._enter_calendar()

    def _enter_calendar(self):
        """임직원 일정 화면을 열고, 로그인 화면이면 사용자가 로그인할 때까지 기다린다."""
        pg = self._browser()
        self._window(pg, "minimized")  # 사용자가 창을 띄워 두었어도 작업은 최소화한 채로
        pg.goto(CAL_URL, wait_until="domcontentloaded")
        if "/login" in pg.url and self._auto_login(pg):
            pg.wait_for_load_state("domcontentloaded")
            if "/sch/" not in pg.url:
                pg.goto(CAL_URL, wait_until="domcontentloaded")
        if "/login" in pg.url:
            self.log("🔑 홈넷 로그인 화면입니다. 열린 Edge 창에서 로그인해 주세요. (최대 10분 대기)")
            self.progress(None, "🔑 Edge 창에서 홈넷에 로그인해 주세요", wait=True)
            self._window(pg, "normal")  # 로그인할 때만 Edge 창을 화면에 띄운다
            t0 = time.time()
            while "/login" in pg.url:
                if time.time() - t0 > LOGIN_TIMEOUT:
                    raise HomnetError("로그인 대기 시간이 지났습니다. 다시 실행해 주세요.")
                pg.wait_for_timeout(1000)
            self.log("로그인 확인")
            self._window(pg, "minimized")
            self.progress(None, "로그인 확인 · 홈넷 접속 중…")
            pg.wait_for_load_state("domcontentloaded")
            if "/sch/" not in pg.url:
                pg.goto(CAL_URL, wait_until="domcontentloaded")
        self.log("임직원 일정 화면 접속")
        self._wait_js(pg, "() => !!(window.AbcSchedule && window.session_user_key)", 30, "임직원 일정 화면")
        return pg

    # ---------- 업로드 ----------
    def upload(self, xlsx_path, expected):
        """임직원 일정 → 일정 등록 → 업로드 순서로 엑셀을 올린다. (성공, 실패, 잘못된 양식) 건수를 돌려준다."""
        self.progress(0.02, "홈넷 접속 중…")
        pg, reused = self._calendar_page()  # 바로 전 중복 확인으로 열어 둔 화면을 그대로 쓴다 (다시 여는 시간 절약)
        if reused and pg.locator("#schBulkUpload").count():  # 이미 업로드한 화면이면 새로 연다
            pg = self._open_calendar()
        self.progress(0.10, "일정 등록 화면 여는 중…")
        try:
            up = self._open_upload_form(pg)
        except HomnetError as e:
            # 로그인이 끊겼거나 홈넷 응답이 늦어 등록 화면이 비어 있는 경우: 화면을 새로 열어 한 번 더
            self.log(f"⚠ {e} 홈넷 화면을 다시 열어 한 번 더 시도합니다.")
            pg = self._open_calendar()
            self.progress(0.10, "일정 등록 화면 여는 중…")
            up = self._open_upload_form(pg)
        # 홈넷이 띄우는 결과 메시지를 붙잡아 둔다
        pg.evaluate("""() => { window.__hcMsg = null;
            if (!layCmn.__hcWrapped) { const o = layCmn.msg;
                layCmn.msg = function (m) { window.__hcMsg = String(m); return o.apply(this, arguments); };
                layCmn.__hcWrapped = true; } }""")
        # 홈넷 엑셀 업로드는 시간이 빈 종일 행을 '잘못된 양식'으로 버린다(사이트 스크립트 오류).
        # 그래서 종일 행에는 시간을 넣어 올리고, 행을 변환하는 사이트 함수를 감싸 종일 표시 열이 있으면 종일로 바꾼다.
        # 서버는 종일을 'true'로만 알아듣는다(사이트 스크립트의 'Y'는 시간 일정으로 저장됨). 시간은 일정 화면에서
        # 종일로 저장할 때처럼 0000으로 보낸다.
        wrapped = pg.evaluate("""() => { const col = %s; window.__hcAllday = 0;
            if (typeof window.parseXlsxRowData !== 'function') return false;
            if (!window.parseXlsxRowData.__hcAllday) { const o = window.parseXlsxRowData;
                window.parseXlsxRowData = function (row) { const r = o.apply(this, arguments);
                    if (r && r.info && r.info.sch_info && row[col] === 'Y') {
                        Object.assign(r.info.sch_info, {aldy_yn: 'true', sche_strt_time: '0000', sche_end_time: '0000'});
                        window.__hcAllday += 1; }
                    return r; };
                window.parseXlsxRowData.__hcAllday = true; }
            return true; }""" % json.dumps(excel_io.ALLDAY_COL))  # 홈넷이 Map을 덮어써 인자 전달이 깨지므로 값을 코드에 넣는다
        if not wrapped:
            self.log("⚠ 홈넷 업로드 스크립트를 찾지 못해 종일 일정은 09:00~18:00 일정으로 등록됩니다.")
        self.log("업로드 실행 중... (일정이 많으면 시간이 걸립니다)")
        failed = []
        sent = [0]  # 홈넷이 한 건씩 보내는 등록 요청의 응답 수 → 진행률 (응답은 업로드 도중에도 바로 도착한다)

        def on_response(r):
            if "/sch/new_.jstl" not in r.url:
                return
            sent[0] += 1
            n = min(sent[0], expected)
            self.progress(0.15 + 0.85 * n / max(expected, 1), "홈넷에 일정 등록 중…", count=(n, expected))
            if r.status != 200:
                try:
                    body = r.text()
                except Exception:  # noqa: BLE001
                    body = ""
                failed.append((r.status, r.request.post_data or "", body))

        pg.on("response", on_response)
        self.progress(0.15, "홈넷에 일정 등록 중…", count=(0, expected))
        try:
            up.set_input_files(xlsx_path)
            self._wait_js(pg, "() => !!(window.__hcMsg && window.__hcMsg.indexOf('전체 실행결과') >= 0)",
                          max(60, expected * 5), "업로드 결과")
        finally:
            pg.remove_listener("response", on_response)
        text = pg.evaluate("() => window.__hcMsg")
        if wrapped:
            self.log(f"종일 일정 {pg.evaluate('() => window.__hcAllday')}건은 시간 없이 종일로 등록")
        for status, req, body in failed[:3]:
            plain = re.sub(r"<[^>]+>|\s+", " ", body).strip()
            self.log(f"⚠ 홈넷 등록 실패 응답 {status}: {plain[:300]}")
            self.log(f"   요청 내용: {req[:600]}")
        self.log("홈넷 결과: " + text.strip())
        nums = [int(x) for x in re.findall(r"(\d+)\s*개", text)]
        return tuple(nums[:3]) if len(nums) >= 3 else (None, None, None)

    def _open_upload_form(self, pg):
        """[일정 등록]을 눌러 업로드 칸이 있는 등록 화면을 연다. 업로드 칸(locator)을 돌려준다.
        홈넷은 등록 화면(/sch/new.jstl)을 따로 불러와 오른쪽 창에 넣는데, 로그인이 끊겼으면 로그인 화면이
        들어와 업로드 칸이 생기지 않는다(예전에는 Playwright의 'Timeout 20000ms exceeded'로 끝남)."""
        pg.get_by_text("일정 등록", exact=True).first.click()
        self.log("일정 등록 화면 열기")
        up = pg.locator("#schBulkUpload")
        t0 = time.time()
        while not up.count():
            if time.time() - t0 > FORM_TIMEOUT:
                if not self._session_ok(pg):
                    raise HomnetError("홈넷 로그인이 끊겨 일정 등록 화면을 열지 못했습니다.")
                raise HomnetError("일정 등록 화면이 열리지 않았습니다(홈넷 응답 지연).")
            pg.wait_for_timeout(300)
        # 캘린더/유형/알림 목록이 준비되어야 업로드 스크립트가 동작한다
        self._wait_js(pg, """() => { const e = window.jQuery && jQuery('#sch_lbl_map\\\\.lbl_seq').data();
                       return !!(e && e.kendoDropDownList && e.kendoDropDownList.dataSource.data().length > 0); }""",
                      FORM_TIMEOUT, "일정 등록 화면")
        return up

    @staticmethod
    def _session_ok(pg):
        """홈넷 로그인이 살아 있는지 서버에 물어본다. 화면에 남은 session_user_key는 로그인이 끊겨도 그대로라
        믿을 수 없다. 끊겼으면 홈넷이 로그인 화면으로 돌려보내므로 JSON이 오지 않는다."""
        try:
            return pg.evaluate("""async () => {
                const r = await fetch('/sch/lbl/findCalendarAll.json?model_query_pageable.enable=false',
                                      {cache: 'no-store', headers: {'X-Requested-With': 'XMLHttpRequest'}});
                if (!r.ok || r.url.indexOf('/login') >= 0) return false;
                try { JSON.parse(await r.text()); return true; } catch (e) { return false; } }""")
        except Exception:  # noqa: BLE001
            return False

    # ---------- 조회 / 삭제 ----------
    def find_mine(self, d_from, d_to, cycles=True):
        """기간 안에서 내가 작성한 일정을 홈넷에서 조회한다. cycles=False면 주기 칸은 채우지 않는다(조회 1번)."""
        self.progress(0.03, "홈넷 접속 중…")
        pg, reused = self._calendar_page()
        self.log(f"내 일정 조회 중: {d_from} ~ {d_to}")
        try:
            rows = self._find(pg, d_from, d_to, cycles)
        except Exception as e:  # noqa: BLE001
            if not reused or "has been closed" in str(e):
                raise
            self.log("홈넷 화면을 다시 열어 조회합니다.")  # 열어 둔 화면의 로그인이 끊긴 경우 등
            rows = self._find(self._open_calendar(), d_from, d_to, cycles)
        self.progress(0.97, f"일정 {len(rows)}건 조회 완료")
        self.log(f"조회 결과: {len(rows)}건")
        return rows

    def _calendar_page(self):
        """임직원 일정 화면이 이미 열려 있고 로그인 상태면 그대로 쓴다(화면을 다시 여는 시간 절약).
        (페이지, 다시 쓴 화면인지)를 돌려준다. 삭제처럼 결과가 중요한 작업은 _open_calendar로 새로 연다."""
        if self._alive():
            try:
                pg = self._page
                if "/sch/" in pg.url and pg.evaluate("() => !!(window.AbcSchedule && window.session_user_key)"):
                    if self._session_ok(pg):
                        self._window(pg, "minimized")
                        return pg, True
                    self.log("홈넷 로그인이 끊겨 화면을 다시 엽니다.")
            except Exception:  # noqa: BLE001
                pass
        return self._open_calendar(), False

    def _find(self, pg, d_from, d_to, cycles=True):
        """앞뒤 366일을 한 번에 조회해서(주기 추정용) 조회 기간 안의 일정만 돌려준다.
        넓은 조회가 실패하면 조회 기간만 다시 조회하고, 주기는 그 안의 일정으로만 판단한다."""
        s_from, s_to = d_from.strftime("%Y%m%d"), d_to.strftime("%Y%m%d")
        self.progress(0.30, "내가 등록한 일정 조회 중…")
        if not cycles:
            return self._query_mine(pg, s_from, s_to)
        try:
            around = self._query_mine(pg, (d_from - CYCLE_MARGIN).strftime("%Y%m%d"),
                                      (d_to + CYCLE_MARGIN).strftime("%Y%m%d"))
            rows = [dict(r) for r in around if s_from <= r["start"] <= s_to]
        except Exception as e:  # noqa: BLE001
            if "has been closed" in str(e):
                raise
            self.log(f"⚠ 주기 확인용 넓은 조회 실패, 조회 기간만 다시 조회: {str(e).splitlines()[0]}")
            rows = self._query_mine(pg, s_from, s_to)
            around = rows
        self.progress(0.75, f"일정 {len(rows)}건 · 반복 주기 확인 중…")
        self._fill_cycles(rows, around)
        return rows

    @staticmethod
    def _fill_cycles(rows, around):
        """주기 칸을 채운다. 홈넷 반복 일정은 등록된 값, 회차별로 올린 일정은 같은 제목·캘린더 일정의 날짜 간격으로 추정.
        시간은 묶는 기준에서 뺀다 (같은 일정을 시간 일정과 종일로 나눠 올린 경우 등에 한 묶음이 둘로 갈라져 틀렸음)."""
        key = lambda r: ((r["title"] or "").strip(), r["lbl"])
        groups = {}
        for r in around:
            if not r["repeat"]:
                groups.setdefault(key(r), []).append(datetime.strptime(r["start"], "%Y%m%d").date())
        for r in rows:
            r["cycle"] = (repeat_rule.site_cycle(r["freq"], r["peri"]) if r["repeat"]
                          else repeat_rule.infer_cycle(groups.get(key(r), [])))

    def _query_mine(self, pg, s_from, s_to):
        """yyyymmdd 기간 안에서 내가 작성한 일정 목록 (시작일·시간·제목 순)."""
        rows = self._call_js(
            pg, """async (s, e) => {
                const getJSON = async (u) => {
                    let last = '';
                    for (let i = 0; i < 3; i++) {
                        const r = await fetch(u, {cache: 'no-store', headers: {'X-Requested-With': 'XMLHttpRequest'}});
                        const t = await r.text();
                        try { return JSON.parse(t); } catch (err) { last = r.status + ' ' + t.slice(0, 200); }
                        await new Promise(ok => setTimeout(ok, 700));
                    }
                    throw new Error('홈넷 응답 오류: ' + u.split('?')[0] + ' / ' + last);
                };
                const q = '?model_query_pageable.enable=false';
                const lbls = await getJSON('/sch/lbl/findCalendarAll.json' + q);
                const names = {};
                for (const l of lbls) names[l.lbl_seq] = l.lbl_nm;
                const seqs = Object.keys(names).join(',');
                const url = '/sch/findAllSchedule.json' + q + '&lbl_seqs=' + encodeURIComponent(seqs)
                          + '&startDate=' + s + '&endDate=' + e;
                const list = await getJSON(url);
                const me = String(window.session_user_key);
                const seen = new Set(), out = [];
                for (const x of list || []) {
                    const i = x.sch_info || {};
                    if (String(i.reg_usr_key) !== me || i.del_yn === 'true') continue;
                    const key = i.sche_seq + '|' + i.sche_strt_date;
                    if (seen.has(key)) continue;
                    seen.add(key);
                    out.push({id: i.sche_seq, title: i.sche_tit, start: i.sche_strt_date, end: i.sche_end_date,
                              stime: i.sche_strt_time, etime: i.sche_end_time, allday: i.aldy_yn === 'true',
                              repeat: i.rept_yn === 'true', freq: i.rept_freq, peri: i.rept_peri,
                              lbl: names[(x.sch_lbl_map || {}).lbl_seq] || ''});
                }
                return out;
            }""",
            s_from, s_to)
        rows = [r for r in rows if s_from <= r["start"] <= s_to]
        rows.sort(key=lambda r: (r["start"], r["stime"] or "", r["title"] or ""))
        return rows

    def _request_deletes(self, pg, paths):
        """삭제 요청을 한꺼번에(동시에 DELETE_PARALLEL건씩) 보낸다. 실패한 요청은 잠시 뒤 다시 시도한다.
        경로마다 마지막 (상태, 응답 내용)을 같은 순서로 돌려준다."""
        res = self._call_js(
            pg, """async (paths, tries, parallel) => {
                const one = async (p) => {
                    let last = {status: 0, body: ''};
                    for (let i = 0; i < tries; i++) {
                        try {
                            const r = await fetch(p, {method: 'POST', body: new URLSearchParams({_method: 'DELETE'}),
                                                      headers: {'X-Requested-With': 'XMLHttpRequest'}});
                            last = {status: r.status, body: await r.text()};
                        } catch (e) { last = {status: 0, body: String(e)}; }
                        if (last.status === 200) break;
                        await new Promise(ok => setTimeout(ok, 700));
                    }
                    return last;
                };
                const out = new Array(paths.length);
                let next = 0;
                const worker = async () => { while (next < paths.length) { const k = next++; out[k] = await one(paths[k]); } };
                await Promise.all(Array.from({length: Math.min(parallel, paths.length)}, worker));
                return out;
            }""", paths, DELETE_TRIES, DELETE_PARALLEL)
        return [(r["status"], r["body"]) for r in res]

    def delete(self, items, repeat_all=False):
        """선택한 일정을 삭제한다. (삭제된 항목 id 목록, 실패 목록 [(일정, 이유)])를 돌려준다.
        응답 코드만으로는 알 수 없으므로(이미 지워진 일정, 일시적 오류) 홈넷을 다시 조회해 실제 결과로 판단한다."""
        self.progress(0.03, "홈넷 접속 중…")
        pg = self._open_calendar()
        label = lambda it: f"{it['start'][:4]}-{it['start'][4:6]}-{it['start'][6:]} {it['title']}"
        whole = lambda it: it["repeat"] and repeat_all
        statuses = {}
        self.progress(0.10, "일정 삭제 중…", count=(0, len(items)))
        step = DELETE_PARALLEL * 3  # 이만큼씩 묶어 보내고 진행률을 올린다
        for k in range(0, len(items), step):
            chunk = items[k:k + step]
            paths = [f"/sch/{it['id']}/edit/repeat/all" if whole(it) else f"/sch/{it['id']}/edit.json" for it in chunk]
            for it, (status, body) in zip(chunk, self._request_deletes(pg, paths)):
                statuses[it["id"]] = status
                if status != 200:
                    plain = re.sub(r"<[^>]+>|\s+", " ", body).strip()
                    self.log(f"⚠ 삭제 요청 실패({status}): {label(it)} — {plain[:200]}")
            done_n = k + len(chunk)
            self.progress(0.10 + 0.75 * done_n / len(items), "일정 삭제 중…", count=(done_n, len(items)))

        starts = [it["start"] for it in items]
        self.progress(0.88, "삭제 결과 확인 중…")
        try:
            rows = self._query_mine(pg, min(starts), max(starts))
        except Exception as e:  # noqa: BLE001
            rows = None
            self.log(f"⚠ 삭제 결과 확인 실패: {str(e).splitlines()[0]}")

        done, failed = [], []
        for it in items:
            status = statuses[it["id"]]
            if rows is None:
                remains = status != 200
            else:
                remains = any(r["id"] == it["id"] and (whole(it) or r["start"] == it["start"]) for r in rows)
            if not remains:
                done.append(it["id"])
                self.log(f"삭제: {label(it)}" + ("" if status == 200 else " (이미 삭제되어 있음)"))
            else:
                reason = "요청 후에도 일정이 남아 있음" if status == 200 else DELETE_FAIL_REASONS.get(status, f"홈넷 응답 {status}")
                failed.append((label(it), reason))
                self.log(f"⚠ 삭제 실패: {label(it)} ({reason})")
        return done, failed  # (Edge는 최소화해 두므로 홈넷 달력 새로 고침은 하지 않는다)
