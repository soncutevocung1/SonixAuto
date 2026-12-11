"""Giọng của tôi (OmniVoice): đọc lời bằng giọng chủ kênh đã huấn luyện, chạy trên card đồ họa của máy, miễn phí.

Bộ OmniVoice cài riêng (thư mục mặc định D:\\OmniVoice, có env\\ + giong_son\\). App gọi giong_cua_toi_doc.py
(đi kèm app) bằng Python của bộ đó, chạy tiến trình riêng để không đụng thư viện của app.
"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from core.video_utils import _ffmpeg, probe

THU_MUC_MAC_DINH = r"D:\OmniVoice"
TOC_DO_MAC_DINH = 1.05  # bác Sơn chọn: 1.1 còn hơi nhanh
SCRIPT = Path(__file__).with_name("giong_cua_toi_doc.py")
_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


class OmniError(Exception):
    pass


def thu_muc(S: dict) -> Path:
    return Path((S.get("omnivoice_dir") or THU_MUC_MAC_DINH).strip())


def thu_muc_giong(S: dict) -> Path:
    """Thư mục giọng đang dùng (có lora\\ + giong.pt). Chưa chọn thì lấy <OmniVoice>\\giong_son (giọng anh Sơn)."""
    g = (S.get("omni_giong") or "").strip()
    return Path(g) if g else thu_muc(S) / "giong_son"


def la_thu_muc_giong(g: Path) -> bool:
    return (g / "lora").is_dir() and ((g / "giong.pt").exists() or (g / "giong_son.pt").exists())


def _python(d: Path) -> Path:
    return d / "env" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")


def kiem_tra(S: dict) -> str:
    """'' nếu dùng được, ngược lại là lý do (để báo cho bác)."""
    d = thu_muc(S)
    if not _python(d).exists():
        return f"Chưa cài OmniVoice ở {d} (thiếu env)"
    g = thu_muc_giong(S)
    if not la_thu_muc_giong(g):
        return f"Chưa có giọng đã huấn luyện ở {g} (cần thư mục lora và file giong.pt)"
    return ""


def tao_giong(loi: str, out, S: dict, log=print) -> dict:
    """Đọc `loi` ra file `out` (mp3/wav). Trả về {'path','duration','cau','nguon'}."""
    ly_do = kiem_tra(S)
    if ly_do:
        raise OmniError(ly_do)
    d = thu_muc(S)
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        txt = Path(tmp) / "loi.txt"
        txt.write_text(loi, encoding="utf-8")
        wav = Path(tmp) / "giong.wav"
        env = dict(os.environ, USE_HUB_KERNELS="NO", PYTHONUTF8="1", HF_HUB_OFFLINE="1",
                   HF_HUB_DISABLE_SYMLINKS_WARNING="1", PYTHONIOENCODING="utf-8")
        for k in ("PYTHONPATH", "PYTHONHOME"):
            env.pop(k, None)
        cmd = [str(_python(d)), "-I", "-X", "utf8", "-u", str(SCRIPT), "--giong", str(thu_muc_giong(S)),
               "--text-file", str(txt), "--out", str(wav),
               "--speed", str(float(S.get("omni_speed") or TOC_DO_MAC_DINH))]
        p = subprocess.Popen(cmd, cwd=str(d), env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True, encoding="utf-8", errors="ignore", creationflags=_NO_WINDOW)
        kq, duoi = None, []
        try:
            for ln in p.stdout:
                ln = ln.rstrip()
                if ln.startswith("KETQUA "):
                    kq = json.loads(ln[7:])
                elif ln.strip().startswith(("cau ", "doc lai")):
                    log("Giọng của tôi: " + ln.strip())  # bấm Hủy thì dừng ở đây
                if ln.strip():
                    duoi = (duoi + [ln])[-8:]
            p.wait()
        finally:
            if p.poll() is None:  # bị Hủy giữa chừng: tắt luôn tiến trình đọc, nhả card đồ họa
                p.kill()
        if p.returncode or not kq or not wav.exists():
            raise OmniError("OmniVoice lỗi: " + " | ".join(duoi)[-600:])
        if out.suffix.lower() == ".wav":
            out.write_bytes(wav.read_bytes())
        else:
            r = subprocess.run([_ffmpeg(), "-y", "-hide_banner", "-loglevel", "error", "-i", str(wav),
                                "-codec:a", "libmp3lame", "-b:a", "192k", str(out)],
                               capture_output=True, text=True, encoding="utf-8", errors="ignore",
                               creationflags=_NO_WINDOW)
            if r.returncode or not out.exists():
                raise OmniError("Không đổi được sang mp3: " + r.stderr[-300:])
    return {"path": str(out), "duration": probe(str(out))["duration"] or kq["duration"],
            "cau": kq.get("cau", []), "nguon": "omnivoice"}
