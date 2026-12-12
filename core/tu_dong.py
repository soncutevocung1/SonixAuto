"""Làm tự động mỗi ngày: DỰNG (tab Edit Video > Tự động, cài riêng từng phong cách) -> ĐĂNG (tab TikTok > Tự động).

Dựng: mỗi phong cách có lịch riêng (bật/tắt, giờ bắt đầu, số video mỗi sản phẩm, kênh nhận, nhạc trong video, tự tắt
máy khi xong). Tới giờ, bộ đăng (chạy nền) chạy quy trình dựng của phong cách đó, xuất video vào CHƯA UP của kênh rồi đưa
vào hàng chờ TikTok ở chế độ tự động.

Đăng: AI viết caption -> app chia giỏ theo số video bác đặt cho từng sản phẩm ở từng shop (vd Đạm cá: 5 NDTC + 5
KTNNTC), gắn đúng sản phẩm trưng bày bác chọn, nhạc / âm gốc theo cài đặt, xếp lịch tối đa 100 video/ngày, xác nhận đăng.
Bộ đăng tải lên + hẹn giờ trên TikTok; tất cả đã lên TikTok thì (nếu bật) tự tắt máy.

Video tự động có cột tu_dong = 1 trong hàng chờ. Luồng phân tích ngầm phân tích xong TẤT CẢ video tự động của 1 kênh
thì gọi hoan_tat().
"""
import copy
import json
import re
from datetime import datetime, timedelta

from . import db
from . import products as prod
from . import schedule as sch

SHOP_MAC_DINH = ["Nông Dược Toàn Cầu", "Kỹ Thuật Nông Nghiệp Toàn Cầu"]
VIET_TAT = {"Nông Dược Toàn Cầu": "NDTC", "Kỹ Thuật Nông Nghiệp Toàn Cầu": "KTNNTC"}
GIOI_HAN_NGAY = 100          # tối đa video / ngày
CHO_TOI_DA_GIO = 4           # dựng xong quá 4 tiếng mà video vẫn chưa lên TikTok hết thì coi như xong (để còn tắt máy)
FMT = "%Y-%m-%d %H:%M"


THU_TU = {"mix": "Xen kẽ sản phẩm (đạm cá, kích rễ, bọ trĩ, đạm cá...)",
          "random": "Ngẫu nhiên (không 2 video cùng sản phẩm liền nhau)",
          "folder": "Theo thứ tự file trong thư mục"}


def thu_tu(c: dict) -> str:
    return c.get("thu_tu") if c.get("thu_tu") in THU_TU else "mix"


def dang_dung_kenh(kenh: str) -> bool:
    """Bộ dựng đang làm lô video cho kênh này -> bộ đăng CHỜ dựng xong cả lô rồi mới xếp lịch (xen kẽ đều)."""
    if not dang_dung():
        return False
    from . import edit_job
    try:
        return json.loads((edit_job.JOB_DIR / "tu_dong_x.json").read_text(encoding="utf-8")).get("kenh") == kenh
    except Exception:
        return False


def ten_ngan(shop: str) -> str:
    return VIET_TAT.get(shop, shop)


# ------------------------------- cài đặt -------------------------------
def cai(S: dict, kenh: str = "") -> dict:
    """Luật ĐĂNG tự động của 1 kênh (tab TikTok > Tự động), lưu ở settings['tu_dong_kenh'][kênh].
    Kênh chưa có luật riêng -> lấy luật chung cũ (settings['tu_dong']) làm mẫu. kenh='' -> kênh đang chọn trên tab."""
    goc = S.get("tu_dong") or {}
    kenh = kenh or goc.get("kenh") or (S.get("edit_kenh") or {}).get("reup", "")
    rieng = (S.get("tu_dong_kenh") or {}).get(kenh)
    c = copy.deepcopy(rieng if rieng is not None else {k: v for k, v in goc.items() if k != "xac_nhan"})
    c["kenh"] = kenh
    c.setdefault("xac_nhan", "")       # "YYYY-MM-DD HH:MM" lúc bác bấm Xác nhận lệnh đăng cho kênh này
    c.setdefault("so_ngay", 30)
    c["so_ngay"] = max(1, min(GIOI_HAN_NGAY, int(c["so_ngay"] or 30)))
    if c.get("nhac") in (None, "") or not (c["nhac"] == "none" or str(c["nhac"]).startswith("auto::")):    # bản trước: "nhac" là nhạc trong video CapCut ("" = ngẫu nhiên)
        c["nhac"] = "none"
    c.setdefault("giu_am", True)
    c.setdefault("nguoi_xem", S.get("default_visibility", "public"))
    c.setdefault("khai_bao", S.get("default_disclosure", "own_brand"))
    c.setdefault("chia", {})           # {item_key: {tên shop: số video}}
    c.setdefault("ma_sp", {})          # {item_key: {tên shop: mã sản phẩm trưng bày}}
    c.setdefault("ten_gio", {})        # {item_key: tên giỏ hiện trên video}
    return c


def da_xac_nhan(S: dict, kenh: str) -> bool:
    """Kênh đã có luật đăng riêng và bác đã bấm Xác nhận lệnh đăng -> video tự động của kênh được tự đăng."""
    return bool(((S.get("tu_dong_kenh") or {}).get(kenh) or {}).get("xac_nhan"))


def luu_cai(S: dict, kenh: str, c: dict):
    """Lưu luật đăng riêng của kênh (không đụng kênh khác) + nhớ kênh đang chọn trên tab."""
    from .config import save_settings
    S.setdefault("tu_dong_kenh", {})[kenh] = {k: v for k, v in c.items() if k != "kenh"}
    S.setdefault("tu_dong", {})["kenh"] = kenh
    save_settings(S)


