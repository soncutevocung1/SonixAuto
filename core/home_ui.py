"""Trang chủ "Vườn Vui Vẻ": bảng điều khiển đầu ngày.

Gồm: banner chào + vòng tiến độ + số liệu nhanh, các khu (bấm cả thẻ để vào), việc trong ngày
(tự tính từ dữ liệu app) và số video đăng hôm nay theo kênh.
"""
from datetime import date, datetime, timedelta

import streamlit as st

from . import db, fbq, lich, stats, tong_quan, ui

# key mục -> (tên khu, mô tả ngắn, màu 1, màu 2, biểu tượng emoji)
ROOMS = [
    ("tiktok", "Vườn TikTok", "Duyệt video, hẹn giờ, kênh, sản phẩm", "#ec4899", "#f97316", "tiktok"),
    ("facebook", "Vườn Facebook", "Bài viết, Reels, nhóm, hộp thư khách", "#1877f2", "#06b6d4", "facebook"),
    ("shopee", "Vườn Shopee", "Video Shopee: duyệt, hẹn giờ trên kênh", "#f97316", "#facc15", "shopee"),
    ("youtube", "Vườn YouTube", "Shorts: duyệt, hẹn giờ trên kênh", "#ef4444", "#f97316", "youtube"),
    ("edit", "Xưởng Dựng video", "Dựng video CapCut, lồng tiếng", "#7c3aed", "#6366f1", "capcut"),
    ("reup", "Xưởng Reup", "Video Douyin: dịch, lồng tiếng, phụ đề", "#0d9488", "#0ea5e9", "reup"),
    ("kho", "Kho video", "1 video đăng nhiều nơi: Shopee, YouTube, Facebook", "#0d9488", "#22c55e", "📦"),
    ("quanly", "Ban quản lý vườn", "Cài đặt, nhật ký, báo lỗi Admin", "#475569", "#64748b", "🧰"),
]

