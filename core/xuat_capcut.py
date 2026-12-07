"""Tự xuất video từ CapCut (1080p) rồi đưa vào CHƯA UP\\<dd.mm.yyyy>\\01.mp4... của kênh.

CapCut không có lệnh xuất từ bên ngoài và giao diện (Qt/QML) không cho phần mềm khác đọc nút bấm, nên tool
điều khiển như người: chụp màn hình CapCut, đọc chữ (RapidOCR) để tìm vị trí, rồi bấm chuột / gõ phím.
Trong lúc tool xuất (khoảng 1 phút / video) KHÔNG đụng chuột, bàn phím.

Mỗi video:
  1. CapCut tắt -> đưa dự án lên đầu danh sách (sửa giờ chỉnh sửa trong danh sách dự án)
  2. Mở CapCut -> bấm thẻ dự án đầu tiên -> Esc (hộp "Liên kết tệp phương tiện" nếu có)
  3. Ctrl+E -> chọn Độ phân giải 1080P -> đặt tên file tạm -> bấm Xuất -> chờ file xong
  4. Tắt CapCut -> chuyển file vào thư mục kênh
"""
import glob
import json
import os
import shutil
import subprocess
import re
import time
import unicodedata
from pathlib import Path

from .capcut_draft import CAPCUT_DRAFTS, _fwd, capcut_dang_mo

CAPCUT_EXE = Path(os.path.expandvars(r"%LOCALAPPDATA%\CapCut\Apps\CapCut.exe"))
_OCR = None
GOC_KENH = ""  # thư mục Sonix Up Video (đặt trong xuat_va_dua) để tìm file vừa xuất


class XuatError(Exception):
    pass


def _kd(s: str) -> str:
    s = unicodedata.normalize("NFD", (s or "").replace("đ", "d").replace("Đ", "D"))
    return "".join(c for c in s if unicodedata.category(c) != "Mn").lower().strip()


def _ocr():
    global _OCR
    if _OCR is None:
        from rapidocr_onnxruntime import RapidOCR
        _OCR = RapidOCR()
    return _OCR


def _cua_so():
    import uiautomation as auto
    ws = [w for w in auto.GetRootControl().GetChildren()
          if (w.Name or "") == "CapCut" and "QMLTYPE" in (w.ClassName or "")]
    # CapCut có thêm cửa sổ thông báo nhỏ cùng tên (vd "Chức năng chỉnh sửa đang chậm..."): lấy cửa sổ chính
    chinh = [w for w in ws if "MainWindow" in (w.ClassName or "")]
    if chinh:
        return chinh[0]
    if ws:
        return max(ws, key=lambda w: w.BoundingRectangle.width() * w.BoundingRectangle.height())
    return None


def ranh_giay() -> float:
    """Số giây từ lần cuối người dùng đụng chuột / bàn phím."""
    import ctypes

    class _L(ctypes.Structure):
        _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]
    li = _L()
    li.cbSize = ctypes.sizeof(_L)
    ctypes.windll.user32.GetLastInputInfo(ctypes.byref(li))
    return (ctypes.windll.kernel32.GetTickCount() - li.dwTime) / 1000


def cho_ranh(log=print, giay=20, toi_da=3600):
    """Chờ bác thôi dùng chuột / bàn phím `giay` giây rồi mới điều khiển CapCut (đang dùng máy thì tool bấm nhầm)."""
    if ranh_giay() >= giay:
        return
    log(f"   chờ bác rời chuột / bàn phím {giay} giây rồi mới xuất (đang dùng máy thì tool bấm nhầm)...")
    end = time.time() + toi_da
    while ranh_giay() < giay and time.time() < end:
        time.sleep(2)


def _len_truoc(w):
    """Ép cửa sổ CapCut lên trên cùng (Windows chặn đổi cửa sổ khi người khác đang gõ -> nhấn Alt giả trước)."""
    import ctypes
    u = ctypes.windll.user32
    h = w.NativeWindowHandle
    try:
        if u.GetForegroundWindow() == h:
            return True
        if u.IsIconic(h):
            u.ShowWindow(h, 9)
        u.keybd_event(0x12, 0, 0, 0)
        u.keybd_event(0x12, 0, 2, 0)
        u.BringWindowToTop(h)
        u.SetForegroundWindow(h)
        time.sleep(0.3)
        return u.GetForegroundWindow() == h
    except Exception:
        return False


