# Sonix Auto - Giọng của tôi: việc chạy nền (app gọi bằng Python của app, không cửa sổ, log ở data\omni\).
#   python -X utf8 core\omni_viec.py cai <thư mục OmniVoice>
#   python -X utf8 core\omni_viec.py huan_luyen <thư mục OmniVoice> <tên giọng>
# Chạy lại được: bước nào xong rồi thì bỏ qua. Dòng cuối: KETQUA {...} khi xong.
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

GOC = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(GOC))
CORE = GOC / "core"
NO_WIN = 0x08000000 if sys.platform == "win32" else 0
OMNI_ZIP = "https://github.com/k2-fsa/OmniVoice/archive/4d5ed0f0621507e8aebd4560bde316549e85c553.zip"
TORCH = ["torch==2.8.0+cu128", "torchaudio==2.8.0+cu128"]
TORCH_INDEX = "https://download.pytorch.org/whl/cu128"
MO_HINH = ["k2-fsa/OmniVoice", "Qwen/Qwen3-0.6B", "openai/whisper-large-v3-turbo"]

LORA = {
    "llm_name_or_path": "Qwen/Qwen3-0.6B", "audio_vocab_size": 1025, "audio_mask_id": 1024, "num_audio_codebook": 8,
    "audio_codebook_weights": [8, 8, 6, 6, 4, 4, 2, 2], "drop_cond_ratio": 0.1, "prompt_ratio_range": [0.0, 0.3],
    "mask_ratio_range": [0.0, 1.0], "language_ratio": 0.8, "use_pinyin_ratio": 0.0, "instruct_ratio": 0.0,
    "only_instruct_ratio": 0.0, "resume_from_checkpoint": None, "init_from_checkpoint": "k2-fsa/OmniVoice",
    "use_lora": True, "lora_r": 16, "lora_alpha": 32, "lora_dropout": 0.05, "lora_bias": "none",
    "lora_target_modules": ["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"],
    "lora_modules_to_save": ["audio_embeddings", "audio_heads"], "learning_rate": 1e-4, "weight_decay": 0.01,
    "max_grad_norm": 1.0, "steps": 1500, "seed": 42, "warmup_type": "ratio", "warmup_ratio": 0.03,
    "warmup_steps": 0, "attn_implementation": "sdpa", "max_sample_tokens": 2000, "min_sample_tokens": 50,
    "max_batch_size": 4, "batch_tokens": 1024, "gradient_accumulation_steps": 4, "num_workers": 0,
    "mixed_precision": "bf16", "allow_tf32": True, "logging_steps": 25, "eval_steps": 250, "save_steps": 250,
    "keep_last_n_checkpoints": -1}


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def env_py(d: Path) -> Path:
    return d / "env" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")


def moi_truong():
    e = dict(os.environ, USE_HUB_KERNELS="NO", PYTHONUTF8="1", PYTHONIOENCODING="utf-8",
             HF_HUB_DISABLE_SYMLINKS_WARNING="1")
    for k in ("PYTHONPATH", "PYTHONHOME", "HF_HUB_OFFLINE"):
        e.pop(k, None)
    return e


def chay(cmd, cwd, buoc):
    """Chạy lệnh, in log từng dòng; lỗi thì dừng hẳn với lời nhắn dễ hiểu."""
    log(f"▶ {buoc}")
    p = subprocess.Popen([str(c) for c in cmd], cwd=str(cwd), env=moi_truong(), stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="ignore", creationflags=NO_WIN)
    duoi = []
    for ln in p.stdout:
        ln = ln.rstrip()
        if not ln:
            continue
        duoi = (duoi + [ln])[-6:]
        if ("%" in ln and "|" in ln) or ln.startswith(("  Downloading", "Downloading", "Collecting")):
            print("   " + ln[-150:], flush=True)  # thanh tải / tiến độ
        elif not ln.startswith(("  ", "Requirement already")):
            print("   " + ln[:200], flush=True)
    p.wait()
    if p.returncode:
        log(f"✖ LỖI ở bước «{buoc}» (mã {p.returncode}): " + " | ".join(duoi)[-500:])
        sys.exit(1)


# ------------------------------- cài -------------------------------
def cai(d: Path):
    from core import omni_cai
    d.mkdir(parents=True, exist_ok=True)
    may = omni_cai.kiem_tra_may(d)
    log(f"Máy: card {may['gpu'] or 'KHÔNG có NVIDIA'} {may['vram']:.0f} GB · RAM {may['ram']:.0f} GB · "
        f"ổ {may['o']} trống {may['o_dia']:.0f} GB")
    if may["loi_hl"]:
        log("✖ Máy chưa đủ cấu hình để cài: " + "; ".join(may["loi_hl"]))
        sys.exit(1)
    py = Path(sys.executable)
    if not env_py(d).exists():
        chay([py, "-m", "venv", d / "env"], d, "Tạo môi trường Python riêng cho OmniVoice")
    e = env_py(d)
    chay([e, "-m", "pip", "install", "--upgrade", "pip"], d, "Cập nhật pip")
    chay([e, "-m", "pip", "install", *TORCH, "--index-url", TORCH_INDEX], d,
         "Tải PyTorch bản card NVIDIA (~3,5 GB, lâu nhất: 5-30 phút tùy mạng)")
    chay([e, "-m", "pip", "install", f"omnivoice @ {OMNI_ZIP}", "peft"], d, "Cài OmniVoice + thư viện huấn luyện")
    chay([e, "-c", "from huggingface_hub import snapshot_download as s\n"
                   f"for m in {MO_HINH!r}:\n    print('tai', m, flush=True); s(m)"], d,
         "Tải mô hình giọng (OmniVoice, Qwen, Whisper ~4 GB)")
    chay([e, "-c", "import torch, omnivoice; assert torch.cuda.is_available(), 'torch khong thay card NVIDIA'; "
                   "print('card:', torch.cuda.get_device_name(0))"], d, "Kiểm tra OmniVoice chạy được trên card")
    shutil.copy2(CORE / "giong_cua_toi_doc.py", d / "giong_cua_toi_doc.py")
    (d / "da_cai.json").write_text(json.dumps({"luc": time.strftime("%Y-%m-%d %H:%M"), "gpu": may["gpu"]},
                                              ensure_ascii=False), encoding="utf-8")
    log("✔ Cài xong OmniVoice. Bước tiếp: huấn luyện giọng mới hoặc gắn giọng có sẵn.")
    print("KETQUA " + json.dumps({"cai": str(d)}, ensure_ascii=False), flush=True)