CSS = """<style>
.hv-hero{position:relative;overflow:hidden;border-radius:26px;padding:26px 30px;color:#fff;
  background:linear-gradient(120deg,#059669 0%,#10b981 38%,#06b6d4 100%);
  box-shadow:0 18px 40px -12px rgba(5,150,105,.55)}
.hv-hero::before{content:'';position:absolute;right:-60px;top:-80px;width:300px;height:300px;border-radius:50%;
  background:radial-gradient(circle,rgba(255,255,255,.35),transparent 68%)}
.hv-hero::after{content:'';position:absolute;left:30%;bottom:-120px;width:340px;height:240px;border-radius:50%;
  background:radial-gradient(circle,rgba(253,224,71,.30),transparent 70%)}
.hv-top{position:relative;z-index:1;display:flex;align-items:center;gap:20px;flex-wrap:wrap}
.hv-av{width:84px;height:84px;border-radius:50%;object-fit:cover;border:4px solid rgba(255,255,255,.9);
  box-shadow:0 8px 22px rgba(0,0,0,.25);background:#a7f3d0;flex:none}
.hv-hi{flex:1;min-width:240px}
.hv-date{font-size:12.5px;font-weight:700;letter-spacing:.08em;text-transform:uppercase;opacity:.85}
.hv-h1{font:800 29px/1.15 Montserrat,sans-serif;margin:3px 0 4px;color:#fff}
.hv-sub{font-size:14.5px;opacity:.95}
.hv-ring{flex:none;width:96px;height:96px;border-radius:50%;display:grid;place-items:center;
  background:conic-gradient(#fde047 var(--p),rgba(255,255,255,.28) 0);box-shadow:0 8px 22px rgba(0,0,0,.2)}
.hv-ring div{width:74px;height:74px;border-radius:50%;background:#047857;display:grid;place-items:center;text-align:center;
  font:800 22px/1 Montserrat,sans-serif}
.hv-ring small{display:block;font:600 10.5px 'Be Vietnam Pro',sans-serif;opacity:.85;margin-top:2px}
.hv-stats{position:relative;z-index:1;display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:12px;margin-top:20px}
.hv-pf{border-radius:18px;padding:14px 16px;background:rgba(255,255,255,.18);border:1px solid rgba(255,255,255,.38);backdrop-filter:blur(8px)}
.hv-pf .h{display:flex;align-items:center;gap:8px;font:800 14px Montserrat,sans-serif;text-transform:uppercase}
.hv-pf .h i{font-style:normal;width:30px;height:30px;border-radius:10px;background:rgba(255,255,255,.28);display:grid;place-items:center;font-size:16px}
.hv-pf .big{font:800 34px/1.05 Montserrat,sans-serif;margin:4px 0 2px}.hv-pf .big small{font-size:15px;opacity:.85;font-weight:700}
.hv-pf .u{font-size:11.5px;opacity:.92;min-height:30px}
.hv-pf .pb{height:8px;border-radius:99px;background:rgba(255,255,255,.28);overflow:hidden;margin:6px 0 8px}.hv-pf .pb b{display:block;height:100%;border-radius:99px;background:#fde047}
.hv-pf .car{overflow:hidden;margin-top:6px}.hv-pf .trk{display:flex}.hv-pf .trk1{display:block}.hv-pf .sl{flex:none;box-sizing:border-box;padding-right:2px}
.hv-pf .stt{font-size:12.5px;font-weight:700;opacity:.95;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.hv-pf .dots{display:flex;gap:5px;justify-content:center;margin-top:8px}.hv-pf .dots i{display:block;height:7px;width:7px;border-radius:99px}
.hv-badge{display:inline-block;padding:3px 10px;border-radius:99px;font-size:12px;font-weight:800}
.hv-badge.ok{background:#bbf7d0;color:#14532d}.hv-badge.mid{background:#fde68a;color:#78350f}.hv-badge.bad{background:#fecaca;color:#7f1d1d}.hv-badge.off{background:rgba(255,255,255,.3);color:#fff}
.hv-kpi{border-radius:14px;padding:10px 14px;background:var(--sx-card);border:1px solid var(--sx-line)}.hv-kpi .l{font-size:12px;color:var(--sx-muted);font-weight:600}.hv-kpi .v{font:800 24px Montserrat,sans-serif}
.hv-gap{display:inline-block;margin:2px 4px 2px 0;padding:2px 10px;border-radius:99px;border:2px solid #ef4444;color:#ef4444;font-size:12px;font-weight:800}
.hv-stat{border-radius:16px;padding:12px 15px;background:rgba(255,255,255,.17);border:1px solid rgba(255,255,255,.35);
  backdrop-filter:blur(8px)}
.hv-stat .l{font-size:12px;font-weight:600;opacity:.92}.hv-stat .v{font:800 28px/1.1 Montserrat,sans-serif}
.hv-zones{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;margin:18px 0 22px}
@media (max-width:1100px){.hv-zones{grid-template-columns:repeat(2,minmax(0,1fr))}.hv-stats{grid-template-columns:repeat(2,1fr)}}
.hv-zone{position:relative;display:block;border-radius:20px;padding:16px 16px 14px;color:#fff!important;overflow:hidden;
  text-decoration:none!important;background:linear-gradient(145deg,var(--a),var(--b));
  box-shadow:0 12px 26px -10px var(--a);transition:transform .18s ease,box-shadow .18s ease;min-height:104px}
.hv-zone:hover{transform:translateY(-4px) scale(1.015);box-shadow:0 18px 32px -10px var(--a)}
.hv-zone::after{content:'';position:absolute;right:-30px;bottom:-40px;width:130px;height:130px;border-radius:50%;
  background:rgba(255,255,255,.16)}
.hv-zone .hd{display:flex;align-items:center;gap:10px;padding-right:18px}
.hv-zone .ic{flex:0 0 34px;width:34px;height:34px;border-radius:10px;background:rgba(255,255,255,.25);display:grid;place-items:center;
  font-size:19px;border:1px solid rgba(255,255,255,.4)}
.hv-zone .n{font:800 15px/1.2 Montserrat,sans-serif;color:#fff;text-transform:uppercase;letter-spacing:.3px}
.hv-zone .d{font-size:12px;opacity:.9;margin-top:2px;color:#fff}
.hv-zone .st{position:relative;z-index:1;display:inline-flex;align-items:center;gap:6px;margin-top:11px;padding:3px 10px;
  border-radius:99px;background:rgba(0,0,0,.22);font-size:12px;font-weight:700;color:#fff}
.hv-zone .st i{width:8px;height:8px;border-radius:50%;background:var(--c)}
.hv-zone .go{position:absolute;right:14px;top:16px;font-size:18px;font-weight:800;opacity:.85;color:#fff}
.hv-card-t{font:800 16px Montserrat,sans-serif;margin:2px 0 10px;text-transform:uppercase}
.hv-bar{height:9px;border-radius:99px;background:var(--sx-line);overflow:hidden;margin:2px 0 10px}
.hv-bar b{display:block;height:100%;border-radius:99px;background:linear-gradient(90deg,#10b981,#84cc16)}
.sx-todo{display:flex;gap:10px;align-items:flex-start;padding:8px 2px;border-top:1px solid var(--sx-line);font-size:14px}
.sx-todo .ck{flex:none;width:22px;height:22px;border-radius:7px;text-align:center;font-size:13px;line-height:22px;font-weight:800}
.sx-todo .ok{background:#10b98122;color:#047857}.sx-todo .no{background:#f59e0b2a;color:#b45309}
.hv-row{display:grid;grid-template-columns:150px 1fr 34px;gap:10px;align-items:center;font-size:13.5px;margin:7px 0}
.hv-row .t{height:12px;border-radius:99px;background:var(--sx-line);overflow:hidden}
.hv-row .t b{display:block;height:100%;border-radius:99px;background:linear-gradient(90deg,#ec4899,#06b6d4)}
.hv-row .c{font:800 14px Montserrat,sans-serif;text-align:right}
</style>"""




