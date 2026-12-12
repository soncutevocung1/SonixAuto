"""Kho video chung: 1 file video đăng được nhiều nơi (Shopee, YouTube, Trang, Facebook cá nhân) mà không chép ra.

- Thư mục kho (tự tạo): <thư mục gốc>/KHO VIDEO/
    XƯỞNG DỰNG VIDEO/   video dựng xong
    NGUỒN KHÁC/         video tự bỏ vào
    ĐÃ ĐĂNG HẾT/        mọi nơi đã chọn đều đăng xong (tool tự chuyển vào)
- Nguồn thêm (không chuyển file): <thư mục gốc>/REUP DOUYIN (Xưởng Reup tự lưu và tự theo dõi file ở đây),
  các kênh TikTok bác chọn (CHƯA UP + ĐÃ UP).
- Mỗi nơi đăng là 1 việc trong hàng chờ của tab đó, cùng trỏ vào 1 file. Bảng kho_dich nhớ video nào đã gửi đi đâu.
- Video nhận ra bằng tên file + dung lượng, nên kênh TikTok chuyển file sang ĐÃ UP thì kho vẫn tìm lại được.
- Thư mục riêng của từng tài khoản (CHƯA UP, ĐÃ UP...) vẫn giữ nguyên cho video chỉ đăng 1 nơi.
"""
import shutil
import time
from pathlib import Path

from . import db
from .config import FOLDER_DONE, FOLDER_TODO, VIDEO_EXTS

KHO = "KHO VIDEO"
NGUON = ("XƯỞNG DỰNG VIDEO", "NGUỒN KHÁC")
REUP = "REUP DOUYIN"  # thư mục Xưởng Reup lưu video (ở thư mục gốc)
XONG = "ĐÃ ĐĂNG HẾT"
DONE = {"vq_xong", "vq_hen", "done", "posted", "scheduled", "scheduled_fb"}
LOI = {"vq_loi", "error", "check", "vq_lo"}
TEN_PF = {"shopee": "🛍 Shopee", "youtube": "▶️ YouTube", "fbpage": "📘 Trang", "fbnick": "👤 FB cá nhân",
          "facebook": "📘 Trang (mã)"}


def goc(S) -> Path | None:
    r = (S or {}).get("root_folder")
    return Path(r) / KHO if r else None


def tao(S, made=None) -> list:
    made = [] if made is None else made
    g = goc(S)
    if not g:
        return made
    for sub in NGUON + (XONG,):
        d = g / sub
        if not d.exists():
            try:
                d.mkdir(parents=True, exist_ok=True)
                made.append(str(d))
            except OSError:
                pass
    return made


def nguon(S) -> list:
    """[(nhãn, thư mục, của kho?)]: của kho thì đăng xong hết tool được chuyển sang ĐÃ ĐĂNG HẾT."""
    g = goc(S)
    if not g:
        return []
    out = [("Xưởng Reup", Path(S["root_folder"]) / REUP, False)]  # Xưởng Reup theo dõi file ở đây: không chuyển đi
    out += [(t, g / s, True) for t, s in zip(("Xưởng Dựng video", "Nguồn khác"), NGUON)]
    from . import channels
    for k in S.get("kho_tiktok") or []:
        for gd in (FOLDER_TODO, FOLDER_DONE):
            out.append((f"TikTok {k} · {gd}", channels.channel_dir(S["root_folder"], k) / gd, False))
    out.append(("Đã đăng hết", g / XONG, True))
    return out


def vid(p: Path, size=None) -> str:
    return f"{p.name.lower()}|{size if size is not None else p.stat().st_size}"


def _bang():
    with db.conn() as c:
        c.execute("CREATE TABLE IF NOT EXISTS kho_dich (vid TEXT, pf TEXT, name TEXT, job_id INTEGER, "
                  "created_at TEXT, PRIMARY KEY (vid, pf, name))")


