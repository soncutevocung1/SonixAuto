"""Tự tạo thư mục video cho mọi nền tảng khi mở app (máy mới cập nhật lên cũng có đủ).

<thư mục gốc>/
  <kênh TikTok>/            CHƯA UP · ĐÃ UP · VIDEO LỖI · ...
  SHOPEE/<tài khoản>/       CHƯA UP · ĐÃ UP · VIDEO LỖI
  YOUTUBE/<tài khoản>/      CHƯA UP · ĐÃ UP · VIDEO LỖI
  FACEBOOK/<nick hoặc Trang>/ CHƯA UP · ĐÃ UP · VIDEO LỖI · ẢNH BÀI ĐĂNG
  REUP DOUYIN/              Xưởng Reup lưu video (kho đọc thẳng, không chuyển file)
  KHO VIDEO/                XƯỞNG DỰNG VIDEO · NGUỒN KHÁC · ĐÃ ĐĂNG HẾT (core/kho.py: 1 video đăng nhiều nơi)
"""
from pathlib import Path

from .config import FOLDER_DONE, FOLDER_ERR, FOLDER_TODO

ANH_BAI = "ẢNH BÀI ĐĂNG"
FB_SUBS = (FOLDER_TODO, FOLDER_DONE, FOLDER_ERR, ANH_BAI)


def _mk(d: Path, made: list):
    try:
        if not d.exists():
            d.mkdir(parents=True, exist_ok=True)
            made.append(str(d))
    except OSError:
        pass


def ten_facebook(S) -> list:
    """Tên mọi nick và Trang Facebook app biết (nick đã thêm, Trang có mã kết nối, Trang nick đọc được)."""
    from . import fb_nick, fbq
    out = []
    def add(n):
        n = (n or "").strip()
        if n and n not in out:
            out.append(n)
    for n in fb_nick.nicks(S):
        add(n["name"])
        try:
            ov = fb_nick.overview(n["name"])
        except Exception:
            ov = {}
        add((ov.get("trang_fanpage") or {}).get("page"))
        for x in ov.get("trang_khac") or []:
            add(x.get("name"))
    for pg in fbq.pages(S):
        add(pg.get("name"))
    return out


def fb_dir(S, name) -> Path:
    """Thư mục Facebook của 1 nick/Trang (Trang có thư mục riêng thì dùng thư mục đó)."""
    from . import fbq
    pg = next((p for p in fbq.pages(S) if p.get("name") == name), None)
    if pg:
        b = fbq.base(pg)
        if b is not None:
            return b
    return fbq.goc_mac_dinh(name, S.get("root_folder") or "")


def tao_tat_ca(S) -> list:
    """Tạo các thư mục còn thiếu. Trả về danh sách thư mục vừa tạo."""
    root = (S.get("root_folder") or "").strip()
    made = []
    if not root:
        return made
    try:
        from . import channels as chs
        made += chs.ensure_structure(root, S.get("channels") or []) or []
    except Exception:
        pass
    try:
        from . import vq
        for a in S.get("vq_acc") or []:
            b = vq.folder(S, a).parent
            for sub in (FOLDER_TODO, FOLDER_DONE, FOLDER_ERR):
                _mk(b / sub, made)
    except Exception:
        pass
    try:
        for name in ten_facebook(S):
            b = fb_dir(S, name)
            if b is None:
                continue
            for sub in FB_SUBS:
                _mk(b / sub, made)
    except Exception:
        pass
    _mk(Path(root) / "REUP DOUYIN", made)
    try:
        from . import kho
        kho.tao(S, made)
    except Exception:
        pass
    return made