def cai_dung(S: dict, pc: str) -> dict:
    """Cài đặt DỰNG tự động của 1 phong cách (tab Edit Video > Tự động), lưu ở settings['edit_tu_dong'][pc]."""
    tat_ca = S.get("edit_tu_dong") or {}
    c = dict(tat_ca.get(pc) or {})
    cu = S.get("tu_dong") or {}
    if not tat_ca and pc == "Reup Aff" and "sp" in cu:  # chuyển từ bản trước (lịch dựng nằm chung với đăng)
        c = {"bat": cu.get("bat", False), "gio_dung": cu.get("gio_dung", "21:00"), "sp": cu.get("sp", {}),
             "nhac": cu.get("nhac") if cu.get("nhac") in ("none", "") else "none"}
    c.setdefault("bat", False)
    c.setdefault("gio_dung", "21:00")
    c.setdefault("sp", {"dam_ca": 10, "tc01": 10, "top_one": 10})
    c.setdefault("nhac", "none")       # nhạc nền trong video CapCut: none = không nhạc, "" = ngẫu nhiên, hoặc đường dẫn
    c.setdefault("kenh", cai(S)["kenh"])
    c.setdefault("tat_may", False)
    c.setdefault("mot_lan", "")        # hẹn dựng 1 lần "YYYY-MM-DD HH:MM" (chạy xong tự xoá)     # xong hết (video đã lên TikTok hẹn giờ) thì tắt máy
    return c


def luu_cai_dung(S: dict, pc: str, c: dict):
    from .config import save_settings
    S.setdefault("edit_tu_dong", {})[pc] = c
    save_settings(S)


TOI_DA_KENH = 5              # tối đa 5 kênh có lệnh dựng (5 lần dựng / ngày)
PHUT_MOI_VIDEO = {"reup_aff": 4.0, "xoay_minh_hoa": 1.5}   # ước lượng khi chưa có video nào xong


def _lenh_tho(S: dict) -> dict:
    """{kênh: lệnh}. Lần đầu: chuyển từ bản trước (mỗi phong cách 1 lịch, có ô kênh) sang mỗi kênh 1 lệnh."""
    if "edit_lenh" not in S:
        d = {}
        for pc in list(S.get("edit_tu_dong") or {}):
            c = cai_dung(S, pc)
            if c.get("kenh") and (c["kenh"] not in d or c.get("bat") or c.get("mot_lan")):
                d[c["kenh"]] = {**{k: v for k, v in c.items() if k != "kenh"}, "pc": pc}
        S["edit_lenh"] = d
    return S["edit_lenh"]


def cai_lenh(S: dict, kenh: str) -> dict:
    """Lệnh dựng tự động của 1 kênh: phong cách, giờ, số video mỗi sản phẩm, nhạc, tắt máy, lặp mỗi ngày / hẹn 1 lần."""
    c = dict(_lenh_tho(S).get(kenh) or {})
    c.setdefault("pc", S.get("edit_phong_cach") or "Reup Aff")
    c.setdefault("bat", False)
    c.setdefault("gio_dung", "21:00")
    c.setdefault("sp", {"dam_ca": 10, "tc01": 10, "top_one": 10})
    c.setdefault("nhac", "none")
    c.setdefault("tat_may", False)
    c.setdefault("mot_lan", "")
    return c


def luu_lenh(S: dict, kenh: str, c: dict):
    from .config import save_settings
    _lenh_tho(S)[kenh] = {k: v for k, v in c.items() if k != "kenh"}
    save_settings(S)


def xoa_lenh(S: dict, kenh: str):
    from .config import save_settings
    _lenh_tho(S).pop(kenh, None)
    save_settings(S)


def ds_lenh(S: dict) -> dict:
    """{kênh: lệnh} của các kênh đã cài (tối đa TOI_DA_KENH)."""
    return {k: cai_lenh(S, k) for k in list(_lenh_tho(S))[:TOI_DA_KENH]}


def lich_dung(S: dict) -> list:
    """[(kênh, lệnh)] các kênh đang có lịch (mỗi ngày hoặc hẹn 1 lần)."""
    return [(k, c) for k, c in ds_lenh(S).items() if c.get("bat") or c.get("mot_lan")]


def _gio_hom_nay(c: dict, now=None):
    now = now or datetime.now()
    try:
        h, m = map(int, str(c.get("gio_dung") or "21:00").split(":"))
    except ValueError:
        h, m = 21, 0
    return now.replace(hour=h, minute=m, second=0, microsecond=0)


def lenh_toi_han(S: dict, now=None) -> list:
    """Các lệnh đã tới giờ (hoặc giờ hẹn đã qua) mà hôm nay chưa chạy, xếp theo giờ hẹn: [(giờ hẹn, kênh, lệnh, kiểu)].
    Giờ hẹn đã qua -> coi như tới giờ ngay bây giờ (chạy liền, hoặc chờ kênh đang dựng xong)."""
    now = now or datetime.now()
    ra = []
    for kenh, c in ds_lenh(S).items():
        hen = c.get("mot_lan") or ""
        if hen and hen <= now.strftime(FMT):
            ra.append((datetime.strptime(hen, FMT), kenh, c, "1lan"))
        elif c.get("bat") and _gio_hom_nay(c, now) <= now and not lan_hom_nay(kenh):
            ra.append((_gio_hom_nay(c, now), kenh, c, "ngay"))
    return sorted(ra, key=lambda x: x[0])


def lenh_sap_toi(S: dict, now=None) -> list:
    """Lệnh còn hẹn trong hôm nay (chưa tới giờ): [(giờ hẹn, kênh, lệnh, kiểu)]."""
    now = now or datetime.now()
    ra = []
    for kenh, c in ds_lenh(S).items():
        hen = c.get("mot_lan") or ""
        if hen and hen > now.strftime(FMT) and hen[:10] == now.strftime("%Y-%m-%d"):
            ra.append((datetime.strptime(hen, FMT), kenh, c, "1lan"))
        elif c.get("bat") and _gio_hom_nay(c, now) > now and not lan_hom_nay(kenh):
            ra.append((_gio_hom_nay(c, now), kenh, c, "ngay"))
    return sorted(ra, key=lambda x: x[0])


def phut_moi_video(pc: str) -> float:
    """Ước lượng phút / video: theo các lần dựng trước của phong cách này, chưa có thì theo mặc định."""
    from . import phong_cach
    mau = []
    for r in lich_su()[-10:]:
        if r.get("pc") == pc and r.get("bat_dau") and r.get("dung_xong") and int(r.get("so_dung") or 0) > 0:
            try:
                p = (datetime.strptime(r["dung_xong"], FMT) - datetime.strptime(r["bat_dau"], FMT)).total_seconds() / 60
                mau.append(p / int(r["so_dung"]))
            except ValueError:
                pass
    if mau:
        return max(0.5, sum(mau) / len(mau))
    try:
        return PHUT_MOI_VIDEO.get(phong_cach.bo(pc)["quy_trinh"], 4.0)
    except Exception:
        return 4.0


