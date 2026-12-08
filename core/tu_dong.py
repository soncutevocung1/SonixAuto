"""Làm tự động: dựng N video mỗi sản phẩm -> đưa vào hàng chờ TikTok -> AI viết caption -> tự gắn giỏ đúng shop
(chia đều 2 shop), giữ âm thanh gốc, không gắn nhạc, xếp lịch (vd 30 video/ngày) -> tự xác nhận đăng.

Mục tiêu của anh Sơn: 30 video/ngày = 3 sản phẩm x 10 video; mỗi sản phẩm 5 video gắn giỏ Nông Dược Toàn Cầu (NDTC),
5 video gắn giỏ Kỹ Thuật Nông Nghiệp Toàn Cầu (KTNNTC).

Video tự động có cột tu_dong = 1 trong hàng chờ. Luồng phân tích ngầm (worker) phân tích xong TẤT CẢ video tự động của
1 kênh thì gọi hoan_tat(): xếp thứ tự xen kẽ sản phẩm, chia shop, gắn giỏ, xếp giờ rồi chuyển sang Chờ đăng.
"""
from datetime import datetime, timedelta

from . import db
from . import products as prod
from . import schedule as sch

SHOP_MAC_DINH = ["Nông Dược Toàn Cầu", "Kỹ Thuật Nông Nghiệp Toàn Cầu"]
VIET_TAT = {"Nông Dược Toàn Cầu": "NDTC", "Kỹ Thuật Nông Nghiệp Toàn Cầu": "KTNNTC"}


def ten_ngan(shop: str) -> str:
    return VIET_TAT.get(shop, shop)


def cai(S: dict) -> dict:
    """Cài đặt làm tự động (lưu trong settings['tu_dong'])."""
    c = dict(S.get("tu_dong") or {})
    c.setdefault("kenh", (S.get("edit_kenh") or {}).get("reup", ""))
    c.setdefault("sp", {"dam_ca": 10, "tc01": 10, "top_one": 10})  # mục tiêu anh Sơn: 3 sản phẩm x 10 video
    c.setdefault("so_ngay", 30)        # số video đăng mỗi ngày của kênh
    c.setdefault("nhac", "none")       # nhạc nền trong video CapCut: none = không nhạc
    c.setdefault("bat", False)         # bật = mỗi ngày tự dựng + đăng theo cài đặt này (bộ đăng chạy nền lo)
    c.setdefault("gio_dung", "21:00")  # giờ bắt đầu dựng mỗi ngày (dựng tối, đăng từ sáng hôm sau)
    return c


def _ngay_file():
    from .config import DATA_DIR
    return DATA_DIR / "edit" / "tu_dong_ngay.json"


def lan_cuoi() -> dict:
    """{'ngay': 'YYYY-MM-DD', 'luc': 'HH:MM', 'ghi_chu': ...} của lần tự dựng gần nhất."""
    import json
    try:
        return json.loads(_ngay_file().read_text(encoding="utf-8"))
    except Exception:
        return {}


def _ghi_lan(ghi_chu: str):
    import json
    f = _ngay_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"ngay": datetime.now().strftime("%Y-%m-%d"), "luc": datetime.now().strftime("%H:%M"),
                             "ghi_chu": ghi_chu}, ensure_ascii=False), encoding="utf-8")


def con_trong_hang(kenh: str) -> int:
    """Số video tự động đã hẹn từ ngày mai trở đi (chưa đăng) của kênh."""
    mai = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")
    return sum(1 for j in db.list_jobs(["pending", "running", "scheduled", "analyzing", "draft"], "tiktok", kenh)
               if j.get("tu_dong") and (j["status"] in ("analyzing", "draft") or (j.get("scheduled_at") or "") >= mai))


def bat_dau_dung(S: dict, log=print, ly_do="") -> bool:
    """Chạy việc dựng tự động (nền) theo cài đặt đã lưu."""
    import json
    from . import desktop, edit_job
    c = cai(S)
    if edit_job.dang_chay("tu_dong_x"):
        return False
    cfg = edit_job.JOB_DIR / "tu_dong_x.json"
    cfg.parent.mkdir(parents=True, exist_ok=True)
    cfg.write_text(json.dumps({"kenh": c["kenh"], "sp": {k: v for k, v in c["sp"].items() if int(v) > 0},
                               "nhac": c.get("nhac", "none"), "luoi": True}, ensure_ascii=False), encoding="utf-8")
    try:
        env, flags = desktop.env(), desktop.no_window_flags()
    except Exception:
        env, flags = None, 0
    edit_job.chay_ngam("tu_dong_x", "tu_dong", "x", str(cfg), env=env, flags=flags)
    _ghi_lan(ly_do or "bắt đầu dựng")
    log(f"Tự động: bắt đầu dựng {sum(int(v) for v in c['sp'].values())} video cho {c['kenh']} {ly_do}".strip())
    return True