def _gather(S, alive):
    """Việc trong ngày: [(đã xong?, nội dung, mục cần vào)] + số việc còn lại + số liệu hôm nay."""
    items = []
    live = {"draft": 0, "pending": 0}
    for j in db.list_jobs(["draft", "pending"], "tiktok"):
        live[j["status"]] += 1
    today = stats.day_detail(date.today().isoformat())
    late = len(lich.tre_lich())

    items.append((alive, "Bộ đăng tự động đang chạy" if alive else "Bật bộ đăng tự động (đang tắt)", None))
    items.append((live["draft"] == 0,
                  "Không còn video chờ duyệt" if not live["draft"] else f"{live['draft']} video TikTok chờ duyệt",
                  "tiktok"))
    items.append((late == 0, "Không có video trễ lịch" if not late else f"{late} video TikTok trễ lịch cần xử lý",
                  "tiktok"))
    n_err = today["loi"]["total"]
    items.append((n_err == 0, "Hôm nay chưa có lỗi đăng" if not n_err else f"Hôm nay có {n_err} lần đăng lỗi",
                  "quanly"))

    pages = fbq.pages(S)
    if not pages:
        items.append((False, "Facebook: chưa kết nối trang nào", "facebook"))
    else:
        from . import facebook
        ws = facebook.week_start()
        for pg in pages:
            tg = {**fbq.DEFAULT_TARGETS, **(pg.get("targets") or {})}
            tw = fbq.tool_week(pg["name"], ws)
            got = tw["reels_done"] + tw["reels_planned"]
            need = int(tg.get("reels", 0))
            items.append((got >= need, f"Facebook «{pg['name']}»: Reels tuần này {got}/{need}", "facebook"))
    return items, live, today


def _zone_status(key, S, alive, live, today, n_err, fb_item):
    """(chữ trạng thái, màu chấm) của từng khu."""
    if key == "tiktok":
        return ((f"{live['draft']} chờ duyệt · {today['hen_gio']['total']} hẹn giờ", "#4ade80") if alive
                else ("Bộ đăng đang tắt", "#fbbf24"))
    if key == "facebook":
        try:  # tài khoản đăng nhập bằng trình duyệt: tin chưa đọc + nhóm chờ duyệt
            from . import fb_nhom, fb_nick, fb_ui
            nk = [n for n in fb_nick.nicks(S) if n.get("logged_in")]
            if nk:
                tin = sum(sum(fb_ui._counts(n["name"])) for n in nk)
                cho = sum(len(fb_nhom.tom_tat(n["name"])["cho"]) for n in nk)
                txt = f"{len(nk)} nick · " + (f"{tin} tin chưa đọc" if tin else "không có tin mới") + (f" · {cho} nhóm chờ duyệt" if cho else "")
                return txt, ("#fbbf24" if tin else "#4ade80")
        except Exception:
            pass
        if fb_item:
            return fb_item[1].split(": ", 1)[-1].capitalize(), ("#4ade80" if fb_item[0] else "#fbbf24")
        return "Chưa nối nick", "#fbbf24"
    if key in ("shopee", "youtube"):
        n, xong, cho, chua = _vq_stat(S, key)
        if not n:
            return "Chưa thêm tài khoản", "#cbd5e1"
        return (f"{chua} tài khoản chưa đăng nhập", "#fbbf24") if chua else (f"{cho} video chờ đăng", "#4ade80")
    if key == "edit":
        return "Sẵn sàng", "#4ade80"
    if key == "kho":
        try:
            from . import kho
            d = kho.dich_tat_ca()
            cho = sum(1 for v in d.values() if any(j and kho.tinh_trang(j)[0] == "cho" for j in v.values()))
            return (f"{cho} video đang chờ đăng nhiều nơi", "#4ade80") if cho else ("Sẵn sàng", "#4ade80")
        except Exception:
            return "Sẵn sàng", "#4ade80"
    if key == "reup":
        try:
            from . import reup
            ds = reup.ds_viec()
            sua = sum(v.get("trang_thai") == "sua" for v in ds)
            cho = sum(v.get("trang_thai") in ("cho", "loi") for v in ds)
            if sua:
                return f"{sua} video chờ sửa bản dịch", "#fbbf24"
            if cho:
                return f"{cho} video chờ làm", "#fbbf24"
        except Exception:
            pass
        return "Sẵn sàng", "#4ade80"
    return (f"{n_err} lỗi cần xem", "#f87171") if n_err else ("Mọi thứ ổn", "#4ade80")


