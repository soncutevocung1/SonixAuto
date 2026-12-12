"""Số liệu cho Trang chủ (tổng quan): hôm nay đã làm gì + biểu đồ theo ngày / tuần / tháng.

Nguồn: bảng jobs (lịch đăng thật theo ngày giờ hẹn), bảng events (việc tool đã làm, gồm 'edit_xong').
"""
import calendar
from datetime import date, datetime, timedelta

from . import db

# nền tảng -> (tên hiện, màu)
PLATFORMS = {"tiktok": ("TikTok", "#ec4899"), "facebook": ("Facebook", "#1877f2"), "shopee": ("Shopee", "#f97316"),
             "youtube": ("YouTube", "#ef4444"), "edit": ("Xưởng Dựng video", "#7c3aed"), "reup": ("Xưởng Reup", "#0ea5e9"),
             "kho": ("Kho video", "#16a34a")}
_VQ = ("vq_cho", "vq_dang", "vq_hen", "vq_xong")
ACTIVE = {"tiktok": ("pending", "running", "scheduled", "done", "check"),
          "facebook": ("pending", "running", "scheduled_fb", "done", "posted") + _VQ,
          "shopee": _VQ, "youtube": _VQ}
SRC = {"facebook": ("facebook", "fbpage", "fbnick")}  # Facebook gộp cả Reels đăng bằng trình duyệt (Trang, nick)
XONG = {"done", "posted", "scheduled", "scheduled_fb", "vq_xong", "vq_hen"}  # đã đăng hoặc đã hẹn trên kênh
CHO = {"pending", "running", "vq_cho", "vq_dang"}  # đã xác nhận, tool sắp làm
DUYET = {"draft", "analyzing", "vq_ai", "vq_nhap"}  # chờ bác duyệt
LOI = {"error", "check", "vq_loi", "vq_lo"}
HORIZON = 7  # ngày tương lai còn trống trong vòng 7 ngày tới thì vẫn báo đỏ (cần lên lịch); xa hơn thì bỏ qua


def _q(seq) -> str:
    return ",".join("?" * len(seq))


def _job_days(platform, start: date, end: date) -> dict:
    """{ngày 'YYYY-MM-DD': số video có lịch đăng ngày đó}."""
    st, pfs = ACTIVE[platform], SRC.get(platform, (platform,))
    out = {}
    try:
        with db.conn() as c:
            q = (f"SELECT substr(scheduled_at,1,10) d, COUNT(*) n FROM jobs WHERE platform IN ({_q(pfs)}) AND scheduled_at!='' "
                 f"AND status IN ({_q(st)}) AND substr(scheduled_at,1,10) BETWEEN ? AND ? GROUP BY d")
            for r in c.execute(q, (*pfs, *st, start.isoformat(), end.isoformat())):
                out[r["d"]] = r["n"]
    except Exception:
        pass
    return out


def _edit_days(start: date, end: date) -> dict:
    out = {}
    try:
        with db.conn() as c:
            for r in c.execute("SELECT day d, COUNT(*) n FROM events WHERE kind='edit_xong' AND day BETWEEN ? AND ? GROUP BY day",
                               (start.isoformat(), end.isoformat())):
                out[r["d"]] = r["n"]
    except Exception:
        pass
    return out


def _reup_viec() -> list:
    try:
        from . import reup
        return reup.ds_viec()
    except Exception:
        return []


def _reup_times(start: date, end: date) -> list:
    """Giờ xong (datetime) các video Xưởng Reup làm xong trong khoảng."""
    out = []
    for v in _reup_viec():
        t = v.get("xong_luc")
        if v.get("trang_thai") in ("xong", "sua") and t:
            d = datetime.fromtimestamp(t)
            if start <= d.date() <= end:
                out.append(d)
    return out


def _kho_times(start: date, end: date) -> list:
    """Lúc đưa video từ Kho đi đăng (mỗi nơi đăng tính 1 lượt)."""
    out = []
    try:
        with db.conn() as c:
            for r in c.execute("SELECT created_at t FROM kho_dich WHERE substr(created_at,1,10) BETWEEN ? AND ?",
                               (start.isoformat(), end.isoformat())):
                try:
                    out.append(datetime.strptime(r["t"][:16], "%Y-%m-%d %H:%M"))
                except Exception:
                    pass
    except Exception:
        pass
    return out


