"""Số liệu cho Trang chủ (tổng quan): hôm nay đã làm gì + biểu đồ theo ngày / tuần / tháng.

Nguồn: bảng jobs (lịch đăng thật theo ngày giờ hẹn), bảng events (việc tool đã làm, gồm 'edit_xong').
"""
import calendar
from datetime import date, datetime, timedelta

from . import db

# nền tảng -> (tên hiện, màu)
PLATFORMS = {"tiktok": ("TikTok", "#ec4899"), "facebook": ("Facebook", "#1877f2"), "edit": ("Edit video", "#7c3aed")}
ACTIVE = {"tiktok": ("pending", "running", "scheduled", "done", "check"),
          "facebook": ("pending", "running", "scheduled_fb", "done")}
HORIZON = 7  # ngày tương lai còn trống trong vòng 7 ngày tới thì vẫn báo đỏ (cần lên lịch); xa hơn thì bỏ qua


def _job_days(platform, start: date, end: date) -> dict:
    """{ngày 'YYYY-MM-DD': số video có lịch đăng ngày đó}."""
    st = ACTIVE[platform]
    out = {}
    try:
        with db.conn() as c:
            q = (f"SELECT substr(scheduled_at,1,10) d, COUNT(*) n FROM jobs WHERE platform=? AND scheduled_at!='' "
                 f"AND status IN ({','.join('?' * len(st))}) AND substr(scheduled_at,1,10) BETWEEN ? AND ? GROUP BY d")
            for r in c.execute(q, (platform, *st, start.isoformat(), end.isoformat())):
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


def daily(platforms, start: date, end: date) -> list:
    """[(ngày date, {nền tảng: số})] mỗi ngày trong khoảng."""
    src = {}
    for p in platforms:
        src[p] = _edit_days(start, end) if p == "edit" else _job_days(p, start, end)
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
                st = ACTIVE[p]
                q = (f"SELECT substr(scheduled_at,12,2) h, COUNT(*) n FROM jobs WHERE platform=? AND substr(scheduled_at,1,10)=? "
                     f"AND status IN ({','.join('?' * len(st))}) GROUP BY h")
                for r in c.execute(q, (p, day.isoformat(), *st)):
                    if (r["h"] or "").isdigit():
                        res[int(r["h"])][p] += r["n"]
    except Exception:
        pass
    return sorted(res.items())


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


def today_cards(S) -> list:
    """Hôm nay đã làm gì, theo từng nền tảng: [dict(key, name, color, done, plan, target, extra, state)]."""
    today = date.today().isoformat()
    n_ch = max(1, len([c for c in S.get("channels", []) if c.get("enabled", True)]))
    per_day = int((S.get("plan") or {}).get("per_day", 4))
    out = []
    tt_done = tt_plan = 0
    try:
        with db.conn() as c:
            for r in c.execute("SELECT status, COUNT(*) n FROM jobs WHERE platform='tiktok' AND substr(scheduled_at,1,10)=? "
                               "GROUP BY status", (today,)):
                if r["status"] in ("scheduled", "done"):
                    tt_done += r["n"]
                if r["status"] in ACTIVE["tiktok"]:
                    tt_plan += r["n"]
    except Exception:
        pass
    out.append(dict(key="tiktok", done=tt_done, plan=tt_plan, target=per_day * n_ch, unit="video",
                    hint="đã đăng / hẹn giờ cho hôm nay"))
    fb_done = fb_plan = 0
    try:
        with db.conn() as c:
            for r in c.execute("SELECT status, COUNT(*) n FROM jobs WHERE platform='facebook' AND substr(scheduled_at,1,10)=? "
                               "GROUP BY status", (today,)):
                if r["status"] in ("scheduled_fb", "done"):
                    fb_done += r["n"]
                if r["status"] in ACTIVE["facebook"]:
                    fb_plan += r["n"]
    except Exception:
        pass
    out.append(dict(key="facebook", done=fb_done, plan=fb_plan, target=max(1, round(int(
        (S.get("facebook_pages") or [{}])[0].get("targets", {}).get("reels", 8) or 8) / 7)) if S.get("facebook_pages") else 0,
        unit="bài", hint="Reels/bài đã đăng hoặc hẹn hôm nay"))
    ed = _edit_days(date.today(), date.today()).get(today, 0)
    out.append(dict(key="edit", done=ed, plan=ed, target=0, unit="video", hint="video đã dựng và xuất hôm nay"))
    return out