_ANH_CUOI = [None, None]  # ảnh chụp lần _doc gần nhất + vị trí trên màn hình (để tìm nút theo màu)


def _nut_mau_xanh(hang_y, anh=None):
    """Tâm nút xanh ngọc (nút Xuất của CapCut) trên hàng y (toạ độ màn hình). None nếu không thấy."""
    try:
        import numpy as np
        img, bb = anh or _ANH_CUOI
        if img is None:
            return None
        a = np.asarray(img.convert("RGB")).astype(int)
        yy = int(hang_y - bb[1])
        if not 3 <= yy < a.shape[0] - 3:
            return None
        row = a[yy - 3:yy + 4]
        m = ((row[:, :, 0] < 90) & (row[:, :, 1] > 150) & (row[:, :, 2] > 160)).any(0)
        xs = np.where(m)[0]
        if len(xs) < 30:
            return None
        # lấy khối liền dài nhất (nút), bỏ chấm xanh lẻ
        khoi, bd = [], xs[0]
        for i in range(1, len(xs) + 1):
            if i == len(xs) or xs[i] - xs[i - 1] > 3:
                khoi.append((bd, xs[i - 1]))
                if i < len(xs):
                    bd = xs[i]
        a0, a1 = max(khoi, key=lambda k: k[1] - k[0])
        if a1 - a0 < 30:
            return None
        return int((a0 + a1) / 2 + bb[0]), int(hang_y)
    except Exception:
        return None


def _doc(w, luu: str = "", len_truoc: bool = True):
    """Chụp cửa sổ CapCut, đọc chữ -> [(x, y, chữ)] theo toạ độ màn hình.
    len_truoc=False: khi đang mở danh sách thả xuống (danh sách là cửa sổ con, ép CapCut lên trước sẽ nhấn Alt giả
    -> danh sách đóng mất)."""
    import numpy as np
    from PIL import ImageGrab
    if len_truoc:
        _len_truoc(w)
    r = w.BoundingRectangle
    bb = (r.left, r.top, r.right, r.bottom)
    img = ImageGrab.grab(bbox=bb, all_screens=True)
    _ANH_CUOI[:] = [img, bb]
    if luu:
        img.save(luu)
    res, _ = _ocr()(np.array(img)[:, :, ::-1])
    return [(int(sum(p[0] for p in b) / 4) + bb[0], int(sum(p[1] for p in b) / 4) + bb[1], t) for b, t, sc in res or []]


def _tim(items, *chu, chua=False):
    for x, y, t in items:
        tt = _kd(t)
        for c in chu:
            if (c in tt) if chua else (tt == c):
                return x, y
    return None


def _bam(w, x, y):
    """Đưa CapCut lên trước rồi mới bấm (người dùng có thể vừa bấm sang cửa sổ khác)."""
    import uiautomation as auto
    if not _len_truoc(w):
        try:
            w.SetActive()
        except Exception:
            pass
    time.sleep(0.2)
    auto.Click(int(x), int(y))


def _cho(dk, giay, buoc=1.0):
    end = time.time() + giay
    while time.time() < end:
        v = dk()
        if v:
            return v
        time.sleep(buoc)
    return None


HOP_CHAN = ("lien ket tep", "link media", "relink", "khong tim thay mot so tep", "media not found", "missing media")


def _nut_huy(x, tieu_de):
    """Toạ độ nút Hủy của hộp "Liên kết tệp phương tiện". Chữ "Hủy" nhỏ trên nền xám OCR hay đọc sót -> lấy theo
    nút xanh "Liên kết tệp phương tiện" (Hủy nằm ngay bên phải, cách ~115 px)."""
    huy = [(xx, yy) for xx, yy, t in x if _kd(t) in ("huy", "cancel", "bo qua", "skip") and yy > tieu_de[1]]
    if huy:
        return max(huy, key=lambda q: q[1])
    nut = [(xx, yy) for xx, yy, t in x if yy > tieu_de[1] and len(_kd(t)) <= 30
           and (_kd(t).startswith("lien ket tep") or _kd(t).startswith("link media") or _kd(t) == "relink")]
    if nut:
        xx, yy = max(nut, key=lambda q: (q[1], q[0]))
        return xx + 115, yy
    return None


