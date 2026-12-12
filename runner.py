"""BỘ ĐĂNG TỰ ĐỘNG của SonixDangVideo — để cửa sổ này chạy, đừng tắt.

  python runner.py                         chạy liên tục
  python runner.py --once                  xử lý 1 lượt rồi thoát
  python runner.py --login "Tên kênh"      mở trình duyệt kênh để đăng nhập TikTok
  python runner.py --sync-showcase "Kênh"  đọc danh sách Trưng bày sản phẩm
  python runner.py --sync-sounds "Kênh"    đọc âm thanh Yêu thích + tải đoạn nghe thử
  python runner.py --inspect "Kênh"        chụp lại giao diện TikTok Studio (gửi người hỗ trợ khi tool lỗi)
"""
import argparse
import logging
import os
import random
import sys
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("PYTHONUTF8", "1")

from core import channels as chs  # noqa: E402
from core import db, facebook, fbq, lich, progress, sounds, stats, telegram, tiktok  # noqa: E402
from core import tu_dong  # noqa: E402
from core.caption import build_text  # noqa: E402
from core.config import (DATA_DIR, FOLDER_DONE, FOLDER_ERR, FOLDER_TODO, HEARTBEAT_FILE, RUNNER_LOG, WORK_DIR,  # noqa: E402
                         ensure_dirs, get_channel, load_settings, save_settings, slug)
from core.video_utils import mix_music, strip_audio  # noqa: E402

ensure_dirs()
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
logging.basicConfig(level=logging.INFO, format="%(asctime)s  %(message)s", datefmt="%d/%m %H:%M:%S",
                    handlers=[logging.FileHandler(RUNNER_LOG, encoding="utf-8"), logging.StreamHandler(sys.stdout)])
_info = logging.getLogger("sonix").info


def log(msg):
    """Ghi nhật ký + cập nhật tiến độ cho tab Hàng chờ."""
    _info(msg)
    progress.on_log(str(msg))

BLOCK_DIR = DATA_DIR / "blocked"


# ---------- kênh bị chặn (chưa đăng nhập / trình duyệt đang mở) ----------
def block_channel(channel, msg):
    BLOCK_DIR.mkdir(parents=True, exist_ok=True)
    (BLOCK_DIR / f"{slug(channel)}.txt").write_text(f"{channel}\n{msg}", encoding="utf-8")


def blocked_channels() -> dict:
    out = {}
    if BLOCK_DIR.exists():
        for f in BLOCK_DIR.glob("*.txt"):
            lines = f.read_text(encoding="utf-8").split("\n", 1)
            out[lines[0]] = lines[1] if len(lines) > 1 else ""
    return out


def unblock_channel(channel):
    f = BLOCK_DIR / f"{slug(channel)}.txt"
    if f.exists():
        f.unlink()


def heartbeat():
    HEARTBEAT_FILE.write_text(str(time.time()), encoding="utf-8")


def runner_alive() -> bool:
    try:
        return time.time() - float(HEARTBEAT_FILE.read_text()) < 90
    except Exception:
        return False


# ---------- thông báo Telegram: 1 báo cáo / vòng đăng, chi tiết từng Vườn · tài khoản · video ----------
_PHIEN = {"ok": [], "loi": [], "start": 0.0}
VUON = {"tiktok": "🎵 Vườn TikTok", "facebook": "📘 Vườn Facebook", "shopee": "🛍 Vườn Shopee", "youtube": "▶️ Vườn YouTube", "fbpage": "📘 Vườn Facebook · Trang (trình duyệt)"}


def _tg_muc(job, trang_thai, ghi_chu=""):
    """1 dòng chi tiết của 1 video: Vườn, tài khoản, tên video, giờ đăng/hẹn, trạng thái."""
    cap = (job.get("caption") or "").strip().splitlines()
    ten = ((job.get("cart_name") if job.get("platform") in ("shopee", "youtube", "fbpage") else "") or (cap[0] if cap else "") or Path(job.get("video_path") or "").stem).strip()
    gio = ""
    if job.get("scheduled_at"):
        try:
            gio = datetime.strptime(job["scheduled_at"], db.TIME_FMT).strftime("%H:%M %d/%m")
        except Exception:
            gio = str(job["scheduled_at"])
    return {"nen": (job.get("platform") or "tiktok").lower(), "kenh": job.get("channel") or "?",
            "file": Path(job.get("video_path") or "").name, "ten": ten[:60], "gio": gio,
            "tt": trang_thai, "ghi": str(ghi_chu or "")[:220], "luc": datetime.now().strftime("%H:%M")}


def tg_su_co(job, title, err, since=None):
    """Ghi lại sự cố của video này vào báo cáo (kèm ảnh chụp lỗi, video quay màn hình)."""
    try:
        m = _tg_muc(job, title, err)
        m.update(anh=telegram.latest_shot(since or time.time() - 600),
                 video=telegram.recorded_video(job.get("id")) if job.get("id") else None)
        _PHIEN["loi"].append(m)
    except Exception:
        pass


def tg_xong(job, note, trang_thai=None):
    try:
        tt = trang_thai or str(note or "").split(":")[0].strip() or db.STATUS_LABELS.get(job.get("status") or "", "")
        _PHIEN["ok"].append(_tg_muc(job, tt))
    except Exception:
        pass


def _tg_noi_dung(ok, loi, late):
    """Chia theo Vườn → tài khoản → từng video (giờ · tên · trạng thái)."""
    from collections import OrderedDict
    nhom = OrderedDict()
    for x in ok:
        nhom.setdefault(x["nen"], OrderedDict()).setdefault(x["kenh"], []).append(("✅", x))
    for x in loi:
        nhom.setdefault(x["nen"], OrderedDict()).setdefault(x["kenh"], []).append(("❌", x))
    lines = []
    for nen in sorted(nhom, key=lambda k: list(VUON).index(k) if k in VUON else 9):
        kenhs = nhom[nen]
        so_ok = sum(1 for v in kenhs.values() for d, _ in v if d == "✅")
        so_loi = sum(len(v) for v in kenhs.values()) - so_ok
        lines.append(f"\n{VUON.get(nen, nen.upper())}: ✅ {so_ok}" + (f" · ❌ {so_loi}" if so_loi else ""))
        for kenh, ds in kenhs.items():
            lines.append(f"👤 {kenh}")
            for dau, x in ds[:8]:
                gio = f"{x['gio']} · " if x["gio"] else ""
                lines.append(f"  {dau} {gio}{x['ten']}")
                lines.append(f"      ↳ {x['tt']}" + (f" (lúc {x['luc']})" if x.get("luc") else ""))
                if dau == "❌" and x.get("ghi"):
                    lines.append(f"      Lý do: {x['ghi'][:160]}")
            if len(ds) > 8:
                lines.append(f"  ... và {len(ds) - 8} video khác (xem tab Hàng chờ)")
    if late:
        lines.append(f"\n⏰ {len(late)} video lỡ giờ đăng, chờ bác chọn trong app (dời khung sau / đăng bù)")
    return lines