def quet(S) -> list:
    """Mọi video trong các nguồn: [{vid, path, name, size, mtime, nguon, cua_kho}], mới nhất trước, không trùng."""
    now, seen, out = time.time(), set(), []
    for nhan, d, cua_kho in nguon(S):
        if not d.is_dir():
            continue
        for p in d.rglob("*"):
            try:
                if not (p.is_file() and p.suffix.lower() in VIDEO_EXTS):
                    continue
                stt = p.stat()
                if now - stt.st_mtime < 20:  # đang chép dở
                    continue
            except OSError:
                continue
            v = vid(p, stt.st_size)
            if v in seen:
                continue
            seen.add(v)
            out.append({"vid": v, "path": str(p), "name": p.name, "size": stt.st_size, "mtime": stt.st_mtime,
                        "nguon": nhan, "cua_kho": cua_kho})
    out.sort(key=lambda x: -x["mtime"])
    return out


def dich_tat_ca() -> dict:
    """{vid: {(pf, name): job hoặc None (việc đã bị xoá)}}"""
    _bang()
    with db.conn() as c:
        rows = c.execute("SELECT vid, pf, name, job_id FROM kho_dich").fetchall()
    jobs = {}
    ids = [r[3] for r in rows if r[3]]
    if ids:
        with db.conn() as c:
            c.row_factory = __import__("sqlite3").Row
            for i in range(0, len(ids), 500):
                part = ids[i:i + 500]
                for r in c.execute(f"SELECT * FROM jobs WHERE id IN ({','.join('?' * len(part))})", part):
                    jobs[r["id"]] = dict(r)
    out = {}
    for v, pf, name, jid in rows:
        out.setdefault(v, {})[(pf, name)] = jobs.get(jid)
    return out


def noi_dang(S) -> list:
    """Các nơi đăng được: [(pf, name, nhãn)]."""
    from . import fbq
    out, co = [], set()
    for a in S.get("vq_acc") or []:
        if a.get("pf") in TEN_PF:
            out.append((a["pf"], a["name"], f"{TEN_PF[a['pf']]} · {a['name']}"))
            co.add(a["name"])
    for pg in fbq.pages(S):
        if pg.get("token") and pg.get("name"):
            out.append(("facebook", pg["name"], f"{TEN_PF['facebook']} · {pg['name']}"))
    return out


def tinh_trang(job) -> tuple:
    """(nhóm, chữ ngắn) — nhóm: cho | xong | loi | mat."""
    if not job:
        return "mat", "đã xoá"
    s = job.get("status") or ""
    if s in DONE:
        return "xong", "đã hẹn" if s in ("vq_hen", "scheduled", "scheduled_fb") else "đã đăng"
    if s in LOI:
        return "loi", "lỗi"
    return "cho", {"vq_ai": "AI đang viết", "analyzing": "AI đang viết", "vq_nhap": "chờ duyệt",
                   "draft": "chờ duyệt"}.get(s, "chờ đăng")


def gui(S, items, dich) -> int:
    """Đưa video (items từ quet) vào hàng chờ các nơi (dich: [(pf, name)]). Nơi nào đã gửi rồi thì bỏ qua."""
    from . import fbq
    _bang()
    da = dich_tat_ca()
    model = S.get("fb_ai_chon") or S.get("ai_model") or ""
    n = 0
    for it in items:
        for pf, name in dich:
            if da.get(it["vid"], {}).get((pf, name)):
                continue
            if pf == "facebook":
                pg = fbq.page(S, name) or {}
                jid = db.add_job(platform="facebook", channel=name, video_path=it["path"], status="analyzing",
                                 ai_model=pg.get("auto_model") or model, fb_story=1 if pg.get("story") else 0)
            else:
                jid = db.add_job(platform=pf, channel=name, video_path=it["path"], status="vq_ai", ai_model=model)
            with db.conn() as c:
                c.execute("INSERT OR REPLACE INTO kho_dich (vid, pf, name, job_id, created_at) VALUES (?,?,?,?,?)",
                          (it["vid"], pf, name, jid, db.now_str()))
            n += 1
    return n