def dong_hop_chan(w, log=print, items=None) -> bool:
    """Hộp che màn hình chỉnh sửa (vd "Liên kết tệp phương tiện": file cũ còn sót trong khuôn). CapCut 9.9 trở đi
    bấm Esc không tắt nữa -> bấm nút Hủy / Cancel của hộp. True nếu đã đóng 1 hộp."""
    x = items if items is not None else _doc(w)
    tieu_de = _tim(x, *HOP_CHAN, chua=True)
    if not tieu_de:
        return False
    tieu_de = min(((xx, yy) for xx, yy, t in x if any(c in _kd(t) for c in HOP_CHAN)), key=lambda q: q[1])
    p = _nut_huy(x, tieu_de)
    if p:
        _bam(w, *p)
        log("   đóng hộp «Liên kết tệp phương tiện» (file cũ của khuôn) → Hủy")
    else:
        import uiautomation as auto
        _len_truoc(w) or w.SetActive()
        auto.SendKeys("{Esc}")
    time.sleep(1.2)
    return True


_DAU_HOP_XUAT = ("xuat sang", "export to", "phan giai", "resolution", "dinh dang", "format", "khung hinh",
                 "frame rate", "toc do bit", "bit rate", "bitrate", "bo ma hoa", "codec")


def la_hop_xuat(x) -> bool:
    """Màn hình đang mở hộp Xuất? (CapCut 9.9 đổi chữ: OCR có lúc đọc sai "Xuất sang" -> dựa vào nhiều dấu hiệu)."""
    n = sum(1 for c in _DAU_HOP_XUAT if _tim(x, c, chua=True))
    tieu_de = any(_kd(t).replace(" ", "").startswith(("xuat-", "export-")) for _, _, t in x)
    return n >= 2 or (tieu_de and n >= 1)


def o_xuat(it, anh=None):
    """Trong hộp Xuất: (thư mục 'Xuất sang' đọc được, toạ độ nút Xuất xanh) — None nếu không tìm ra."""
    import re as _re
    duong_it = [(x, y, t) for x, y, t in it if _re.match(r"^[a-z]:[/\\]", _kd(t))]
    xs = _tim(it, "xuat sang", "export to", chua=True)
    if xs:
        cung = [q for q in duong_it if abs(q[1] - xs[1]) < 14]
        duong_it = cung or duong_it
    duong = duong_it[0][2] if duong_it else ""
    if not xs and duong_it:  # nhãn "Xuất sang" đọc sai chữ: lấy chữ bên trái cùng hàng với đường dẫn
        hang = [q for q in it if abs(q[1] - duong_it[0][1]) < 14 and q[0] < duong_it[0][0] - 40]
        xs = min(hang)[:2] if hang else None
    # hàng dưới cùng: "Khoảng thời gian: .. | Kích thước: .." + [Xuất] [Hủy]
    kt = next(((x, y) for x, y, t in it if any(c in _kd(t) for c in ("khoang th", "kich th", "duration", "size:"))
               or _re.search(r"\d+\s*mb\b", _kd(t))), None)
    huy = next(((x, y) for x, y, t in it if _kd(t) in ("huy", "cancel", "hoy", "huv", "hiy")), None)
    hang_y = kt[1] if kt else huy[1] if huy else None
    p = _nut_mau_xanh(hang_y, anh) if hang_y is not None else None
    if p is None and hang_y is not None:  # không tìm được theo màu -> theo chữ
        tu_x = kt[0] + 250 if kt else 0
        nut = sorted((x, y) for x, y, t in it if abs(y - hang_y) < 25 and x > tu_x and len(_kd(t)) <= 8)
        # KHÔNG lấy chữ "Xuất" ở thanh trên cùng cửa sổ (bấm vào sẽ mở lại hộp Xuất): chỉ tìm trên hàng dưới cùng
        if len(nut) >= 2:
            p = nut[0]
        elif huy:
            p = (huy[0] - 80, huy[1])
        elif nut:
            p = nut[0]
        elif xs:
            p = (xs[0] + 202, hang_y)
    return duong, p


