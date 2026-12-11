# Sonix Auto - Giọng của tôi: chuẩn bị dữ liệu huấn luyện (chạy bằng Python của bộ OmniVoice, có torch + card).
#   <OmniVoice>\env\Scripts\python.exe -I -X utf8 omni_chuan_bi.py --goc goc.wav --out <thư mục dữ liệu>
# Cắt bản ghi âm theo chỗ ngừng nghỉ -> đoạn 2,5-12 giây, Whisper chép lời từng đoạn, loại đoạn ngập ngừng / lặp /
# quá ngắn -> <out>\clips\*.wav + train.jsonl + dev.jsonl. In "XONG" khi xong.
import argparse
import json
import os
import random
import re
import shutil

import numpy as np
import soundfile as sf
import torch
from transformers import pipeline

ap = argparse.ArgumentParser()
ap.add_argument("--goc", required=True)
ap.add_argument("--out", required=True)
a = ap.parse_args()

shutil.rmtree(a.out, ignore_errors=True)
os.makedirs(os.path.join(a.out, "clips"), exist_ok=True)
x, sr = sf.read(a.goc, dtype="float32")
if x.ndim > 1:
    x = x.mean(1)
hop = int(sr * 0.02)
n = len(x) // hop
db = 20 * np.log10(np.sqrt((x[: n * hop].reshape(n, hop) ** 2).mean(1) + 1e-12))
noi = db > np.percentile(db, 30) + 8


def tach(a_, b_, im_toi_thieu):
    out, bd, im = [], None, 0
    for i in range(a_, b_):
        if noi[i]:
            if bd is None:
                bd = i
            im = 0
        elif bd is not None:
            im += 1
            if im >= im_toi_thieu:
                out.append((bd, i - im + 1))
                bd, im = None, 0
    if bd is not None:
        out.append((bd, b_))
    return out


cau = []
for a_, b_ in tach(0, n, 18):  # ngắt câu ở chỗ nghỉ >= 0,36 giây
    if (b_ - a_) * 0.02 <= 12:
        cau.append((a_, b_))
    else:
        cau += [c for c in tach(a_, b_, 10) if (c[1] - c[0]) * 0.02 <= 12]

doan, cur = [], None
for a_, b_ in cau:  # gộp câu liền nhau thành đoạn 3-12 giây
    if cur is None:
        cur = [a_, b_]
    elif (b_ - cur[0]) * 0.02 <= 12 and (a_ - cur[1]) * 0.02 < 1.0 and (cur[1] - cur[0]) * 0.02 < 4:
        cur[1] = b_
    else:
        doan.append(tuple(cur))
        cur = [a_, b_]
if cur:
    doan.append(tuple(cur))
doan = [d for d in doan if 2.5 <= (d[1] - d[0]) * 0.02 <= 12]
print("So doan sau khi cat:", len(doan), "| tong", round(sum(d[1] - d[0] for d in doan) * 0.02 / 60, 1), "phut",
      flush=True)
if len(doan) < 40:
    raise SystemExit("LOI: ban ghi am qua ngan hoac qua on (it hon 40 doan noi ro)")

print("Dang chep loi bang Whisper (lan dau tai mo hinh ~1,6 GB)...", flush=True)
asr = pipeline("automatic-speech-recognition", model="openai/whisper-large-v3-turbo",
               device=0 if torch.cuda.is_available() else -1,
               torch_dtype=torch.float16 if torch.cuda.is_available() else torch.float32)
am = [x[max(0, a_ * hop - int(0.08 * sr)):min(len(x), b_ * hop + int(0.12 * sr))] for a_, b_ in doan]
kq = []
for i in range(0, len(am), 64):
    kq += asr([{"raw": s, "sampling_rate": sr} for s in am[i:i + 64]], batch_size=8,
              generate_kwargs={"language": "vi", "task": "transcribe"})
    print(f"chep loi {min(i + 64, len(am))}/{len(am)}", flush=True)

mau, loai = [], {"ngan": 0, "cham_ngap_ngung": 0, "nhanh_bat_thuong": 0, "lap": 0}
for i, ((a_, b_), s, r) in enumerate(zip(doan, am, kq)):
    t = r["text"].strip()
    dai = len(s) / sr
    tieng = re.findall(r"\w+", t)
    if len(tieng) < 4:
        loai["ngan"] += 1
        continue
    tps = len(tieng) / dai  # số tiếng / giây; nói bình thường 3,5-7
    if tps < 2.8:
        loai["cham_ngap_ngung"] += 1
        continue
    if tps > 8.5:
        loai["nhanh_bat_thuong"] += 1
        continue
    w = [v.lower() for v in tieng]
    if len(w) >= 6 and len(set(w)) / len(w) < 0.45:
        loai["lap"] += 1
        continue
    f = os.path.join(a.out, "clips", "c%04d.wav" % i)
    sf.write(f, s, sr)
    mau.append({"id": "g_%04d" % i, "audio_path": f, "text": t, "language_id": "vi", "dai": round(dai, 2)})

if len(mau) < 30:
    raise SystemExit(f"LOI: chi con {len(mau)} doan dung duoc sau khi loc, can ghi am ro hon / dai hon")
random.seed(1)
random.shuffle(mau)
nd = max(10, len(mau) // 25)
for ten, ds in (("dev", mau[:nd]), ("train", mau[nd:])):
    with open(os.path.join(a.out, ten + ".jsonl"), "w", encoding="utf-8") as f:
        for m in ds:
            f.write(json.dumps({k: v for k, v in m.items() if k != "dai"}, ensure_ascii=False) + "\n")
print("Bi loai:", loai, flush=True)
print("So doan dung duoc:", len(mau), "| tong", round(sum(m["dai"] for m in mau) / 60, 1), "phut | kiem tra", nd,
      flush=True)
print("XONG", flush=True)