def tg_bao_cao_phien(late=()):
    """Cuối mỗi vòng đăng: gửi 1 tin tổng hợp chi tiết. Có lỗi -> loại 'sự cố' (kèm ảnh + video); êm -> 'đã xong'."""
    ok, loi = _PHIEN["ok"], _PHIEN["loi"]
    if not ok and not loi and not late:
        return
    try:
        n = len(ok) + len(loi)
        dau = [f"🕒 Vòng đăng {datetime.fromtimestamp(_PHIEN['start'] or time.time()):%H:%M}–{datetime.now():%H:%M} · {n} video"
               + f" · ✅ {len(ok)}" + (f" · ❌ {len(loi)}" if loi else "")]
        bad = bool(loi or late)
        title = "Báo cáo đăng video" + (": cần bác xem lại" if bad else ": tất cả ổn")
        telegram.notify("up", "su_co" if bad else "xong", title, "\n".join(dau + _tg_noi_dung(ok, loi, late)),
                        photos=[x["anh"] for x in loi if x.get("anh")][:3],
                        video=next((x["video"] for x in loi if x.get("video")), None))
    except Exception as e:
        log(f"  ! Không gửi được báo cáo Telegram: {telegram._safe(e)[:150]}")
    finally:
        _PHIEN.update(ok=[], loi=[], start=time.time())


_UPD_AT = 0.0


def tg_cap_nhat(settings):
    """6 tiếng hỏi GitHub 1 lần; có bản mới thì báo Telegram (mỗi bản 1 lần)."""
    global _UPD_AT
    if time.time() - _UPD_AT < 6 * 3600 or not telegram.ready(settings):
        return
    _UPD_AT = time.time()
    try:
        from core import updater
        info = updater.check(settings)
        if info.get("newer") and telegram.once(f"cap_nhat_{info['latest']}"):
            notes = "\n".join(str(info.get("notes") or "").splitlines()[:8])
            for app in ("up", "edit"):
                telegram.notify(app, "cap_nhat", f"Bản {info['latest']} (máy đang dùng {info['current']})",
                                notes + "\nMở app → Cài đặt → Cập nhật để cài.")
    except Exception as e:
        log(f"  · Kiểm tra bản cập nhật (Telegram) lỗi: {telegram._safe(e)[:120]}")


# ---------- xử lý từng loại job ----------
def due_tiktok(job, now, settings) -> bool:
    if not job["scheduled_at"]:
        return True
    t = datetime.strptime(job["scheduled_at"], db.TIME_FMT)
    if int(job.get("tu_dong") or 0):
        # video tự động: chỉ lên lịch trước cho HÔM NAY + NGÀY MAI (TikTok giới hạn ~50 video hẹn giờ / kênh)
        if t.date() > (now + timedelta(days=1)).date():
            return False
    return t - now <= timedelta(days=int(settings.get("tt_max_ahead_days", 10)))


def dang_hen(channel, now) -> int:
    """Số video của kênh đang hẹn giờ trên TikTok (chưa tới giờ đăng)."""
    moc = now.strftime(db.TIME_FMT)
    return sum(1 for j in db.list_jobs(["scheduled", "running"], "tiktok", channel) if (j.get("scheduled_at") or "") > moc)


def due_facebook(job, now, settings=None) -> bool:
    """Đẩy lên Facebook trước giờ đăng tối đa N ngày (FB tự giữ lịch, máy tắt vẫn đăng).
    Để N nhỏ (mặc định 2) để bác còn sửa caption/giờ trong tool trước khi đẩy."""
    if not job.get("scheduled_at"):
        return False  # chưa có giờ thì không bao giờ tự đăng
    t = datetime.strptime(job["scheduled_at"], db.TIME_FMT)
    ahead = timedelta(days=float((settings or {}).get("fb_max_ahead_days", 2)))
    return t <= now or (t - now) <= ahead


