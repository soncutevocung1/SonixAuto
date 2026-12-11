"""Giọng của tôi (OmniVoice): kiểm tra cấu hình máy, tự cài bộ OmniVoice, huấn luyện giọng mới, gắn giọng có sẵn.

Bộ OmniVoice nặng (~8 GB: PyTorch + mô hình) nên KHÔNG nằm trong bản cập nhật app. Bản cập nhật chỉ mang theo
bộ cài (file này + omni_viec.py + omni_chuan_bi.py + omni_xuat.py); bấm nút Cài thì app tự tải về máy.
Việc cài / huấn luyện chạy nền bằng omni_viec.py (tiến trình riêng, không cửa sổ), ghi log vào data\\omni\\.
"""
import ctypes
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from .config import DATA_DIR

VIEC_DIR = DATA_DIR / "omni"
_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0

# Yêu cầu tối thiểu (đo trên máy Sơn ở nhà: RTX 3050 6 GB, RAM 16 GB, huấn luyện ~1 giờ cho 50 phút giọng)
CAN = {"vram_hl": 6, "vram_doc": 4, "ram": 16, "o_dia": 30, "cuda": (12, 8)}
YEU_CAU = [
    ("Hệ điều hành", "Windows 10 / 11 bản 64-bit"),
    ("Card đồ họa", "NVIDIA, bộ nhớ card từ 6 GB (vd RTX 3050 6 GB, RTX 3060, RTX 4060). Card AMD / Intel: "
                    "KHÔNG huấn luyện được; đọc giọng chạy bằng CPU rất chậm (nên dùng Vbee)"),
    ("Driver NVIDIA", "Bản mới, hỗ trợ CUDA 12.8 trở lên (cập nhật ở nvidia.com hoặc GeForce Experience)"),
    ("RAM", "Từ 16 GB"),
    ("Ổ đĩa trống", "Từ 30 GB ở ổ đặt thư mục OmniVoice (PyTorch ~4 GB, mô hình ~4 GB, dữ liệu huấn luyện)"),
    ("Mạng", "Ổn định, lần đầu tải khoảng 8-10 GB"),
    ("Dữ liệu giọng", "30-60 phút ghi âm GIỌNG CỦA CHÍNH BÁC (hoặc người đã đồng ý), 1 người nói, rõ, ít tạp âm, "
                      "không nhạc nền"),
]