PF_META = {"tiktok": ("TikTok", "tiktok"), "facebook": ("Facebook", "facebook"), "edit": ("Xưởng Dựng video", "capcut"),
           "shopee": ("Shopee", "shopee"), "youtube": ("YouTube", "youtube")}

# biểu tượng thương hiệu (assets/icons/*.png) nhúng 1 lần vào CSS, mỗi chỗ chỉ dùng class
_ICON_KEYS = ("tiktok", "facebook", "shopee", "youtube", "capcut", "reup")
_ICON_CSS = None


def _icon_css() -> str:
    global _ICON_CSS
    if _ICON_CSS is None:
        import base64
        from .config import BASE_DIR
        rules = ""
        for k in _ICON_KEYS:
            f = BASE_DIR / "assets" / "icons" / f"{k}.png"
            if f.exists():
                b64 = base64.b64encode(f.read_bytes()).decode()
                rules += f".ico-{k}{{background-image:url(data:image/png;base64,{b64})}}"
        _ICON_CSS = ("<style>.ico{display:block;width:100%;height:100%;background-size:contain;background-repeat:no-repeat;"
                     "background-position:center}.hv-pf .h i:has(.ico),.hv-zone .ic:has(.ico){background:none}"
                     ".hv-pf .h i:has(.ico){width:30px;height:30px}.hv-zone .ic:has(.ico){box-shadow:0 4px 12px rgba(0,0,0,.18);border:0;"
                     "border-radius:10px}" + rules + "</style>")
    return _ICON_CSS


def _ic(key) -> str:
    """Biểu tượng: thương hiệu có ảnh thì dùng ảnh, còn lại dùng emoji."""
    return f'<span class="ico ico-{key}"></span>' if key in _ICON_KEYS else key


def _slide(c, title, done, plan, target, hint):
    """1 trang trượt: tên (tổng/kênh), số lớn, thanh tiến độ, nhãn trạng thái."""
    if target:
        bar = min(100, int(100 * done / target))
        big = f'{done}<small> / {target}</small>'
        if done >= target:
            badge = '<span class="hv-badge ok">Đạt chỉ tiêu</span>'
        elif done == 0 and plan == 0:
            badge = '<span class="hv-badge bad">Chưa làm gì hôm nay</span>'
        else:
            badge = f'<span class="hv-badge mid">Còn thiếu {target - done}</span>'
    else:
        bar = 100 if done else 0
        big = f'{done}<small> {c["unit"]}</small>'
        badge = ('<span class="hv-badge ok">Đã làm hôm nay</span>' if done else
                 '<span class="hv-badge bad">Chưa làm gì hôm nay</span>')
    return (f'<div class="sl"><div class="stt">{title}</div><div class="big">{big}</div><div class="u">{hint}</div>'
            f'<div class="pb"><b style="width:{bar}%"></b></div>{badge}</div>')