def run_tiktok(job, settings):
    root = settings["root_folder"]
    tmp = None
    try:  # giỏ hàng / ảnh bìa / âm thanh phải cùng 1 sản phẩm trước khi đăng
        from core import dong_bo
        dong_bo.khop(settings, job["channel"], job, root, log)
    except Exception as e:
        log(f"  ! Kiểm tra khớp sản phẩm lỗi: {str(e)[:120]}")
    if job.get("music_mode") == "auto" and job.get("music_ref") == "favitem":  # chưa gán bài: thử mượn âm thanh
        b = sounds.borrow_for(job["channel"], job.get("item_key") or "", settings)
        if b:
            job.update(b)
            db.update_job(job["id"], **b)
            log(f"  - Mượn âm thanh kênh khác đúng sản phẩm: {Path(b['music_ref']).name}")
    keep = job.get("keep_audio") is None or int(job.get("keep_audio")) == 1
    src = Path(job["video_path"])
    if job.get("music_mode") == "local" and job.get("music_ref"):
        log(f"  - Ghép nhạc nền {Path(job['music_ref']).name}" + ("" if keep else " (tắt âm thanh gốc)") + "...")
        tmp = WORK_DIR / str(job["id"]) / ("nhac_" + src.stem + (".mp4" if keep else src.suffix))
        tmp.parent.mkdir(parents=True, exist_ok=True)
        if keep:
            mix_music(job["video_path"], job["music_ref"], str(tmp), float(settings.get("music_volume", 0.15)))
        else:
            strip_audio(job["video_path"], str(tmp), job["music_ref"])
        job["_upload_path"] = str(tmp)
    elif not keep:
        log("  - Tắt âm thanh gốc của video...")
        tmp = WORK_DIR / str(job["id"]) / ("tat_tieng_" + src.name)
        tmp.parent.mkdir(parents=True, exist_ok=True)
        strip_audio(job["video_path"], str(tmp))
        job["_upload_path"] = str(tmp)
    if telegram.want_record(settings):
        import shutil
        shutil.rmtree(telegram.rec_dir(job["id"]), ignore_errors=True)
        job["_rec_dir"] = str(telegram.rec_dir(job["id"]))
    with tiktok.ProfileLock(job["channel"]) as lock:
        status, note = tiktok.post(job, settings, log=log, lock=lock)
    new_path = chs.move_to(job["video_path"], root, job["channel"], FOLDER_DONE)
    db.rename_video_path(job["video_path"], new_path)
    db.update_job(job["id"], status=status, result=note)
    stats.record("hen_gio", job)
    log(f"  ✔ {db.STATUS_LABELS.get(status)}: {note} → đã chuyển vào {FOLDER_DONE}")
    try:  # lịch có thể vừa bị xếp lại trong lúc đẩy video này lên -> ngày nào dư thì dời video dư đi
        from core import lich
        lich.can_bang(settings, job["channel"], log=log)
    except Exception as e:
        log(f"  (chưa cân lại lịch được: {e})")
    if tmp and tmp.exists():
        tmp.unlink()
    if status == "check":
        tg_su_co(job, "Đã bấm đăng nhưng chưa thấy TikTok xác nhận", note)
    else:
        import shutil
        shutil.rmtree(telegram.rec_dir(job["id"]), ignore_errors=True)
        tg_xong(job, f"{db.STATUS_LABELS.get(status)}: {note}")


def fail_tiktok(job, settings, err):
    msg = f"{type(err).__name__}: {str(err)[:500]}"
    new_path = chs.move_to(job["video_path"], settings["root_folder"], job["channel"], FOLDER_ERR)
    db.rename_video_path(job["video_path"], new_path)
    chs.write_error_note(new_path, msg)
    db.update_job(job["id"], status="error", result=msg)
    stats.record("loi", job)
    log(f"  ✖ Lỗi → chuyển vào {FOLDER_ERR}: {msg}")
    tg_su_co(job, "Đăng TikTok lỗi, video đã chuyển vào " + FOLDER_ERR, msg)


def run_facebook(job, settings):
    page = fbq.page(settings, job["channel"])
    if not page:
        raise facebook.FacebookError(f"Không thấy trang FB '{job['channel']}' trong tool (tab Facebook)")
    t = datetime.strptime(job["scheduled_at"], db.TIME_FMT) if job.get("scheduled_at") else datetime.now()
    if t < datetime.now() - timedelta(minutes=15):  # đã qua giờ (duyệt trễ / máy tắt) -> dời sang khung trống kế tiếp
        slots = fbq.next_slots(page, 1, exclude_ids=[job["id"]])
        t = slots[0] if slots else datetime.now()  # hết khung trong lịch -> đăng ngay
        db.update_job(job["id"], scheduled_at=t.strftime(db.TIME_FMT))
        log(f"  - Lỡ giờ cũ, dời sang {t:%d/%m %H:%M}")
    text = build_text(job["caption"], job["hashtags"], job.get("product_link", ""), "facebook")
    cover = job.get("cover_path") if int(job.get("cover_by_user") or 0) else ""
    status, note = facebook.post(job["video_path"], text, page, t, job.get("product_link", ""),
                                 settings.get("fb_graph_version", "v23.0"), cover=cover)
    if page.get("folder"):
        new_path = fbq.move(job["video_path"], page, FOLDER_DONE)
        db.rename_video_path(job["video_path"], new_path)
    db.update_job(job["id"], status=status, result=note)
    stats.record("hen_gio", job)
    log(f"  ✔ FB {db.STATUS_LABELS.get(status)}: {note}")
    tg_xong(job, f"{db.STATUS_LABELS.get(status)}: {note}")


def fail_facebook(job, settings, err):
    msg = f"{type(err).__name__}: {facebook.safe(err)[:400]}"
    page = fbq.page(settings, job["channel"])
    if page.get("folder") and "Token" not in msg and "token" not in msg:  # lỗi mã thì giữ video để đăng lại
        new_path = fbq.move(job["video_path"], page, FOLDER_ERR)
        db.rename_video_path(job["video_path"], new_path)
        chs.write_error_note(new_path, msg)
    db.update_job(job["id"], status="error", result=msg)
    stats.record("loi", job)
    log(f"  ✖ FB lỗi: {msg}")
    tg_su_co({**job, "platform": "facebook"}, "Đăng Facebook lỗi", msg)


def _thu_lai_tu_dong(job, err, lan_toi_da=3, phut=15) -> bool:
    """Video tự động lỗi (chưa bấm đăng) -> giữ ở CHƯA UP, 15 phút sau tự thử lại, tối đa 3 lần."""
    if not int(job.get("tu_dong") or 0):
        return False
    n = int(job.get("attempts") or 0)
    if n >= lan_toi_da or "chưa có sản phẩm" in str(err):  # thiếu giỏ thì thử lại cũng vô ích
        return False
    msg = f"{type(err).__name__}: {str(err)[:300]}"
    db.update_job(job["id"], status="pending", result=f"Lỗi lần {n}/{lan_toi_da}, {phut} phút sau tự thử lại: {msg}")
    _RETRY_AFTER[job["id"]] = time.time() + phut * 60
    log(f"  ! Lỗi lần {n}/{lan_toi_da} → {phut} phút sau tự đăng lại: {msg[:150]}")
    return True


_LAST_COVER_CHECK = {}
_RETRY_AFTER = {}  # job id -> lúc được thử lại (ảnh bìa chưa lên)


UNCONFIRMED = "Đã bấm đăng nhưng chưa thấy TikTok xác nhận"