def tien_do() -> dict:
    """Việc dựng đang chạy: {kenh, pc, tong, xong, bat_dau, dang_sp} (rỗng nếu đang trống)."""
    from . import edit_job
    if not dang_dung():
        return {}
    try:
        return json.loads((edit_job.JOB_DIR / "tu_dong_x_tien.json").read_text(encoding="utf-8"))
    except Exception:
        return {"kenh": "", "pc": "", "tong": 0, "xong": 0, "bat_dau": ""}


def du_kien_xong(td: dict, now=None) -> datetime:
    now = now or datetime.now()
    con = max(0, int(td.get("tong") or 0) - int(td.get("xong") or 0))
    phut = phut_moi_video(td.get("pc", ""))
    try:
        bd = datetime.strptime(td.get("bat_dau", ""), FMT)
        if int(td.get("xong") or 0) > 0:
            phut = max(0.5, (now - bd).total_seconds() / 60 / int(td["xong"]))
    except ValueError:
        pass
    return now + timedelta(minutes=con * phut)


# ------------------------------- nhật ký các lần chạy -------------------------------
def _file():
    from .config import DATA_DIR
    return DATA_DIR / "edit" / "tu_dong_ngay.json"


def lich_su() -> list:
    """Các lần chạy, mới nhất cuối: {pc, kenh, ngay, bat_dau, dung_xong, so_dung, so_muon, dang_xong, tat_may, ghi_chu}."""
    try:
        d = json.loads(_file().read_text(encoding="utf-8"))
    except Exception:
        return []
    if isinstance(d, dict) and "lan" in d:
        return d["lan"]
    if isinstance(d, dict) and d.get("ngay"):  # bản trước chỉ lưu 1 lần
        return [{"pc": "Reup Aff", "ngay": d["ngay"], "bat_dau": "", "ghi_chu": d.get("ghi_chu", ""),
                 "bo_qua": "bỏ qua" in d.get("ghi_chu", "") or "bật sau" in d.get("ghi_chu", "")}]
    return []


def _luu_ls(ds: list):
    f = _file()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"lan": ds[-30:]}, ensure_ascii=False, indent=1), encoding="utf-8")


def them_lan(pc: str, **f) -> dict:
    ds = lich_su()
    r = {"pc": pc, "ngay": datetime.now().strftime("%Y-%m-%d"), **f}
    ds.append(r)
    _luu_ls(ds)
    return r


def ghi_moc(kenh: str, **f):
    """Cập nhật lần chạy mới nhất của kênh."""
    ds = lich_su()
    for r in reversed(ds):
        if r.get("kenh") == kenh and not r.get("bo_qua"):
            r.update(f)
            break
    else:
        ds.append({"pc": "", "kenh": kenh, "ngay": datetime.now().strftime("%Y-%m-%d"), **f})
    _luu_ls(ds)


def lan_hom_nay(kenh: str) -> dict:
    hom_nay = datetime.now().strftime("%Y-%m-%d")
    for r in reversed(lich_su()):
        if r.get("kenh") == kenh and r.get("ngay") == hom_nay:
            return r
    return {}


def bo_qua_hom_nay(kenh: str, pc: str, ly_do: str):
    them_lan(pc, kenh=kenh, bo_qua=True, ghi_chu=ly_do, bat_dau=datetime.now().strftime(FMT))


# ------------------------------- dựng -------------------------------
def dang_dung() -> bool:
    from . import edit_job
    return edit_job.dang_chay("tu_dong_x")


def bat_dau_dung(S: dict, kenh: str, log=print, ly_do="") -> bool:
    """Chạy việc dựng tự động (nền) theo lệnh của kênh."""
    from . import desktop, edit_job
    c = cai_lenh(S, kenh)
    pc = c["pc"]
    if dang_dung():
        return False
    sp = {k: int(v) for k, v in c["sp"].items() if int(v) > 0}
    cfg = edit_job.JOB_DIR / "tu_dong_x.json"
    cfg.parent.mkdir(parents=True, exist_ok=True)
    cfg.write_text(json.dumps({"phong_cach": pc, "kenh": kenh, "sp": sp, "nhac": c.get("nhac", "none"),
                               "luoi": True}, ensure_ascii=False), encoding="utf-8")
    (edit_job.JOB_DIR / "tu_dong_x_tien.json").write_text(json.dumps(
        {"kenh": kenh, "pc": pc, "tong": sum(sp.values()), "xong": 0, "bat_dau": datetime.now().strftime(FMT),
         "dang_sp": ""}, ensure_ascii=False), encoding="utf-8")
    try:
        env, flags = desktop.env(), desktop.no_window_flags()
    except Exception:
        env, flags = None, 0
    edit_job.chay_ngam("tu_dong_x", "tu_dong", "x", str(cfg), env=env, flags=flags)
    them_lan(pc, kenh=kenh, bat_dau=datetime.now().strftime(FMT), so_muon=sum(sp.values()),
             tat_may_bat=bool(c.get("tat_may")), ghi_chu=ly_do)
    log(f"Tự động: bắt đầu dựng {sum(sp.values())} video ({pc}) cho {kenh} {ly_do}".strip())
    return True


def con_trong_hang(kenh: str) -> int:
    """Số video tự động đã hẹn từ ngày mai trở đi (chưa đăng) của kênh."""
    mai = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")
    return sum(1 for j in db.list_jobs(["pending", "running", "scheduled", "analyzing", "draft"], "tiktok", kenh)
               if j.get("tu_dong") and (j["status"] in ("analyzing", "draft") or (j.get("scheduled_at") or "") >= mai))


def con_chua_len(kenh: str) -> int:
    """Video tự động của kênh chưa lên TikTok (đang phân tích / chờ xếp / chờ đăng / đang tải lên)."""
    mai = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")
    return sum(1 for j in db.list_jobs(["analyzing", "draft", "pending", "running"], "tiktok", kenh) if j.get("tu_dong")
               and (j["status"] != "pending" or not j.get("scheduled_at") or j["scheduled_at"][:10] <= mai))


