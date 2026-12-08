# Sonix Auto - Giọng của tôi: đọc lời bằng giọng chủ kênh đã huấn luyện (OmniVoice + LoRA).
# File này KHÔNG chạy trong app: app gọi nó bằng Python của bộ OmniVoice (thư mục riêng, có torch + card đồ họa):
#   <OmniVoice>\env\Scripts\python.exe -I -X utf8 giong_cua_toi_doc.py --giong <OmniVoice>\giong_son
#       --text-file loi.txt --out giong.wav [--speed 1.0]
# Đọc từng câu (theo lô 4 câu) để không bị nuốt câu như khi đọc cả đoạn dài; câu tốc độ bất thường thì đọc lại.
# Dòng cuối in ra: KETQUA {"path":..., "duration":..., "cau":[{"text","start","end"}]}
import argparse
import json
import os
import re
import time

GS = ""

# ---------- đổi số thành chữ ----------
CS = ["không", "một", "hai", "ba", "bốn", "năm", "sáu", "bảy", "tám", "chín"]


def _ba_so(n, day_du):
    tr, ch, dv = n // 100, n // 10 % 10, n % 10
    out = []
    if tr or day_du:
        out += [CS[tr], "trăm"]
    if ch == 0:
        if dv and (tr or day_du):
            out.append("linh")
    elif ch == 1:
        out.append("mười")
    else:
        out += [CS[ch], "mươi"]
    if dv:
        if dv == 5 and ch:
            out.append("lăm")
        elif dv == 1 and ch > 1:
            out.append("mốt")
        else:
            out.append(CS[dv])
    return out


def doc_so(n):
    if n == 0:
        return "không"
    nhom = []
    while n:
        nhom.append(n % 1000)
        n //= 1000
    ten = ["", "nghìn", "triệu", "tỷ"]
    out = []
    for i in range(len(nhom) - 1, -1, -1):
        g = nhom[i]
        if g == 0:
            continue
        out += _ba_so(g, i < len(nhom) - 1)
        if 0 < i < 4:
            out.append(ten[i])
    return " ".join(out)


DV = {"kg": "ký", "g": "gam", "gr": "gam", "ml": "mi li", "l": "lít", "lit": "lít", "ha": "héc ta",
      "m": "mét", "cm": "xen ti mét", "mm": "mi li mét", "k": "nghìn", "tr": "triệu", "đ": "đồng",
      "%": "phần trăm", "h": "giờ", "kgs": "ký"}


def chuan_hoa(s):
    s = s.replace(" ", " ")
    s = re.sub(r"(?<=\d)\.(?=\d{3}(?!\d))", "", s)        # 10.000 -> 10000

    def so_don_vi(m):
        n, le, dv = m.group(1), m.group(2), (m.group(3) or "")
        chu = doc_so(int(n)) if len(n) < 13 else " ".join(CS[int(c)] for c in n)
        if le:
            chu += " phẩy " + (doc_so(int(le)) if len(le) == 1 or le[0] != "0" else
                               " ".join(CS[int(c)] for c in le))
        dvl = dv.lower()
        return chu + (" " + DV[dvl] if dvl in DV else "")
    s = re.sub(r"(?<![A-Za-zÀ-ỹ\d])(\d+)(?:[,.](\d+))?\s*(kgs|kg|gr|ml|lit|mm|cm|ha|tr|g|l|m|k|đ|h|%)?"
               r"(?![A-Za-zÀ-ỹ\d])", so_don_vi, s)
    s = s.replace("&", " và ").replace("+", " cộng ")
    return re.sub(r"\s+", " ", s).strip()


# ---------- tách câu ----------
def am_tiet(s):
    return len(re.findall(r"\w+", s))


def tach_cau(loi, toi_da=28):
    cau = [c.strip() for c in re.split(r"(?<=[.!?…])\s+|\n+", loi) if c.strip()]
    out = []
    for c in cau:
        if am_tiet(c) <= toi_da:
            out.append(c)
            continue
        cur = ""          # câu quá dài -> cắt ở dấu phẩy
        for p in re.split(r"(?<=[,;:])\s+", c):
            if cur and am_tiet(cur + " " + p) > toi_da:
                out.append(cur)
                cur = p
            else:
                cur = (cur + " " + p).strip()
        if cur:
            out.append(cur)
    gop = []          # câu quá ngắn (<5 chữ) gộp với câu sau cho tự nhiên
    for c in out:
        if gop and am_tiet(gop[-1]) < 5 and am_tiet(gop[-1] + " " + c) <= toi_da:
            gop[-1] = gop[-1] + " " + c
        else:
            gop.append(c)
    return gop


