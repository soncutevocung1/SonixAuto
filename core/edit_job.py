"""Việc chạy lâu của tab Edit video (chạy ngầm, ghi nhật ký ra file để giao diện đọc).

python -m core.edit_job quet_canh <sp_key>
python -m core.edit_job quet_kenh <ten_kenh> <file_link.txt>
"""
import json
import os
import sys
import time
import traceback
from pathlib import Path

from core.config import DATA_DIR

JOB_DIR = DATA_DIR / "edit" / "viec"


def log_file(name: str) -> Path:
    return JOB_DIR / f"{name}.log"


def pid_file(name: str) -> Path:
    return JOB_DIR / f"{name}.pid"


def dang_chay(name: str) -> bool:
    p = pid_file(name)
    if not p.exists():
        return False
    try:
        pid = int(p.read_text())
    except ValueError:
        return False
    if sys.platform == "win32":
        import subprocess
        out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True,
                             creationflags=0x08000000).stdout
        return str(pid) in out
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


# ---- Tạm dừng / Hủy: giao diện tạo file cờ, việc chạy ngầm kiểm tra mỗi lần ghi nhật ký ----
class DaHuy(BaseException):
    """Bác bấm Hủy. Kế thừa BaseException để các chỗ `except Exception` trong việc không nuốt mất."""


def _co(name: str, loai: str) -> Path:
    return JOB_DIR / f"{name}.{loai}"


def tam_dung(name: str):
    _co(name, "tam_dung").write_text("1", encoding="utf-8")


def chay_tiep(name: str):
    _co(name, "tam_dung").unlink(missing_ok=True)


def dang_tam_dung(name: str) -> bool:
    return _co(name, "tam_dung").exists()


def huy(name: str):
    _co(name, "huy").write_text("1", encoding="utf-8")
    chay_tiep(name)


def dang_huy(name: str) -> bool:
    return _co(name, "huy").exists()


def buoc_dung(name: str):
    """Việc treo không ghi nhật ký nữa (Hủy không ăn): tắt hẳn tiến trình và các tiến trình con."""
    try:
        pid = int(pid_file(name).read_text())
    except (OSError, ValueError):
        return
    import subprocess
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, creationflags=0x08000000)
    else:
        try:
            os.kill(pid, 9)
        except OSError:
            pass
    with open(log_file(name), "a", encoding="utf-8") as f:
        f.write(time.strftime("%H:%M:%S ") + "ĐÃ BUỘC DỪNG theo yêu cầu\n")
    for p in (pid_file(name), _co(name, "huy"), _co(name, "tam_dung")):
        p.unlink(missing_ok=True)


def kiem_tra_dung(name: str, log=None):
    """Gọi thường xuyên trong việc: đang tạm dừng thì chờ; bấm Hủy thì dừng ngay (raise DaHuy)."""
    if dang_huy(name):
        raise DaHuy()
    if dang_tam_dung(name):
        if log:
            log("TẠM DỪNG: bấm Chạy tiếp để làm tiếp, hoặc Hủy để dừng hẳn")
        while dang_tam_dung(name):
            if dang_huy(name):
                raise DaHuy()
            time.sleep(1)
        if dang_huy(name):  # Hủy lúc đang tạm dừng (Hủy cũng bỏ cờ tạm dừng) -> dừng luôn, không làm thêm bước nào
            raise DaHuy()
        if log:
            log("Chạy tiếp...")