def _days_of(times) -> dict:
    out = {}
    for t in times:
        out[t.date().isoformat()] = out.get(t.date().isoformat(), 0) + 1
    return out


def _src_days(p, start: date, end: date) -> dict:
    if p == "edit":
        return _edit_days(start, end)
    if p == "reup":
        return _days_of(_reup_times(start, end))
    if p == "kho":
        return _days_of(_kho_times(start, end))
    return _job_days(p, start, end)


def daily(platforms, start: date, end: date) -> list:
    """[(ngày date, {nền tảng: số})] mỗi ngày trong khoảng."""
    src = {}
    for p in platforms:
        src[p] = _src_days(p, start, end)
    out, d = [], start
    while d <= end:
        out.append((d, {p: src[p].get(d.isoformat(), 0) for p in platforms}))
        d += timedelta(days=1)
    return out


def hourly(platforms, day: date) -> list:
    """[(giờ 0-23, {nền tảng: số})] của 1 ngày (theo giờ hẹn đăng)."""
    res = {h: {p: 0 for p in platforms} for h in range(24)}
    try:
        with db.conn() as c:
            for p in platforms:
                if p == "edit":
                    for r in c.execute("SELECT substr(ts,12,2) h, COUNT(*) n FROM events WHERE kind='edit_xong' AND day=? "
                                       "GROUP BY h", (day.isoformat(),)):
                        if (r["h"] or "").isdigit():
                            res[int(r["h"])][p] += r["n"]
                    continue
                if p in ("reup", "kho"):
                    for t in (_reup_times if p == "reup" else _kho_times)(day, day):
                        res[t.hour][p] += 1
                    continue
                st, pfs = ACTIVE[p], SRC.get(p, (p,))
                q = (f"SELECT substr(scheduled_at,12,2) h, COUNT(*) n FROM jobs WHERE platform IN ({_q(pfs)}) "
                     f"AND substr(scheduled_at,1,10)=? AND status IN ({_q(st)}) GROUP BY h")
                for r in c.execute(q, (*pfs, day.isoformat(), *st)):
                    if (r["h"] or "").isdigit():
                        res[int(r["h"])][p] += r["n"]
    except Exception:
        pass
    return sorted(res.items())


def tien_do(start: date, end: date) -> list:
    """Bảng tiến độ từng phần của app trong khoảng ngày:
    [{key, ten, mau, xong, cho, duyet, loi, don_vi}]; None = phần đó không có số này."""
    out = []
    a, b = start.isoformat(), end.isoformat()
    try:
        with db.conn() as c:
            for p in ("tiktok", "facebook", "shopee", "youtube"):
                pfs = SRC.get(p, (p,))
                r = {"xong": 0, "cho": 0, "loi": 0, "duyet": 0}
                for x in c.execute(f"SELECT status, COUNT(*) n FROM jobs WHERE platform IN ({_q(pfs)}) "
                                   f"AND substr(scheduled_at,1,10) BETWEEN ? AND ? GROUP BY status", (*pfs, a, b)):
                    for k, grp in (("xong", XONG), ("cho", CHO), ("loi", LOI)):
                        if x["status"] in grp:
                            r[k] += x["n"]
                r["duyet"] = c.execute(f"SELECT COUNT(*) FROM jobs WHERE platform IN ({_q(pfs)}) AND status IN ({_q(DUYET)})",
                                       (*pfs, *DUYET)).fetchone()[0]  # đang chờ duyệt (mọi ngày)
                out.append(dict(key=p, don_vi="video", **r))
            n_edit = c.execute("SELECT COUNT(*) FROM events WHERE kind='edit_xong' AND day BETWEEN ? AND ?", (a, b)).fetchone()[0]
            out.append(dict(key="edit", don_vi="video dựng", xong=n_edit, cho=None, duyet=None, loi=None))
            kho = {"xong": 0, "cho": 0, "loi": 0, "duyet": 0}
            for x in c.execute("SELECT j.status s, COUNT(*) n FROM kho_dich k LEFT JOIN jobs j ON j.id=k.job_id "
                               "WHERE substr(k.created_at,1,10) BETWEEN ? AND ? GROUP BY j.status", (a, b)):
                for k, grp in (("xong", XONG), ("cho", CHO), ("loi", LOI), ("duyet", DUYET)):
                    if x["s"] in grp:
                        kho[k] += x["n"]
    except Exception:
        kho = {"xong": 0, "cho": 0, "loi": 0, "duyet": 0}
    vs = _reup_viec()
    rp = {"xong": len(_reup_times(start, end)), "cho": 0, "duyet": 0, "loi": 0}
    for v in vs:
        tt = v.get("trang_thai")
        if tt in ("cho", "dang", "xep", "da_duyet"):
            rp["cho"] += 1
        elif tt == "sua":
            rp["duyet"] += 1
        elif tt == "loi" and v.get("them_luc") and start <= datetime.fromtimestamp(v["them_luc"]).date() <= end:
            rp["loi"] += 1
    out.append(dict(key="reup", don_vi="video", **rp))
    out.append(dict(key="kho", don_vi="lượt đăng", **kho))
    for r in out:
        r["ten"], r["mau"] = PLATFORMS[r["key"]]
        x, l = r["xong"] or 0, r["loi"] or 0
        r["ty_le"] = round(100 * x / (x + l)) if (x + l) else None
    return out