def dua_len_dau(ten: str):
    """Cho dự án `ten` thành mới chỉnh sửa nhất (CapCut xếp lên đầu trang chủ). CapCut phải đang tắt."""
    now = int(time.time() * 1_000_000)
    rp = CAPCUT_DRAFTS / "root_meta_info.json"
    root = json.loads(rp.read_text(encoding="utf-8"))
    ok = False
    for e in root.get("all_draft_store", []):
        if e.get("draft_name") == ten:
            e["tm_draft_modified"] = now
            ok = True
    if not ok:
        raise XuatError(f"Không thấy dự án '{ten}' trong CapCut")
    t = rp.with_suffix(".json.sonix_tmp")
    t.write_text(json.dumps(root, ensure_ascii=False), encoding="utf-8")
    os.replace(t, rp)
    mp = CAPCUT_DRAFTS / ten / "draft_meta_info.json"
    if mp.exists():
        m = json.loads(mp.read_text(encoding="utf-8"))
        m["tm_draft_modified"] = now
        mp.write_text(json.dumps(m, ensure_ascii=False), encoding="utf-8")


def tat_capcut(giay=12):
    w = _cua_so()
    if w:
        try:
            w.GetWindowPattern().Close()
        except Exception:
            import uiautomation as auto
            w.SetActive()
            auto.SendKeys("{Alt}{F4}")
    if not _cho(lambda: not capcut_dang_mo(), giay):
        subprocess.run(["taskkill", "/IM", "CapCut.exe", "/F", "/T"], capture_output=True, creationflags=0x08000000)
        _cho(lambda: not capcut_dang_mo(), 20)


def cho_capcut_tat_han(log=print, giay=60):
    """Xuất xong, CapCut có lúc còn chạy ngầm cả phút (lưu dự án, dọn bộ nhớ). Chờ tắt hẳn; quá lâu thì tắt cưỡng bức
    (CapCut lúc này do tool mở để xuất, không phải bác đang dùng)."""
    if not capcut_dang_mo():
        return
    log("   chờ CapCut tắt hẳn...")
    if not _cho(lambda: not capcut_dang_mo(), giay):
        tat_capcut(giay=5)


def _gon(s: str) -> str:
    """Chỉ giữ chữ + số, không dấu, chữ thường (để so tên thư mục với chữ OCR)."""
    return "".join(c for c in _kd(s) if c.isalnum())


def _duong_that(ocr_path: str):
    """Đường dẫn đọc từ màn hình (mất dấu, bị cắt '...') -> thư mục thật sâu nhất khớp được.
    vd 'D:/SONIX_UP_VIDEO/Mai Vang Farm/...' -> D:\\SONIX_UP_VIDEO\\Mai Vàng Farm."""
    s = ocr_path.replace("\\", "/").split("..")[0].split("…")[0]
    i = s.find(":")
    if i < 1:
        return None
    cur = Path(s[i - 1] + ":\\")
    if not cur.exists():
        return None
    phan = [x for x in s[i + 1:].split("/") if x.strip()]
    for k, x in enumerate(phan):
        cuoi = k == len(phan) - 1 and not s.rstrip().endswith("/")  # phần cuối có thể bị cắt dở
        try:
            con = [d for d in cur.iterdir() if d.is_dir()]
        except OSError:
            break
        kx = _gon(x)
        if not kx:
            break
        hop = [d for d in con if _gon(d.name) == kx] or \
              ([d for d in con if _gon(d.name).startswith(kx)] if cuoi else [])
        if len(hop) != 1:  # OCR đọc sai vài chữ (vd SONIX_UP -> SONIXLUP): lấy thư mục giống nhất
            import difflib
            diem = sorted(((difflib.SequenceMatcher(None, kx, _gon(d.name)).ratio(), d) for d in con),
                          key=lambda q: -q[0])
            if not diem or diem[0][0] < 0.8 or (len(diem) > 1 and diem[1][0] > diem[0][0] - 0.05):
                break
            hop = [diem[0][1]]
        cur = hop[0]
    return cur if cur.parent != cur else None


def _thu_muc_tim(ocr_path: str) -> list:
    """Nơi có thể chứa file vừa xuất."""
    """Nơi có thể chứa file vừa xuất: [(thư mục, tìm cả thư mục con?)]."""
    home = Path.home()
    out = []
    if ocr_path and ":" in ocr_path:
        p = _duong_that(ocr_path)
        if p:
            out.append((p, True))
    if GOC_KENH and os.path.isdir(GOC_KENH):
        out.append((Path(GOC_KENH), True))
    out += [(Path(f"{d}:\\"), False) for d in "CDEFGH" if os.path.exists(f"{d}:\\")]
    out += [(home / "Videos", True), (home / "Desktop", False), (home / "Documents", False)]
    return out