def tat_may(log=print):
    """Tắt Windows sau 2 phút (Start > Power > Shut down). Muốn hủy: Win+R gõ  shutdown /a"""
    import subprocess
    import sys
    if sys.platform != "win32":
        return
    log("Tự động: xong hết, TẮT MÁY sau 2 phút (hủy: Win+R gõ shutdown /a)")
    subprocess.run(["shutdown", "/s", "/t", "120", "/c", "Sonix Auto: làm tự động xong, máy tắt sau 2 phút. "
                    "Muốn hủy: Win+R gõ shutdown /a"], creationflags=0x08000000)


def can_ai(pc: str) -> bool:
    """Phong cách cần AI viết lời (Reup Aff) hay không (Xoay + minh hoạ giữ tiếng gốc)."""
    from . import phong_cach
    return phong_cach.bo(pc)["quy_trinh"] != "xoay_minh_hoa"


def can_ai_ok(S: dict, pc: str) -> bool:
    from .config import edit_co_ai
    return not can_ai(pc) or edit_co_ai(S)


def chu_ky(S: dict, log=print):
    """Bộ đăng (chạy nền) gọi mỗi vòng: tới giờ thì dựng video của ngày; có video tự động chờ phân tích thì bật luồng
    phân tích (không cần mở cửa sổ app); dựng xong + video đã lên TikTok hết thì ghi giờ xong, (nếu bật) tắt máy."""
    if db.list_jobs(["analyzing"], "tiktok"):
        from . import worker
        worker.start()
    _theo_doi(S, log)
    # video đã phân tích xong đang chờ (kênh vừa được xác nhận lệnh đăng) -> chia giỏ, xếp lịch, đăng
    for kenh in {j["channel"] for j in db.list_jobs(["draft"], "tiktok") if j.get("tu_dong")}:
        if da_xac_nhan(S, kenh):
            try:
                hoan_tat(S, kenh, log)
            except Exception as e:
                log(f"Tự động {kenh}: xếp lịch lỗi {str(e)[:150]}")
    kiem_lenh_dung(S, log)


_KHOA_LENH = __import__("threading").Lock()


def kiem_lenh_dung(S: dict, log=print):
    """Lệnh dựng tới giờ thì bắt đầu dựng. Bộ đăng gọi từ 1 luồng riêng 30 giây/lần, để lúc đang tải 1 loạt video
    lên TikTok (có khi cả tiếng) lệnh dựng của kênh khác vẫn chạy đúng giờ."""
    if not _KHOA_LENH.acquire(blocking=False):
        return
    try:
        _kiem_lenh_dung(S, log)
    finally:
        _KHOA_LENH.release()


def _kiem_lenh_dung(S: dict, log=print):
    now = datetime.now()
    from . import edit_job
    ban = lambda: dang_dung() or any(edit_job.dang_chay(f.stem) for f in edit_job.JOB_DIR.glob("*.pid")  # noqa: E731
                                     if f.stem.startswith(("hang_loat", "lam_video", "xuat", "xoay", "cai_khuon")))
    # Lệnh tới giờ (giờ hẹn đã qua thì làm ngay), xếp theo giờ hẹn; đang có kênh khác dựng thì đợi xong mới làm
    for hen, kenh, c, kieu in lenh_toi_han(S, now):
        pc = c["pc"]
        ten_hen = f"hẹn 1 lần {hen.strftime('%H:%M %d/%m')}" if kieu == "1lan" else f"lịch hằng ngày {c.get('gio_dung')}"
        if ban():
            return  # đang có việc dùng CapCut khác -> đợi xong rồi làm (lệnh vẫn nằm trong hàng đợi)
        if kieu == "1lan":
            luu_lenh(S, kenh, {**c, "mot_lan": ""})
        if not any(int(v) > 0 for v in c["sp"].values()) or not can_ai_ok(S, pc):
            ly = "thiếu số video" if not any(int(v) > 0 for v in c["sp"].values()) else "chưa có AI viết lời"
            bo_qua_hom_nay(kenh, pc, f"bỏ {ten_hen}: {ly}")
            log(f"Tự động ({kenh}): bỏ {ten_hen} vì {ly}")
            continue
        hom_nay = now.strftime("%Y-%m-%d")
        da_chay = {r.get("kenh") for r in lich_su() if r.get("ngay") == hom_nay and not r.get("bo_qua")}
        if kenh not in da_chay and len(da_chay) >= TOI_DA_KENH:
            bo_qua_hom_nay(kenh, pc, f"bỏ {ten_hen}: hôm nay đã dựng đủ {TOI_DA_KENH} kênh")
            log(f"Tự động ({kenh}): hôm nay đã dựng đủ {TOI_DA_KENH} kênh, không dựng thêm")
            continue
        con = con_trong_hang(kenh)
        if kieu == "ngay" and con >= cai(S, kenh)["so_ngay"]:
            bo_qua_hom_nay(kenh, pc, f"bỏ qua: hàng chờ còn {con} video từ ngày mai")
            log(f"Tự động ({kenh}): hàng chờ còn {con} video từ ngày mai, hôm nay không dựng thêm")
            continue
        bat_dau_dung(S, kenh, log, ten_hen + (" (giờ hẹn đã qua → làm ngay)" if (now - hen).total_seconds() > 300
                                              else ""))
        return


def _theo_doi(S: dict, log=print):
    """Các lần dựng: dựng xong thì chờ video lên TikTok hết -> ghi 'đăng xong'. Tắt máy (nếu có lệnh bật) khi hôm nay
    không còn lệnh nào đang dựng / đang chờ / còn hẹn, và video các lần dựng hôm nay đã lên TikTok hết."""
    now = datetime.now()
    ds = [r for r in lich_su() if not r.get("bo_qua")]
    if not ds:
        return
    for r in ds[-TOI_DA_KENH * 2:]:
        if r.get("dung_xong") and not r.get("dang_xong"):
            con = con_chua_len(r.get("kenh", ""))
            qua_lau = now - datetime.strptime(r["dung_xong"], FMT) > timedelta(hours=CHO_TOI_DA_GIO)
            if con == 0 or qua_lau:
                _ghi_lan(r, dang_xong=now.strftime(FMT),
                         **({"ghi_chu": (r.get("ghi_chu", "") + f" · quá {CHO_TOI_DA_GIO} tiếng còn {con} video chưa "
                                         "lên TikTok (lần mở máy sau đăng tiếp)").strip(" ·")} if con else {}))
                log(f"Tự động ({r.get('kenh')}): video đã lên TikTok hẹn giờ hết" if not con else
                    f"Tự động ({r.get('kenh')}): quá {CHO_TOI_DA_GIO} tiếng, còn {con} video chưa lên TikTok")
    hom_nay = now.strftime("%Y-%m-%d")
    nay = [r for r in lich_su() if not r.get("bo_qua") and r.get("ngay") == hom_nay]
    if not nay or not any(r.get("tat_may_bat") for r in nay) or any(r.get("tat_may") for r in nay):
        return
    if dang_dung() or lenh_toi_han(S, now) or lenh_sap_toi(S, now) or not all(r.get("dang_xong") for r in nay):
        return
    cuoi = max(r["dang_xong"] for r in nay)
    if now - datetime.strptime(cuoi, FMT) <= timedelta(minutes=30):  # mở máy lại sau đó thì không tắt nữa
        _ghi_lan(nay[-1], tat_may=now.strftime(FMT))
        tat_may(log)
    else:
        _ghi_lan(nay[-1], tat_may="bỏ (đã quá 30 phút)")