# ------------------------------- kiểm tra máy -------------------------------
def _ram_gb() -> float:
    if sys.platform == "win32":
        class MS(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
        m = MS()
        m.dwLength = ctypes.sizeof(MS)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
        return m.ullTotalPhys / 2 ** 30
    try:
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2 ** 30
    except (ValueError, OSError, AttributeError):
        return 0.0


def _nvidia() -> dict:
    """{'ten', 'vram' (GB), 'cuda' (12, 8)} của card NVIDIA đầu tiên; {} nếu không có."""
    exe = shutil.which("nvidia-smi") or r"C:\Windows\System32\nvidia-smi.exe"
    try:
        r = subprocess.run([exe, "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
                           capture_output=True, text=True, timeout=20, creationflags=_NO_WINDOW)
        if r.returncode or not r.stdout.strip():
            return {}
        ten, mb = [x.strip() for x in r.stdout.strip().splitlines()[0].split(",")[:2]]
        r2 = subprocess.run([exe], capture_output=True, text=True, timeout=20, creationflags=_NO_WINDOW)
        m = re.search(r"CUDA[^:\n|]*Version:\s*(\d+)\.(\d+)", r2.stdout or "")
        return {"ten": ten, "vram": float(mb) / 1024, "cuda": (int(m[1]), int(m[2])) if m else (0, 0)}
    except Exception:
        return {}


def kiem_tra_may(thu_muc: Path) -> dict:
    """Đo cấu hình máy -> {'gpu','vram','cuda','ram','o_dia','loi_hl':[...], 'loi_doc':[...]}.
    loi_hl rỗng = huấn luyện được; loi_doc rỗng = đọc giọng nhanh bằng card (không thì chạy CPU, chậm)."""
    g = _nvidia()
    goc = Path(thu_muc).anchor or str(thu_muc)
    try:
        trong = shutil.disk_usage(goc).free / 2 ** 30
    except OSError:
        trong = 0.0
    ram = _ram_gb()
    kq = {"gpu": g.get("ten", ""), "vram": g.get("vram", 0.0), "cuda": g.get("cuda", (0, 0)), "ram": ram,
          "o_dia": trong, "o": goc, "loi_hl": [], "loi_doc": []}
    if sys.platform != "win32":
        kq["loi_hl"].append("Chỉ hỗ trợ Windows")
    if not g:
        kq["loi_hl"].append("Không thấy card NVIDIA (máy dùng card AMD / Intel hoặc chưa cài driver NVIDIA)")
        kq["loi_doc"].append("Không có card NVIDIA: đọc giọng chạy CPU, rất chậm")
    else:
        if g["vram"] < CAN["vram_hl"] - 0.3:
            kq["loi_hl"].append(f"Card {g['ten']} chỉ có {g['vram']:.0f} GB, cần từ {CAN['vram_hl']} GB để huấn luyện")
        if g["vram"] < CAN["vram_doc"] - 0.3:
            kq["loi_doc"].append(f"Card chỉ có {g['vram']:.0f} GB, cần từ {CAN['vram_doc']} GB để đọc nhanh")
        if (0, 0) < g["cuda"] < CAN["cuda"]:  # (0, 0) = không đọc được số bản, không chặn
            kq["loi_hl"].append(f"Driver NVIDIA cũ (CUDA {g['cuda'][0]}.{g['cuda'][1]}), cần CUDA "
                                f"{CAN['cuda'][0]}.{CAN['cuda'][1]} trở lên: cập nhật driver ở nvidia.com")
    if ram and ram < CAN["ram"] - 1:
        kq["loi_hl"].append(f"RAM {ram:.0f} GB, cần từ {CAN['ram']} GB")
    can_o = 8 if da_cai(thu_muc) else CAN["o_dia"]  # đã cài rồi thì chỉ cần chỗ cho dữ liệu huấn luyện
    if trong < can_o:
        kq["loi_hl"].append(f"Ổ {goc} còn trống {trong:.0f} GB, cần từ {can_o} GB (hoặc đổi thư mục "
                            "OmniVoice sang ổ khác)")
    return kq


# ------------------------------- trạng thái cài -------------------------------
def _env_py(thu_muc: Path) -> Path:
    return Path(thu_muc) / "env" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")


def da_cai(thu_muc: Path) -> bool:
    """Đã cài xong bộ OmniVoice (môi trường + thư viện + tải mô hình)."""
    return (Path(thu_muc) / "da_cai.json").exists() and _env_py(thu_muc).exists()


def ghi_am_dir(thu_muc: Path) -> Path:
    return Path(thu_muc) / "ghi_am"


DUOI_AM = (".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg", ".mp4", ".mov")


def ds_ghi_am(thu_muc: Path) -> list:
    d = ghi_am_dir(thu_muc)
    return sorted(p for p in d.rglob("*") if p.suffix.lower() in DUOI_AM) if d.exists() else []


def tong_phut(files: list) -> float:
    from .video_utils import probe
    tong = 0.0
    for f in files:
        try:
            tong += probe(str(f))["duration"] or 0
        except Exception:
            pass
    return tong / 60


def ten_giong(ten: str) -> str:
    from .san_pham import khong_dau
    s = re.sub(r"[^a-z0-9]+", "_", khong_dau(ten).lower()).strip("_")
    return s or "giong_moi"


# ------------------------------- việc chạy nền -------------------------------
def _log(viec: str) -> Path:
    return VIEC_DIR / f"{viec}.log"


def dang_chay(viec: str) -> bool:
    f = VIEC_DIR / f"{viec}.pid"
    if not f.exists():
        return False
    try:
        pid = int(f.read_text().strip())
    except ValueError:
        return False
    if sys.platform == "win32":
        r = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True,
                           creationflags=_NO_WINDOW)
        return str(pid) in (r.stdout or "")
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def bat_dau(viec: str, *args: str) -> None:
    """Chạy omni_viec.py <viec> <args> nền (không cửa sổ), log ở data\\omni\\<viec>.log."""
    VIEC_DIR.mkdir(parents=True, exist_ok=True)
    py = Path(sys.executable)
    if py.name.lower() == "pythonw.exe":
        py = py.with_name("python.exe")
    log = open(_log(viec), "w", encoding="utf-8")
    p = subprocess.Popen([str(py), "-X", "utf8", "-u", str(Path(__file__).with_name("omni_viec.py")), viec, *args],
                         stdout=log, stderr=subprocess.STDOUT, cwd=str(Path(__file__).resolve().parent.parent),
                         creationflags=_NO_WINDOW | (0x00000200 if sys.platform == "win32" else 0))
    (VIEC_DIR / f"{viec}.pid").write_text(str(p.pid))


def dung(viec: str) -> None:
    f = VIEC_DIR / f"{viec}.pid"
    if not f.exists():
        return
    pid = f.read_text().strip()
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/F", "/T", "/PID", pid], capture_output=True, creationflags=_NO_WINDOW)
    else:
        try:
            os.kill(int(pid), 9)
        except (OSError, ValueError):
            pass
    with open(_log(viec), "a", encoding="utf-8") as g:
        g.write("\n✖ Bác đã dừng. Bấm lại nút để chạy tiếp (bước đã xong thì bỏ qua).\n")


def doc_log(viec: str, n: int = 14) -> list:
    f = _log(viec)
    if not f.exists():
        return []
    return [ln for ln in f.read_text(encoding="utf-8", errors="ignore").splitlines() if ln.strip()][-n:]


def ket_qua(viec: str) -> dict:
    """Dòng KETQUA {...} cuối log (việc xong)."""
    f = _log(viec)
    if not f.exists():
        return {}
    for ln in reversed(f.read_text(encoding="utf-8", errors="ignore").splitlines()):
        if ln.startswith("KETQUA "):
            try:
                return json.loads(ln[7:])
            except ValueError:
                return {}
    return {}