def chu_ky(S: dict, log=print):
    """Bộ đăng (chạy nền) gọi mỗi vòng: tới giờ thì tự dựng video của ngày, có video tự động chờ phân tích thì bật
    luồng phân tích (app không mở cửa sổ vẫn chạy)."""
    c = cai(S)
    if db.list_jobs(["analyzing"], "tiktok"):
        from . import worker
        worker.start()
    if not c.get("bat") or not c.get("kenh") or not any(int(v) > 0 for v in c["sp"].values()):
        return
    now = datetime.now()
    hom_nay = now.strftime("%Y-%m-%d")
    if lan_cuoi().get("ngay") == hom_nay:
        return
    try:
        h, m = map(int, str(c.get("gio_dung") or "21:00").split(":"))
    except ValueError:
        h, m = 21, 0
    if (now.hour, now.minute) < (h, m):
        return
    from . import edit_job
    from .config import edit_co_ai
    if any(edit_job.dang_chay(f.stem) for f in edit_job.JOB_DIR.glob("*.pid")
           if f.stem.startswith(("hang_loat", "lam_video", "xuat", "xoay", "cai_khuon"))):
        return  # đang có việc dùng CapCut khác (bác bấm tay) -> đợi xong
    if not edit_co_ai(S):
        _ghi_lan("bỏ qua: chưa có AI viết lời")
        log("Tự động: bỏ qua hôm nay vì chưa có AI viết lời (Gemini key / Claude)")
        return
    con = con_trong_hang(c["kenh"])
    if con >= int(c.get("so_ngay") or 30):
        _ghi_lan(f"bỏ qua: hàng chờ còn {con} video từ ngày mai")
        log(f"Tự động: hàng chờ {c['kenh']} còn {con} video từ ngày mai, hôm nay không dựng thêm")
        return
    bat_dau_dung(S, log, f"(lịch hằng ngày {c.get('gio_dung')})")


def shops(S: dict, kenh: str) -> list:
    """2 shop để chia giỏ: theo tên shop bác ghi cho kênh (tab Kênh & sản phẩm), thiếu thì NDTC + KTNNTC."""
    ds = [x.strip() for x in (S.get("channel_shops") or {}).get(kenh, []) or [] if x.strip()]
    ds = [x for x in ds if x not in ("Shop 1", "Shop 2")]
    for x in SHOP_MAC_DINH:
        if len(ds) >= 2:
            break
        if x not in ds:
            ds.append(x)
    # thứ tự cố định NDTC trước cho dễ nhìn
    return sorted(ds[:2], key=lambda x: SHOP_MAC_DINH.index(x) if x in SHOP_MAC_DINH else 9)


def item_cua(S: dict, sp_key: str) -> str:
    """Sản phẩm bên Edit (dam_ca, tc01, top_one...) -> sản phẩm gắn giỏ bên Đăng video (dam_ca_5l, tc01...)."""
    keys = [it["key"] for it in S.get("items", [])]
    if sp_key in keys:
        return sp_key
    cung = [k for k in keys if k.startswith(sp_key + "_")]
    if not cung:
        return ""
    try:
        from .san_pham import SAN_PHAM
        qc = (SAN_PHAM.get(sp_key) or {}).get("quy_cach", "")
        so = "".join(ch for ch in qc if ch.isdigit())
        hop = [k for k in cung if so and k.split("_")[-1].startswith(so)]
        if hop:
            return hop[0]
    except Exception:
        pass
    return cung[0]


def dua_vao_hang(S: dict, kenh: str, ds: list, log=print) -> int:
    """ds = [(đường dẫn video, item_key)] -> thêm vào hàng chờ TikTok ở chế độ tự động (phân tích ngầm)."""
    from .worker import default_model
    model = default_model(S)
    n = 0
    da_co = db.active_paths()
    for path, item in ds:
        if str(path) in da_co:
            continue
        db.add_job(platform="tiktok", channel=kenh, video_path=str(path), status="analyzing", ai_model=model,
                   keep_audio=1, music_mode="none", music_ref="", music_by_user=1,  # giữ âm gốc, không gắn nhạc
                   visibility=S.get("default_visibility", "public"),
                   disclosure=S.get("default_disclosure", "own_brand"),
                   tu_dong=1, auto_item=item or "")
        n += 1
    log(f"Đã đưa {n} video vào hàng chờ đăng tự động của {kenh} (phân tích, gắn giỏ, xếp lịch tự làm)")
    return n