def _ghi_lan(r: dict, **f):
    """Cập nhật đúng 1 lần chạy (theo kênh + giờ bắt đầu)."""
    ds = lich_su()
    for x in reversed(ds):
        if x.get("kenh") == r.get("kenh") and x.get("bat_dau") == r.get("bat_dau") and not x.get("bo_qua"):
            x.update(f)
            break
    _luu_ls(ds)


# ------------------------------- đăng -------------------------------
def shops(S: dict, kenh: str) -> list:
    """2 shop để chia giỏ: theo tên shop bác ghi cho kênh (tab Kênh & sản phẩm), thiếu thì NDTC + KTNNTC."""
    ds = [x.strip() for x in (S.get("channel_shops") or {}).get(kenh, []) or [] if x.strip()]
    ds = [x for x in ds if x not in ("Shop 1", "Shop 2")]
    for x in SHOP_MAC_DINH:
        if len(ds) >= 2:
            break
        if x not in ds:
            ds.append(x)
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


KHOA_SP = {"dam_ca": ["đạm cá", "cá tươi", "amino", "dịch cá", "cá biển"],
           "tc01": ["tc01", "tc 01", "kích rễ"],
           "top_one": ["top one", "topone", "bọ trĩ"]}


def sai_san_pham(key: str, caption: str) -> str:
    """Caption nhắc sản phẩm KHÁC mà không nhắc sản phẩm của video -> trả về tên nhóm kia (nghi nhận sai)."""
    cap, h = (caption or "").lower(), ho(key)
    if h not in KHOA_SP or any(w in cap for w in KHOA_SP[h]):
        return ""
    return next((k for k, ws in KHOA_SP.items() if k != h and any(w in cap for w in ws)), "")


def ho(key: str) -> str:
    """Nhóm dùng chung 1 dạng video: dam_ca_1l, dam_ca_5l -> dam_ca (chỉ khác dung tích)."""
    return re.sub(r"_\d+(ml|l|kg|g|lit)$", "", key or "", flags=re.I)


def san_pham_shop(S: dict, kenh: str, key: str, shop: str) -> list:
    """Sản phẩm trưng bày của `key` thuộc `shop` (để bác chọn)."""
    tags, names = prod.shop_tags(kenh), prod.seller_names(kenh)
    return [p for p in prod.candidates(S, kenh, key) if prod.shop_of(kenh, p, tags, names) == shop]


def dua_vao_hang(S: dict, kenh: str, ds: list, log=print) -> int:
    """ds = [(đường dẫn video, item_key)] -> thêm vào hàng chờ TikTok ở chế độ tự động (phân tích ngầm)."""
    from .worker import default_model
    c = cai(S, kenh)
    model = c.get("ai") or default_model(S)
    mus = c.get("nhac") or "none"
    n = 0
    da_co = db.active_paths()
    for path, item in ds:
        if str(path) in da_co:
            continue
        db.add_job(platform="tiktok", channel=kenh, video_path=str(path), status="analyzing", ai_model=model,
                   keep_audio=1 if (c.get("giu_am", True) or mus == "none") else 0,
                   music_mode=mus.partition("::")[0] if mus != "none" else "none", music_ref=mus.partition("::")[2],
                   music_by_user=int(mus == "none"),
                   visibility=c.get("nguoi_xem", "public"), disclosure=c.get("khai_bao", "own_brand"),
                   tu_dong=1, auto_item=item or "")
        n += 1
    log(f"Đã đưa {n} video vào hàng chờ đăng tự động của {kenh} (phân tích, gắn giỏ, xếp lịch tự làm)")
    return n


def phan_shop(n: int, quota: dict, ds_shop: list) -> list:
    """Chia n video cho các shop theo tỉ lệ số video bác đặt (5/5 -> xen kẽ A, B, A, B...)."""
    q = {s: max(0, int(quota.get(s, 0) or 0)) for s in ds_shop}
    if not sum(q.values()):
        q = {s: 1 for s in ds_shop}
    da = {s: 0 for s in ds_shop}
    out = []
    for _ in range(n):
        s = min(ds_shop, key=lambda x: (da[x] / q[x] if q[x] else float("inf"), ds_shop.index(x)))
        da[s] += 1
        out.append(s)
    return out


def _sp_cho(S, kenh, key, shop, c):
    """Sản phẩm gắn cho video: mã bác chọn cho (sản phẩm, shop) > sản phẩm đầu tiên của shop > mã ghép sẵn."""
    pid = (c.get("ma_sp", {}).get(key) or {}).get(shop)
    ds = san_pham_shop(S, kenh, key, shop)
    if pid:
        p = next((x for x in ds if str(x["id"]) == str(pid)), None) or \
            next((x for x in prod.candidates(S, kenh, key) if str(x["id"]) == str(pid)), None)
        if p:
            return [{"id": p["id"], "name": p.get("name", "")}], True
    if ds:
        return [{"id": ds[0]["id"], "name": ds[0].get("name", "")}], True
    products, _ = prod.resolve(S, kenh, key)
    return products, False


def ten_gio(S, kenh, key, c=None) -> str:
    c = c or cai(S, kenh)
    t = (c.get("ten_gio") or {}).get(key, "").strip()
    return (t or prod.resolve(S, kenh, key)[1] or "")[:30]


