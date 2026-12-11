# Sonix Auto - Giọng của tôi: đóng gói giọng sau huấn luyện (chạy bằng Python của bộ OmniVoice).
#   <OmniVoice>\env\Scripts\python.exe -I -X utf8 omni_xuat.py --ket-qua <ket_qua> --dev dev.jsonl --out <giọng>
# Lấy mốc huấn luyện cuối -> <giọng>\lora\, tạo mẫu giọng giong.pt từ 1 đoạn sạch ~8 giây, đọc thử thu.wav.
import argparse
import glob
import json
import os
import shutil

import soundfile as sf
import torch
from omnivoice import OmniVoice, VoiceClonePrompt  # noqa: F401
from omnivoice.utils.lora import load_lora_adapter

ap = argparse.ArgumentParser()
ap.add_argument("--ket-qua", required=True)
ap.add_argument("--dev", required=True)
ap.add_argument("--out", required=True)
a = ap.parse_args()

moc = sorted(glob.glob(os.path.join(a.ket_qua, "checkpoint-*")), key=lambda p: int(p.rsplit("-", 1)[1]))
if not moc:
    raise SystemExit("LOI: khong thay ket qua huan luyen (checkpoint-*)")
ck = moc[-1]
print("Moc huan luyen:", os.path.basename(ck), flush=True)
lora = os.path.join(a.out, "lora")
shutil.rmtree(lora, ignore_errors=True)
os.makedirs(lora)
for f in os.listdir(ck):  # bỏ file chỉ dùng để huấn luyện tiếp (nặng, không cần khi đọc)
    if f in ("optimizer.bin", "scheduler.bin") or f.startswith("random_states"):
        continue
    src = os.path.join(ck, f)
    (shutil.copytree if os.path.isdir(src) else shutil.copy2)(src, os.path.join(lora, f))

dev = [json.loads(ln) for ln in open(a.dev, encoding="utf-8") if ln.strip()]
dev = sorted(dev, key=lambda r: abs(sf.info(r["audio_path"]).duration - 8.5))
mau = dev[0]
cuda = torch.cuda.is_available()
m = OmniVoice.from_pretrained("k2-fsa/OmniVoice", device_map="cuda:0" if cuda else "cpu",
                              dtype=torch.float16 if cuda else torch.float32)
m = load_lora_adapter(m, lora)
p = m.create_voice_clone_prompt(ref_audio=mau["audio_path"], ref_text=mau["text"])
p.save(os.path.join(a.out, "giong.pt"))
shutil.copy2(mau["audio_path"], os.path.join(a.out, "mau.wav"))
with open(os.path.join(a.out, "mau.txt"), "w", encoding="utf-8") as f:
    f.write(mau["text"])
torch.manual_seed(7)
am = m.generate(text="Dạ em chào các bác, hôm nay em chia sẻ cho các bác cách chăm cây sau thu hoạch cho rễ khỏe, "
                     "lá xanh, cây hồi phục nhanh.", language="vi", voice_clone_prompt=p)
sf.write(os.path.join(a.out, "thu.wav"), am[0], 24000)
print("XONG", flush=True)