def _chon_sp_shop(S, kenh, key, shop):
    """Mã sản phẩm trưng bày của `key` thuộc đúng `shop`. Không có thì lấy mã ghép sẵn."""
    tags, names = prod.shop_tags(kenh), prod.seller_names(kenh)
    for p in prod.candidates(S, kenh, key):
        if prod.shop_of(kenh, p, tags, names) == shop:
            return [{"id": p["id"], "name": p.get("name", "")}], True
    products, _ = prod.resolve(S, kenh, key)
    return products, False


def hoan_tat(S: dict, kenh: str, log=print) -> int:
    """Phân tích xong hết video tự động của kênh -> chia shop, gắn giỏ, xếp lịch, xác nhận đăng. Trả về số video."""
    if any(j.get("tu_dong") for j in db.list_jobs(["analyzing"], "tiktok", kenh)):
        return 0  # còn video đang phân tích -> đợi đủ rồi xếp 1 lần (xen kẽ sản phẩm cho đều)
    jobs = [j for j in db.list_jobs(["draft"], "tiktok", kenh) if j.get("tu_dong")]
    if not jobs:
        return 0
    ok = []
    for j in jobs:
        key = j.get("auto_item") or j.get("item_key") or ""
        if not key or not (j.get("caption") or "").strip():
            db.update_job(j["id"], tu_dong=0, ai_note="Tự động: " + ("không nhận ra sản phẩm" if not key else
                                                                     "AI chưa viết được caption")
                          + ", bác duyệt tay video này. " + (j.get("ai_note") or ""))
            continue
        j["item_key"] = key
        ok.append(j)
    if not ok:
        return 0
    c = cai(S)
    ds_shop = shops(S, kenh)
    ok = sch.order_jobs(ok, "mix")  # xen kẽ sản phẩm: đạm cá, kích rễ, bọ trĩ, đạm cá...
    dem, nhom = {}, {}
    for j in ok:
        k = j["item_key"]
        nhom.setdefault(k, len(nhom))
        i = dem.get(k, 0)
        dem[k] = i + 1
        j["_shop"] = j.get("auto_shop") or ds_shop[(i + nhom[k]) % len(ds_shop)]  # mỗi sản phẩm chia đều 2 shop
    from .config import channel_plan
    p = channel_plan(S, kenh)
    per_day = max(1, int(c.get("so_ngay") or 30))
    h0, m0 = map(int, str(p.get("start", "05:30")).split(":"))
    h1, m1 = map(int, str(p.get("end", "22:30")).split(":"))
    phut = max(60, (h1 * 60 + m1) - (h0 * 60 + m0))
    gap = max(10, (phut // per_day) // 5 * 5)  # 30 video trong 5:30-18:00 -> cách nhau 25 phút
    times = sch.plan(len(ok), datetime.now() + timedelta(minutes=30), S.get("golden_hours", []), per_day, gap,
                     p.get("start", "05:30"), p.get("end", "22:30"), False, 1, taken=db.taken_times(kenh))
    xong, thieu_shop = 0, 0
    for j, t in zip(ok, times):
        products, dung_shop = _chon_sp_shop(S, kenh, j["item_key"], j["_shop"])
        thieu_shop += not dung_shop
        _, cart = prod.resolve(S, kenh, j["item_key"])
        db.update_job(j["id"], item_key=j["item_key"], products=products, cart_name=cart, reviewed=1,
                      auto_shop=j["_shop"], scheduled_at=t.strftime(sch.FMT), status="pending",
                      music_mode="none", music_ref="", keep_audio=1)
        xong += 1
    if xong:
        log(f"Tự động {kenh}: đã gắn giỏ, xếp lịch {xong} video ({per_day} video/ngày, cách {gap} phút), chờ đăng"
            + (f" · {thieu_shop} video chưa tìm thấy sản phẩm đúng shop, đã gắn mã ghép sẵn" if thieu_shop else ""))
    return xong


def thong_ke(kenh: str) -> dict:
    """Số video tự động của kênh theo trạng thái và theo shop (để hiện trên app)."""
    out = {"dang_phan_tich": 0, "cho_dang": 0, "da_hen": 0, "shop": {}}
    for j in db.list_jobs(None, "tiktok", kenh):
        if not j.get("tu_dong"):
            continue
        st_ = j["status"]
        if st_ == "analyzing":
            out["dang_phan_tich"] += 1
        elif st_ in ("pending", "running"):
            out["cho_dang"] += 1
        elif st_ in ("scheduled", "done"):
            out["da_hen"] += 1
        if st_ in ("pending", "running", "scheduled", "done") and j.get("auto_shop"):
            out["shop"][j["auto_shop"]] = out["shop"].get(j["auto_shop"], 0) + 1
    return out