def chay_ngam(name: str, *args, env=None, flags=0):
    import subprocess
    JOB_DIR.mkdir(parents=True, exist_ok=True)
    for loai in ("huy", "tam_dung"):
        _co(name, loai).unlink(missing_ok=True)
    log_file(name).write_text("", encoding="utf-8")
    base = Path(__file__).resolve().parent.parent
    p = subprocess.Popen([sys.executable, "-m", "core.edit_job", *args], cwd=str(base), env=env,
                         creationflags=flags, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    pid_file(name).write_text(str(p.pid))


def doc_log(name: str, n: int = 12) -> list:
    f = log_file(name)
    if not f.exists():
        return []
    return f.read_text(encoding="utf-8", errors="replace").splitlines()[-n:]


VIEC = {"quet_canh": "Quét cảnh", "lam_video": "Làm video", "hang_loat": "Làm video hàng loạt",
        "cai_khuon": "Cài khuôn CapCut", "hoc_mau": "Học mẫu", "loc_sp": "Lọc video theo sản phẩm",
        "quet_kenh": "Quét kênh tham khảo", "xuat": "Xuất video vào kênh", "xoay": "Làm video Xoay + minh hoạ",
        "tu_dong": "Làm tự động (dựng + đăng)", "reup_dang_nhap": "Đăng nhập Douyin",
        "reup_tim": "Tìm video Douyin", "reup_link": "Lấy video từ link Douyin", "reup_lam": "Làm video Reup"}


def _tg(kind, name, loai, err):
    """Báo Telegram [Sonix Edit Video]: việc xong / sự cố (kèm vài dòng nhật ký cuối)."""
    try:
        from core import telegram
        tail = "\n".join(doc_log(name, 6))
        title = VIEC.get(kind, kind) + (" xong" if loai == "xong" else " bị lỗi")
        telegram.notify("edit", loai, title, (f"Lỗi: {err[:500]}\n" if err else "") + "Nhật ký:\n" + tail[-700:],
                        wait=True)  # việc chạy riêng, đợi gửi xong rồi mới thoát
    except Exception:
        pass


def main(argv):
    kind = argv[0]
    name = kind + "_" + argv[1] if len(argv) > 1 else kind
    JOB_DIR.mkdir(parents=True, exist_ok=True)
    fh = open(log_file(name), "a", encoding="utf-8")

    def ghi(m):
        fh.write(time.strftime("%H:%M:%S ") + str(m) + "\n")
        fh.flush()

    def log(m):
        ghi(m)
        kiem_tra_dung(name, ghi)  # mỗi bước ghi nhật ký là 1 điểm có thể Tạm dừng / Hủy

    try:
        from core.config import load_settings
        S = load_settings()
        if kind == "quet_canh":
            from core import canh, edit_video
            sp = argv[1]
            files = edit_video.thu_muc_clip(sp, edit_video.input_root(S))
            log(f"Quét {len(files)} video (đã quét rồi thì bỏ qua)...")
            canh.quet(sp, files, log=log)
            canh.gan_nhan_ai(sp, S, log=log)
            canh.soat_su_dung(sp, S, log=log)  # cảnh phun / tưới / rót / pha: AI xem kỹ lại 3 khung
        elif kind in ("lam_video", "hang_loat"):
            from core import edit_video
            cfg = json.loads(Path(argv[2]).read_text(encoding="utf-8"))
            if kind == "lam_video":
                kb = json.loads(Path(cfg["kb"]).read_text(encoding="utf-8"))
                try:
                    edit_video.lam_video(cfg["sp"], kb, S, ten=cfg.get("ten", ""), nhac=cfg.get("nhac", ""),
                                         luoi=cfg.get("luoi", True), log=log, kenh=cfg.get("kenh", ""),
                                         khuon=cfg.get("khuon", ""))
                finally:
                    Path(cfg["kb"]).write_text(json.dumps(kb, ensure_ascii=False, indent=1), encoding="utf-8")
            else:
                edit_video.hang_loat(cfg["sp"], int(cfg["n"]), S, y_tuong=cfg.get("y_tuong", ""),
                                     nhac=cfg.get("nhac", ""), luoi=cfg.get("luoi", True), log=log,
                                     kenh=cfg.get("kenh", ""), khuon=cfg.get("khuon", ""))
        elif kind == "tu_dong":
            from core import edit_video, tu_dong
            cfg = json.loads(Path(argv[2]).read_text(encoding="utf-8"))
            kenh, ds = cfg["kenh"], []
            pc = cfg.get("phong_cach") or S.get("edit_phong_cach") or ""
            if pc:  # dựng theo phong cách của lịch tự động (không đổi phong cách đang chọn trên app)
                S["edit_phong_cach"] = pc
                os.environ["SONIX_PHONG_CACH"] = pc
            tong = sum(int(v) for v in cfg["sp"].values())
            f_tien = JOB_DIR / "tu_dong_x_tien.json"
            tien = {"kenh": kenh, "pc": pc, "tong": tong, "xong": 0, "bat_dau": time.strftime("%Y-%m-%d %H:%M"),
                    "dang_sp": ""}
            try:
                tien["bat_dau"] = json.loads(f_tien.read_text(encoding="utf-8")).get("bat_dau") or tien["bat_dau"]
            except Exception:
                pass

            def ghi_tien(**f):  # tiến độ cho khung "Bộ dựng" (đang trống / đang chạy, khi nào xong)
                tien.update(f)
                try:
                    f_tien.write_text(json.dumps(tien, ensure_ascii=False), encoding="utf-8")
                except Exception:
                    pass
            ghi_tien()
            log_goc = log

            def log(m, _ra=None):  # noqa: F811  mỗi dòng nhật ký: đếm lại số video đã xuất
                log_goc(m)
                n = len(ds) + len(ra_dang)
                if n != tien["xong"]:
                    ghi_tien(xong=n)
            ra_dang = []
            log(f"Làm tự động {tong} video ({pc or 'phong cách đang chọn'}) cho kênh {kenh}: "
                + ", ".join(f"{k} {v}" for k, v in cfg["sp"].items()))
            try:
                from core import phong_cach
                quy = phong_cach.bo(pc)["quy_trinh"] if pc else "reup_aff"
                for sp, n in cfg["sp"].items():
                    if int(n) <= 0:
                        continue
                    log(f"##### {sp}: {n} video")
                    ra = ra_dang
                    ra.clear()
                    ghi_tien(dang_sp=sp)
                    try:
                        if quy == "xoay_minh_hoa":  # Xoay + minh hoạ: lấy video xoay gốc chưa làm của sản phẩm
                            from core import xoay
                            goc = xoay.chua_lam(S, pc, sp)
                            if len(goc) < int(n):
                                log(f"!! {sp}: chỉ còn {len(goc)} video xoay gốc chưa làm (cần {n}), quay thêm bỏ vào "
                                    "đúng thư mục sản phẩm")
                            if goc:
                                ra += xoay.lam(S, goc[:int(n)], kenh, log=log, sp_chon=sp)
                        else:
                            edit_video.hang_loat(sp, int(n), S, y_tuong=cfg.get("y_tuong", ""),
                                                 nhac=cfg.get("nhac", "none"), luoi=cfg.get("luoi", True), log=log,
                                                 kenh=kenh, files=ra)
                            thieu = int(n) - len(ra)
                            if thieu > 0:  # dự án CapCut hỏng (không xuất được) -> dựng video mới thay, cho đủ số
                                log(f"!! {sp}: thiếu {thieu} video (xuất lỗi) -> dựng {thieu} video mới thay vào")
                                edit_video.hang_loat(sp, thieu, S, y_tuong=cfg.get("y_tuong", ""),
                                                     nhac=cfg.get("nhac", "none"), luoi=cfg.get("luoi", True),
                                                     log=log, kenh=kenh, files=ra)
                    finally:  # lỗi / hủy giữa chừng: video đã xuất vẫn đưa đi đăng
                        ds += [(f, tu_dong.item_cua(S, sp)) for f in ra]
                        ra.clear()
                        ghi_tien(xong=len(ds))
            finally:
                if ds:
                    tu_dong.dua_vao_hang(S, kenh, ds, log=ghi)
                tu_dong.ghi_moc(kenh, dung_xong=time.strftime("%Y-%m-%d %H:%M"), so_dung=len(ds))
            log(f"Đã dựng {len(ds)}/{tong} video. App đang mở sẽ phân tích, gắn giỏ chia đều 2 shop, xếp lịch, đăng.")
        elif kind == "xoay":
            from core import xoay
            cfg = json.loads(Path(argv[2]).read_text(encoding="utf-8"))
            xoay.lam(S, cfg["files"], cfg["kenh"], so_chen=int(cfg.get("so_chen") or 0), log=log,
                     sp_chon=cfg.get("sp", ""))
        elif kind == "xuat":
            from core import edit_video
            cfg = json.loads(Path(argv[2]).read_text(encoding="utf-8"))
            edit_video.xuat(cfg["du_an"], S, cfg["kenh"], log=log)
        elif kind == "cai_khuon":
            from core import edit_video, khuon
            log(khuon.cai_dat(edit_video.input_root(S) / edit_video.TAI_NGUYEN, log=log))
        elif kind == "hoc_mau":
            from core import mau
            ten = Path(argv[2]).read_text(encoding="utf-8").strip()
            mau.hoc(S, ten, log=log)
        elif kind == "loc_sp":
            from core import edit_video, loc_sp
            cfg = json.loads(Path(argv[2]).read_text(encoding="utf-8"))
            loc_sp.loc(Path(cfg["nguon"]), edit_video.input_root(S), cfg["ten_dot"], S,
                       chuyen=cfg.get("chuyen", False), log=log)
        elif kind == "quet_kenh":
            from core import tham_khao
            ten, f = argv[1], argv[2]
            links = [ln.strip() for ln in Path(f).read_text(encoding="utf-8").splitlines() if ln.strip()]
            so_hoc = int(argv[3]) if len(argv) > 3 else 20
            # link kênh (@ten) -> lấy các video NHIỀU VIEW NHẤT của kênh; link video -> học đúng video đó
            try:
                tham_khao.hoc_kenh(DATA_DIR / "edit" / "tham_khao" / ten, links, S, so_hoc=so_hoc, log=log)
            except ValueError as e:
                log(f"Chưa phân tích được dạng content: {e}")
        elif kind.startswith("reup_"):
            from core import reup_viec
            reup_viec.chay(kind, json.loads(Path(argv[2]).read_text(encoding="utf-8")) if len(argv) > 2 else {},
                           S, log)
        else:
            raise ValueError(f"Không biết việc {kind}")
        ghi("XONG")
        _tg(kind, name, "xong", "")
    except DaHuy:
        ghi("ĐÃ HỦY theo yêu cầu (sửa xong thì bấm chạy lại)")
    except Exception as e:
        ghi(f"LỖI: {e}")
        fh.write(traceback.format_exc())
        fh.flush()
        _tg(kind, name, "su_co", str(e))
    finally:
        fh.close()
        for p in (pid_file(name), _co(name, "huy"), _co(name, "tam_dung")):
            try:
                p.unlink()
            except OSError:
                pass


if __name__ == "__main__":
    main(sys.argv[1:])