def xuat_mot(ten: str, log=print, anh_dir: Path = None) -> Path:
    """Xuất dự án `ten` ra file mp4 1080p. Trả về đường dẫn file."""
    import uiautomation as auto
    if capcut_dang_mo():
        raise XuatError("CapCut đang mở: tắt CapCut trước")
    if not CAPCUT_EXE.exists():
        raise XuatError(f"Không thấy CapCut ở {CAPCUT_EXE}")
    dua_len_dau(ten)
    log(f"Mở CapCut: {ten}")
    subprocess.Popen([str(CAPCUT_EXE)])
    w = _cho(_cua_so, 90, 2)
    if not w:
        raise XuatError("CapCut không mở lên")
    time.sleep(2)  # trang chủ còn đang vẽ: phần dưới tự chờ chữ "Dự án" hiện ra
    anh = (lambda n: str(anh_dir / f"{n}.png")) if anh_dir else (lambda n: "")
    try:
        _len_truoc(w) or w.SetActive()
        auto.SendKeys("{Esc}")  # tắt thông báo / quảng cáo nếu có
        time.sleep(0.5)
        DU_AN = ("du an", "dy an", "du án", "dv an", "projects")
        # Hàng "Dự án": [Dự án] ........ [kính lúp] [lưới] [Thùng rác] [Đồng bộ dự án]. Chữ nhỏ trên nút hay bị
        # OCR đọc sai ("Thùng rác" -> "gu buqu"), nên chỉ cần thấy chữ "Dự án" ở nửa trái; kính lúp tính theo nút
        # đọc được, không có thì theo mép phải cửa sổ (luôn cách mép phải ~339 px).
        r0 = w.BoundingRectangle

        giua = r0.left + (r0.right - r0.left) / 2

        def la_du_an(t):  # OCR đọc "Dự án" thành "Dy�n", "Dvan", "Du an"...: so gần đúng
            g = re.sub(r"[^a-z]", "", _kd(t))
            return _kd(t) in DU_AN or g in ("projects", "project") or re.fullmatch(r"d[uyv]?a?n", g) is not None

        def trang_chu():
            x = _doc(w, anh("1_trangchu"))
            for xx, yy, t in x:
                if la_du_an(t) and xx < giua:
                    return x, (xx, yy)
            # không đọc ra chữ "Dự án": lấy theo hàng nút [Thùng rác] [Đồng bộ dự án] cùng dòng bên phải
            nut = _tim([q for q in x if q[0] > giua], "thung rac", "trash", "dong b", "sync", chua=True)
            if nut:
                trai = [q for q in x if abs(q[1] - nut[1]) < 15 and q[0] < giua]
                return x, ((min(trai)[0] if trai else r0.left + 260), nut[1])
            return None
        kq = _cho(trang_chu, 45, 1)
        if not kq:
            raise XuatError("Không thấy mục Dự án ở trang chủ CapCut")
        it, (hx, hy) = kq
        tr = _tim([q for q in it if abs(q[1] - hy) < 15], "thung rac", "trash", chua=True)
        db = _tim([q for q in it if abs(q[1] - hy) < 15], "dong b", "sync", chua=True)
        kx = tr[0] - 115 if tr else db[0] - 223 if db else w.BoundingRectangle.right - 339
        _bam(w, kx, hy)  # kính lúp tìm dự án
        time.sleep(1)
        auto.SendKeys("{Ctrl}a")
        auto.SendKeys(ten)
        time.sleep(2.5)
        it = _doc(w, anh("1b_tim"))
        so_khop = [t for x, y, t in it if y > hy + 60 and _kd(ten)[-6:].replace(" ", "") in _kd(t).replace(" ", "")]
        if not so_khop:
            log("   (không đọc được tên dưới thẻ, vẫn mở thẻ đầu tiên của kết quả tìm)")
        _bam(w, hx + 48, hy + 90)  # thẻ dự án đầu tiên trong kết quả tìm
        # chờ vào màn hình chỉnh sửa (có chữ "Tệp phương tiện" / "Media")
        def vao():
            ww = _cua_so()
            if not ww:
                return None
            x = _doc(ww)
            # hộp "Liên kết tệp phương tiện" hiện ngay khi mở dự án, che màn hình chỉnh sửa -> cũng tính là đã vào
            if _tim(x, "nhap", "import", "dong thoi gian", "timeline", *HOP_CHAN, chua=True):
                return ww, x
            return None
        r = _cho(vao, 90, 1.5)
        if not r:
            raise XuatError("Không mở được dự án")
        w, x0 = r
        if dong_hop_chan(w, log, x0):  # hộp chặn đã thấy -> đóng luôn, không phải chờ
            time.sleep(0.5)
        else:
            time.sleep(1.5)
            _len_truoc(w) or w.SetActive()
            auto.SendKeys("{Esc}")  # CapCut cũ: Esc tắt được hộp "Liên kết tệp phương tiện"
            time.sleep(0.8)
        # hộp chặn hiện lại / hiện muộn: vòng chờ hộp Xuất bên dưới tự đóng (dong_hop_chan mỗi lần đọc màn hình)
        it = None
        for lan in range(3):
            x0 = _doc(w) if lan else []  # lần đầu chưa bấm gì: khỏi đọc màn hình
            if la_hop_xuat(x0):  # hộp Xuất đã mở sẵn (lần bấm trước) -> không bấm Ctrl+E nữa (bấm lại sẽ đóng hộp)
                it = x0
                break
            _len_truoc(w) or w.SetActive()
            auto.SendKeys("{Ctrl}e")
            it = _cho(lambda: (lambda x: x if la_hop_xuat(x) else
                               (dong_hop_chan(w, log, x) and None))(_doc(w, anh("2_xuat"))), 15, 1.5)
            if it:
                break
            log(f"   chưa mở được hộp Xuất, thử lại (lần {lan + 2})")
        if not it:
            x = _doc(w)
            if _tim(x, "tinh nang pro", "pro features", "dung thu mien phi", "free trial", chua=True):
                raise XuatError("CapCut chặn xuất: dự án đang dùng tính năng Pro (CapCut hiện bảng 'Bạn đang sử dụng các "
                                "tính năng Pro'). Mở dự án trong CapCut xem tính năng nào trong danh sách rồi bỏ nó đi")
            raise XuatError("Không mở được hộp Xuất (Ctrl+E)")
        # độ phân giải 1080P
        lab = _tim(it, "phan gia", "resolution", chua=True)
        cur = [t for x, y, t in it if lab and abs(y - lab[1]) < 12 and x > lab[0] + 40]
        if lab and not any("1080" in t for t in cur):
            # CapCut đang nhớ 4K / 2K (vd lần trước xuất 4K) -> mở danh sách, chọn mục có "1080" (chữ đọc có thể là
            # "1080P", "1080p HD"...), bỏ qua dòng của chính ô đang chọn
            _bam(w, lab[0] + 180, lab[1])
            time.sleep(1.5)
            it2 = _doc(w, anh("2b_do_phan_giai"), len_truoc=False)
            o = next(((x, y) for x, y, t in it2 if "1080" in _kd(t).replace(" ", "") and abs(y - lab[1]) > 12), None)
            if not o:
                raise XuatError("Không chọn được 1080P")
            auto.Click(int(o[0]), int(o[1]))  # bấm thẳng (không ép cửa sổ lên trước -> danh sách không bị đóng)
            time.sleep(1)
            it3 = _doc(w, anh("2c_da_chon"))
            if not any("1080" in t for x, y, t in it3 if abs(y - lab[1]) < 12 and x > lab[0] + 40):
                raise XuatError("Đã bấm 1080P nhưng ô Độ phân giải chưa đổi")
            log("Chọn độ phân giải 1080P")
        # tên file tạm
        token = "SONIXXUAT" + time.strftime("%y%m%d%H%M%S")
        tl = _tim(it, "ten", "name")
        for _ in range(4):  # máy bận: hộp Xuất hiện khung trước, chữ vẽ sau -> đọc lại vài lần thay vì mở lại cả dự án
            if tl:
                break
            time.sleep(1.5)
            it = _doc(w, anh("2d_doc_lai_o_ten"))
            tl = _tim(it, "ten", "name")
        if not tl:
            raise XuatError("Không thấy ô Tên trong hộp Xuất")
        _bam(w, tl[0] + 230, tl[1])
        time.sleep(0.4)
        auto.SendKeys("{Ctrl}a")
        auto.SendKeys(token)
        time.sleep(0.8)
        it = _doc(w, anh("3_ten"))
        duong, p = o_xuat(it)
        if duong:
            log(f"   CapCut lưu vào: {duong}")
        if not p:
            raise XuatError("Không thấy nút Xuất")
        noi = _thu_muc_tim(duong)

        def thay():
            for d, sau in noi:
                h = glob.glob(os.path.join(glob.escape(str(d)), f"{token}*.mp4"))
                if not h and sau:  # ô "Xuất sang" bị cắt "...": tìm cả thư mục con
                    h = glob.glob(os.path.join(glob.escape(str(d)), "**", f"{token}*.mp4"), recursive=True)
                if h:
                    return h[0]
            return None

        def dang_xuat():  # hộp Xuất đã chuyển sang thanh tiến độ / xong
            x = _doc(w)
            return thay() or ("%" in "".join(t for _, _, t in x)) or _tim(x, "dong", "close", "done") \
                or _tim(x, "dang xuat", "exporting", chua=True)
        for lan in (1, 2, 3):
            _bam(w, *p)
            if _cho(dang_xuat, 12, 2):
                break
            log(f"   chưa thấy bắt đầu xuất, bấm lại nút Xuất (lần {lan + 1})")
        _doc(w, anh("3b_dang_xuat"))
        t0 = time.time()
        log("Đang xuất...")
        f = _cho(thay, 300, 1.5)
        if not f:
            raise XuatError("Không thấy file xuất ra (quá 5 phút)")
        last, same = -1, 0
        while same < 3 and time.time() - t0 < 900:  # chờ file thôi lớn lên
            s = os.path.getsize(f)
            same = same + 1 if s == last and s > 0 else 0
            last = s
            time.sleep(1.5)
        log(f"Xuất xong {time.time() - t0:.0f} giây, {last / 1e6:.0f} MB")
        it = _doc(w, anh("4_xong"))
        d = _tim(it, "dong", "close", "done")
        if d:
            _bam(w, *d)
        return Path(f)
    finally:
        time.sleep(1)
        tat_capcut()