def _pf_card(c, S):
    name, ico = PF_META[c["key"]]
    head = f'<div class="h"><i>{_ic(ico)}</i>{name}</div>'
    rows = c["rows"]
    if not c.get("connected", True):
        return (f'<div class="hv-pf">{head}<div class="big">–</div><div class="u">Vào Vườn Facebook để kết nối trang</div>'
                f'<div class="pb"><b style="width:0"></b></div><span class="hv-badge off">Chưa nối trang</span></div>')
    tot_done = sum(r["done"] for r in rows)
    tot_plan = sum(r["plan"] for r in rows)
    tot_target = sum(r["target"] for r in rows)
    slides = [_slide(c, "Tổng cộng tất cả kênh" if len(rows) > 1 else (rows[0]["name"] if rows else "Tổng cộng"),
                     tot_done, tot_plan, tot_target, c["hint"])]
    if len(rows) > 1:
        slides += [_slide(c, r["name"], r["done"], r["plan"], r["target"], c["hint"]) for r in rows]
    n = len(slides)
    if n == 1:
        return f'<div class="hv-pf">{head}<div class="car"><div class="trk1">{slides[0]}</div></div></div>'
    dur = n * 3.8
    kf = []
    for i in range(n):
        a, b = i * 100 / n, (i + 1) * 100 / n - 4
        kf.append(f"{a:.2f}%,{b:.2f}%{{transform:translateX(-{i * 100 / n:.3f}%)}}")
    kf.append("100%{transform:translateX(0)}")  # slide cuối -> quay về slide đầu
    nm = f"hvs_{c['key']}"
    dots = "".join(f'<i style="animation-delay:{i * 3.8:.1f}s"></i>' for i in range(n))
    css = (f"<style>@keyframes {nm}{{{''.join(kf)}}}"
           f"@keyframes {nm}d{{0%,{100 / n - 1:.2f}%{{background:#fde047;width:18px}}{100 / n:.2f}%,100%{{background:rgba(255,255,255,.4);width:7px}}}}"
           f".hv-pf.{nm} .trk{{width:{n * 100}%;animation:{nm} {dur:.1f}s ease-in-out infinite}}"
           f".hv-pf.{nm} .trk .sl{{width:{100 / n:.4f}%}}"
           f".hv-pf.{nm}:hover .trk,.hv-pf.{nm}:hover .dots i{{animation-play-state:paused}}"
           f".hv-pf.{nm} .dots i{{animation:{nm}d {dur:.1f}s linear infinite;background:rgba(255,255,255,.4)}}</style>")
    return (f'{css}<div class="hv-pf {nm}">{head}<div class="car"><div class="trk">{"".join(slides)}</div></div>'
            f'<div class="dots">{dots}</div></div>')


def _vq_stat(S, pf):
    """(số tài khoản, đã đăng hôm nay, đang chờ, chưa đăng nhập) cho thẻ Shopee/YouTube."""
    try:
        from . import vq
        accs = vq.accounts(S, pf)
        hom = datetime.now().strftime("%Y-%m-%d")
        js = [j for a in accs for j in vq.jobs(pf, a["name"])]
        return (len(accs), sum(1 for j in js if j["status"] == "vq_xong" and (j.get("updated_at") or "").startswith(hom)),
                sum(1 for j in js if j["status"] in vq.OPEN), sum(1 for a in accs if not a.get("logged_in")))
    except Exception:
        return 0, 0, 0, 0


def _vq_card(S, pf, ico, name):
    n, xong, cho, chua = _vq_stat(S, pf)
    if not n:
        return _soon_card(ico, name, "Chưa có tài khoản, bấm vào để thêm")
    note = f"{cho} video đang chờ" + (f" · {chua} chưa đăng nhập" if chua else "")
    return (f'<div class="hv-pf"><div class="h"><i>{_ic(ico)}</i>{name}</div><div class="big">{xong}</div><div class="u">{note}</div>'
            f'<div class="pb"><b style="width:{min(100, xong * 34)}%"></b></div><span class="hv-badge {"off" if chua else ""}">đăng hôm nay</span></div>')


def _soon_card(ico, name, note):
    return (f'<div class="hv-pf"><div class="h"><i>{_ic(ico)}</i>{name}</div><div class="big">–</div><div class="u">{note}</div>'
            '<div class="pb"><b style="width:0"></b></div><span class="hv-badge off">Chưa có tài khoản</span></div>')