def check_covers(settings):
    """Lúc rảnh: vào TikTok Studio kiểm tra ảnh bìa các video đã hẹn giờ.
    - Thiếu bìa: đưa video về CHƯA UP, báo bác xoá bài trong app TikTok (web không cho xoá bài có giỏ hàng).
    - Bác đã xoá bài (thiếu bìa, hoặc chưa kiểm): tự đăng lại kèm ảnh bìa."""
    from core import schedule as sch
    from core.config import channel_plan
    now = datetime.now()
    soon, old = (now + timedelta(minutes=5)).strftime(db.TIME_FMT), (now - timedelta(minutes=3)).strftime(db.TIME_FMT)
    todo = {}
    for j in db.list_jobs(["scheduled", "check"], "tiktok"):
        unconfirmed = j["status"] == "check" and str(j.get("result") or "").startswith(UNCONFIRMED)
        if unconfirmed and j.get("scheduled_at", "") > soon and (j.get("updated_at") or "") <= old:
            todo.setdefault(j["channel"], []).append(j)  # bấm đăng mà chưa thấy xác nhận -> xem bài có trên TikTok chưa
            continue
        if (int(j.get("cover_checked") or 0) in (0, 2) and j.get("cover_path") and j.get("scheduled_at", "") > soon
                and (j.get("updated_at") or "") <= old and (j["status"] == "scheduled" or int(j.get("cover_checked") or 0) == 2)):
            todo.setdefault(j["channel"], []).append(j)
    blocked = blocked_channels()
    for ch, jobs in todo.items():
        if ch in blocked or time.time() - _LAST_COVER_CHECK.get(ch, 0) < 15 * 60:
            continue
        _LAST_COVER_CHECK[ch] = time.time()
        log(f"Kiểm tra ảnh bìa {len(jobs)} video đã hẹn giờ của kênh «{ch}» trên TikTok Studio...")
        heartbeat()
        try:
            res = tiktok.verify_covers(settings, ch, jobs, log)
        except Exception as e:
            log(f"  ! Chưa kiểm tra được: {str(e)[:150]}")
            continue
        from collections import Counter
        cnt = Counter(v[0] for v in res.values())
        log(f"  Kết quả: {cnt.get('ok', 0)} đúng bìa · {cnt.get('thieu_bia', 0)} thiếu bìa · "
            f"{cnt.get('da_xoa', 0)} đã xoá trên TikTok · {cnt.get('chua_ro', 0)} chưa rõ (kiểm lại sau)")
        root = settings.get("root_folder")
        for j in jobs:
            r_ = res.get(j["id"], ("chua_ro", -1))
            kind, sc = r_[0], r_[1]
            name = Path(j["video_path"]).name
            if len(r_) > 2 and r_[2] is not None:  # bài còn trên TikTok nhưng giờ hẹn khác giờ tool ghi -> sửa lại giờ
                log(f"  · {name}: giờ hẹn thật trên TikTok là {r_[2] or 'đã đăng'} (tool ghi {j['scheduled_at']})")
                if r_[2]:
                    db.update_job(j["id"], scheduled_at=r_[2])
                    j["scheduled_at"] = r_[2]
            if j["status"] == "check" and str(j.get("result") or "").startswith(UNCONFIRMED) and kind in ("ok", "thieu_bia"):
                db.update_job(j["id"], status="scheduled", result=f"Đã hẹn giờ trên TikTok lúc {j['scheduled_at']} "
                                                                  "(tool kiểm lại trên TikTok Studio)")
                log(f"  ✔ {name}: đã có trên TikTok (hẹn {j['scheduled_at']}) → chuyển 'Đã hẹn giờ'")
                j["status"] = "scheduled"
            if kind == "ok":
                db.update_job(j["id"], cover_checked=1)
            elif kind == "thieu_bia" and int(j.get("cover_checked") or 0) == 0:
                new_path = chs.move_to(j["video_path"], root, ch, FOLDER_TODO) if root else j["video_path"]
                db.rename_video_path(j["video_path"], new_path)
                t = datetime.strptime(j["scheduled_at"], db.TIME_FMT)
                db.update_job(j["id"], status="check", cover_checked=2,
                              result=f"THIẾU ẢNH BÌA trên TikTok (bài hẹn {t:%H:%M %d/%m}). Bác vào app TikTok xoá bài "
                                     f"đó, tool tự đăng lại kèm ảnh bìa.")
                log(f"  ✖ {name}: thiếu ảnh bìa (điểm {sc:.0f}) → về CHƯA UP, nhờ bác xoá bài {t:%H:%M %d/%m} trong app")
            elif kind == "da_xoa":
                if root:
                    new_path = chs.move_to(j["video_path"], root, ch, FOLDER_TODO)
                    db.rename_video_path(j["video_path"], new_path)
                t = datetime.strptime(j["scheduled_at"], db.TIME_FMT)
                if t < now + timedelta(minutes=40):  # giờ cũ sắp tới / đã qua -> khung trống kế tiếp
                    p = channel_plan(settings, ch)
                    slots = sch.plan(1, now + timedelta(minutes=30), settings["golden_hours"], p["per_day"],
                                     p["gap_min"], p["start"], p["end"], p["golden_first"], p["golden_per_slot"],
                                     taken=db.taken_times(ch))
                    t = slots[0] if slots else now + timedelta(minutes=30)
                db.update_job(j["id"], status="pending", cover_checked=0, scheduled_at=t.strftime(db.TIME_FMT),
                              result="Bài cũ đã bị xoá trên TikTok → đăng lại kèm ảnh bìa")
                log(f"  ↻ {name}: bài đã xoá trên TikTok → đăng lại lúc {t:%H:%M %d/%m}")


def run_fb_stories(settings, now):
    """Video đã tới giờ đăng mà bác chọn 'đăng kèm vào Tin' -> đăng vào Tin (Tin không hẹn giờ trước được)."""
    for job in db.list_jobs(["scheduled_fb", "done"], "facebook"):
        if not int(job.get("fb_story") or 0) or job.get("fb_story_state"):
            continue
        try:
            t = datetime.strptime(job["scheduled_at"], db.TIME_FMT)
        except Exception:
            continue
        if now < t + timedelta(minutes=2):
            continue
        if now > t + timedelta(hours=12):  # máy tắt quá lâu: bỏ, tránh đăng Tin cũ dồn cục
            db.update_job(job["id"], fb_story_state="bỏ (quá giờ)")
            continue
        page = fbq.page(settings, job["channel"])
        heartbeat()
        try:
            from core.video_utils import probe
            if probe(job["video_path"])["duration"] > 60:
                db.update_job(job["id"], fb_story_state="bỏ (video dài hơn 60 giây)")
                continue
            facebook.post_story(page["page_id"], page["token"], job["video_path"],
                                settings.get("fb_graph_version", "v23.0"))
            db.update_job(job["id"], fb_story_state="done")
            log(f"  ✔ FB Tin: {Path(job['video_path']).name} ({job['channel']})")
        except Exception as e:
            db.update_job(job["id"], fb_story_state=f"lỗi: {facebook.safe(e)[:150]}")
            log(f"  ✖ FB Tin lỗi: {facebook.safe(e)}")