def bo(vid_, pf, name) -> bool:
    """Bỏ 1 nơi đăng của video (chỉ khi việc chưa đăng/hẹn)."""
    d = dich_tat_ca().get(vid_, {})
    job = d.get((pf, name))
    if job and job.get("status") in DONE | {"vq_dang", "running"}:
        return False
    if job:
        db.delete_jobs([job["id"]])
    with db.conn() as c:
        c.execute("DELETE FROM kho_dich WHERE vid=? AND pf=? AND name=?", (vid_, pf, name))
    return True


def la_cua_kho(S, path) -> bool:
    """File nằm trong kho hoặc nguồn của kho (kênh TikTok đã chọn, REUP DOUYIN cũ): tab đăng xong không được chuyển đi."""
    try:
        p = Path(path).resolve()
    except Exception:
        return False
    for _, d, _ in nguon(S):
        try:
            p.relative_to(d.resolve())
            return True
        except Exception:
            continue
    _bang()
    with db.conn() as c:  # video gửi từ kho dù nguồn đã bị bỏ chọn
        return bool(c.execute("SELECT 1 FROM kho_dich k JOIN jobs j ON j.id=k.job_id WHERE j.video_path=? LIMIT 1",
                              (str(path),)).fetchone())


def tim_lai(S, path) -> str:
    """File không còn ở chỗ cũ (kênh TikTok chuyển sang ĐÃ UP, tool chuyển sang ĐÃ ĐĂNG HẾT): tìm lại trong các nguồn
    theo tên + dung lượng (tên kiểu 01.mp4 trùng nhau nhiều nên phải khớp cả dung lượng)."""
    _bang()
    with db.conn() as c:
        r = c.execute("SELECT k.vid FROM kho_dich k JOIN jobs j ON j.id=k.job_id WHERE j.video_path=? LIMIT 1",
                      (str(path),)).fetchone()
    if not r:
        return ""
    ten, _, size = r[0].rpartition("|")
    for _, d, _ in nguon(S):
        if not d.is_dir():
            continue
        for p in d.rglob("*"):
            try:
                if p.name.lower() == ten and p.is_file() and str(p.stat().st_size) == size:
                    db.rename_video_path(str(path), str(p))
                    return str(p)
            except OSError:
                continue
    return ""


def don(S) -> int:
    """Video của kho mà mọi nơi đã chọn đều đăng/hẹn xong -> chuyển sang ĐÃ ĐĂNG HẾT. Trả về số file chuyển."""
    g = goc(S)
    if not g:
        return 0
    xong_dir = g / XONG
    n = 0
    for v, d in dich_tat_ca().items():
        jobs = [j for j in d.values() if j]
        if not jobs or any(tinh_trang(j)[0] != "xong" for j in jobs):
            continue
        p = Path(jobs[0]["video_path"])
        if not p.exists():
            continue
        try:
            rel = p.resolve().relative_to(g.resolve())
        except Exception:
            continue  # nguồn ngoài kho (kênh TikTok...): để nguyên
        if rel.parts and rel.parts[0] == XONG:
            continue
        xong_dir.mkdir(parents=True, exist_ok=True)
        dst, i = xong_dir / p.name, 1
        while dst.exists():
            dst, i = xong_dir / f"{p.stem}_{i}{p.suffix}", i + 1
        try:
            shutil.move(str(p), str(dst))
        except OSError:
            continue
        db.rename_video_path(str(p), str(dst))
        if dst.name != p.name:  # trùng tên phải thêm số -> đổi mã nhận diện theo tên mới
            with db.conn() as c:
                c.execute("UPDATE kho_dich SET vid=? WHERE vid=?", (vid(dst), v))
        n += 1
    return n