def _bang_tien_do(start, end, cap):
    """Bảng tiến độ từng phần của app: đã xong / tool sắp làm / chờ bác duyệt / lỗi + tỷ lệ thành công."""
    rows = tong_quan.tien_do(start, end)
    def o(v, red=False):
        if v is None:
            return '<td class="na">-</td>'
        return f'<td class="{"red" if red and v else ""}">{v}</td>'
    body = ""
    for r in rows:
        tl = r["ty_le"]
        if tl is None:
            bar, danh = '<span class="na">chưa có việc</span>', ""
        else:
            mau = "#10b981" if tl >= 90 else ("#f59e0b" if tl >= 70 else "#ef4444")
            danh = "Tốt" if tl >= 90 else ("Tạm ổn" if tl >= 70 else "Cần xem lỗi")
            bar = (f'<div class="tdb"><b style="width:{tl}%;background:{mau}"></b></div>'
                   f'<span style="color:{mau};font-weight:800">{tl}% · {danh}</span>')
        body += (f'<tr><td class="ten"><i style="background:{r["mau"]}"></i>{r["ten"]}<small>{r["don_vi"]}</small></td>'
                 f'{o(r["xong"])}{o(r["cho"])}{o(r["duyet"])}{o(r["loi"], True)}<td class="tl">{bar}</td></tr>')
    st.markdown(f"""<style>.hv-td{{width:100%;border-collapse:collapse;margin-top:14px;font-size:14px}}
.hv-td th{{text-align:left;font-size:12px;text-transform:uppercase;color:var(--sx-muted);padding:6px 8px;border-bottom:2px solid var(--sx-line)}}
.hv-td td{{padding:7px 8px;border-bottom:1px solid var(--sx-line);font-weight:700}}
.hv-td td.ten i{{display:inline-block;width:10px;height:10px;border-radius:3px;margin-right:8px}}
.hv-td td.ten small{{display:block;margin-left:18px;font-weight:500;color:var(--sx-muted);font-size:11px}}
.hv-td td.na,.hv-td .na{{color:var(--sx-muted);font-weight:500}}.hv-td td.red{{color:#ef4444}}
.hv-td .tdb{{height:8px;border-radius:99px;background:var(--sx-line);overflow:hidden;margin-bottom:3px}}
.hv-td .tdb b{{display:block;height:100%;border-radius:99px}}.hv-td td.tl{{min-width:170px;font-size:12px}}</style>
<div class="hv-card-t" style="margin-top:16px">Tiến độ và hiệu quả từng phần · {cap}</div>
<table class="hv-td"><tr><th>Phần</th><th>Đã xong</th><th>Tool sắp làm</th><th>Chờ bác duyệt</th><th>Lỗi</th>
<th>Tỷ lệ thành công</th></tr>{body}</table>""", unsafe_allow_html=True)
    st.caption("Đã xong = đã đăng hoặc đã hẹn giờ trên kênh (Xưởng: video làm xong; Kho: lượt đăng đã lên kênh). "
               "Tỷ lệ thành công = đã xong ÷ (đã xong + lỗi). Chờ bác duyệt tính cả các ngày khác.")