def run_once(bao_cao=True):
    if not _PHIEN["start"]:
        _PHIEN["start"] = time.time()
    try:
        _run_once()
    finally:
        if bao_cao:
            tg_bao_cao_phien(_LATE)
            _LATE.clear()


_LATE = []
_LAST_XEP = 0.0


def _run_once():
    settings = load_settings()
    now = datetime.now()
    blocked = blocked_channels()
    did_tt = False
    try:
        run_fb_stories(settings, now)
    except Exception as e:
        log(f"  ✖ FB Tin: {facebook.safe(e)}")
    late = []
    global _LAST_XEP
    if time.time() - _LAST_XEP > 10 * 60:  # 10 phút 1 lần: xếp lại video tự động chưa lên TikTok (lấp ngày còn thiếu)
        _LAST_XEP = time.time()
        for ch in {j["channel"] for j in db.list_jobs(["pending", "paused"], "tiktok") if int(j.get("tu_dong") or 0)}:
            try:
                tu_dong.xep_lai(settings, ch, log=lambda m: None)
            except Exception as e:
                log(f"  ! Xếp lại lịch tự động {ch} lỗi: {str(e)[:150]}")
    for job in db.list_jobs(["pending"]):
        heartbeat()
        if (DATA_DIR / "stop_runner.flag").exists():  # có lệnh dừng (tắt tool / cập nhật): dừng sau video đang đăng
            log("  · Có lệnh dừng → không đăng thêm video, dừng bộ đăng")
            return
        if job["platform"] == "facebook":
            if not due_facebook(job, now, settings) or not db.claim_job(job["id"]):
                continue
            log(f"▶ #{job['id']} FACEBOOK · {job['channel']} · {Path(job['video_path']).name}")
            try:
                run_facebook(db.get_job(job["id"]), settings)
            except Exception as e:
                fail_facebook(db.get_job(job["id"]), settings, e)
            continue

        if lich.is_late(job, now) and int(job.get("tu_dong") or 0):  # video tự động: tự dời sang khung trống kế tiếp
            try:
                tu_dong.doi_gio(settings, job, log)
                continue
            except Exception as e:
                log(f"  ! Không tự dời giờ được #{job['id']}: {str(e)[:150]}")
        if lich.is_late(job, now):  # quá giờ hẹn (máy tắt / bộ đăng dừng) -> không tự đăng, hỏi bác
            db.update_job(job["id"], status="lo_gio",
                          result=f"Lỡ giờ đăng {job['scheduled_at']} → chờ bác chọn dời giờ hoặc đăng bù")
            late.append(job)
            continue
        if job["channel"] in blocked or not due_tiktok(job, now, settings) \
                or _RETRY_AFTER.get(job["id"], 0) > time.time():
            continue
        tran = int(settings.get("tt_max_scheduled", 48))
        if job.get("scheduled_at") and dang_hen(job["channel"], datetime.now()) >= tran:
            # đủ số video hẹn giờ tối đa trên TikTok -> chờ bớt (video tới giờ đăng) rồi lên tiếp; hôm nay xếp trước
            continue
        if not settings.get("root_folder"):
            log("! Chưa chọn thư mục gốc trong tool")
            return
        if did_tt:
            a, b = settings.get("tt_gap_seconds", [10, 25])
            wait = random.uniform(a, b)
            log(f"  … nghỉ {wait:.0f} giây trước video kế tiếp")
            end = time.time() + wait
            while time.time() < end:
                heartbeat()
                time.sleep(5)
        if not db.claim_job(job["id"]):
            continue
        job = db.get_job(job["id"])
        log(f"▶ #{job['id']} TIKTOK · {job['channel']} · {Path(job['video_path']).name}")
        try:
            run_tiktok(job, settings)
        except (tiktok.NeedLogin, tiktok.BrowserBusy) as e:
            # lỗi của cả kênh: giữ video ở CHƯA UP, dừng kênh đến khi người dùng xử lý
            db.update_job(job["id"], status="pending", result=str(e))
            block_channel(job["channel"], str(e))
            blocked[job["channel"]] = str(e)
            log(f"  ⛔ DỪNG KÊNH «{job['channel']}»: {e}")
            tg_su_co(job, f"Kênh «{job['channel']}» đang dừng, cần bác xử lý", e)
        except tiktok.TikTokError as e:
            if str(e).startswith("Ảnh bìa"):  # bìa không lên -> KHÔNG đăng, giữ ở CHƯA UP, 10 phút sau thử lại
                n = int(job.get("attempts") or 0) + 1
                if n >= 3:
                    db.update_job(job["id"], status="check", attempts=n,
                                  result=f"Không gắn được ảnh bìa sau {n} lần → chưa đăng, video vẫn ở CHƯA UP. {e}")
                    log(f"  ✖ Không gắn được ảnh bìa sau {n} lần → chuyển 'Cần kiểm tra', video vẫn ở CHƯA UP")
                    tg_su_co(job, "Không gắn được ảnh bìa sau 3 lần, video chưa đăng", e)
                else:
                    t = max(datetime.strptime(job["scheduled_at"], db.TIME_FMT) if job.get("scheduled_at") else now,
                            datetime.now() + timedelta(minutes=10))
                    db.update_job(job["id"], status="pending", attempts=n, result=f"Ảnh bìa chưa lên, thử lại ({n}/3)",
                                  scheduled_at=job.get("scheduled_at") or t.strftime(db.TIME_FMT))
                    _RETRY_AFTER[job["id"]] = time.time() + 600
                    log(f"  ! Ảnh bìa chưa lên → chưa đăng, 10 phút sau thử lại ({n}/3)")
            elif not _thu_lai_tu_dong(job, e):
                fail_tiktok(job, settings, e)
        except Exception as e:
            if not _thu_lai_tu_dong(job, e):
                fail_tiktok(job, settings, e)
        did_tt = True
    if late:
        log(f"  ! {len(late)} video lỡ giờ đăng → chờ bác chọn trong app (dời sang khung sau / đăng bù)")
        _LATE.extend(late)
    tg_cap_nhat(settings)
    if not did_tt:  # rảnh: kiểm tra ảnh bìa các bài đã hẹn giờ trên TikTok
        try:
            check_covers(settings)
        except Exception as e:
            log(f"  ! Kiểm tra ảnh bìa lỗi: {str(e)[:150]}")