def hoan_tat(S: dict, kenh: str, log=print) -> int:
    """Phân tích xong hết video tự động của kênh -> chia shop, gắn giỏ, xếp lịch, xác nhận đăng. Trả về số video."""
    if any(j.get("tu_dong") for j in db.list_jobs(["analyzing"], "tiktok", kenh)):
        return 0  # còn video đang phân tích -> đợi đủ rồi xếp 1 lần (xen kẽ sản phẩm cho đều)
    jobs = [j for j in db.list_jobs(["draft"], "tiktok", kenh) if j.get("tu_dong")]
    if not jobs:
        return 0
    if dang_dung_kenh(kenh):
        return 0  # đang dựng lô của kênh này: chờ xong cả lô rồi xếp 1 lần cho xen kẽ đều
    if not da_xac_nhan(S, kenh):
        log(f"Tự động {kenh}: {len(jobs)} video đã phân tích xong, CHỜ bác xác nhận lệnh đăng (TikTok → Tự động)")
        return 0
    ok = []
    for j in jobs:
        key = j.get("auto_item") or j.get("item_key") or ""
        if not key or not (j.get("caption") or "").strip():
            db.update_job(j["id"], tu_dong=0, ai_note="Tự động: " + ("không nhận ra sản phẩm" if not key else
                                                                     "AI chưa viết được caption")
                          + ", bác duyệt tay video này. " + (j.get("ai_note") or ""))
            continue
        lech = sai_san_pham(key, j.get("caption") or "")
        if lech:
            db.update_job(j["id"], tu_dong=0, ai_note=f"Tự động: video nhận là {key} nhưng caption nói về {lech} "
                          "→ có thể nhận sai sản phẩm, bác xem lại rồi duyệt tay. " + (j.get("ai_note") or ""))
            log(f"Tự động {kenh}: #{j['id']} nghi nhận sai sản phẩm ({key} / caption nói {lech}) → để duyệt tay")
            continue
        j["item_key"] = key
        ok.append(j)
    if not ok:
        return 0
    c = cai(S, kenh)
    ds_shop = shops(S, kenh)
    ok = sch.order_jobs(ok, thu_tu(c))  # mặc định xen kẽ sản phẩm: đạm cá, kích rễ, bọ trĩ, đạm cá...
    nhom = {}
    for j in ok:
        nhom.setdefault(ho(j["item_key"]), []).append(j)
    chia = c.get("chia") or {}
    for h, js in nhom.items():
        # cùng nhóm (đạm cá 1L + 5L dùng chung video): chia theo số video bác đặt cho từng (sản phẩm, shop)
        cap = [(k, sh) for k in chia if ho(k) == h for sh in ds_shop]
        quota = {(k, sh): int((chia.get(k) or {}).get(sh, 0) or 0) for k, sh in cap}
        if not sum(quota.values()):
            k0 = js[0]["item_key"]
            cap, quota = [(k0, sh) for sh in ds_shop], {}
        for j, (k, sh) in zip(js, phan_shop(len(js), quota, cap)):
            if j.get("auto_shop"):
                continue
            j["item_key"], j["_shop"] = k, sh
        for j in js:
            j["_shop"] = j.get("auto_shop") or j.get("_shop") or ds_shop[0]
    from .config import channel_plan
    p = channel_plan(S, kenh)
    per_day = c["so_ngay"]
    h0, m0 = map(int, str(p.get("start", "05:30")).split(":"))
    h1, m1 = map(int, str(p.get("end", "22:30")).split(":"))
    phut = max(60, (h1 * 60 + m1) - (h0 * 60 + m0))
    gap = max(5, (phut // per_day) // 5 * 5)  # 30 video trong 5:30-18:00 -> cách nhau 25 phút
    bd = datetime.now() + timedelta(minutes=30)
    try:
        tu = datetime.strptime(c.get("tu_ngay") or "", "%Y-%m-%d")
        bd = max(bd, tu)
    except ValueError:
        pass
    times = sch.plan(len(ok), bd, S.get("golden_hours", []), per_day, gap,
                     p.get("start", "05:30"), p.get("end", "22:30"), False, 1, taken=db.taken_times(kenh))
    xong, thieu_shop = 0, 0
    for j, t in zip(ok, times):
        products, dung_shop = _sp_cho(S, kenh, j["item_key"], j["_shop"], c)
        if not products:  # không tìm được mã sản phẩm -> KHÔNG đăng video không giỏ, để bác duyệt tay
            db.update_job(j["id"], tu_dong=0, ai_note=f"Tự động: không tìm thấy sản phẩm trưng bày cho "
                          f"{j['item_key']} ({ten_ngan(j['_shop'])}), bác gắn giỏ tay. " + (j.get("ai_note") or ""))
            log(f"Tự động {kenh}: video #{j['id']} không có mã sản phẩm {j['item_key']} → để duyệt tay, không đăng")
            continue
        thieu_shop += not dung_shop
        db.update_job(j["id"], item_key=j["item_key"], products=products, cart_name=ten_gio(S, kenh, j["item_key"], c),
                      reviewed=1, auto_shop=j["_shop"], scheduled_at=t.strftime(sch.FMT), status="pending")
        xong += 1
    if xong:
        try:
            xep_lai(S, kenh, log, bu_hom_nay=True)  # chia lại từng ngày cho đúng phần chia từng (sản phẩm, shop)
        except Exception as e:
            log(f"Tự động {kenh}: xếp lại theo phần chia lỗi: {str(e)[:150]}")
        log(f"Tự động {kenh}: đã gắn giỏ, xếp lịch {xong} video ({per_day} video/ngày, cách {gap} phút), chờ đăng"
            + (f" · {thieu_shop} video chưa tìm thấy sản phẩm đúng shop, đã gắn mã ghép sẵn" if thieu_shop else ""))
    return xong


def xep_lai(S: dict, kenh: str, log=print, bu_hom_nay: bool = False) -> int:
    """Xếp lại lịch các video tự động CHƯA lên TikTok của kênh, TỪNG NGÀY đúng số video bác chia cho từng
    (sản phẩm, shop); ngày nào thiếu loại nào thì lấy video loại khác bù cho đủ số video/ngày. Từ ngày bắt đầu."""
    from .config import channel_plan
    if not da_xac_nhan(S, kenh):
        return 0
    c = cai(S, kenh)
    js = sorted([j for j in db.list_jobs(["pending", "paused"], "tiktok", kenh) if j.get("tu_dong")],
                key=lambda j: (j.get("scheduled_at") or "", j["id"]))
    if not js:
        return 0
    ids = {j["id"] for j in js}
    p = channel_plan(S, kenh)
    d0, d1 = p.get("start", "05:30"), p.get("end", "22:30")
    h0, m0 = map(int, str(d0).split(":"))
    h1, m1 = map(int, str(d1).split(":"))
    per = c["so_ngay"]
    gap = max(5, (max(60, (h1 * 60 + m1) - (h0 * 60 + m0)) // per) // 5 * 5)
    bd = datetime.now() + timedelta(minutes=30)
    try:
        bd = max(bd, datetime.strptime(c.get("tu_ngay") or "", "%Y-%m-%d"))
    except ValueError:
        pass
    khac = [j for j in db.list_jobs(None, "tiktok", kenh) if j.get("scheduled_at") and j["id"] not in ids
            and j["status"] in ("pending", "running", "scheduled", "done", "paused", "analyzing")]
    taken = {j["scheduled_at"] for j in khac}
    quota = {(k, sh): int(n or 0) for k, v in (c.get("chia") or {}).items() for sh, n in v.items() if int(n or 0)}
    con = list(js)
    ngay = bd.date()
    xong = 0
    for _ in range(60):
        if not con:
            break
        # video đã có sẵn trong ngày (đã lên TikTok / video khác) chiếm chỗ + chiếm phần chia của (sản phẩm, shop)
        san = [j for j in khac if j["scheduled_at"][:10] == ngay.strftime("%Y-%m-%d")]
        cho = per - len(san)
        if cho <= 0:
            ngay += timedelta(days=1)
            continue
        da = {}
        for j in san:
            if j.get("tu_dong"):
                kk = (j.get("item_key") or "", j.get("auto_shop") or "")
                da[kk] = da.get(kk, 0) + 1
        chon, thieu = [], {}
        for kk, n in quota.items():  # đúng phần chia từng (sản phẩm, shop)
            can = max(0, n - da.get(kk, 0))
            hop = [j for j in con if (j.get("item_key"), j.get("auto_shop")) == kk and j not in chon][:can]
            chon += hop
            if len(hop) < can:
                thieu[kk] = can - len(hop)
        for kk, n in thieu.items():  # còn thiếu: lấy video dư CÙNG sản phẩm (shop kia / dung tích khác), đổi giỏ cho khớp
            du = [j for j in con if j not in chon and ho(j.get("item_key")) == ho(kk[0])
                  and j.get("status") in ("pending", "paused")][:n]
            for j in du:
                j["_doi"] = kk
            chon += du
        chon = chon[:cho]
        # Bù cho đủ số video/ngày: video sản phẩm KHÔNG có trong bảng chia thì luôn được bù; video sản phẩm khác
        # chỉ bù cho HÔM NAY và chỉ khi vừa dựng xong cả lô (bu_hom_nay, không còn video nào sắp tới); còn lại để
        # trống chỗ đó, lần dựng sau có video đúng loại thì lấp vào (không để 1 sản phẩm dư còn sản phẩm khác thiếu).
        hom_nay = bu_hom_nay and ngay == datetime.now().date()
        bu = [j for j in con if j not in chon
              and (hom_nay or not quota or (j.get("item_key"), j.get("auto_shop")) not in quota)][:cho - len(chon)]
        chon = sch.order_jobs(chon + bu, thu_tu(c))
        if not chon:
            break
        start = max(bd, datetime.combine(ngay, datetime.min.time()))
        # hôm nay còn ít giờ (vd dựng xong lúc chiều) -> thu ngắn khoảng cách để vẫn đăng đủ số video trong ngày
        dau = max(start, datetime.combine(ngay, datetime.min.time()).replace(hour=h0, minute=m0))
        con_phut = int((datetime.combine(ngay, datetime.min.time()).replace(hour=h1, minute=m1) - dau)
                       .total_seconds() // 60)
        moc = dau.strftime(sch.FMT)
        da_sau = sum(1 for t in taken if t[:10] == moc[:10] and t >= moc)  # video đã có giờ trong phần còn lại của ngày
        g = max(5, min(gap, (con_phut // max(1, len(chon) + da_sau)) // 5 * 5)) if con_phut > 0 else gap
        while True:  # chưa đủ chỗ (xen giữa các video đã hẹn) -> giảm dần khoảng cách, tối thiểu 5 phút
            times = [t for t in sch.plan(len(chon), start, S.get("golden_hours", []), per, g, d0, d1, False, 1,
                                         taken=taken) if t.date() == ngay]
            if len(times) >= len(chon) or g <= 5:
                break
            g -= 5
        if not times:
            ngay += timedelta(days=1)
            continue
        for j, t in zip(chon, times):
            ts = t.strftime(sch.FMT)
            kk = j.pop("_doi", None)
            if kk and (j.get("item_key"), j.get("auto_shop")) != kk:
                products, dung = _sp_cho(S, kenh, kk[0], kk[1], c)
                if products and dung:
                    db.update_job(j["id"], item_key=kk[0], auto_shop=kk[1], products=products,
                                  cart_name=ten_gio(S, kenh, kk[0], c))
                    log(f"Tự động {kenh}: #{j['id']} đổi giỏ {j.get('item_key')} ({ten_ngan(j.get('auto_shop') or '')}) "
                        f"→ {kk[0]} ({ten_ngan(kk[1])}) cho đủ phần chia ngày {ngay:%d/%m}")
                    j["item_key"], j["auto_shop"] = kk
            db.update_job(j["id"], scheduled_at=ts)
            j["scheduled_at"] = ts
            taken.add(ts)
            khac.append(j)
            con.remove(j)
            xong += 1
        ngay += timedelta(days=1)
    log(f"Tự động {kenh}: xếp lại {xong} video chưa lên TikTok ({per}/ngày theo phần chia từng sản phẩm, "
        f"cách {gap} phút)")
    return xong


def doi_gio(S: dict, job: dict, log=print) -> str:
    """Video tự động lỡ giờ (máy tắt / lỗi) -> tự dời sang khung trống kế tiếp, vẫn giữ đúng số video mỗi ngày."""
    from .config import channel_plan
    kenh = job["channel"]
    c = cai(S, kenh)
    p = channel_plan(S, kenh)
    h0, m0 = map(int, str(p.get("start", "05:30")).split(":"))
    h1, m1 = map(int, str(p.get("end", "22:30")).split(":"))
    gap = max(5, (max(60, (h1 * 60 + m1) - (h0 * 60 + m0)) // c["so_ngay"]) // 5 * 5)
    taken = db.taken_times(kenh) - {job.get("scheduled_at")}
    t = sch.plan(1, datetime.now() + timedelta(minutes=20), S.get("golden_hours", []), c["so_ngay"], gap,
                 p.get("start", "05:30"), p.get("end", "22:30"), False, 1, taken=taken)[0]
    moi = t.strftime(sch.FMT)
    db.update_job(job["id"], status="pending", scheduled_at=moi,
                  result=f"Lỡ giờ {job.get('scheduled_at')} → tự dời sang {moi}")
    log(f"  ↻ #{job['id']} tự động lỡ giờ {job.get('scheduled_at')} → dời sang {moi}")
    return moi


def thong_ke(kenh: str) -> dict:
    """Số video tự động của kênh theo trạng thái, theo shop và theo (sản phẩm, shop)."""
    out = {"dang_phan_tich": 0, "cho_dang": 0, "da_hen": 0, "shop": {}, "sp_shop": {}}
    for j in db.list_jobs(None, "tiktok", kenh):
        if not j.get("tu_dong"):
            continue
        st_ = j["status"]
        if st_ in ("analyzing", "draft"):
            out["dang_phan_tich"] += 1
        elif st_ in ("pending", "running"):
            out["cho_dang"] += 1
        elif st_ in ("scheduled", "done"):
            out["da_hen"] += 1
        if st_ in ("pending", "running", "scheduled", "done") and j.get("auto_shop"):
            out["shop"][j["auto_shop"]] = out["shop"].get(j["auto_shop"], 0) + 1
            k = (j.get("item_key") or "", j["auto_shop"])
            out["sp_shop"][k] = out["sp_shop"].get(k, 0) + 1
    return out


def bang_lich(S: dict, kenh: str, them_ngay: int = 2) -> dict:
    """Số liệu cho bảng trạng thái ĐĂNG tự động: từng ngày bao nhiêu video, đủ / thiếu theo từng (sản phẩm, shop),
    bao nhiêu đã lên TikTok, video chờ duyệt tay, video còn trong CHƯA UP chưa đưa vào, gợi ý số video dựng lần tới."""
    c = cai(S, kenh)
    per = c["so_ngay"]
    quota = {(k, sh): int(n or 0) for k, v in (c.get("chia") or {}).items() for sh, n in v.items() if int(n or 0)}
    now = datetime.now()
    moc, hom = now.strftime(sch.FMT), now.date()
    tat_ca = db.list_jobs(None, "tiktok", kenh)
    js = [j for j in tat_ca if j.get("tu_dong") and j.get("scheduled_at")
          and j["status"] in ("pending", "paused", "running", "scheduled", "done")]
    hen = sum(1 for j in tat_ca if j["status"] in ("scheduled", "running") and (j.get("scheduled_at") or "") > moc)
    ngay_co = sorted({j["scheduled_at"][:10] for j in js if j["scheduled_at"][:10] >= hom.strftime("%Y-%m-%d")})
    cuoi = max([datetime.strptime(d, "%Y-%m-%d").date() for d in ngay_co] + [hom])
    ngays = [hom + timedelta(days=i) for i in range((cuoi - hom).days + 1 + them_ngay)]
    mai = hom + timedelta(days=1)
    dong = []
    for d in ngays:
        ds = [j for j in js if j["scheduled_at"][:10] == d.strftime("%Y-%m-%d")]
        co = {}
        for j in ds:
            kk = (j.get("item_key") or "", j.get("auto_shop") or "")
            co[kk] = co.get(kk, 0) + 1
        thieu = {kk: n - co.get(kk, 0) for kk, n in quota.items() if co.get(kk, 0) < n}
        du = {kk: n - quota.get(kk, 0) for kk, n in co.items() if n > quota.get(kk, 0)}
        nhom = {}
        for (k, sh), n in quota.items():
            h = ho(k)
            a, b = nhom.get(h, (0, 0))
            nhom[h] = (a + co.get((k, sh), 0), b + n)
        for (k, sh), n in co.items():
            if (k, sh) not in quota:
                h = ho(k)
                a, b = nhom.get(h, (0, 0))
                nhom[h] = (a + n, b)
        dong.append({"ngay": d, "tong": len(ds), "can": per, "nhom": nhom, "thieu": thieu, "du": du,
                     "len": sum(1 for j in ds if j["status"] in ("scheduled", "done", "running")),
                     "cho": sum(1 for j in ds if j["status"] in ("pending", "paused")),
                     "chi_app": d > mai})
    duyet_tay = [j for j in tat_ca if not j.get("tu_dong") and j["status"] in ("draft", "pending")
                 and "Tự động:" in (j.get("ai_note") or "")]
    dang_pt = sum(1 for j in tat_ca if j.get("tu_dong") and j["status"] in ("analyzing", "draft"))
    con_thu_muc = []
    root = S.get("root_folder") or ""
    if root:
        try:
            from . import channels as chs
            dang = db.active_paths()
            con_thu_muc = [v for v in chs.todo_videos(root, kenh) if str(v) not in dang]
        except Exception:
            pass
    # gợi ý lần dựng tới: ngày đầu tiên (từ ngày mai) còn thiếu video -> dựng bù đúng chỗ thiếu của ngày đó
    goi_y, ngay_goi_y = {}, None
    for r in dong:
        if r["ngay"] >= mai and r["thieu"]:
            ngay_goi_y = r["ngay"]
            for (k, sh), n in r["thieu"].items():
                goi_y[ho(k)] = goi_y.get(ho(k), 0) + n
            break
    return {"ngay_goi_y": ngay_goi_y, "hen": hen, "tran": int(S.get("tt_max_scheduled", 48)), "dong": dong, "duyet_tay": duyet_tay,
            "dang_phan_tich": dang_pt, "con_thu_muc": con_thu_muc, "goi_y": goi_y, "quota": quota}