# ---------- đọc ----------
_model = None
_prompt = None


def nap():
    global _model, _prompt
    if _model is None:
        import torch
        from omnivoice import OmniVoice
        from omnivoice.models.omnivoice import VoiceClonePrompt
        from omnivoice.utils.lora import load_lora_adapter
        _model = OmniVoice.from_pretrained("k2-fsa/OmniVoice", device_map="cuda:0", dtype=torch.float16)
        _model = load_lora_adapter(_model, os.path.join(GS, "lora"))
        _prompt = VoiceClonePrompt.load(os.path.join(GS, "giong_son.pt"))
    return _model, _prompt


def doc_cau(c, speed=1.0, log=print):
    import torch
    m, p = nap()
    n = am_tiet(c)
    best = None
    for lan in range(3):
        torch.manual_seed(7 + lan * 101)
        a = m.generate(text=c, language="vi", voice_clone_prompt=p, speed=speed)[0]
        toc = n / max(len(a) / 24000, 0.1) * speed          # âm tiết/giây (quy về tốc độ 1.0)
        if best is None or abs(toc - 4.3) < best[1]:
            best = (a, abs(toc - 4.3))
        if 2.2 <= toc <= 6.8:
            break
        log("  doc lai (lan %d): %.1f am tiet/giay - %s" % (lan + 1, toc, c[:40]))
    return best[0]


def doc_lo(cau, speed=1.0, log=print, lo=4):
    """Đọc nhiều câu cùng lúc (nhanh hơn), câu nào tốc độ bất thường thì đọc lại riêng."""
    import torch
    m, p = nap()
    kq = []
    for i in range(0, len(cau), lo):
        nhom = cau[i:i + lo]
        torch.manual_seed(7)
        try:
            auds = m.generate(text=nhom, language=["vi"] * len(nhom), voice_clone_prompt=[p] * len(nhom),
                              speed=speed)
        except torch.cuda.OutOfMemoryError:
            torch.cuda.empty_cache()
            auds = [None] * len(nhom)
        for c, a in zip(nhom, auds):
            if a is not None:
                toc = am_tiet(c) / max(len(a) / 24000, 0.1) * speed
                if not 2.2 <= toc <= 6.8:
                    log("  doc lai: %.1f am tiet/giay - %s" % (toc, c[:40]))
                    a = None
            kq.append(a if a is not None else doc_cau(c, speed, log))
            log("  cau %d/%d xong" % (len(kq), len(cau)))
    return kq


def doc(loi, out, speed=1.0, log=print):
    import numpy as np
    import soundfile as sf
    cau = tach_cau(chuan_hoa(loi))
    if not cau:
        raise ValueError("Lời đọc trống")
    sr = 24000
    nghi = np.zeros(int(sr * 0.22), dtype=np.float32)
    phan, moc, t = [], [], 0.0
    giong = doc_lo(cau, speed, log)
    for i, c in enumerate(cau):
        a = np.asarray(giong[i], dtype=np.float32)
        nguong = 0.01 * max(1e-6, float(np.abs(a).max()))      # bỏ khoảng lặng thừa đầu/cuối câu
        idx = np.where(np.abs(a) > nguong)[0]
        if len(idx):
            a = a[max(0, idx[0] - int(sr * 0.05)): idx[-1] + int(sr * 0.08)]
        phan.append(a)
        moc.append({"text": c, "start": round(t, 3), "end": round(t + len(a) / sr, 3)})
        t += len(a) / sr
        if i < len(cau) - 1:
            g = nghi if not c.endswith(",") else nghi[: len(nghi) // 2]
            phan.append(g)
            t += len(g) / sr
    wav = np.concatenate(phan)
    wav = wav / max(1e-6, float(np.abs(wav).max())) * 0.89      # chuẩn âm lượng
    sf.write(out, wav, sr)
    return {"path": out, "duration": round(len(wav) / sr, 3), "cau": moc}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--giong", required=True, help="thư mục giọng: có lora\\ và giong_son.pt")
    ap.add_argument("--text-file", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--speed", type=float, default=1.0)
    a = ap.parse_args()
    GS = a.giong
    t0 = time.time()
    with open(a.text_file, encoding="utf-8") as f:
        loi = f.read()
    kq = doc(loi, a.out, a.speed, log=lambda s: print(s, flush=True))
    print("mat %.1f giay" % (time.time() - t0), flush=True)
    print("KETQUA " + json.dumps(kq, ensure_ascii=False), flush=True)