def label_sounds(ch, settings, force=False):
    """Nghe lời nói trong từng âm thanh Yêu thích và tự gắn sản phẩm (Whisper, chạy trên máy)."""
    if not sounds.whisper_ok():
        log("(Chưa có bộ nghe giọng nói faster-whisper → bác tự gắn sản phẩm cho âm thanh ở tab 🎵 Nhạc nền)")
        return
    log(f"Nghe từng âm thanh của kênh «{ch}» để gắn sản phẩm...")
    n = sounds.label_all(ch, settings, log, force=force)
    log(f"✔ Đã nghe {n} âm thanh. Bác vào tab 🎵 Nhạc nền nghe thử và sửa nếu tool gắn sai.")


def run_task(args):
    settings = load_settings()
    ch = args.login or args.sync_showcase or args.sync_sounds or args.label_sounds or args.inspect
    if not get_channel(settings, ch):
        log(f"✖ Không có kênh «{ch}» trong tool")
        return
    try:
        if args.login:
            ok, handle = tiktok.login(settings, ch)
            if ok:
                unblock_channel(ch)
                c = get_channel(settings, ch)
                if handle and not c.get("handle"):
                    c["handle"] = handle
                    save_settings(settings)
                log(f"Đăng nhập kênh «{ch}» OK {('@' + handle) if handle else ''}")
            else:
                log(f"Kênh «{ch}»: chưa đăng nhập được")
        elif args.sync_showcase:
            log(f"Đồng bộ Trưng bày sản phẩm kênh «{ch}»...")
            items = tiktok.sync_showcase(settings, ch, log)
            log(f"✔ Đã lưu {len(items)} sản phẩm của kênh «{ch}»")
        elif args.sync_sounds:
            log(f"Đồng bộ âm thanh Yêu thích kênh «{ch}»...")
            items = tiktok.sync_sounds(settings, ch, log)
            log(f"✔ Đã lưu {len(items)} âm thanh của kênh «{ch}»")
            label_sounds(ch, settings)
        elif args.label_sounds:
            label_sounds(ch, settings, force=True)
        elif args.inspect:
            shots = tiktok.inspect_ui(settings, ch, log)
            log(f"✔ Đã chụp {len(shots)} màn hình vào data/logs/debug")
    except Exception as e:
        log(f"✖ Lỗi: {type(e).__name__}: {e}")
        time.sleep(8)


def run_vq_task(args):
    """Việc phụ Shopee/YouTube: login:pf:tên | ai:pf:tên | soan:id | dang:id."""
    from core import vq
    settings = load_settings()
    kind, _, rest = args.vq.partition(":")
    try:
        if kind == "login":
            pf, _, name = rest.partition(":")
            log(f"Đăng nhập {pf} · {name}: " + ("xong ✔" if vq.dang_nhap(settings, pf, name) else "chưa vào được trang quản lý ✖"))
        elif kind == "ai":
            pf, _, name = rest.partition(":")
            n = vq.phan_tich_het(settings, pf, name, log)
            log(f"AI viết xong {n} video")
        elif kind in ("soan", "dang"):
            job = db.get_job(int(rest))
            r = vq.dang(settings, job, "soan" if kind == "soan" else "dang", log)
            log(("xong ✔" if r["ok"] else "✖ " + r["loi"]))
    except Exception as e:
        log(f"✖ Lỗi Shopee/YouTube: {type(e).__name__}: {e}")


