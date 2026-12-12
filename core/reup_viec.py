"""Việc chạy ngầm của Xưởng Reup (gọi từ core.edit_job: python -m core.edit_job reup_<việc> x <cfg.json>)."""
import json
import time

from core import douyin, reup


def _anh_bia(ds: list, log):
    for it in ds:
        it["anh_may"] = douyin.tai_anh(it, reup.REUP_DIR / "anh" / f"{it['id']}.jpg")


def chay(kind: str, cfg: dict, S: dict, log):
    if kind == "reup_dang_nhap":
        douyin.dang_nhap(log=log)
        return
    if kind == "reup_tim":
        tu = cfg.get("tu_khoa", "")
        n = int(cfg.get("n") or 30)
        ds_tu = reup.tu_khoa_trung(tu, S)
        log(f"Từ khóa tìm trên Douyin: {', '.join(ds_tu)}")
        da_lam = {v["id"] for v in reup.ds_viec()}
        gom, loi = {}, None
        for t in ds_tu:
            try:
                for it in douyin.tim(t, n=max(10, n // len(ds_tu)) * (2 if cfg.get("khung") in ("doc", "ngang") else 1) + min(30, len(da_lam)), log=log):
                    gom.setdefault(it["id"], it)
            except douyin.CanXacNhan as e:  # 1 từ khóa lỗi: bỏ qua, giữ kết quả các từ khóa khác
                log(f"«{t}»: {e}")
                loi = e
        if not gom:
            raise loi or RuntimeError("Không tìm thấy video nào.")
        ds = [x for x in gom.values() if x["id"] not in da_lam]
        if len(ds) < len(gom):
            log(f"Bỏ {len(gom) - len(ds)} video bác đã chọn / đã làm trước đó.")
        if cfg.get("khung") in ("doc", "ngang"):
            truoc = len(ds)
            ds = [x for x in ds if reup.khung_hinh(x) in (cfg["khung"], "")]
            log(f"Lọc khung hình {'dọc 9:16' if cfg['khung'] == 'doc' else 'ngang 16:9'}: còn {len(ds)}/{truoc} video.")
        if cfg.get("giay_max"):
            ds = [x for x in ds if not x.get("giay") or x["giay"] <= float(cfg["giay_max"])]
        log(f"Chấm điểm {len(ds)} video...")
        ds = reup.cham_diem(ds, S, log=log)
        log("Tải ảnh bìa...")
        _anh_bia(ds, log)
        reup.REUP_DIR.mkdir(parents=True, exist_ok=True)
        reup.TIM_FILE.write_text(json.dumps({"tu_khoa": tu, "tu_trung": ds_tu, "luc": time.time(), "video": ds},
                                            ensure_ascii=False, indent=1), encoding="utf-8")
        log(f"Xong: {len(ds)} video, cao nhất {ds[0]['diem'] if ds else 0} điểm.")
        return
    if kind == "reup_link":
        links = cfg.get("links") or []
        log(f"Mở {len(links)} link Douyin...")
        ds = douyin.lay_link(links, log=log)
        if not ds:
            raise RuntimeError("Không lấy được video nào từ link (thử đăng nhập Douyin rồi làm lại).")
        ds = reup.cham_diem(ds, S, log=log)
        _anh_bia(ds, log)
        for it in ds:
            reup.them_viec(it)
        log(f"Đã đưa {len(ds)} video vào tiến trình.")
        if cfg.get("lam_luon"):
            chay("reup_lam", {"ids": [x["id"] for x in ds]}, S, log)
        return
    if kind == "reup_lam":
        # Làm các video được giao; xong thì làm tiếp các video bác duyệt / xếp hàng trong lúc máy đang chạy
        from core.config import load_settings
        hang = [(vid, cfg.get("tu_buoc", "")) for vid in cfg.get("ids") or []]
        ok = n = 0
        while hang:
            vid, buoc = hang.pop(0)
            n += 1
            log(f"===== Video {n} (còn {len(hang)} trong hàng) =====")
            try:
                v = reup.lam(vid, load_settings(), log=log, tu_buoc=buoc)
                ok += v.get("trang_thai") in ("xong", "sua")
            except Exception as e:
                log(f"!! Lỗi video {vid}: {str(e)[:300]}")
            if not hang:
                ds = reup.ds_viec()[::-1]  # thêm trước làm trước
                hang = ([(v["id"], "long_tieng") for v in ds if v.get("trang_thai") == "da_duyet"]
                        + [(v["id"], "") for v in ds if v.get("trang_thai") == "xep"])
        log(f"Làm xong {ok}/{n} video.")
        return
    raise ValueError(f"Không biết việc {kind}")