def dua_vao_kenh(f: Path, root: str, kenh: str) -> Path:
    """Chuyển video vào CHƯA UP\\<hôm nay>\\NN.mp4 của kênh."""
    from . import channels
    d = channels.thu_muc_ngay(root, kenh)
    dst = d / f"{channels.so_tiep(d)}{f.suffix.lower()}"
    shutil.move(str(f), str(dst))
    return dst


def xuat_va_dua(ten_du_an: list, S: dict, kenh: str, log=print) -> list:
    """Xuất lần lượt các dự án rồi đưa vào kênh. Trả về [đường dẫn video]."""
    root = S.get("root_folder") or ""
    if not root or not kenh:
        raise XuatError("Chưa chọn kênh / thư mục Sonix Up Video")
    from .config import DATA_DIR
    global GOC_KENH
    GOC_KENH = root
    anh_dir = DATA_DIR / "edit" / "xuat_anh"
    anh_dir.mkdir(parents=True, exist_ok=True)
    out, hong = [], []

    def mot(ten) -> bool:
        for lan in (1, 2, 3):
            try:
                cho_ranh(log)
                cho_capcut_tat_han(log)
                f = xuat_mot(ten, log=log, anh_dir=anh_dir)
                dst = dua_vao_kenh(f, root, kenh)
                log(f"   -> {dst}")
                try:
                    from . import stats
                    stats.record("edit_xong", {"channel": kenh})  # để Trang chủ đếm số video đã dựng mỗi ngày
                except Exception:
                    pass
                out.append(dst)
                return True
            except Exception as e:
                log(f"   lỗi (lần {lan}): {e}")
                tat_capcut()
                time.sleep(3)
        return False

    for i, ten in enumerate(ten_du_an, 1):
        log(f"[{i}/{len(ten_du_an)}] Xuất {ten}")
        if not mot(ten):
            hong.append(ten)
            log("   tạm bỏ qua, xuất lại ở cuối")
    for ten in list(hong):  # video lỗi: xuất lại 1 lượt cuối (thường do CapCut tắt chậm, lần sau được)
        log(f"[xuất lại] {ten}")
        if mot(ten):
            hong.remove(ten)
    if hong:
        log("✖ Chưa xuất được: " + ", ".join(hong) + " (dự án vẫn còn trong CapCut, bấm xuất lại sau)")
    return out