def span(view: str, anchor: date) -> tuple:
    """(đầu, cuối) khoảng xem theo lịch thật."""
    if view == "Ngày":
        return anchor, anchor
    if view == "Tuần":
        s = anchor - timedelta(days=anchor.weekday())
        return s, s + timedelta(days=6)
    last = calendar.monthrange(anchor.year, anchor.month)[1]
    return anchor.replace(day=1), anchor.replace(day=last)


def is_gap(d: date, total: int, today: date) -> bool:
    """Ngày trống cần khoanh đỏ: đã qua / hôm nay / trong 7 ngày tới mà không có việc gì."""
    return total == 0 and d <= today + timedelta(days=HORIZON)


def _by_channel(platform, day: str) -> dict:
    """{kênh: (số đã đăng/hẹn, số có lịch)} của 1 ngày, từ bảng jobs."""
    done_st = ("scheduled", "done") if platform == "tiktok" else ("scheduled_fb", "done")
    out = {}
    try:
        with db.conn() as c:
            for r in c.execute("SELECT channel, status, COUNT(*) n FROM jobs WHERE platform=? AND substr(scheduled_at,1,10)=? "
                               "GROUP BY channel, status", (platform, day)):
                if r["status"] not in ACTIVE[platform]:
                    continue
                d, p = out.get(r["channel"], (0, 0))
                out[r["channel"]] = (d + (r["n"] if r["status"] in done_st else 0), p + r["n"])
    except Exception:
        pass
    return out


def today_cards(S) -> list:
    """Hôm nay đã làm gì theo nền tảng; mỗi nền tảng có 'rows' = từng kênh/trang (để thẻ trượt từng kênh).
    row: dict(name, done, plan, target). 'connected' False = chưa dùng được."""
    from .config import channel_plan
    today = date.today().isoformat()
    chans = [c["name"] for c in S.get("channels", []) if c.get("enabled", True)]
    tt = _by_channel("tiktok", today)
    rows = []
    for ch in chans:
        d, p = tt.get(ch, (0, 0))
        rows.append(dict(name=ch, done=d, plan=p, target=int(channel_plan(S, ch).get("per_day", 4))))
    out = [dict(key="tiktok", rows=rows, unit="video", hint="đã đăng / hẹn giờ cho hôm nay", connected=True)]

    pages = [p for p in S.get("facebook_pages", []) if p.get("name")]
    fb = _by_channel("facebook", today)
    frows = []
    for pg in pages:
        d, p = fb.get(pg["name"], (0, 0))
        reels = int(({**{"reels": 8}, **(pg.get("targets") or {})}).get("reels", 8) or 8)
        frows.append(dict(name=pg["name"], done=d, plan=p, target=max(1, round(reels / 7))))
    out.append(dict(key="facebook", rows=frows, unit="bài", hint="Reels/bài đã đăng hoặc hẹn hôm nay",
                    connected=bool(pages)))

    erows = []
    try:
        with db.conn() as c:
            got = {r["channel"]: r["n"] for r in c.execute(
                "SELECT channel, COUNT(*) n FROM events WHERE kind='edit_xong' AND day=? GROUP BY channel", (today,))}
    except Exception:
        got = {}
    for ch in sorted(set(chans) | set(got)):
        erows.append(dict(name=ch or "(chưa rõ kênh)", done=got.get(ch, 0), plan=got.get(ch, 0), target=0))
    out.append(dict(key="edit", rows=erows, unit="video", hint="video đã dựng và xuất hôm nay", connected=True))
    return out