def _chart(S):
    """Biểu đồ theo ngày/tuần/tháng; ngày trống khoanh đỏ."""
    import altair as alt
    import pandas as pd
    with st.container(border=True):
        st.markdown('<div class="hv-card-t">Biểu đồ hoạt động toàn app</div>', unsafe_allow_html=True)
        c1, c2, c3 = st.columns([1.1, 1.2, 2.2], vertical_alignment="top")
        view = c1.segmented_control("Xem theo", ["Ngày", "Tuần", "Tháng"], default="Tuần", key="hv_view") or "Tuần"
        anchor = c2.date_input({"Ngày": "Chọn ngày", "Tuần": "Chọn 1 ngày trong tuần", "Tháng": "Chọn 1 ngày trong tháng"}[view],
                               date.today(), format="DD/MM/YYYY", key="hv_anchor")
        keys = list(tong_quan.PLATFORMS)
        pick = c3.pills("Phần trong app", [tong_quan.PLATFORMS[k][0] for k in keys], selection_mode="multi",
                        default=[tong_quan.PLATFORMS[k][0] for k in keys], key="hv_pf2")
        chosen = [k for k in keys if tong_quan.PLATFORMS[k][0] in (pick or [])]
        if not chosen:
            st.info("Chọn ít nhất 1 nền tảng để xem biểu đồ.")
            return
        start, end = tong_quan.span(view, anchor)
        today = date.today()
        names = [tong_quan.PLATFORMS[k][0] for k in chosen]
        colors = [tong_quan.PLATFORMS[k][1] for k in chosen]
        rows, labels, totals, gaps = [], [], [], []
        if view == "Ngày":
            data = [(h, v) for h, v in tong_quan.hourly(chosen, anchor)]
            for h, v in data:
                lb = f"{h:02d}h"
                labels.append(lb)
                for k in chosen:
                    rows.append({"Mốc": lb, "Nền tảng": tong_quan.PLATFORMS[k][0], "Số": v[k]})
                totals.append((lb, sum(v.values())))
            cap = f"Ngày {anchor:%d/%m/%Y}, tính theo giờ hẹn đăng"
        else:
            data = tong_quan.daily(chosen, start, end)
            wd = ["T2", "T3", "T4", "T5", "T6", "T7", "CN"]
            for d, v in data:
                lb = f"{wd[d.weekday()]} {d:%d/%m}" if view == "Tuần" else f"{d:%d}"
                labels.append(lb)
                tot = sum(v.values())
                totals.append((lb, tot))
                if tong_quan.is_gap(d, tot, today):
                    gaps.append((lb, d))
                for k in chosen:
                    rows.append({"Mốc": lb, "Nền tảng": tong_quan.PLATFORMS[k][0], "Số": v[k]})
            cap = (f"Tuần {start:%d/%m} – {end:%d/%m/%Y}" if view == "Tuần" else f"Tháng {start:%m/%Y}")
        df = pd.DataFrame(rows)
        x = alt.X("Mốc:N", sort=labels, title=None, axis=alt.Axis(labelAngle=0 if view != "Tuần" else -25))
        bars = alt.Chart(df).mark_bar(cornerRadiusTopLeft=5, cornerRadiusTopRight=5).encode(
            x=x, y=alt.Y("Số:Q", title=None, axis=alt.Axis(tickMinStep=1)),
            color=alt.Color("Nền tảng:N", scale=alt.Scale(domain=names, range=colors), legend=alt.Legend(orient="top", title=None)),
            tooltip=["Mốc", "Nền tảng", "Số"])
        layers = [bars]
        if gaps:
            gdf = pd.DataFrame({"Mốc": [g[0] for g in gaps], "y": [0] * len(gaps), "t": ["Trống"] * len(gaps)})
            layers.append(alt.Chart(gdf).mark_point(shape="circle", size=700 if view == "Tuần" else 330, filled=False,
                                                    color="#ef4444", strokeWidth=3).encode(x=alt.X("Mốc:N", sort=labels), y="y:Q"))
            if view == "Tuần":
                layers.append(alt.Chart(gdf).mark_text(dy=-26, color="#ef4444", fontWeight="bold", fontSize=12).encode(
                    x=alt.X("Mốc:N", sort=labels), y="y:Q", text="t:N"))
        tl = f"{today:%d}" if view == "Tháng" else (f"{['T2','T3','T4','T5','T6','T7','CN'][today.weekday()]} {today:%d/%m}")
        if view != "Ngày" and tl in labels:
            layers.append(alt.Chart(pd.DataFrame({"Mốc": [tl]})).mark_rule(color="#10b981", strokeDash=[5, 4], strokeWidth=2).encode(
                x=alt.X("Mốc:N", sort=labels)))
        st.altair_chart(alt.layer(*layers).properties(height=300), width="stretch")
        st.caption(cap + (" · vòng tròn đỏ = ngày trống, chưa có việc nào (từ nay tới 7 ngày tới)" if view != "Ngày" else ""))
        total = sum(t for _l, t in totals)
        n_days = max(1, len(totals)) if view != "Ngày" else 1
        best = max(totals, key=lambda x: x[1]) if totals else ("-", 0)
        k = st.columns(4)
        for col, (l, v, red) in zip(k, (("Tổng cộng", total, False),
                                        ("Trung bình / ngày" if view != "Ngày" else "Số giờ có việc",
                                         round(total / n_days, 1) if view != "Ngày" else sum(1 for _l, t in totals if t), False),
                                        ("Ngày trống" if view != "Ngày" else "Cao nhất", len(gaps) if view != "Ngày" else best[1], bool(gaps)),
                                        ("Nhiều nhất" if view != "Ngày" else "Vào lúc", (("ngày " + best[0]) if view == "Tháng" else best[0]) if best[1] else "-", False))):
            col.markdown(f'<div class="hv-kpi"><div class="l">{l}</div><div class="v" style="color:{"#ef4444" if red else "inherit"}">'
                         f'{v}</div></div>', unsafe_allow_html=True)
        _bang_tien_do(start, end, cap)
        if gaps:
            st.markdown("<div style=\"margin-top:12px\"></div>**Ngày trống cần lên lịch:** " + "".join(f'<span class="hv-gap">{d:%d/%m}</span>' for _l, d in gaps),
                        unsafe_allow_html=True)