def run_fb_task(args):
    """Việc phụ cho nick Facebook cá nhân (chạy ngoài bộ đăng, mở Chrome riêng của nick)."""
    from core import fb_nick
    settings = load_settings()
    name = args.fb_login or args.fb_doc or args.fb_open or args.fb_thread or args.fb_post or args.fb_nhom_doc or args.fb_nhom_vao or args.fb_nhom_roi or args.fb_nhom_tim or args.fb_nhom_bai or args.fb_mkt or args.fb_reels
    if args.fb_nhom_bai:  # đọc tương tác các bài của nick trong 1 nhóm (kèm --fb-url)
        from core import fb_nhom
        try:
            fb_nhom.doc_tuong_tac(settings, args.fb_nhom_bai, args.fb_url, log)
        except Exception as e:
            log(f"✖ Lỗi đọc bài trong nhóm: {type(e).__name__}: {e}")
        return
    if args.fb_reels:  # mã việc đăng Reels
        from core import fb_reels
        try:
            r = fb_reels.chay_viec(settings, args.fb_reels, log)
            log("Reels: " + ("xong ✔" if r.get("ok") else "✖ " + r.get("loi", "")))
        except Exception as e:
            log(f"✖ Lỗi Reels: {type(e).__name__}: {e}")
        return
    if args.fb_mkt:  # mã việc đăng Marketplace
        from core import fb_mkt
        try:
            r = fb_mkt.chay_viec(settings, args.fb_mkt, log)
            log("Marketplace: " + ("xong ✔" if r.get("ok") else "✖ " + r.get("loi", "")))
        except Exception as e:
            log(f"✖ Lỗi Marketplace: {type(e).__name__}: {e}")
        return
    if args.fb_nhom_doc:
        from core import fb_nhom
        try:
            fb_nhom.doc_danh_sach(settings, args.fb_nhom_doc, log)
        except Exception as e:
            log(f"✖ Lỗi đọc danh sách nhóm: {type(e).__name__}: {e}")
        return
    if args.fb_nhom_roi:  # mã việc rời nhóm
        from core import fb_nhom
        try:
            fb_nhom.roi_nhom(settings, args.fb_nhom_roi, log)
        except Exception as e:
            log(f"✖ Lỗi rời nhóm: {type(e).__name__}: {e}")
        return
    if args.fb_nhom_tim:  # tìm nhóm gợi ý theo kế hoạch của nick
        from core import fb_nhom
        try:
            from core import tiktok
            nk = args.fb_nhom_tim
            kh = fb_nhom.ke_hoach(nk)
            het = time.time() + 20 * 60
            while True:  # trình duyệt nick đang bận (rời nhóm, đọc tin nhắn...) -> đợi rảnh rồi tìm
                try:
                    fb_nhom.luu_ke_hoach(nk, tim_tt=f"⏳ Đang tìm nhóm (chạy ẩn) từ {datetime.now():%H:%M}, khoảng 1-3 phút...")
                    uv = fb_nhom.tim_nhom(settings, nk, kh.get("tu_khoa", []), log)[:40]
                    break
                except tiktok.BrowserBusy:
                    if time.time() > het:
                        raise
                    fb_nhom.luu_ke_hoach(nk, tim_tt="⏳ Trình duyệt nick đang bận việc khác (rời nhóm / đọc tin nhắn). Tool tự đợi xong rồi tìm...")
                    time.sleep(20)
            fb_nhom.luu_ke_hoach(nk, ung_vien=uv, tim_tt=f"✔ Tìm xong lúc {datetime.now():%H:%M}: {len(uv)} nhóm gợi ý.")
            log(f"Tìm thấy {len(uv)} nhóm gợi ý.")
        except Exception as e:
            fb_nhom.luu_ke_hoach(args.fb_nhom_tim, tim_tt=f"✖ Lỗi tìm nhóm lúc {datetime.now():%H:%M}: {e}")
            log(f"✖ Lỗi tìm nhóm: {type(e).__name__}: {e}")
        return
    if args.fb_nhom_vao:  # mã việc xin vào nhóm
        from core import fb_nhom
        try:
            fb_nhom.xin_vao(settings, args.fb_nhom_vao, log)
        except Exception as e:
            log(f"✖ Lỗi xin vào nhóm: {type(e).__name__}: {e}")
        return
    if args.fb_post:  # việc đăng bài: tên nick nằm trong file việc, --fb-post là mã việc
        from core import fb_post
        try:
            r = fb_post.chay_viec(settings, args.fb_post, log)
            log("Đăng bài: " + ("xong ✔" if r.get("ok") else "✖ " + r.get("loi", "")))
        except Exception as e:
            log(f"✖ Lỗi đăng bài: {type(e).__name__}: {e}")
        return
    if not fb_nick.find(settings, name):
        log(f"✖ Không có nick Facebook «{name}» trong tool")
        return
    try:
        if args.fb_thread:
            r = fb_nick.read_thread(settings, name, args.fb_url or "")
            log("Đã đọc cuộc trò chuyện" if r.get("ok") else "✖ " + r.get("loi", "không đọc được"))
        elif args.fb_open:
            fb_nick.open_url(settings, name, args.fb_url or "https://www.facebook.com/")
            log(f"Đã mở Chrome nick «{name}»")
        elif args.fb_login:
            ok, uid = fb_nick.login(settings, name)
            fb_nick.mark_login(name, ok, uid)
            log(f"Nick Facebook «{name}»: " + ("đã đăng nhập ✔" if ok else "chưa đăng nhập được"))
        else:
            got = fb_nick.cap_nhat_nhanh(settings, name, log) if args.fb_nhanh else fb_nick.read_pages(settings, name, log)
            if "_dung" in got:
                log("✖ Đã dừng vì Facebook đòi đăng nhập/xác minh lại.")
            else:
                log(f"✔ Đã đọc {len(got)} trang của nick «{name}»")
    except Exception as e:
        try:
            fb_nick._write_progress(name, 1, 1, "Lỗi", done=True)
        except Exception:
            pass
        log(f"✖ Lỗi nick Facebook: {type(e).__name__}: {e}")
        time.sleep(8)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--login")
    ap.add_argument("--vq")            # việc phụ Shopee/YouTube (login:pf:tên | ai:pf:tên | soan:id | dang:id)
    ap.add_argument("--fb-login")      # đăng nhập nick Facebook cá nhân (mở Chrome của nick)
    ap.add_argument("--fb-doc")        # đọc số liệu nick Facebook (chỉ đọc, không đăng)
    ap.add_argument("--fb-open")       # mở 1 địa chỉ Facebook trong Chrome của nick (kèm --fb-url)
    ap.add_argument("--fb-url")
    ap.add_argument("--fb-nhom-doc")   # đọc danh sách nhóm đã tham gia của nick
    ap.add_argument("--fb-nhom-roi")   # mã việc rời nhóm
    ap.add_argument("--fb-nhom-bai")   # tên nick: đọc tương tác bài trong 1 nhóm (kèm --fb-url)
    ap.add_argument("--fb-reels")      # mã việc đăng Reels (file data/fb_viec/<mã>.json)
    ap.add_argument("--fb-mkt")        # mã việc đăng Marketplace (file data/fb_viec/<mã>.json)
    ap.add_argument("--fb-nhom-tim")   # tên nick: tìm nhóm gợi ý theo kế hoạch
    ap.add_argument("--fb-nhom-vao")   # mã việc xin vào nhóm (file data/fb_viec/<mã>.json)
    ap.add_argument("--fb-nhanh", action="store_true")  # kèm --fb-doc: chỉ cập nhật nhanh thông báo + tin nhắn
    ap.add_argument("--fb-post")       # mã việc đăng bài (file data/fb_viec/<mã>.json)
    ap.add_argument("--fb-thread")     # đọc nội dung 1 cuộc trò chuyện (kèm --fb-url), chỉ đọc
    ap.add_argument("--sync-showcase")
    ap.add_argument("--sync-sounds")
    ap.add_argument("--label-sounds")
    ap.add_argument("--inspect")
    args = ap.parse_args()
    db.init_db()
    stats.init()
    if args.vq:
        run_vq_task(args)
        return
    if args.fb_login or args.fb_doc or args.fb_open or args.fb_thread or args.fb_post or args.fb_nhom_doc or args.fb_nhom_vao or args.fb_nhom_roi or args.fb_nhom_tim or args.fb_nhom_bai or args.fb_mkt or args.fb_reels:
        run_fb_task(args)
        return
    if args.login or args.sync_showcase or args.sync_sounds or args.label_sounds or args.inspect:
        run_task(args)
        return
    if args.once:
        run_once()
        return
    if not _single_instance():
        print("Bộ đăng tự động ĐANG CHẠY ở cửa sổ khác. Cửa sổ này tự đóng sau 10 giây.")
        time.sleep(10)
        return
    _ALIVE.set()
    try:  # đường dẫn còn ghi thư mục cũ (trước khi đổi tên SonixDangVideo -> Sonix Auto) -> sửa
        from core import updater as _up
        _up.sua_duong_dan_cu(log=log)
        from core import sua_duong_dan as _sd
        _sd.sua_thu_muc_video(load_settings(), log)
    except Exception as e:
        log(f"! Sửa đường dẫn cũ lỗi: {e}")
    from core import desktop as _dk
    _dk.low_priority()  # nhường CPU cho việc khác của bác (Chrome, ffmpeg tool mở cũng nhường theo)
    threading.Thread(target=_beat_forever, name="nhip-tim", daemon=True).start()
    db.reset_stuck()
    try:
        from core import vq as _vq
        _vq.reset_stuck()
    except Exception as e:
        log(f"! Lỗi vq.reset_stuck: {e}")
    telegram.clean_records()
    stop_flag = DATA_DIR / "stop_runner.flag"
    stop_flag.unlink(missing_ok=True)
    log("=== SonixDangVideo: BỘ ĐĂNG TỰ ĐỘNG ĐÃ BẬT ===")
    threading.Thread(target=_lenh_dung_forever, daemon=True).start()
    while True:
        heartbeat()
        try:
            run_once(bao_cao=False)  # báo cáo Telegram gửi 1 lần ở cuối vòng (gồm cả Shopee / YouTube)
        except Exception as e:
            log(f"! Lỗi vòng lặp: {e}")
        try:  # tự cập nhật nhanh thông báo + tin nhắn Facebook của các nick đã đăng nhập
            from core import fb_nick
            fb_nick.tu_dong_nhanh(load_settings(), log)
        except Exception as e:
            log(f"! Lỗi cập nhật nhanh Facebook: {e}")
        try:  # tự tìm + xin vào nhóm theo kế hoạch (nếu nick nào bật)
            from core import fb_nhom
            fb_nhom.tu_dong_xin_vao(load_settings(), log)
        except Exception as e:
            log(f"! Lỗi tự xin vào nhóm: {e}")
        try:  # Làm tự động (tab TikTok > Tự động): tới giờ tự dựng video của ngày, phân tích + gắn giỏ + xếp lịch
            from core import tu_dong
            tu_dong.chu_ky(load_settings(), log)
        except Exception as e:
            log(f"! Lỗi làm tự động: {e}")
        try:  # bài Facebook hẹn giờ (nếu có)
            from core import fb_post
            fb_post.xu_ly_lich(load_settings(), log)
            fb_post.tu_dong_nhom(load_settings(), log)
        except Exception as e:
            log(f"! Lỗi bài hẹn giờ Facebook: {e}")
        try:  # video Shopee / YouTube đã duyệt, tới giờ thì đăng
            from core import vq
            kq = vq.chay_den_gio(load_settings(), log)
            if kq:
                job, r = kq
                job = db.get_job(job["id"]) or job
                if r.get("ok"):
                    tg_xong(job, "", trang_thai=vq.nhan_trang_thai(job))
                elif "hết lượt tải" in (r.get("loi") or ""):
                    tg_su_co(job, f"Kênh {vq.PF[job['platform']]['ten']} hết lượt tải lên hôm nay, tool tự thử lại sau {vq.HET_LUOT_GIO} tiếng", r["loi"])
                else:
                    tg_su_co(job, f"Đăng {vq.PF[job['platform']]['ten']} lỗi", r.get("loi"))
        except Exception as e:
            log(f"! Lỗi đăng Shopee/YouTube: {e}")
        try:
            tg_bao_cao_phien(_LATE)
            _LATE.clear()
        except Exception as e:
            log(f"! Lỗi báo cáo Telegram: {e}")
        for _ in range(4):
            if stop_flag.exists():  # người dùng bấm "Tắt hẳn tool" trong giao diện
                stop_flag.unlink(missing_ok=True)
                _ALIVE.clear()
                HEARTBEAT_FILE.unlink(missing_ok=True)
                log("=== Đã tắt bộ đăng tự động ===")
                return
            heartbeat()
            time.sleep(5)


