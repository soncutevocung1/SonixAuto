"""Đồng bộ lịch đăng TikTok: không để ngày nào thiếu video so với số video/ngày đã đặt, xử lý video lỡ giờ.

- lap_ngay_thieu: ngày còn thiếu (vd đặt 10/ngày mà ngày cuối mới 5) -> kéo video xếp ở NGÀY SAU CÙNG (chưa đẩy lên
  TikTok) về lấp chỗ trống sớm nhất. Video mới bác thêm vào cũng được xếp vào ngày thiếu trước (schedule.plan).
- Lỡ giờ: video chưa kịp đăng mà đã quá giờ hẹn > LATE_MIN phút (máy tắt, bộ đăng dừng...) -> bộ đăng KHÔNG tự đăng,
  chuyển 'lo_gio' và hỏi bác: dời sang khung giờ trống tiếp theo, hoặc đăng bù dồn 2-4 video/lần.
"""
from datetime import datetime, timedelta

from . import db
from . import schedule as sch
from .config import channel_plan, post_now

FMT = db.TIME_FMT
LATE_MIN = 20
MOVABLE = ("draft", "pending")  # chưa đẩy lên TikTok nên đổi giờ thoải mái


def _dt(s):
    try:
        return datetime.strptime(s, FMT)
    except Exception:
        return None


def _jobs(channel, statuses):
    return [j for j in db.list_jobs(list(statuses), "tiktok", channel) if j.get("scheduled_at")]


def day_counts(channel, days=14) -> list:
    """[(ngày, số video đã xếp, số/ngày đặt)] từ hôm nay tới ngày xếp muộn nhất (tối đa `days` ngày)."""
    from .config import load_settings
    per = int(channel_plan(load_settings(), channel).get("per_day", 4))
    js = _jobs(channel, ("draft", "pending", "running", "scheduled", "done", "paused", "lo_gio"))
    cnt = {}
    for j in js:
        t = _dt(j["scheduled_at"])
        if t:
            cnt[t.date()] = cnt.get(t.date(), 0) + 1
    today = datetime.now().date()
    last = max([d for d in cnt if d >= today] or [today])
    out, d = [], today
    while d <= last and len(out) < days:
        out.append((d, cnt.get(d, 0), per))
        d += timedelta(days=1)
    return out


def _plan_one(settings, channel, exclude_id):
    p = channel_plan(settings, channel)
    taken = {j["scheduled_at"] for j in _jobs(channel, ("draft", "pending", "running", "scheduled", "done", "paused"))
             if j["id"] != exclude_id}
    t = sch.plan(1, datetime.now() + timedelta(minutes=30), settings["golden_hours"], p["per_day"], p["gap_min"],
                 p["start"], p["end"], p["golden_first"], p["golden_per_slot"], taken=taken)
    return t[0] if t else None


def lap_ngay_thieu(settings, channel, log=None) -> int:
    """Kéo video ở cuối lịch (chưa lên TikTok) về lấp ngày còn thiếu sớm hơn. Trả về số video đã dời."""
    if post_now(settings, channel):
        return 0
    moved = 0
    soon = datetime.now() + timedelta(minutes=30)
    for _ in range(300):
        movable = [j for j in _jobs(channel, MOVABLE) if (_dt(j["scheduled_at"]) or soon) > soon
                   and not int(j.get("tu_dong") or 0)]  # video Làm tự động có lịch riêng (TikTok > Tự động)
        if not movable:
            break
        last = max(movable, key=lambda j: j["scheduled_at"])
        t = _plan_one(settings, channel, last["id"])
        if not t or t.date() >= _dt(last["scheduled_at"]).date():
            break  # không còn ngày nào sớm hơn bị thiếu
        db.update_job(last["id"], scheduled_at=t.strftime(FMT))
        moved += 1
    if moved and log:
        log(f"  · Kênh «{channel}»: dời {moved} video ở cuối lịch về lấp ngày còn thiếu")
    return moved