def render(S, alive, goto, start, avatar, render_log=None):
    now = datetime.now()
    items, live, today = _gather(S, alive)
    todo = [i for i in items if not i[0]]
    done_n = len(items) - len(todo)
    pct = int(round(100 * done_n / len(items))) if items else 100
    name = (S.get("ten_nguoi_dung") or "bác").strip()
    part = "sáng" if now.hour < 11 else "trưa" if now.hour < 14 else "chiều" if now.hour < 18 else "tối"
    wd = ["Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ nhật"][now.weekday()]
    sub = (f"Hôm nay còn <b>{len(todo)}</b> việc cần xử lý. Bác chọn khu bên dưới để vào làm nhé."
           if todo else "Mọi việc hôm nay đã ổn. Bác nghỉ ngơi hoặc ghé khu nào đó làm thêm.")
    n_err = today["loi"]["total"]
    fb_item = next((i for i in items if i[1].startswith("Facebook")), None)
    img = f'<img class="hv-av" src="{avatar}" alt="">' if avatar else '<div class="hv-av"></div>'
    cards = tong_quan.today_cards(S)
    by = {c["key"]: _pf_card(c, S) for c in cards}  # thứ tự: TikTok, Facebook, Shopee, YouTube, Edit video
    pf_html = (by["tiktok"] + by["facebook"] + _vq_card(S, "shopee", "shopee", "Shopee")
               + _vq_card(S, "youtube", "youtube", "YouTube") + by["edit"])
    st.markdown(CSS + _icon_css() + f"""<div class="hv-hero"><div class="hv-top">{img}
<div class="hv-hi"><div class="hv-date">{wd}, {now:%d/%m/%Y}</div>
<div class="hv-h1">Chào {name}, buổi {part} nhé!</div><div class="hv-sub">{sub}</div></div>
<div class="hv-ring" style="--p:{pct}%"><div><span>{done_n}/{len(items)}<small>việc xong</small></span></div></div></div>
<div class="hv-stats">{pf_html}</div></div>""", unsafe_allow_html=True)

    zones = ""
    for key, title, desc, c1, c2, ico in ROOMS:
        txt, dot = _zone_status(key, S, alive, live, today, n_err, fb_item)
        zones += (f'<a class="hv-zone" href="?go={key}" target="_self" style="--a:{c1};--b:{c2};--c:{dot}">'
                  f'<div class="go">→</div><div class="hd"><div class="ic">{_ic(ico)}</div><div class="n">{title}</div></div>'
                  f'<div class="d">{desc}</div><div class="st"><i></i>{txt}</div></a>')
    st.markdown(f'<div class="hv-zones">{zones}</div>', unsafe_allow_html=True)
    _hc = st.columns([5, 1.3])
    _hc[0].caption("Mới dùng hoặc vừa cập nhật? Xem hướng dẫn nhanh từng khu.")
    if _hc[1].button("Hướng dẫn dùng app", icon=":material/school:", key="hd_mo", width="stretch"):
        from . import huong_dan
        huong_dan.mo()

    _chart(S)

    with st.container(border=True):
        st.markdown('<div class="hv-card-t">Việc trong ngày</div>'
                    f'<div class="hv-bar"><b style="width:{pct}%"></b></div>', unsafe_allow_html=True)
        for ok, text, to in items:
            st.markdown(f'<div class="sx-todo"><span class="ck {"ok" if ok else "no"}">'
                        f'{"✓" if ok else "!"}</span><span>{text}</span></div>', unsafe_allow_html=True)
            if not ok:
                if to is None:
                    st.button("Bật bộ đăng tự động", icon=":material/play_arrow:", key="home_start",
                              type="primary", on_click=start)
                else:
                    st.button("Vào xử lý", key=f"home_go_{text}", on_click=goto, args=(to,),
                              icon=":material/arrow_forward:")
    if render_log:
        with st.expander("Nhật ký chạy của app", icon=":material/receipt_long:"):
            render_log()