_MUTEX = None
_ALIVE = threading.Event()


def _single_instance() -> bool:
    """Chỉ cho 1 bộ đăng chạy. Bật trùng 2 bộ thì 2 bộ tranh 1 trình duyệt kênh -> kênh bị dừng."""
    global _MUTEX
    try:
        if sys.platform == "win32":
            import ctypes
            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            _MUTEX = k32.CreateMutexW(None, False, "SonixDangVideo_BoDangTuDong")
            return ctypes.get_last_error() != 183  # 183 = đã có bộ đăng khác giữ
        import fcntl
        _MUTEX = open(DATA_DIR / "runner.lock", "w")
        fcntl.flock(_MUTEX, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False
    except Exception:
        return True


def _lenh_dung_forever():
    """Luồng riêng: 30 giây/lần xem lệnh dựng tự động nào tới giờ thì bắt đầu dựng (không phải chờ bộ đăng tải xong
    cả loạt video đang tới giờ đăng)."""
    from core import tu_dong
    while _ALIVE.is_set():
        try:
            tu_dong.kiem_lenh_dung(load_settings(), log)
        except Exception as e:
            log(f"! Lỗi lệnh dựng tự động: {e}")
        time.sleep(30)


def _beat_forever():
    """Báo 'còn sống' 15 giây/lần kể cả khi đang đăng 1 video lâu (trước đây đăng lâu > 90 giây thì giao diện
    tưởng bộ đăng đã tắt, bật thêm bộ thứ 2)."""
    while _ALIVE.is_set():
        try:
            heartbeat()
        except Exception:
            pass
        time.sleep(15)


if __name__ == "__main__":
    main()