def lap_tat_ca(settings, log=None) -> int:
    return sum(lap_ngay_thieu(settings, c["name"], log) for c in settings.get("channels", [])
               if c.get("enabled", True))


def can_bang(settings, channel, log=None) -> int:
    """Ngày nào dư video so với số video/ngày đã đặt (vd vừa xếp lại lịch đúng lúc 1 video đang được đẩy lên TikTok
    với giờ cũ) -> dời video dư CHƯA lên TikTok (chờ duyệt / chờ đăng / tạm dừng) sang khung trống kế tiếp.
    Video đã hẹn giờ trên TikTok giữ nguyên. Trả về số video đã dời."""
    if post_now(settings, channel):
        return 0
    per = int(channel_plan(settings, channel).get("per_day", 4))
    soon = datetime.now() + timedelta(minutes=30)
    # video Làm tự động có lịch riêng (số video/ngày, ngày bắt đầu ở TikTok > Tự động) -> không tính, không dời
    tat_ca = [j for j in _jobs(channel, ("draft", "pending", "running", "scheduled", "done", "paused"))
              if not int(j.get("tu_dong") or 0)]
    theo_ngay = {}
    for j in tat_ca:
        t = _dt(j["scheduled_at"])
        if t and t.date() >= datetime.now().date():
            theo_ngay.setdefault(t.date(), []).append(j)
    du = []
    for d, js in theo_ngay.items():
        if len(js) <= per:
            continue
        doi_duoc = sorted([j for j in js if j["status"] in ("draft", "pending", "paused")
                           and (_dt(j["scheduled_at"]) or soon) > soon], key=lambda j: j["scheduled_at"], reverse=True)
        du += doi_duoc[:len(js) - per]
    if not du:
        return 0
    n = doi_khung_sau(settings, [j["id"] for j in du], giu_tam_dung=True)
    if n and log:
        log(f"  · Kênh «{channel}»: {n} video dư so với {per} video/ngày → dời sang khung giờ trống")
    return n


# ------------------------------- lỡ giờ -------------------------------
def is_late(job, now=None) -> bool:
    t = _dt(job.get("scheduled_at") or "")
    return bool(t) and not int(job.get("late_ok") or 0) and (now or datetime.now()) - t > timedelta(minutes=LATE_MIN)


def tre_lich(platform="tiktok") -> list:
    """Video chưa đăng mà giờ hẹn đã qua (tạm dừng, chờ đăng, lỡ giờ, cần kiểm tra chưa lên TikTok)."""
    now = datetime.now().strftime(FMT)
    return [j for j in db.list_jobs(["paused", "pending", "lo_gio", "draft"], platform)
            if j.get("scheduled_at") and j["scheduled_at"] < now and not int(j.get("late_ok") or 0)]


def doi_khung_sau(settings, ids, giu_tam_dung=False) -> int:
    """Dời các video sang khung giờ trống từ bây giờ (vẫn giữ đủ số video/ngày đã đặt).
    giu_tam_dung: video đang tạm dừng thì chỉ đổi giờ, vẫn tạm dừng (bác bấm Chạy lại khi sẵn sàng)."""
    jobs = sorted([j for j in (db.get_job(i) for i in ids) if j], key=lambda j: j.get("scheduled_at") or "")
    by_ch = {}
    for j in jobs:
        by_ch.setdefault(j["channel"], []).append(j)
    n = 0
    for ch, js in by_ch.items():
        p = channel_plan(settings, ch)
        moving = {j["id"] for j in js}
        taken = {j["scheduled_at"] for j in _jobs(ch, ("draft", "pending", "running", "scheduled", "done", "paused"))
                 if j["id"] not in moving}
        times = sch.plan(len(js), datetime.now() + timedelta(minutes=30), settings["golden_hours"], p["per_day"],
                         p["gap_min"], p["start"], p["end"], p["golden_first"], p["golden_per_slot"], taken=taken)
        for j, t in zip(js, times):
            stt = j["status"] if (giu_tam_dung and j["status"] == "paused") or j["status"] == "draft" else "pending"
            db.update_job(j["id"], status=stt, scheduled_at=t.strftime(FMT), late_ok=0)
            n += 1
    return n


