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
        gom, loi = {}, None
        for t in ds_tu:
            try:
                for it in douyin.tim(t, n=max(10, n // len(ds_tu)), log=log):
                    gom.setdefault(it["id"], it)
            except douyin.CanXacNhan as e:  # 1 từ khóa lỗi: bỏ qua, giữ kết quả các từ khóa khác
                log(f"«{t}»: {e}")
                loi = e
        if not gom:
            raise loi or RuntimeError("Không tìm thấy video nào.")
        ds = list(gom.values())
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
        log(f"Đã đưa {len(ds)} video vào hàng làm.")
        if cfg.get("lam_luon"):
            chay("reup_lam", {"ids": [x["id"] for x in ds]}, S, log)
        return
    if kind == "reup_lam":
        ids = cfg.get("ids") or []
        ok = 0
        for i, vid in enumerate(ids, 1):
            log(f"===== Video {i}/{len(ids)} =====")
            try:
                v = reup.lam(vid, S, log=log, tu_buoc=cfg.get("tu_buoc", ""))
                ok += v.get("trang_thai") in ("xong", "sua")
            except Exception as e:
                log(f"!! Lỗi video {vid}: {str(e)[:300]}")
        log(f"Làm xong {ok}/{len(ids)} video.")
        return
    raise ValueError(f"Không biết việc {kind}")