# ------------------------------- huấn luyện -------------------------------
def huan_luyen(d: Path, ten: str):
    from core import omni_cai
    from core.video_utils import _ffmpeg
    if not omni_cai.da_cai(d):
        log("✖ Chưa cài OmniVoice: bấm Cài trước")
        sys.exit(1)
    e = env_py(d)
    hl = d / f"hl_{ten}"
    hl.mkdir(parents=True, exist_ok=True)
    files = omni_cai.ds_ghi_am(d)
    if not files:
        log(f"✖ Chưa có file ghi âm trong {omni_cai.ghi_am_dir(d)}")
        sys.exit(1)
    phut = omni_cai.tong_phut(files)
    log(f"Dữ liệu: {len(files)} file, tổng {phut:.0f} phút")
    if phut < 15:
        log("✖ Cần ít nhất 15 phút giọng nói (khuyên 30-60 phút)")
        sys.exit(1)

    goc = hl / "goc.wav"
    if not goc.exists():
        ds = hl / "ds.txt"
        ds.write_text("".join(f"file '{str(f).replace(chr(39), chr(39) + chr(92) + chr(39) + chr(39))}'\n"
                              for f in files), encoding="utf-8")
        chay([_ffmpeg(), "-y", "-hide_banner", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", ds,
              "-vn", "-ac", "1", "-ar", "24000", goc.with_suffix(".tam.wav")], hl, "Ghép các file ghi âm thành 1 file")
        goc.with_suffix(".tam.wav").replace(goc)

    dl = hl / "du_lieu"
    if not (dl / "train.jsonl").exists():
        chay([e, "-I", "-X", "utf8", "-u", CORE / "omni_chuan_bi.py", "--goc", goc, "--out", dl], d,
             "Cắt câu + Whisper chép lời từng câu (10-20 phút)")
    for s in ("train", "dev"):
        lst = dl / "tokens" / s / "data.lst"
        if lst.exists():
            continue
        shutil.rmtree(dl / "tokens" / s, ignore_errors=True)
        chay([e, "-m", "omnivoice.scripts.extract_audio_tokens", "--input_jsonl", dl / f"{s}.jsonl",
              "--tar_output_pattern", f"{(dl / 'tokens' / s).as_posix()}/audios/shard-%06d.tar",
              "--jsonl_output_pattern", f"{(dl / 'tokens' / s).as_posix()}/txts/shard-%06d.jsonl",
              "--nj_per_gpu", "1", "--loader_workers", "0", "--min_num_shards", "1", "--skip_errors"], d,
             f"Tách mã âm thanh ({'huấn luyện' if s == 'train' else 'kiểm tra'})")

    buoc = 1000 if phut < 25 else 1500
    kq = hl / "ket_qua"
    if not (kq / f"checkpoint-{buoc}").exists():
        (hl / "data.json").write_text(json.dumps({s: [{"manifest_path": [(dl / "tokens" / s / "data.lst").as_posix()]}]
                                                  for s in ("train", "dev")}), encoding="utf-8")
        cfg = dict(LORA, steps=buoc)
        moc = sorted(kq.glob("checkpoint-*"), key=lambda p: int(p.name.rsplit("-", 1)[1])) if kq.exists() else []
        if moc:
            cfg["resume_from_checkpoint"] = str(moc[-1])  # máy tắt giữa chừng: học tiếp từ mốc đã lưu
            log(f"Học tiếp từ {moc[-1].name}")
        (hl / "train_lora.json").write_text(json.dumps(cfg, indent=1), encoding="utf-8")
        chay([e, "-m", "accelerate.commands.launch", "--num_processes", "1", "--num_machines", "1",
              "--mixed_precision", "bf16", "--dynamo_backend", "no", "-m", "omnivoice.cli.train",
              "--train_config", hl / "train_lora.json", "--data_config", hl / "data.json", "--output_dir", kq], d,
             f"Huấn luyện giọng ({buoc} bước, khoảng 1-2 giờ trên card 6 GB; máy chạy nóng là bình thường)")

    out = d / f"giong_{ten}"
    chay([e, "-I", "-X", "utf8", "-u", CORE / "omni_xuat.py", "--ket-qua", kq, "--dev", dl / "dev.jsonl",
          "--out", out], d, "Đóng gói giọng + đọc thử")
    log(f"✔ Huấn luyện xong giọng «{ten}»: {out}. Bấm «Dùng giọng này» rồi Nghe thử.")
    print("KETQUA " + json.dumps({"giong": str(out)}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    viec, thu = sys.argv[1], Path(sys.argv[2])
    try:
        if viec == "cai":
            cai(thu)
        elif viec == "huan_luyen":
            huan_luyen(thu, sys.argv[3])
    except SystemExit:
        raise
    except Exception as ex:
        log(f"✖ LỖI: {ex}")
        sys.exit(1)