def dang_bu(ids, per_batch=3, gap_min=30) -> int:
    """Đăng bù: dồn `per_batch` video mỗi lần, các lần cách nhau `gap_min` phút. Đợt đầu đăng ngay."""
    jobs = sorted([j for j in (db.get_job(i) for i in ids) if j], key=lambda j: j.get("scheduled_at") or "")
    now = datetime.now().replace(second=0, microsecond=0)
    for i, j in enumerate(jobs):
        t = now + timedelta(minutes=gap_min * (i // max(1, per_batch)))
        if t > now:
            t = sch.round5(t)
        db.update_job(j["id"], status="pending", scheduled_at=t.strftime(FMT), late_ok=1)
    return len(jobs)


def sua_gio_hong(settings, channel) -> int:
    """Trước khi xác nhận: GIỮ NGUYÊN giờ bác đã xếp, chỉ dời video có giờ hỏng (đã qua / quá sát giờ đăng / trùng giờ
    video khác) sang khung trống gần nhất. (Trước đây dồn lại cả lịch -> giờ bác xếp bị lệch, ngày đầu hụt video.)"""
    if post_now(settings, channel):
        return 0
    js = sorted([j for j in db.list_jobs(["draft"], "tiktok", channel) if j.get("scheduled_at")],
                key=lambda j: (j["scheduled_at"], j["id"]))
    som = datetime.now() + timedelta(minutes=25)  # TikTok cần hẹn trước >= 15 phút, chừa thời gian đẩy video lên
    taken = set(db.taken_times(channel))
    hong = []
    for j in js:
        t = _dt(j["scheduled_at"])
        if not t or t < som or j["scheduled_at"] in taken:
            hong.append(j)
        else:
            taken.add(j["scheduled_at"])
    if not hong:
        return 0
    p = channel_plan(settings, channel)
    times = sch.plan(len(hong), som, settings["golden_hours"], p["per_day"], p["gap_min"], p["start"], p["end"],
                     False, p["golden_per_slot"], taken=taken)
    for j, t in zip(hong, times):
        db.update_job(j["id"], scheduled_at=t.strftime(FMT))
    return len(hong)


def don_lich(settings, channel) -> int:
    """Dồn lại lịch các video CHỜ DUYỆT của kênh (giữ thứ tự): lấp chỗ trống do bỏ / xoá video, bỏ giờ trùng, giờ đã
    qua. Video bác tự đặt giờ thì giữ nguyên. Trả về số video đã đổi giờ."""
    if post_now(settings, channel):
        return 0
    js = [j for j in db.list_jobs(["draft"], "tiktok", channel) if j.get("scheduled_at")]
    fixed = {j["scheduled_at"] for j in js if int(j.get("time_by_user") or 0)}
    js = sorted([j for j in js if not int(j.get("time_by_user") or 0)], key=lambda j: (j["scheduled_at"], j["id"]))
    if not js:
        return 0
    p = channel_plan(settings, channel)
    taken = db.taken_times(channel) | fixed
    # không kéo sớm hơn giờ sớm nhất bác đã xếp (vd xếp từ ngày 25 thì giữ từ ngày 25); giờ đã qua -> từ bây giờ
    first = min(_dt(j["scheduled_at"]) or datetime.now() for j in js)
    start = max(datetime.now() + timedelta(minutes=30), first)
    times = sch.plan(len(js), start, settings["golden_hours"], p["per_day"],
                     p["gap_min"], p["start"], p["end"], p["golden_first"], p["golden_per_slot"], taken=taken)
    n = 0
    for j, t in zip(js, times):
        ts = t.strftime(FMT)
        if ts != j["scheduled_at"]:
            db.update_job(j["id"], scheduled_at=ts)
            n += 1
    return n
