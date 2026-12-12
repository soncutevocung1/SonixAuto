"""GIAO DIỆN Sonix Auto — chạy bằng Sonix Auto.exe (hoặc 2_MO_SonixAuto.bat)"""
import io
from html import escape as html_escape
import json
import os
import subprocess
import sys
import time
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

sys.path.insert(0, str(Path(__file__).resolve().parent))

# Máy chủ giao diện chạy lâu nên giữ bản cũ của các file giao diện trong bộ nhớ: file nào vừa đổi trên đĩa thì nạp lại
# (để cập nhật xong không phải tắt hẳn tool mới thấy giao diện mới).
import importlib  # noqa: E402
_UI_MODS = ("ui", "home_ui", "tong_quan", "tg_ui", "fb_parse", "fb_nick", "fb_inbox_ai", "fb_post", "fb_nhom", "fb_ui", "vq", "vq_ui", "edit_ui", "lich")  # file nào dùng file nào thì đứng sau
_mt = sys.modules.setdefault("_sx_mtimes", type(sys)("_sx_mtimes"))
for _m in _UI_MODS:
    _name = "core." + _m
    _f = Path(__file__).resolve().parent / "core" / (_m + ".py")
    try:
        _t = _f.stat().st_mtime
    except OSError:
        continue
    if _name in sys.modules and getattr(_mt, _m, None) != _t:  # lần đầu thấy (máy chủ chạy từ trước) cũng nạp lại
        try:
            importlib.reload(sys.modules[_name])
        except Exception:
            pass
    setattr(_mt, _m, _t)

from core import va_loi  # noqa: E402,F401  (vá lỗi 'Internal Server Error' của máy chủ giao diện)

from core import analyze as ana  # noqa: E402
from core import caption as cap  # noqa: E402
from core import channels as chs  # noqa: E402
from core import db, facebook  # noqa: E402
from core import products as prod  # noqa: E402
from core import schedule as sch  # noqa: E402
from core.config import (ai_key, channel_plan, post_now, NO_AI_LABEL, APP_NAME, BASE_DIR, DATA_DIR, DEBUG_DIR, FOLDER_ERR, FOLDER_MUSIC,  # noqa: E402
                         FOLDER_TODO, HEARTBEAT_FILE, MODELS, NO_AI, REF_DIR, RUNNER_LOG, SOUNDS_DIR,
                         VIDEO_EXTS, load_settings, profile_dir, save_settings, slug)
from core import desktop  # noqa: E402
from core.video_utils import make_preview  # noqa: E402
from core.tiktok import chrome_exe, is_busy  # noqa: E402
import threading  # noqa: E402
from core import worker  # noqa: E402
from core import sounds as snd  # noqa: E402
from core import covers as cov  # noqa: E402
from core import lich, stats, ui  # noqa: E402
from core import updater as upd  # noqa: E402
from collections import Counter  # noqa: E402
from datetime import date  # noqa: E402

st.set_page_config(page_title=ui.APP_TITLE, layout="wide", initial_sidebar_state="collapsed",
                   page_icon=str(ui.AVATAR) if ui.AVATAR.exists() else None)
st.session_state["_lan_chay"] = st.session_state.get("_lan_chay", 0) + 1  # số lần vẽ trang: ô nhập biết lần trước mình có trên màn hình không
db.init_db()
stats.init()
worker.start()  # luồng phân tích ngầm


@st.cache_resource(show_spinner=False)
def _sua_duong_dan_1_lan():
    """Bản 2.5.0 đổi tên thư mục SonixDangVideo -> Sonix Auto nhưng chưa sửa đường dẫn trong hàng chờ: sửa 1 lần."""
    try:
        return upd.sua_duong_dan_cu()
    except Exception:
        return 0


_sua_duong_dan_1_lan()
S = load_settings()
if not st.session_state.get("_thu_muc_ok"):  # tự tạo thư mục còn thiếu (TikTok, Shopee, YouTube, Facebook, REUP DOUYIN)
    st.session_state["_thu_muc_ok"] = True
    try:
        from core import thu_muc as _tm
        _tm.tao_tat_ca(S)
    except Exception:
        pass
if not S.get("_mig_headless"):  # bản 2.4: đăng chạy ẩn mặc định (bật hiện trình duyệt ở tab Hàng chờ khi cần)
    S["tt_headless"], S["_mig_headless"] = True, 1
    save_settings(S)
st.markdown(ui.css(S, getattr(getattr(st.context, "theme", None), "type", None)), unsafe_allow_html=True)
FMT = db.TIME_FMT
VIS = {"public": "Mọi người", "friends": "Bạn bè", "private": "Chỉ mình tôi (đăng thử)"}
DISC = {"own_brand": "Thương hiệu của bạn", "branded": "Nội dung định hướng thương hiệu",
        "none": "Không khai báo"}
ITEMS = {it["key"]: it for it in S.get("items", [])}

# ---------- mở từ điện thoại / máy khác: phải bật cho phép + nhập mã PIN ----------
_ip = getattr(st.context, "ip_address", None)
if _ip not in (None, "", "127.0.0.1", "::1", "localhost"):
    if not S.get("lan_access"):
        st.error("Tool đang tắt chế độ mở từ máy khác. Bật ở Cài đặt trên máy tính chạy tool.")
        st.stop()
    if S.get("app_pin") and not st.session_state.get("pin_ok"):
        st.title(f"{APP_NAME}")
        _pin = st.text_input("Nhập mã PIN để mở tool", type="password")
        if _pin and _pin == S["app_pin"]:
            st.session_state["pin_ok"] = True
            st.rerun()
        elif _pin:
            st.error("Sai mã PIN")
        st.stop()



# =============================== tiện ích ===============================
def spawn(args=()):
    """Chạy bộ đăng / việc phụ ở chế độ ẩn (không bật cửa sổ đen)."""
    from core.config import LOG_DIR
    out = subprocess.DEVNULL
    if args:  # việc phụ (vd nút Đồng bộ Trưng bày bấm mà không chạy): ghi lỗi khởi động để còn biết vì sao
        try:
            LOG_DIR.mkdir(parents=True, exist_ok=True)
            out = open(LOG_DIR / "viec_phu.log", "a", encoding="utf-8")
            out.write(f"\n=== {time.strftime('%d/%m %H:%M:%S')} {' '.join(map(str, args))}\n")
            out.flush()
        except Exception:
            out = subprocess.DEVNULL
    subprocess.Popen([sys.executable, str(BASE_DIR / "runner.py"), *args], cwd=str(BASE_DIR), env=desktop.env(),
                     creationflags=desktop.no_window_flags(), stdout=out, stderr=out)
    if out is not subprocess.DEVNULL:
        out.close()


def shutdown_all():
    desktop.stop_all()
    threading.Timer(2.0, lambda: os._exit(0)).start()


def runner_alive():
    try:
        return time.time() - float(HEARTBEAT_FILE.read_text()) < 90
    except Exception:
        return False


def pick_folder(title="Chọn thư mục"):
    code = ("import tkinter as tk\nfrom tkinter import filedialog\nr=tk.Tk();r.withdraw();r.attributes('-topmost',True)\n"
            f"print(filedialog.askdirectory(title={title!r}))")
    try:
        return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=600,
                              encoding="utf-8").stdout.strip()
    except Exception:
        return ""


def open_folder(path):
    try:
        if sys.platform == "win32":
            os.startfile(path)  # noqa
        else:
            subprocess.Popen(["xdg-open" if sys.platform.startswith("linux") else "open", path])
    except Exception as e:
        st.error(f"Không mở được thư mục: {e}")


def blocked():
    d = DATA_DIR / "blocked"
    out = {}
    if d.exists():
        for f in d.glob("*.txt"):
            a = f.read_text(encoding="utf-8").split("\n", 1)
            out[a[0]] = (a[1] if len(a) > 1 else "", f)
    return out


def favorites(channel):
    f = SOUNDS_DIR / slug(channel) / "favorites.json"
    try:
        return json.loads(f.read_text(encoding="utf-8")) if f.exists() else []
    except Exception:
        return []


def conf_badge(c, item_key, reviewed=0):
    what0 = ITEMS.get(item_key, {}).get("name", "Không có sản phẩm (video kiến thức)") if item_key else \
        "Không có sản phẩm (video kiến thức)"
    if reviewed:
        return f"<span class='sx-cdot g'></span><span class='conf-g'>Bác đã kiểm tra</span> · <b>{what0}</b>"
    if c >= 80:
        cls, ic = "conf-g", "<span class='sx-cdot g'></span>"
    elif c >= 60:
        cls, ic = "conf-y", "<span class='sx-cdot y'></span>"
    else:
        cls, ic = "conf-r", "<span class='sx-cdot r'></span>"
    what = ITEMS.get(item_key, {}).get("name", "Không có sản phẩm (video kiến thức)") if item_key else \
        "Không có sản phẩm (video kiến thức)"
    return f"{ic}<span class='{cls}'>{c}%</span> · <b>{what}</b>"


def needs_check(j):
    return int(j.get("confidence") or 0) < 60 and not int(j.get("reviewed") or 0)


def discard_cb(jid, reason="Bỏ khi duyệt (không nhận diện được / bác chọn bỏ)"):
    """Chuyển video vào VIDEO LỖI (kèm ghi chú) và bỏ khỏi danh sách duyệt."""
    j = db.get_job(jid)
    if j:
        new = chs.move_to(j["video_path"], ROOT, j["channel"], FOLDER_ERR)
        chs.write_error_note(new, reason)
        db.delete_jobs([jid])
        _don_sau_khi_bo(j["channel"])
    forget(jid)
    st.session_state.pop(k("sel", jid), None)


def _don_sau_khi_bo(channel):
    """Bỏ / xoá video khỏi lịch -> dồn các video chờ duyệt còn lại lên lấp chỗ trống (đủ số video/ngày)."""
    try:
        from core import lich as _l
        if _l.don_lich(S, channel):
            for j in db.list_jobs(["draft"], "tiktok", channel):
                forget(j["id"], ("d", "t"))
    except Exception:
        pass


def default_model():
    return S.get("ai_model") if S.get("ai_model") in MODELS and ai_key(S, S.get("ai_model")) else NO_AI


def reanalyze_cb(jid):
    db.update_job(jid, status="analyzing", ai_model=default_model(), ai_note="", cover_by_user=0)
    worker.start()
    forget(jid)


def golden_tag(ts):
    try:
        return " <span class='gold'>GIỜ VÀNG</span>" if sch.is_golden(datetime.strptime(ts, FMT),
                                                                         S["golden_hours"]) else ""
    except Exception:
        return ""


def make_shortcut(channel):
    return desktop.channel_shortcut(channel, profile_dir(S, channel), chrome_exe())


# ---------- trạng thái ô nhập của từng video ----------
FIELDS = ("it", "pr", "cart", "cap", "tag", "d", "t", "mu", "vis", "rev", "ka")


def k(f, jid):
    return f"{f}_{jid}"


def forget(jid, fields=FIELDS):
    for f in fields:
        st.session_state.pop(k(f, jid), None)


def auto_music_opts():
    """Các lựa chọn nhạc tự động (TikTok tự chọn bài lúc đăng)."""
    from core.tiktok import AUTO_MUSIC
    opts = {f"auto::{kk}": v for kk, v in AUTO_MUSIC.items()}
    for kw in S.get("music_keywords", []):
        if kw.strip():
            opts[f"auto::search:{kw.strip()}"] = f"Tự động: tìm nhạc «{kw.strip()}»"
    return opts


def music_value(j):
    if j.get("music_mode") == "auto" and j.get("music_ref"):
        return "auto::" + j["music_ref"]
    if j.get("music_mode") == "tiktok" and j.get("music_ref"):
        return "tiktok::" + j["music_ref"]
    if j.get("music_mode") == "local" and j.get("music_ref"):
        return "local::" + j["music_ref"]
    return "none"


def init_state(j):
    jid = j["id"]
    ss = st.session_state
    when = datetime.strptime(j["scheduled_at"], FMT) if j.get("scheduled_at") else \
        sch.round5(datetime.now() + timedelta(minutes=30))
    vals = {"it": j.get("item_key") or "", "pr": [p["id"] for p in j["products"]], "cart": j.get("cart_name") or "",
            "cap": j.get("caption") or "", "tag": j.get("hashtags") or "", "d": when.date(), "t": when.time(),
            "mu": music_value(j), "vis": j.get("visibility") or "public", "rev": bool(j.get("reviewed")),
            "ka": j.get("keep_audio") is None or int(j.get("keep_audio")) == 1}
    for f, v in vals.items():
        if k(f, jid) not in ss:
            ss[k(f, jid)] = v


def quiet_cb(fn):
    """Lệnh lưu chạy khi ô nhập của video đã biến mất (video vừa xác nhận / bỏ / phân tích lại) thì bỏ qua,
    không hiện lỗi đỏ."""
    import functools

    @functools.wraps(fn)
    def run(*a, **kw):
        try:
            return fn(*a, **kw)
        except KeyError:
            return None
    return run


@quiet_cb
def save(jid, field, f, conv=lambda v: v):
    db.update_job(jid, **{field: conv(st.session_state[k(f, jid)])})


@quiet_cb
def save_products(jid, channel):
    names = {p["id"]: p.get("name", "") for p in prod.load_showcase(channel)["products"]}
    products = [{"id": i, "name": names.get(i, "")} for i in st.session_state[k("pr", jid)]]
    upd = {"products": products}
    key = prod.item_for(S, channel, products)  # đổi giỏ -> sản phẩm của video đổi theo (ảnh bìa, âm thanh theo đó)
    if key:
        upd["item_key"] = key
    db.update_job(jid, **upd)
    if key:
        forget(jid, ("it",))


@quiet_cb
def toggle_product(jid, channel, pid):
    """Bấm vào thẻ sản phẩm: gắn mã đó (bấm lại thì bỏ). Đổi sản phẩm của video theo giỏ."""
    j = db.get_job(jid) or {}
    names = {p["id"]: p.get("name", "") for p in prod.load_showcase(channel)["products"]}
    cur = [p["id"] for p in (j.get("products") or [])]
    cur = [x for x in cur if x != pid] if pid in cur else cur + [pid]
    products = [{"id": i, "name": names.get(i, "")} for i in cur]
    upd = {"products": products}
    key = prod.item_for(S, channel, products)
    if key:
        upd["item_key"] = key
    db.update_job(jid, **upd)
    forget(jid, ("pr", "it"))


@quiet_cb
def pick_shop(jid, channel, item_key, shop):
    """Gắn mã theo shop: 1 shop hoặc 'all' (mỗi shop 1 mã)."""
    products = prod.pick_by_shop(S, channel, item_key, shop)
    if products:
        db.update_job(jid, products=products)
        forget(jid, ("pr",))
    else:
        st.toast(f"Shop «{shop}» chưa có mã nào khớp sản phẩm này. Ghi shop cho sản phẩm ở tab Kênh & sản phẩm.")


@quiet_cb
def save_item(jid, channel):
    key = st.session_state[k("it", jid)]
    products, cart = prod.resolve(S, channel, key)
    db.update_job(jid, item_key=key, products=products, cart_name=cart, reviewed=1)
    forget(jid, ("pr", "cart", "rev"))


@quiet_cb
def save_time(jid):
    dt = datetime.combine(st.session_state[k("d", jid)], st.session_state[k("t", jid)])
    db.update_job(jid, scheduled_at=sch.round5(dt).strftime(FMT), time_by_user=1)


@quiet_cb
def save_music(jid):
    v = st.session_state[k("mu", jid)]
    mode, _, ref = v.partition("::")
    db.update_job(jid, music_mode=mode if ref else "none", music_ref=ref, music_by_user=1)


def next_fav(jid, channel):
    """Đổi sang âm thanh Yêu thích khác cùng sản phẩm (xoay vòng)."""
    j = db.get_job(jid) or {}
    item = j.get("item_key") or ""
    refs = [snd.ref_of(f) for f in snd.load_favs(channel)
            if item and item in (f.get("items") or []) and f.get("file") and not f.get("skip")]
    if not refs:
        return
    cur = j.get("music_ref") or ""
    nxt = refs[(refs.index(cur) + 1) % len(refs)] if cur in refs else refs[0]
    db.update_job(jid, music_mode="tiktok", music_ref=nxt, keep_audio=0, music_by_user=0)
    forget(jid, ("mu", "ka"))


def use_theme_cb(ids, theme, msg_key=""):
    """Dùng ảnh theme làm ảnh bìa cho các video (tool chỉnh ảnh về đúng khung từng video)."""
    ok, err = 0, ""
    for i in ids:
        j = db.get_job(i)
        if not j:
            continue
        try:
            db.update_job(i, cover_path=cov.make_cover(j, theme), cover_by_user=1)
            ok += 1
        except Exception as e:
            err = str(e)[:150]
    if msg_key:
        st.session_state[msg_key] = ((f"Đã đặt ảnh bìa «{Path(theme).name}» cho {ok} video." if ok else "")
                                     + (f" Lỗi: {err}" if err else ""))


def auto_theme_cb(ids, channel, msg_key=""):
    """Mỗi video lấy ảnh bìa trùng tên sản phẩm của nó (đi theo sản phẩm: đổi sản phẩm thì bìa đổi theo)."""
    ok, miss, err = 0, [], ""
    for i in ids:
        j = db.get_job(i)
        if not j:
            continue
        t = cov.theme_for_job(S, channel, j, ROOT)
        if not t:
            miss.append(Path(j["video_path"]).name)
            continue
        try:
            follow = bool(cov.default_for(S, channel, j.get("item_key")))  # có bìa mặc định -> bìa đi theo sản phẩm
            db.update_job(i, cover_path=cov.make_cover(j, t), cover_by_user=0 if follow else 1)
            ok += 1
        except Exception as e:
            err = str(e)[:150]
    if msg_key:
        st.session_state[msg_key] = (f"Đã gắn ảnh bìa theo sản phẩm cho {ok} video."
                                     + (f" {len(miss)} video chưa có ảnh trùng sản phẩm (hoặc chưa nhận ra sản phẩm): "
                                        + ", ".join(miss[:5]) + ("…" if len(miss) > 5 else "") if miss else "")
                                     + (f" Lỗi: {err}" if err else ""))


def upload_theme_cb(wkey, nkey, ids, msg_key):
    """Lưu ảnh bác tải lên vào thư mục ẢNH BÌA; tải cho 1 video thì dùng luôn ảnh đó làm bìa."""
    files = st.session_state.get(wkey) or []
    files = files if isinstance(files, list) else [files]
    st.session_state[nkey] = st.session_state.get(nkey, 0) + 1  # ô tải lên trống lại cho lần sau
    if not ROOT:
        st.session_state[msg_key] = "Chưa chọn thư mục gốc (tab Đăng video) nên chưa lưu được ảnh."
        return
    saved, err = [], ""
    for f in files:
        try:
            saved.append(cov.save_upload(ROOT, f.name, f.getvalue()))
        except Exception as e:
            err = f"{f.name}: không đọc được ảnh ({str(e)[:80]})"
    if ids and saved:
        use_theme_cb(ids, saved[-1], msg_key)
        if err:
            st.session_state[msg_key] += f" {err}"
    else:
        st.session_state[msg_key] = ((f"Đã thêm {len(saved)} ảnh vào thư viện ảnh bìa." if saved else "")
                                     + (f" {err}" if err else ""))


def set_cover_cb(jid, idx):
    j = db.get_job(jid)
    db.update_job(jid, cover_path=ana.set_cover(j, idx), reviewed=1, cover_by_user=1)


@quiet_cb
def save_cover_default(channel, item_key, wkey):
    """Lưu ảnh bìa mặc định cho 1 sản phẩm của kênh."""
    m = S.setdefault("cover_by_product", {}).setdefault(channel, {})
    if st.session_state.get(wkey):
        m[item_key] = st.session_state[wkey]
    else:
        m.pop(item_key, None)
    save_settings(S)


@quiet_cb
def ai_cover_cb(ids, msg_key=""):
    """Bỏ ảnh bìa bác đã đổi / tải lên, trả về khung hình AI chọn (thấy rõ sản phẩm nhất)."""
    ok, miss = 0, 0
    for i in ids:
        j = db.get_job(i)
        a = ana.ai_cover(j) if j else ""
        if a:
            db.update_job(i, cover_path=a, cover_by_user=1)  # 1 = giữ bìa AI, không tự đổi sang bìa mặc định sản phẩm
            ok += 1
        else:
            miss += 1
    if msg_key:
        st.session_state[msg_key] = (f"Đã trả {ok} video về ảnh bìa AI chọn."
                                     + (f" {miss} video chưa phân tích nên chưa có bìa AI." if miss else ""))


@quiet_cb
def del_theme_cb(path, msg_key=""):
    """Bỏ ảnh lỡ tải lên khỏi thư viện ẢNH BÌA (chuyển vào ẢNH BÌA\\_DA_BO, không xoá hẳn)."""
    if not path or not ROOT:
        return
    n = cov.remove_theme(ROOT, path, S)
    save_settings(S)
    if msg_key:
        st.session_state[msg_key] = (f"Đã bỏ «{Path(path).name}» khỏi thư viện (cất trong ẢNH BÌA\\_DA_BO, cần lại thì "
                                     f"chép ra)." + (f" {n} video đang dùng ảnh này đã về bìa AI chọn." if n else ""))


def reset_cover_cb(jid):
    """Video này quay lại dùng bìa mặc định của sản phẩm."""
    db.update_job(jid, cover_by_user=0)


@quiet_cb
def save_cart_template(channel, jid):
    item_key, cart = st.session_state[k("it", jid)], st.session_state[k("cart", jid)]
    if not item_key:
        return
    cp = S.setdefault("channel_products", {}).setdefault(channel, {})
    m = cp.setdefault(item_key, {})
    m["cart"] = cart[:30]
    if "ids" not in m:
        m["ids"] = prod.mapping(S, channel)[item_key]["ids"]
    save_settings(S)


def xao_thu_tu(channel, mode) -> int:
    """Xếp lại thứ tự các video chờ duyệt đã có giờ: giữ nguyên tập khung giờ, đổi video nào đăng giờ nào."""
    import random as _r
    js = [j for j in db.list_jobs(["draft"], "tiktok", channel) if j.get("scheduled_at")]
    if len(js) < 2:
        return 0
    times = sorted(j["scheduled_at"] for j in js)
    ordered = sch.order_jobs(js, mode, seed=_r.random() if mode == "random" else None)
    for j, t in zip(ordered, times):
        if j["scheduled_at"] != t:
            db.update_job(j["id"], scheduled_at=t)
        forget(j["id"], ("d", "t"))
    return len(ordered)


def plan_channel(channel, jobs, p):
    jobs = sch.order_jobs(jobs, channel_plan(S, channel).get("order", "folder"))  # thứ tự đăng bác chọn
    others = {j["scheduled_at"] for j in db.list_jobs(["draft"], "tiktok", channel)
              if j["id"] not in {x["id"] for x in jobs}}
    times = sch.plan(len(jobs), p["start_dt"], S["golden_hours"], p["per_day"], p["gap_min"], p["start"], p["end"],
                     p["golden_first"], p["golden_per_slot"], taken=db.taken_times(channel) | others)
    for j, t in zip(jobs, times):
        db.update_job(j["id"], scheduled_at=t.strftime(FMT))
        forget(j["id"], ("d", "t"))
    return len(times)


# =============================== THANH BÊN ===============================
@st.cache_data(ttl=6 * 3600, show_spinner=False)
def new_version_cached(repo, channel, token):
    """Hỏi GitHub có bản mới không (6 giờ hỏi 1 lần). Kho công khai nên không cần mã đọc. Lỗi mạng thì im lặng."""
    try:
        man = json.loads(upd.fetch("manifest.json", {"update_repo": repo, "update_channel": channel,
                                                     "github_token": token}).decode("utf-8"))
        return man.get("version", "") if upd.vtuple(man.get("version", "0")) > upd.vtuple(upd.local_version()) else ""
    except Exception:
        return ""


def item_name(key):
    return ITEMS.get(key, {}).get("name", key) if key else "Không gắn sản phẩm (video kiến thức)"


@quiet_cb
def save_ui(field, wkey):
    S[field] = st.session_state[wkey]
    save_settings(S)


def render_log():
    """Nhật ký chạy + gói báo cáo lỗi (nằm ở Trang chủ)."""
    c = st.columns(3)
    if c[0].button("Tải lại"):
        st.rerun()
    if c[1].button("Mở thư mục ảnh lỗi"):
        open_folder(str(DEBUG_DIR))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        if RUNNER_LOG.exists():
            z.write(RUNNER_LOG, "runner.log")
        for f in sorted(DEBUG_DIR.glob("*"), key=lambda x: x.stat().st_mtime)[-40:]:
            z.write(f, f"debug/{f.name}")
    c[2].download_button("Tải gói báo cáo lỗi (gửi người hỗ trợ)", buf.getvalue(),
                         file_name=f"{APP_NAME}_baocao_{datetime.now():%Y%m%d_%H%M}.zip",
                         help="Chỉ gồm nhật ký + ảnh chụp lỗi. KHÔNG có mật khẩu, token, API key.")
    if RUNNER_LOG.exists():
        lines = RUNNER_LOG.read_text(encoding="utf-8", errors="ignore").splitlines()[-250:]
        st.code("\n".join(reversed(lines)) or "(trống)", language=None)


def _start_runner():
    spawn()
    time.sleep(3)


def sys_alerts():
    """Cảnh báo hệ thống (kênh bị dừng, đang phân tích ngầm, có bản mới): hiện đầu mọi mục."""
    for ch, (msg, f) in blocked().items():
        st.error(f"Kênh **{ch}** đang dừng:\n\n{msg}")
        if st.button(f"Đã xử lý xong, chạy tiếp «{ch}»", key=f"unb_{slug(ch)}"):
            f.unlink()
            st.rerun()
    def _ana_status():
        left = sum(worker.pending_counts().values())
        redo = sum(worker.redo_counts("tiktok").values())
        prev = st.session_state.get("_ana_left", 0)
        st.session_state["_ana_left"] = left
        if redo:
            rc = st.columns([3, 1])
            rc[0].info(f"**AI đang viết lại caption: còn {redo} video.** Video viết xong dùng caption mới.")
            if rc[1].button("Dừng viết lại caption", key="redo_stop", type="primary", width="stretch",
                            help="Dừng ngay. Video đã viết lại giữ caption mới, video chưa viết giữ caption cũ."):
                n = worker.stop_redo("tiktok")
                st.session_state["_redo_msg"] = f"Đã dừng. {n} video chưa viết lại giữ nguyên caption cũ."
                st.rerun(scope="app")
        if left - redo > 0:
            st.info(f"**Đang phân tích ngầm: còn {left - redo} video.** Tắt cửa sổ cũng được, mở lại tool sẽ "
                    f"phân tích tiếp.")
            with st.popover("Dừng phân tích", width="stretch"):
                st.write("Bỏ các video chưa phân tích khỏi hàng (file vẫn nằm trong CHƯA UP, quét lại được).")
                if st.button("Dừng & bỏ khỏi hàng", key="ana_stop", type="primary"):
                    worker.stop_redo("tiktok")  # video đang viết lại caption: giữ lại, không xoá
                    db.delete_jobs([j["id"] for j in db.list_jobs(["analyzing"], "tiktok")])
                    st.rerun(scope="app")
        elif prev:
            st.rerun(scope="app")  # vừa phân tích xong -> tải lại để hiện video ở tab Duyệt

    _rm = st.session_state.pop("_redo_msg", None)
    if _rm:
        st.success(_rm)
    _live = bool(worker.pending_counts())
    st.fragment(run_every=3 if _live else None)(_ana_status)()
    _newv = new_version_cached(S.get("update_repo") or upd.DEFAULT_REPO, S.get("update_channel") or "main",
                               (S.get("github_token") or "").strip())
    if _newv:
        st.info(f"Có bản mới **{_newv}** · vào Cài đặt → Cập nhật để cài.")
    if S.get("lan_access"):
        st.info(f"Mở trên điện thoại (cùng Wi-Fi):\n\nhttp://{desktop.local_ip()}:{desktop.PORT}")


def sys_controls():
    """Nút hệ thống: sáng/tối, cách mở tool, lưu ý, tắt hẳn (nằm ở Trang chủ, không còn cột trái)."""
    _sb = st.columns(1)
    with _sb[0].popover("Mở", icon=":material/web:", width="stretch", help="Mở tool bằng cửa sổ app riêng hay Chrome"):
        st.radio("Mở tool bằng", ["app", "chrome"], index=1 if S.get("ui_window") == "chrome" else 0,
                 format_func={"app": "Cửa sổ app riêng (mặc định)",
                              "chrome": "Chrome (khi gõ tiếng Việt có dấu bị lỗi)"}.get,
                 key="ui_window_set", on_change=save_ui, args=("ui_window", "ui_window_set"))
        st.caption("Bộ gõ Unikey/EVKey có thể gõ sai dấu trong cửa sổ app riêng. Chọn Chrome rồi tắt tool, mở lại bằng "
                   "biểu tượng ngoài màn hình.")
    with st.popover("Lưu ý khi tool đang đăng", icon=":material/help:", width="stretch"):
        st.markdown("Tool đang đăng kênh nào thì **đừng mở trình duyệt của kênh đó** (biểu tượng ngoài màn hình), "
                    "mở trùng là kênh bị dừng.")


components.html(ui.theme_script(S), height=0)

def handle_mismatch(channel):
    """Lần gần nhất tool báo 'đang đăng nhập @A, KHÔNG PHẢI @B' cho kênh này (mà ô @ vẫn ghi B) -> (A, B)."""
    import re as _re
    try:
        lines = RUNNER_LOG.read_text(encoding="utf-8", errors="ignore").splitlines()[-300:]
    except Exception:
        return None
    want = (next((c.get("handle") or "" for c in S.get("channels", []) if c["name"] == channel), "")).lstrip("@")
    for ln in reversed(lines):
        if f"«{channel}»" not in ln:
            continue
        m = _re.search(r"đang đăng nhập @([\w.]+), KHÔNG PHẢI @([\w.]+)", ln)
        if m:
            got, need = m.group(1).rstrip("."), m.group(2).rstrip(".")  # bỏ dấu chấm cuối câu
            return (got, need) if need == want and got != want else None
        if "OK @" in ln or "Đồng bộ" in ln and "✖" not in ln:
            continue
    return None


def manage_channels():
    """Thêm kênh, tạm ẩn, hoặc xoá kênh khỏi app (thư mục video, đăng nhập trình duyệt vẫn giữ)."""
    chans = S.get("channels") or []
    st.markdown("**Kênh trong app**")
    for i, c in enumerate(chans):
        a, b, d = st.columns([3, 1.3, 1])
        a.markdown(f"{c['name']}" + (f" · @{c['handle']}" if c.get("handle") else ""))
        on = b.toggle("Dùng", c.get("enabled", True), key=f"mc_on_{i}")
        if on != c.get("enabled", True):
            c["enabled"] = on
            save_settings(S)
            st.rerun()
        if d.button("Xoá", key=f"mc_del_{i}"):
            st.session_state["mc_confirm"] = c["name"]
        if st.session_state.get("mc_confirm") == c["name"]:
            st.warning(f"Xoá kênh «{c['name']}» khỏi app? Thư mục video và đăng nhập TikTok vẫn giữ, thêm lại là dùng tiếp.")
            y, n_ = st.columns(2)
            if y.button("Xoá khỏi app", key=f"mc_yes_{i}", type="primary"):
                S["channels"] = [x for x in chans if x["name"] != c["name"]]
                save_settings(S)
                st.session_state.pop("mc_confirm", None)
                st.rerun()
            if n_.button("Thôi", key=f"mc_no_{i}"):
                st.session_state.pop("mc_confirm", None)
                st.rerun()
    st.divider()
    st.markdown("**Thêm kênh mới**")
    nm = st.text_input("Tên kênh (cũng là tên thư mục)", key="mc_new_name", placeholder="vd: Phân Bón Sầu Riêng")
    hd = st.text_input("@ tên TikTok", key="mc_new_handle", placeholder="vd: phanbonsaurieng")
    if st.button("Thêm kênh", type="primary", key="mc_add", disabled=not nm.strip()):
        if any(x["name"].lower() == nm.strip().lower() for x in chans):
            st.error("Đã có kênh tên này.")
        else:
            chans.append({"name": nm.strip(), "handle": hd.strip().lstrip("@"), "enabled": True, "profile_dir": ""})
            S["channels"] = chans
            save_settings(S)
            if ROOT:
                chs.ensure_structure(ROOT, chans)
            st.success("Đã thêm. Vào tab Kênh & sản phẩm để đăng nhập TikTok cho kênh này.")
            st.rerun()


def today_panel():
    """Số liệu hôm nay + giờ vàng (trước nằm cột trái, giờ nằm trong tab Tổng hợp)."""
    _live = {"draft": [], "pending": []}
    for _j in db.list_jobs(["draft", "pending"]):
        _live[_j["status"]].append(_j)
    _today = stats.day_detail(date.today().isoformat())
    _wd = ["Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ nhật"][date.today().weekday()]
    st.markdown(f'<div class="sx-day"><div><b>Hôm nay</b> · <span class="sx-note">{_wd}, {date.today():%d/%m}'
                f'</span></div></div>', unsafe_allow_html=True)
    st.markdown(ui.tiles_html([("Chờ duyệt", len(_live["draft"]), "var(--sx-blue)"),
                               ("Chờ đăng", len(_live["pending"]), "var(--sx-purple)"),
                               ("Đã hẹn giờ", _today["hen_gio"]["total"], "var(--sx-cyan)"),
                               ("Lỗi", _today["loi"]["total"], "var(--sx-danger)")], cols=4), unsafe_allow_html=True)
    _pick = st.pills("Xem chi tiết", ["Chờ duyệt", "Chờ đăng", "Đã hẹn giờ", "Lỗi"], key="sx_pick",
                     help="Bấm 1 mục để xem số video theo từng kênh hoặc từng sản phẩm")
    if _pick:
        _by = st.radio("Xem theo", ["Kênh", "Sản phẩm"], horizontal=True, key="sx_by", label_visibility="collapsed")
        if _pick in ("Chờ duyệt", "Chờ đăng"):
            _cnt = Counter(_j["channel"] if _by == "Kênh" else item_name(_j.get("item_key"))
                           for _j in _live["draft" if _pick == "Chờ duyệt" else "pending"])
        else:
            _d = _today["hen_gio" if _pick == "Đã hẹn giờ" else "loi"]
            _cnt = Counter(_d["channels"]) if _by == "Kênh" else Counter()
            if _by != "Kênh":
                for _kk, _v in _d["items"].items():
                    _cnt[item_name(_kk)] += _v
        st.markdown(ui.table_html(_by, sorted(_cnt.items(), key=lambda x: -x[1])), unsafe_allow_html=True)
    st.markdown("**Giờ vàng:** " + " · ".join(f"<span class='gold'>{g}</span>" for g in S["golden_hours"]),
                unsafe_allow_html=True)



def warn_nocover():
    _nocover = [j for j in db.list_jobs(["check"], "tiktok") if int(j.get("cover_checked") or 0) == 2]
    if _nocover:
        st.error(f"**{len(_nocover)} bài thiếu ảnh bìa trên TikTok.** Bác vào app TikTok (điện thoại) xoá các bài hẹn "
                 "giờ này, tool tự đăng lại kèm ảnh bìa:\n" + "\n".join(
                     f"- {j['channel']} · {datetime.strptime(j['scheduled_at'], FMT):%H:%M %d/%m}"
                     for j in sorted(_nocover, key=lambda x: x["scheduled_at"])[:12]))


# ---------- Sonix Auto: thanh điều hướng chính (mỗi mục 1 nút, không còn cột trái) ----------
SEC_HOME, SEC_TIKTOK, SEC_FB, SEC_SHOPEE, SEC_YT, SEC_EDIT, SEC_REUP, SEC_QL = (
    "home", "tiktok", "facebook", "shopee", "youtube", "edit", "reup", "quanly")
SEC_KHO = "kho"
SEC_TITLES = {SEC_HOME: "Trang chủ - Vườn Vui Vẻ", SEC_TIKTOK: "Vườn TikTok", SEC_FB: "Vườn Facebook",
              SEC_SHOPEE: "Vườn Shopee", SEC_YT: "Vườn YouTube", SEC_EDIT: "Xưởng Dựng video", SEC_REUP: "Xưởng Reup",
              SEC_QL: "Ban quản lý vườn", SEC_KHO: "Kho video"}
st.markdown("<style>[data-testid=\"stSidebar\"],[data-testid=\"stSidebarCollapsedControl\"],"
            "[data-testid=\"stExpandSidebarButton\"]{display:none!important}"
            ".st-key-back_home button{font-weight:700}</style>", unsafe_allow_html=True)
if "sx_nav" not in st.session_state:  # phiên mới: nếu vừa đổi sáng/tối (trang tự tải lại) thì về đúng mục đang làm, không về Trang chủ
    _rs = S.pop("ui_nav_resume", None)
    _rf = S.pop("ui_fb_resume", "")
    if _rs:
        save_settings(S)
        if _rf:
            st.session_state["fb_view"] = _rf
    st.session_state["sx_nav"] = _rs if _rs in SEC_TITLES else SEC_HOME
_qg = st.query_params.get("go")  # bấm thẻ khu ở Trang chủ
_qf = st.query_params.get("fb")  # bấm thẻ tài khoản / Fanpage trong khu Facebook
if _qf:
    st.session_state["fb_view"] = _qf
if _qg:
    if _qg in SEC_TITLES:
        st.session_state["sx_nav"] = _qg
    st.query_params.clear()


def _goto(key):
    st.session_state["sx_nav"] = key


_sec = st.session_state["sx_nav"] if st.session_state["sx_nav"] in SEC_TITLES else SEC_HOME
_alive = runner_alive()
_rw = st.session_state.get("_rn_want")  # vừa gạt công tắc: bộ đăng cần ít phút mới bật/tắt hẳn, hiện theo ý bác trước
_shown = _rw[0] if _rw and time.time() - _rw[1] < 100 else _alive
if _sec == SEC_HOME:
    _hh = st.columns([2.2, 2.5, 1.9, 1.5, 1.4, 1.7, 1.1], vertical_alignment="center")
    _hh[0].markdown(ui.nav_css(_sec), unsafe_allow_html=True)
    _pc, _ac, _tc = _hh[1], _hh[5], _hh[6]
    _rv = _hh[2].toggle("Bật bộ đăng" if not _shown else "Bộ đăng: bật", _shown, key=f"top_runner_{int(_shown)}",
                        help="Gạt sang phải: bật bộ đăng tự động (tới giờ tự đăng, tự hẹn giờ). Gạt về: tắt bộ đăng, "
                             "app vẫn mở. Video đã hẹn giờ trên kênh vẫn tự đăng.")
    if _rv != _shown:
        if _rv:
            spawn()
        else:
            desktop.stop_all()
        st.session_state["_rn_want"] = (_rv, time.time())
        st.rerun()
    with _hh[3].container(key="top_off"), st.popover("Tắt hẳn tool", icon=":material/power_settings_new:", width="stretch"):
        st.write("Tắt bộ đăng tự động và giao diện. Video đã **hẹn giờ trên kênh** vẫn tự đăng. "
                 "Video **chưa tải lên** sẽ không đăng cho tới khi mở lại tool.")
        if st.button("Tắt luôn", type="primary", key="top_off_ok"):
            shutdown_all()
            st.success("Đã tắt. Đóng cửa sổ này. Muốn mở lại: bấm biểu tượng Sonix Auto ngoài màn hình.")
            st.stop()
    _gc = _hh[4]
else:  # trong khu làm việc: nút quay lại (hoặc nhấn Esc) + tiêu đề
    _hh = st.columns([1.5, 4.6, 3.2, 1.3, 1.5, 1.1], vertical_alignment="center")
    _hh[0].button("Trang chủ", icon=":material/arrow_back:", key="back_home", on_click=_goto, args=(SEC_HOME,),
                  width="stretch", help="Về Trang chủ (phím Esc)")
    _hh[1].markdown(ui.nav_css(_sec) + ui.hero_html(_sec, SEC_TITLES[_sec]), unsafe_allow_html=True)
    _pc, _gc, _ac, _tc = _hh[2], _hh[3], _hh[4], _hh[5]
from core import huong_dan
if getattr(huong_dan, "BAN", 0) < 2:  # app đang chạy còn giữ bản cũ trong bộ nhớ (vừa cập nhật file): nạp lại
    import importlib
    huong_dan = importlib.reload(huong_dan)
if _gc.button("Hướng dẫn", icon=":material/school:", key="top_guide", width="stretch",
              help="Xem hướng dẫn từng khu: làm tối nền, chỉ đúng chỗ cần bấm"):
    huong_dan.mo()
with _pc:
    if not _alive and _sec != SEC_HOME:
        _p1, _p2 = st.columns([3, 2], vertical_alignment="center")
        _p1.markdown(ui.pill_html(_alive), unsafe_allow_html=True)
        _p2.button("Bật bộ đăng", icon=":material/play_arrow:", key="top_start", type="primary",
                   on_click=_start_runner, width="stretch")
    else:
        st.markdown(ui.pill_html(_shown), unsafe_allow_html=True)
_auto_on = desktop.is_autostart()
_auto = _ac.toggle("Tự bật khi mở máy", _auto_on, key="top_autostart",
                   help="Bật: mở máy là Sonix Auto tự chạy và mở cửa sổ app: bộ đăng đăng theo lịch, tới giờ tự "
                        "dựng video theo cài đặt ở Edit Video → Tự động. Đóng cửa sổ thì bộ đăng vẫn chạy nền.")
if _auto != _auto_on:
    _ok_a, _err_a = desktop.set_autostart(_auto)
    if not _ok_a:
        st.toast(f"Không cài được tự bật: {_err_a}")
_dk = ui.mode(S) == "dark"
_tc.markdown(ui.theme_switch_html(_dk), unsafe_allow_html=True)
if _tc.button("Sáng" if _dk else "Tối", key="top_theme", width="stretch",
              icon=":material/light_mode:" if _dk else ":material/dark_mode:", help="Chuyển giao diện sáng / tối"):
    S["ui_theme"] = "light" if _dk else "dark"
    S["ui_nav_resume"] = _sec  # trang sẽ tự tải lại để đổi màu: nhớ mục đang mở
    S["ui_fb_resume"] = st.session_state.get("fb_view", "")
    save_settings(S)
    st.rerun()
components.html("""<script>(function(){var P=window.parent;if(P.__sxEsc)return;P.__sxEsc=true;
P.document.addEventListener('keydown',function(e){if(e.key!=='Escape')return;
var t=e.target&&e.target.tagName;if(t==='INPUT'||t==='TEXTAREA')return;
if(P.document.querySelector('[data-baseweb="popover"],[role="dialog"]'))return;
var b=P.document.querySelector('.st-key-back_home button');if(b)b.click();});})();(function(){var P=window.parent;if(P.__sxTheme)return;P.__sxTheme=true;P.document.addEventListener('click',function(e){var s=e.target.closest&&e.target.closest('.u447-b');if(!s)return;s.setAttribute('aria-checked',String(s.getAttribute('aria-checked')!=='true'));var h=P.document.querySelector('.st-key-top_theme button');if(h)setTimeout(function(){h.click()},650);});})();</script>""", height=0)
huong_dan.chen(S, _sec)
sys_alerts()
if _sec == SEC_HOME:
    from core import home_ui
    home_ui.render(S, _alive, _goto, _start_runner, ui.avatar_uri(), render_log)
    with st.expander("Hệ thống (giao diện, cách mở, tắt tool)", icon=":material/tune:"):
        sys_controls()
        st.caption(f"Sonix Auto · phiên bản {upd.local_version()}")
    st.stop()
if _sec == SEC_KHO:
    from core import kho_ui
    kho_ui.render(S)
    st.stop()
if _sec == SEC_EDIT:
    from core import edit_ui, tg_ui
    edit_ui.render(S)
    st.stop()
if _sec == SEC_REUP:
    from core import reup_ui
    reup_ui.render(S)
    st.stop()
if _sec in (SEC_YT, SEC_SHOPEE):
    from core import vq_ui
    vq_ui.render(S, "youtube" if _sec == SEC_YT else "shopee")
    st.stop()

if _sec == SEC_TIKTOK:
    # ---------- video lỡ giờ đăng: hỏi bác cách đăng ----------
    _late = db.list_jobs(["lo_gio"], "tiktok")
    if _late:
        with st.container(border=True):
            st.warning(f"**{len(_late)} video lỡ giờ đăng** (máy tắt hoặc bộ đăng dừng nên chưa đăng kịp). "
                       "Tool đang giữ lại, chờ bác chọn cách đăng:")
            _lc = Counter(_j["channel"] for _j in _late)
            st.caption(" · ".join(f"{c}: {n} video" for c, n in _lc.items()) + " · sớm nhất "
                       + min(_j["scheduled_at"] for _j in _late))
            _lm = st.radio("Cách đăng", ["doi", "bu"], horizontal=True, key="late_mode",
                           format_func={"doi": "Dời sang khung giờ trống tiếp theo (giữ đúng số video/ngày)",
                                        "bu": "Đăng bù ngay, dồn nhiều video 1 lần"}.get)
            if _lm == "bu":
                _lb = st.columns(2)
                _per = _lb[0].select_slider("Mỗi lần đăng", [1, 2, 3, 4], value=3, key="late_per",
                                            format_func=lambda x: f"{x} video")
                _gap = _lb[1].select_slider("Các lần cách nhau", [10, 20, 30, 45, 60], value=30, key="late_gap",
                                            format_func=lambda x: f"{x} phút")
            if st.button("Xác nhận", key="late_ok_btn", type="primary"):
                _ids = [_j["id"] for _j in _late]
                if _lm == "doi":
                    _n = lich.doi_khung_sau(S, _ids)
                    st.session_state["_late_msg"] = f"Đã dời {_n} video sang các khung giờ trống tiếp theo."
                else:
                    _n = lich.dang_bu(_ids, st.session_state.get("late_per", 3), st.session_state.get("late_gap", 30))
                    st.session_state["_late_msg"] = (f"Đã xếp đăng bù {_n} video, đợt đầu đăng ngay. Bộ đăng sẽ đăng "
                                                     "lần lượt, xem tiến độ ở tab Hàng chờ.")
                st.rerun()
    _tre = [_j for _j in lich.tre_lich() if _j["status"] != "lo_gio"]
    if _tre:
        with st.container(border=True):
            _tc = Counter(db.STATUS_LABELS.get(_j["status"], _j["status"]) for _j in _tre)
            st.warning(f"**{len(_tre)} video TikTok đã trễ lịch** (giờ hẹn đã qua mà chưa đăng: "
                       + ", ".join(f"{n} {k.lower()}" for k, n in _tc.items()) + "). Sớm nhất "
                       + min(_j["scheduled_at"] for _j in _tre) + ".")
            _t1, _t2 = st.columns([1.4, 3])
            if _t1.button("Dời về lịch từ hôm nay", key="tre_today", type="primary",
                          help="Xếp lại vào các khung giờ trống từ bây giờ, giữ đúng số video/ngày. Video đang tạm dừng "
                               "vẫn tạm dừng (bấm Chạy lại ở tab Hàng chờ khi muốn đăng), video chờ duyệt vẫn ở tab Duyệt."):
                _n = lich.doi_khung_sau(S, [_j["id"] for _j in _tre], giu_tam_dung=True)
                st.session_state["_late_msg"] = f"Đã dời {_n} video về lịch từ hôm nay. Xem giờ mới ở tab Hàng chờ."
                st.rerun()
            _t2.caption("Hoặc vào tab Hàng chờ, tick chọn video rồi bấm «Dời về lịch từ hôm nay».")
    _lmsg = st.session_state.pop("_late_msg", None)
    if _lmsg:
        st.success(_lmsg)
if _sec == SEC_TIKTOK:  # 6 tab con của TikTok (chỉ dựng tab đang mở -> nhẹ máy)
    warn_nocover()
    _t = st.tabs(["Đăng video", "Duyệt & xác nhận", "Hàng chờ", "Tổng hợp", "Kênh & sản phẩm", "Nhạc nền", "Tự động",
                  "Báo lỗi Admin"],
                 key="tab_tiktok", on_change="rerun")
else:
    _t = [None] * 8


def _show(tab):
    """Chỉ chạy nội dung mục/tab bác đang mở (mục khác không dựng lại mỗi lần bấm nút)."""
    if tab is not None and getattr(tab, "open", True) is not False:
        with tab:
            yield


def _sec_box(key):
    return st.container() if _sec == key else None


if _sec == SEC_QL:  # Ban quản lý vườn: 3 tab con
    _ql = st.tabs(["Cài đặt", "Báo lỗi Admin"], key="tab_quanly", on_change="rerun")
else:
    _ql = [None] * 2
tabs = [_t[0], _t[1], _t[2], _t[4], _t[5], _ql[0], _sec_box(SEC_FB), None, _ql[1] or _t[7]]
TAB_TONGHOP = _t[3]
CHANNELS = [c for c in S.get("channels", []) if c.get("enabled", True)]
ROOT = S.get("root_folder", "")
READY = bool(ROOT and Path(ROOT).is_dir() and CHANNELS)

# =============================== TỰ ĐỘNG (dựng + gắn giỏ + lên lịch + đăng mỗi ngày) ===============================
for _ in _show(_t[6]):
    from core import edit_ui as _eu
    _eu.tu_dong_tab(S)

# =============================== ĐĂNG VIDEO ===============================
for _ in _show(tabs[0]):
    if not READY:
        _h = st.columns([14, 1])
        _h[0].header("Chào bác! Cài đặt ban đầu (làm 1 lần)")
        with _h[1]:
            ui.help_pop("""
1. **Chọn thư mục gốc** chứa video (bấm **Chọn** để chọn bằng chuột), ví dụ `D:\\SONIX_UP_VIDEO`.
2. **Nhập các kênh TikTok** sẽ đăng. Tên kênh = tên thư mục con. Tool tự tạo:
```
D:\\SONIX_UP_VIDEO\\
 ├─ NHẠC NỀN\\
 └─ Tên kênh\\  ├─ CHƯA UP\\   ← bỏ video chờ đăng vào đây
               ├─ ĐÃ UP\\     ← đăng xong tool tự chuyển vào
               └─ VIDEO LỖI\\ ← đăng lỗi tool chuyển vào (kèm file .LOI.txt ghi lý do)
```
3. Qua tab **Kênh & sản phẩm**: đăng nhập TikTok cho từng kênh, đồng bộ Trưng bày sản phẩm.
4. (Nên có) Dán **Gemini API key** (miễn phí) ở tab Cài đặt để AI viết caption hay, mỗi video một kiểu.""", "Hướng dẫn cài đặt ban đầu")
        c1, c2 = st.columns([4, 1])
        root_in = c1.text_input("Thư mục gốc", ROOT or chs.default_root())
        c2.write("")
        c2.write("")
        if c2.button("Chọn", key="pick_root0"):
            f = pick_folder("Chọn thư mục gốc chứa video")
            if f:
                S["root_folder"] = f
                save_settings(S)
                st.rerun()
        ch_df = st.data_editor(pd.DataFrame(S.get("channels") or [{"name": "", "handle": "", "enabled": True}],
                                            columns=["name", "handle", "enabled"]),
                               num_rows="dynamic", hide_index=True, width="stretch", key="setup_ch",
                               column_config={"name": "Tên kênh (= tên thư mục)", "handle": "@ tên TikTok (vd sonphanthuoc)",
                                              "enabled": st.column_config.CheckboxColumn("Dùng", default=True)})
        if st.button("Lưu & tạo thư mục", type="primary"):
            chans = [{"name": str(r["name"]).strip(), "handle": str(r.get("handle") or "").strip().lstrip("@"),
                      "enabled": bool(r.get("enabled", True)), "profile_dir": ""}
                     for r in ch_df.fillna("").to_dict("records") if str(r["name"]).strip()]
            if not root_in.strip() or not chans:
                st.error("Cần có thư mục gốc và ít nhất 1 kênh.")
            elif chs.check_root(root_in):
                st.error(chs.check_root(root_in))
            else:
                try:
                    Path(root_in).mkdir(parents=True, exist_ok=True)
                    S.update(root_folder=root_in.strip(), channels=chans)
                    save_settings(S)
                    made = chs.ensure_structure(root_in, chans)
                    st.success(f"Đã lưu! Tạo mới {len(made)} thư mục.")
                    st.rerun()
                except Exception as e:
                    st.error(f"Không tạo được thư mục: {e}")
    else:
        h1, h2 = st.columns([4, 1])
        h1.header("Bước 1 · Chọn kênh cần đăng")
        with h2.popover("Quản lý kênh", width="stretch"):
            manage_channels()
        active = db.active_paths()
        counts = {}
        for c in CHANNELS:
            vids = [v for v in chs.todo_videos(ROOT, c["name"]) if str(v) not in active]
            counts[c["name"]] = vids
        anc = worker.pending_counts()
        names = [c["name"] for c in CHANNELS]

        def _ch_label(n):
            k = len(counts[n])
            return f"{n} · {k} mới" + (f" · {anc[n]} đang phân tích" if anc.get(n) else "")

        sel = st.pills("Bấm để chọn / bỏ chọn kênh", names, selection_mode="multi", key="pick_channels",
                       default=[n for n in names if counts[n]] or names, format_func=_ch_label) or []
        if not sel:
            st.info("Chưa chọn kênh nào. Bấm vào tên kênh ở trên để chọn.")
        for n in sel:
            r = st.columns([3, 1.2, 3])
            r[0].markdown(f"**{n}** · {len(counts[n])} video mới trong {FOLDER_TODO}"
                          + (f" · {anc[n]} đang phân tích" if anc.get(n) else ""))
            if r[1].button("Mở thư mục", key=f"open_{slug(n)}"):
                open_folder(str(chs.channel_dir(ROOT, n) / FOLDER_TODO))
            if not prod.load_showcase(n)["products"]:
                r[2].caption("Chưa đồng bộ Trưng bày sản phẩm → chưa tự gắn giỏ được (tab Kênh & sản phẩm).")
            if len(counts[n]) > 1:  # không phân tích hết: chọn số lượng hoặc chọn từng video
                q = st.columns([1.3, 1.2, 3])
                _mode = q[0].segmented_control("Phân tích", ["all", "n", "pick"], default="all",
                                               key=f"anmode_{slug(n)}", label_visibility="collapsed",
                                               format_func={"all": "Tất cả", "n": "Số lượng", "pick": "Chọn video"}.get)
                if _mode == "n":
                    _k = q[1].number_input("Phân tích bao nhiêu video", 1, len(counts[n]), min(10, len(counts[n])),
                                           key=f"ann_{slug(n)}", label_visibility="collapsed",
                                           help="Lấy các video đầu tiên theo thứ tự tên file")
                    q[2].caption(f"Phân tích **{_k}** video đầu (theo tên file), {len(counts[n]) - _k} video còn lại "
                                 f"để trong {FOLDER_TODO} cho lần sau.")
                    counts[n] = counts[n][:int(_k)]
                elif _mode == "pick":
                    _names = [v.name for v in counts[n]]
                    _pk = st.multiselect(f"Chọn video của «{n}» cần phân tích", _names, key=f"anpick_{slug(n)}",
                                         placeholder="Bấm để chọn video (gõ tên file để tìm nhanh)")
                    counts[n] = [v for v in counts[n] if v.name in set(_pk)]
        st.header("Bước 2 · Chọn AI để nhận diện sản phẩm & viết caption")
        opts = list(MODELS) + [NO_AI]
        default = default_model()
        model = st.radio("Mức AI (chọn mỗi lần đăng)", opts, index=opts.index(default), format_func=lambda m: MODELS.get(
            m, NO_AI_LABEL))
        has_key = model == NO_AI or bool(ai_key(S, model))
        if not has_key:
            st.error(("Chưa có Gemini API key" if model.startswith("gemini") else "Chưa có Claude API key")
                     + " → vào tab Cài đặt dán key, hoặc chọn mức khác.")
        elif model.startswith("gemini"):
            st.caption("Gemini miễn phí: Google giới hạn số lượt mỗi phút/mỗi ngày và được dùng ảnh gửi lên để "
                       "cải thiện sản phẩm của họ. Hết lượt thì video đó đoán theo tên file, bấm Phân tích lại hôm sau.")
        with st.expander("Tuỳ chọn mặc định cho đợt này"):
            o1, o2, o3 = st.columns(3)
            amo0 = {"none": "Không thêm nhạc", **auto_music_opts()}
            dm = S.get("default_music", "auto::smart")
            mus0 = st.selectbox("Nhạc nền (TikTok tự chọn bài lúc đăng)", list(amo0), format_func=amo0.get,
                                index=list(amo0).index(dm) if dm in amo0 else 0,
                                help="Đổi từng video được ở tab Duyệt. Video có giỏ nên dùng nhạc thương mại.")
            vis0 = o1.selectbox("Người xem", list(VIS), format_func=VIS.get,
                                index=list(VIS).index(S.get("default_visibility", "public")))
            ai0 = o2.checkbox("Bật nhãn 'Nội dung do AI tạo'")
            ka0 = o2.checkbox("Giữ âm thanh gốc của video", bool(S.get("default_keep_audio", False)),
                              help="Bỏ tick = tắt tiếng gốc, video chỉ còn nhạc/âm thanh bác chọn")
            disc0 = o3.selectbox("Khai báo nội dung bài đăng", list(DISC), format_func=DISC.get,
                                 index=list(DISC).index(S.get("default_disclosure", "own_brand")))
        total = sum(len(counts[n]) for n in sel)
        if st.button(f"Bước 3 · Phân tích {total} video", type="primary",
                     disabled=total == 0 or (model != NO_AI and not has_key)):
            n_new = 0
            for n in sel:
                for v in counts[n]:
                    db.add_job(platform="tiktok", channel=n, video_path=str(v), status="analyzing", ai_model=model,
                               keep_audio=int(ka0),
                               visibility=vis0, ai_content=int(ai0), disclosure=disc0,
                               music_mode=mus0.partition("::")[0] if mus0 != "none" else "none",
                               music_ref=mus0.partition("::")[2],
                               music_by_user=int(mus0 == "none"))  # chọn Không thêm nhạc -> tool không tự gắn nhạc
                    n_new += 1
            worker.start()
            st.session_state["_ana_msg"] = n_new
            st.rerun()
        if st.session_state.pop("_ana_msg", 0):
            st.success("Đã đưa video vào phân tích **chạy ngầm**. Tiến độ hiện ở thanh bên trái. Bác cứ làm việc "
                       "khác hoặc tắt cửa sổ cũng được. Xong tool tự xếp lịch giờ vàng, video hiện ở tab "
                       "**Duyệt & xác nhận**.")

# =============================== DUYỆT ===============================
for _ in _show(tabs[1]):
    from core.tiktok import restriction as _rst1
    _tt_rest = {c["name"]: _rst1(c["name"]) for c in S.get("channels", [])}
    drafts = db.list_jobs(["draft"], "tiktok")
    if not drafts:
        st.info("Chưa có video chờ duyệt. Qua tab Đăng video để phân tích.")
    if default_model() == NO_AI:
        st.info("Đang để 'Không dùng AI' (hoặc chưa có API key): tool **đọc chữ trên nhãn** trong video và tên file để nhận "
                "sản phẩm (miễn phí, chạy trên máy). Video đọc rõ nhãn ở 2 khung trở lên được chấm xanh; không đọc được thì "
                "chấm đỏ, bác bấm **Xem video** rồi chọn sản phẩm. Caption là caption mẫu: muốn caption hay hơn mà vẫn MIỄN "
                "PHÍ thì dán Gemini API key ở Cài đặt và chọn Gemini.")
    st.markdown("**Màu độ chắc chắn:** <span class='sx-cdot g'></span>≥80% · <span class='sx-cdot y'></span>60-79% · "
                "<span class='sx-cdot r'></span>dưới 60% — video chấm đỏ phải tick "
                "*'Tôi đã kiểm tra'* mới cho đăng. **Giờ vàng:** " +
                " · ".join(f"<span class='gold'>{g}</span>" for g in S["golden_hours"]), unsafe_allow_html=True)
    for chname in sorted({j["channel"] for j in drafts}):
        jobs = [j for j in drafts if j["channel"] == chname]
        from core import dong_bo as _db_
        if _db_.khop_tat_ca(S, chname, jobs, ROOT):  # giỏ hàng / ảnh bìa / âm thanh sai sản phẩm -> sửa cho khớp
            for _j in jobs:
                forget(_j["id"], ("it", "mu", "ka"))
        for _i in snd.auto_assign(chname, S, jobs):  # gắn sẵn âm thanh Yêu thích đúng sản phẩm
            forget(_i, ("mu", "ka"))
        show_all = prod.load_showcase(chname)["products"]
        show = prod.usable(show_all, S)
        smap = {p["id"]: p for p in show_all}
        bad_ids = {p["id"] for p in show_all} - {p["id"] for p in show}
        favs = [f for f in snd.load_favs(chname) if f.get("title") and not f.get("skip")]
        themes = [str(p) for p in cov.theme_files(ROOT)]  # ảnh bìa có sẵn trong thư mục ẢNH BÌA
        if cov.undo_auto_defaults(S):  # bỏ bìa mặc định bản 2.3.1 tự đặt: mặc định là khung hình trong video
            save_settings(S)
        cov.auto_assign(chname, S, jobs, ROOT)  # video chưa tự chọn bìa -> dùng bìa mặc định của sản phẩm
        amo = auto_music_opts()
        fav_opts = list(dict.fromkeys("tiktok::" + snd.ref_of(f) for f in favs))  # bỏ trùng tên
        fav_items = {"tiktok::" + snd.ref_of(f): f.get("items") or [] for f in favs}
        local_opts = [f"local::{m}" for m in chs.music_files(ROOT)]
        mus_opts = ["none"] + list(amo) + fav_opts + local_opts
        mus_fmt = {"none": "Không thêm nhạc", **amo}
        for f in favs:
            tag = ", ".join(ITEMS.get(x, {}).get("name", x) for x in (f.get("items") or []))
            mus_fmt["tiktok::" + snd.ref_of(f)] = (f"Yêu thích · {f['title']} · {f.get('artist', '')} {f.get('duration', '')}"
                                                   + (f"  [{tag}]" if tag else ""))
        for m in chs.music_files(ROOT):
            mus_fmt[f"local::{m}"] = f"Trên máy: {m.name}"
        if not snd.has_own(chname):  # kênh không có Yêu thích riêng -> cho chọn âm thanh mượn của kênh khác
            for f in snd.shared_pool(chname, S):
                tag = ", ".join(ITEMS.get(x, {}).get("name", x) for x in (f.get("items") or []))
                key_ = f"local::{f['file']}"
                if key_ not in mus_opts:
                    mus_opts.append(key_)
                mus_fmt[key_] = (f"Mượn · {f['title']} · {f.get('artist', '')} {f.get('duration', '')}"
                                 + (f"  [{tag}]" if tag else "") + f" (từ {f['_src']})")
        favfile = {"tiktok::" + snd.ref_of(f): f.get("file") for f in favs}
        favfile.update({f"tiktok::{f['title']}": f.get("file") for f in favs})  # video cũ chọn theo tên

        st.divider()
        st.header(f"{chname} · {len(jobs)} video")
        if not show:
            st.warning("Kênh này chưa đồng bộ Trưng bày sản phẩm → chưa có ID để gắn giỏ. Vào tab Kênh & sản phẩm bấm "
                       "'Đồng bộ Trưng bày' rồi quay lại chọn lại sản phẩm.")
        sel_ids = [j["id"] for j in jobs if st.session_state.get(k("sel", j["id"]))]

        # ----- Đăng ngay hay hẹn giờ -----
        _chobj = next((c for c in S.get("channels", []) if c["name"] == chname), None)
        _pn = bool((_chobj or {}).get("post_now"))
        _pn_new = st.toggle("Đăng ngay khi bấm Xác nhận (không hẹn giờ, đăng lần lượt từng video)", _pn,
                            key=f"pn_{slug(chname)}",
                            help="Bật: bấm Xác nhận video nào thì bộ đăng đăng thẳng video đó lên TikTok, lần lượt theo "
                                 "thứ tự xác nhận. Tắt: hẹn giờ theo lịch giờ vàng như bình thường. Lưu riêng cho kênh này.")
        if _chobj is not None and _pn_new != _pn:
            _chobj["post_now"] = bool(_pn_new)
            save_settings(S)
            st.rerun()
        if not _pn:
            _dc = lich.day_counts(chname)
            _thieu = [(d, c, p) for d, c, p in _dc[1:] if c < p]  # bỏ hôm nay (giờ đã qua không xếp thêm được)
            with st.expander("Số video từng ngày" + (f" · {len(_thieu)} ngày còn thiếu" if _thieu else " · đủ"),
                             expanded=False):
                st.markdown(" ".join(
                    f'<span style="display:inline-block;margin:3px;padding:4px 10px;border-radius:10px;'
                    f'background:{"rgba(190,18,60,.18)" if c < p and i else "rgba(4,120,87,.18)"}">'
                    f'{d:%d/%m} <b>{c}/{p}</b></span>' for i, (d, c, p) in enumerate(_dc)), unsafe_allow_html=True)
                if _thieu:
                    st.caption("Ngày tô đỏ còn thiếu: " + ", ".join(f"{d:%d/%m} thiếu {p - c}" for d, c, p in _thieu)
                               + ". Lần sau bác thêm video vào CHƯA UP, tool tự xếp video mới vào các ngày này trước "
                               "cho đủ số video/ngày, rồi mới sang ngày tiếp theo. Video đã có lịch giữ nguyên giờ.")
                else:
                    st.caption("Các ngày đã đủ số video. Video mới thêm vào sẽ xếp tiếp sau ngày cuối.")
        if _pn:
            st.info("Kênh này **đăng ngay khi xác nhận**: giờ ghi ở từng video không dùng tới. Bấm Xác nhận video nào "
                    "là video đó vào hàng đăng ngay (mỗi video cách nhau vài chục giây).")

        # ----- Xếp lịch -----
        with st.expander("Xếp lịch tự động (ưu tiên giờ vàng)", expanded=False):
            p = channel_plan(S, chname)
            st.caption(f"Cài đặt này **lưu riêng cho kênh {chname}**: lần sau tự điền sẵn, và tool dùng nó để tự xếp "
                       f"lịch sau khi phân tích. Giờ vàng ngoài khung 'Đăng từ - Đến' sẽ không dùng.")
            a1, a2, a3, a4 = st.columns(4)
            sd = a1.date_input("Từ ngày", datetime.now().date(), key=f"pl_d_{slug(chname)}", format="DD/MM/YYYY")
            stt = a2.time_input("Ngày đầu: bắt đầu lúc", sch.round5(datetime.now() + timedelta(minutes=30)).time(),
                                key=f"pl_t_{slug(chname)}", step=300)
            per_day = a3.number_input("Số video/ngày", 1, 30, int(p["per_day"]), key=f"pl_n_{slug(chname)}")
            gap = a4.number_input("Cách nhau ít nhất (phút)", 5, 1440, int(p["gap_min"]), 5, key=f"pl_g_{slug(chname)}")
            b1, b2, b3, b4 = st.columns(4)
            w0 = b1.text_input("Mỗi ngày chỉ đăng từ (giờ)", p["start"], key=f"pl_w0_{slug(chname)}")
            w1 = b2.text_input("Mỗi ngày đăng đến (giờ)", p["end"], key=f"pl_w1_{slug(chname)}")
            gf = b3.checkbox("Ưu tiên giờ vàng", p["golden_first"], key=f"pl_gf_{slug(chname)}")
            gps = b4.number_input("Số video mỗi khung giờ vàng", 1, 5, int(p["golden_per_slot"]),
                                  key=f"pl_gp_{slug(chname)}", help="Tăng lên để dồn nhiều video vào giờ vàng")
            scope = st.radio("Áp dụng cho", ["all", "sel"], horizontal=True, key=f"pl_sc_{slug(chname)}",
                             format_func={"all": "Tất cả video kênh này", "sel": f"Video đang chọn ({len(sel_ids)})"}.get)
            try:
                bad_w = (datetime.strptime(w0.strip(), "%H:%M") >= datetime.strptime(w1.strip(), "%H:%M")
                         and "giờ bắt đầu phải nhỏ hơn giờ kết thúc")
            except ValueError:
                bad_w = "giờ phải ghi dạng HH:MM, ví dụ 14:50"
            if bad_w:
                st.error(f"Khung 'Đăng từ - Đến' chưa đúng: {bad_w}.")
            else:
                st.caption(f"Ngày {sd:%d/%m} bắt đầu lúc **{stt:%H:%M}** · các ngày sau đăng từ **{w0.strip()}** "
                           f"đến **{w1.strip()}**.")
                try:
                    if stt > datetime.strptime(w0.strip(), "%H:%M").time():
                        st.warning(f"Ngày đầu bắt đầu {stt:%H:%M} nhưng các ngày sau lại đăng từ {w0.strip()}. "
                                   f"Muốn ngày nào cũng từ {stt:%H:%M} thì sửa ô 'Mỗi ngày chỉ đăng từ' thành "
                                   f"{stt:%H:%M}.")
                except ValueError:
                    pass
            if st.button("Xếp lịch", key=f"pl_go_{slug(chname)}", disabled=bool(bad_w)):
                target = jobs if scope == "all" else [j for j in jobs if j["id"] in sel_ids]
                n = plan_channel(chname, target, {"start_dt": datetime.combine(sd, stt), "per_day": per_day,
                                                  "gap_min": gap, "start": w0, "end": w1, "golden_first": gf,
                                                  "golden_per_slot": gps})
                S.setdefault("plan_by_channel", {})[chname] = dict(
                    per_day=int(per_day), gap_min=int(gap), start=w0.strip(), end=w1.strip(), golden_first=bool(gf),
                    golden_per_slot=int(gps), order=channel_plan(S, chname).get("order", "folder"))
                save_settings(S)
                st.success(f"Đã xếp {n} video.")
                st.rerun()
            rows = {}
            for j in jobs:
                if j["scheduled_at"]:
                    d, t = j["scheduled_at"].split(" ")
                    rows.setdefault(d, []).append(t + (" (giờ vàng)" if golden_tag(j["scheduled_at"]) else ""))
            if rows:
                _ids = {j["id"] for j in jobs}
                _da = {}  # video ĐÃ hẹn / chờ đăng trong cùng ngày (cũng tính vào số video/ngày)
                for _j in db.list_jobs(["pending", "running", "scheduled", "done", "paused"], "tiktok", chname):
                    if _j["id"] not in _ids and _j.get("scheduled_at", "")[:10] in rows:
                        _da.setdefault(_j["scheduled_at"][:10], []).append(_j["scheduled_at"][11:])
                _pd = int(channel_plan(S, chname).get("per_day", 4))
                st.dataframe(pd.DataFrame([{
                    "Ngày": datetime.strptime(d, "%Y-%m-%d").strftime("%d/%m"),
                    "Video mới": len(v),
                    "Đã hẹn sẵn": len(_da.get(d, [])),
                    "Tổng / ngày": f"{len(v) + len(_da.get(d, []))}/{_pd}",
                    "Giờ đăng (video mới)": "  ·  ".join(sorted(v)),
                    "Giờ đã hẹn sẵn": "  ·  ".join(sorted(_da.get(d, [])))}
                    for d, v in sorted(rows.items())]), hide_index=True, width="stretch")
                if _da:
                    st.caption(f"Số video/ngày ({_pd}) tính cả video đã hẹn sẵn trên TikTok. Muốn dồn hết video mới vào "
                               f"ngày đầu thì tăng 'Số video/ngày' rồi bấm Xếp lịch lại.")

        # ----- Thao tác hàng loạt -----
        def _sel_all(js=jobs, v=True):
            for j in js:
                st.session_state[k("sel", j["id"])] = v

        def _sel_red(js=jobs):
            for j in js:
                st.session_state[k("sel", j["id"])] = needs_check(j)

        def _bulk(ids, chn=chname, **f):
            for i in ids:
                db.update_job(i, **f)
                forget(i)

        def _bulk_fav(ids, chn=chname):
            """Mỗi video lấy 1 âm thanh Yêu thích đúng sản phẩm (kênh mình trước, thiếu thì mượn kênh khác)."""
            used, used_b, ok, borrowed, why = {}, {}, 0, 0, []
            for i in ids:
                jj = db.get_job(i) or {}
                upd_, reason = snd.fav_for(chn, jj.get("item_key") or "", S, used, used_b)
                if upd_:
                    db.update_job(i, music_by_user=1, **upd_)
                    ok += 1
                    borrowed += upd_["music_mode"] == "local"
                else:
                    why.append(f"{Path(jj.get('video_path') or '').name}: {reason}")
                forget(i)
            st.session_state[f"favmsg_{slug(chn)}"] = (ok, len(why), borrowed, why)

        def _bulk_item(ids, key, chn=chname):
            products, cart = prod.resolve(S, chn, key)
            _bulk(ids, item_key=key, products=products, cart_name=cart, reviewed=1)

        def _bulk_keep(ids, which):
            for i in ids:
                j = db.get_job(i)
                ds = prod.resolve(S, j["channel"], j["item_key"], tat_ca=True)[0] or j["products"]
                if which == "all":
                    products = ds
                else:  # giỏ 1 / giỏ 2 theo danh sách ghép (video giờ chỉ tự gắn 1 mã)
                    products = ds[which:which + 1] or j["products"][:1]
                db.update_job(i, products=products)
                forget(i)

        def _bulk_shop(ids, shop):
            miss = 0
            for i in ids:
                j = db.get_job(i)
                if not j or not j.get("item_key"):
                    continue
                products = prod.pick_by_shop(S, j["channel"], j["item_key"], shop)
                if products:
                    db.update_job(i, products=products)
                    forget(i)
                else:
                    miss += 1
            if miss:
                st.toast(f"{miss} video không có mã của shop đó → giữ nguyên.")

        with st.container(border=True, key=f"card_bulk_{slug(chname)}"):
            _ck = slug(chname)
            _sel_jobs = [j for j in jobs if j["id"] in sel_ids]
            _sig = f"{len(sel_ids)}_{hash(tuple(sorted(sel_ids))) & 0xffffff}"

            def _seg(label, opts, cur, fmt, key, apply, help_=None):
                """Lựa chọn áp dụng NGAY cho video đang chọn; lựa chọn đang đúng với các video đó được tô màu."""
                wk = f"{key}_{_ck}_{_sig}_{cur}"

                def _cb():
                    v = st.session_state.get(wk)
                    if v is not None and sel_ids:
                        apply(sel_ids, v)
                st.segmented_control(label, opts, default=cur, format_func=fmt, key=wk, on_change=_cb,
                                     disabled=not sel_ids, help=help_)

            def _same(field, conv=lambda v: v):
                vals = {conv(j.get(field)) for j in _sel_jobs}
                return vals.pop() if len(vals) == 1 else None

            st.markdown(f"**Thao tác hàng loạt** · đang chọn **{len(sel_ids)}/{len(jobs)}** video")
            r1 = st.columns([1, 1, 1.5, 1.5, 1.4])
            r1[0].button("Chọn tất cả", key=f"sa_{_ck}", on_click=_sel_all, width="stretch",
                         type="primary" if jobs and len(sel_ids) == len(jobs) else "secondary")
            r1[1].button("Bỏ chọn", key=f"sn_{_ck}", on_click=_sel_all, kwargs={"v": False}, width="stretch",
                         disabled=not sel_ids)
            r1[2].button("Chọn video cần kiểm tra", key=f"sr_{_ck}", on_click=_sel_red, width="stretch")
            r1[3].button("Đánh dấu đã kiểm tra", key=f"rv_{_ck}", disabled=not sel_ids, width="stretch",
                         on_click=lambda ids=sel_ids: _bulk(ids, reviewed=1),
                         help="Cho các video đang chọn: bác đã xem và xác nhận sản phẩm đúng")
            with r1[4].popover("Bỏ video", disabled=not sel_ids, width="stretch"):
                st.write(f"Bỏ **{len(sel_ids)}** video đang chọn?")
                st.button("Chuyển vào VIDEO LỖI", key=f"delx_{_ck}", type="primary",
                          on_click=lambda ids=sel_ids: [discard_cb(i) for i in ids])
                st.button("Chỉ bỏ khỏi danh sách (để lại CHƯA UP)", key=f"del_{_ck}",
                          on_click=lambda ids=sel_ids, c_=chname: (db.delete_jobs(ids), [forget(i) for i in ids],
                                                                   _don_sau_khi_bo(c_)))

            # ----- Thứ tự đăng (cả kênh) -----
            st.markdown('<div class="sx-grp" style="--c:#2563eb">Thứ tự đăng · cả kênh</div>', unsafe_allow_html=True)
            _po = channel_plan(S, chname).get("order", "folder")
            ro = st.columns([4, 1])

            def _po_cb(k_=f"po_{_ck}"):
                v = st.session_state.get(k_)
                if v and v != channel_plan(S, chname).get("order", "folder"):
                    S.setdefault("plan_by_channel", {}).setdefault(chname, {})["order"] = v
                    save_settings(S)
                    n_ = xao_thu_tu(chname, v)
                    st.session_state[f"pomsg_{_ck}"] = f"Đã xếp lại thứ tự {n_} video ({sch.ORDERS[v].lower()})."
            if st.session_state.get(f"po_{_ck}") is None:
                st.session_state[f"po_{_ck}"] = _po
            ro[0].segmented_control("Thứ tự đăng", list(sch.ORDERS), key=f"po_{_ck}",
                                    format_func={"folder": "Theo thư mục (tên file)", "mix": "Xen kẽ sản phẩm",
                                                 "random": "Ngẫu nhiên"}.get,
                                    on_change=_po_cb, label_visibility="collapsed",
                                    help="Đổi là tool xếp lại NGAY các video chờ duyệt: giữ nguyên các khung giờ, chỉ đổi "
                                         "video nào đăng giờ nào. Xen kẽ / Ngẫu nhiên: 2 video cùng sản phẩm không đăng "
                                         "liền nhau. Video mới phân tích sau này cũng xếp theo cách này.")
            if _po == "random" and ro[1].button("Xáo lại", key=f"poshuf_{_ck}", width="stretch",
                                                help="Xáo ngẫu nhiên lần nữa (vẫn không để 2 video cùng sản phẩm liền nhau)"):
                st.session_state[f"pomsg_{_ck}"] = f"Đã xáo lại {xao_thu_tu(chname, 'random')} video."
                st.rerun()
            _pm = st.session_state.pop(f"pomsg_{_ck}", None)
            if _pm:
                st.success(_pm)

            # ----- Sản phẩm & giỏ -----
            st.markdown('<div class="sx-grp" style="--c:#16a34a">Sản phẩm &amp; giỏ hàng</div>', unsafe_allow_html=True)
            r2 = st.columns([2.2, 1.2, 1.2])
            bi = r2[0].selectbox("Sản phẩm", [""] + list(ITEMS), key=f"bi_{_ck}", label_visibility="collapsed",
                                 format_func=lambda x: ITEMS[x]["name"] if x else "— Không gắn giỏ (video kiến thức) —")
            r2[1].button("Gắn cho video chọn", key=f"bia_{_ck}", disabled=not sel_ids, width="stretch", type="primary",
                         on_click=_bulk_item, args=(sel_ids, bi))
            with r2[2].popover("Chọn shop / giỏ", disabled=not sel_ids, width="stretch"):
                _shn = prod.shop_names(S, chname)
                if _shn:
                    st.caption("Gắn mã của shop nào cho các video đang chọn:")
                    for _si, _sn in enumerate(_shn):
                        st.button(f"Chỉ shop {_sn}", key=f"bs{_si}_{_ck}", on_click=_bulk_shop, args=(sel_ids, _sn))
                    if len(_shn) > 1:
                        st.button("Cả 2 shop (mỗi shop 1 mã)", key=f"bsa_{_ck}", on_click=_bulk_shop,
                                  args=(sel_ids, "all"))
                    st.divider()
                else:
                    st.caption("Muốn chọn theo shop: ghi tên shop cho sản phẩm ở tab Kênh & sản phẩm.")
                st.caption("Sản phẩm có 2 giỏ trùng nhau trong Trưng bày: chọn giỏ nào gắn cho video đang chọn.")
                st.button("Chỉ giữ giỏ 1", key=f"k1_{_ck}", on_click=_bulk_keep, args=(sel_ids, 0))
                st.button("Chỉ giữ giỏ 2", key=f"k2_{_ck}", on_click=_bulk_keep, args=(sel_ids, 1))
                st.button("Gắn đủ cả 2 giỏ", key=f"ka_{_ck}", on_click=_bulk_keep, args=(sel_ids, "all"))

            # ----- Âm thanh -----
            st.markdown('<div class="sx-grp" style="--c:#db2777">Âm thanh</div>', unsafe_allow_html=True)
            r3 = st.columns([2.2, 1.2, 1.2])
            bm = r3[0].selectbox("Nhạc nền", mus_opts, key=f"bm_{_ck}", format_func=lambda x: mus_fmt.get(x, x),
                                 label_visibility="collapsed")
            # chọn hết video của kênh -> áp dụng luôn cho video còn đang phân tích (xong sau vẫn giữ nhạc bác chọn)
            _dang_pt = [x["id"] for x in db.list_jobs(["analyzing"], "tiktok", chname)] \
                if sel_ids and set(sel_ids) == {x["id"] for x in jobs} else []
            if _dang_pt:
                st.caption(f"Còn {len(_dang_pt)} video đang phân tích: bấm Áp dụng nhạc thì các video đó cũng theo.")
            r3[1].button("Áp dụng nhạc", key=f"bma_{_ck}", disabled=not sel_ids, width="stretch", type="primary",
                         on_click=lambda ids=sel_ids, v=bm, them=_dang_pt: (
                             _bulk_fav(ids) if v == "auto::favitem" else _bulk(
                                 ids + them, music_mode=v.partition("::")[0] if v != "none" else "none",
                                 music_ref=v.partition("::")[2], music_by_user=1)))
            with r3[2]:
                _seg("Âm gốc của video đang chọn", [0, 1], _same("keep_audio", lambda v: 1 if v is None else int(v)),
                     {0: "Tắt âm gốc", 1: "Giữ âm gốc"}.get, "ka_bulk", lambda ids, v: _bulk(ids, keep_audio=int(v)),
                     "Ô tô màu = trạng thái của các video đang chọn. Bấm để đổi cho tất cả video đang chọn.")
            if not any(f.get("items") for f in favs):  # kênh không có âm thanh riêng -> mượn ngay tại đây
                _pool = snd.shared_pool(chname, S)
                _lenders = []
                for c2 in S.get("channels", []):
                    if c2["name"] == chname:
                        continue
                    _fs = [f for f in snd.load_favs(c2["name"]) if f.get("items") and f.get("file")
                           and not f.get("skip")]
                    _closed = [f for f in _fs if not snd.is_shared(f, S)]
                    if _closed:
                        _lenders.append((c2["name"], len(_fs), len(_closed)))
                st.info(f"Kênh này không có âm thanh Yêu thích riêng → mượn âm thanh đúng sản phẩm của kênh khác "
                        f"(ghép vào video, tắt âm gốc). Đang mượn được **{len(_pool)}** âm thanh."
                        + (" Bấm nút dưới để cho mượn thêm, rồi chọn «Tự động: âm thanh Yêu thích đúng sản phẩm» "
                           "→ Áp dụng nhạc." if _lenders else ""))

                def _cho_muon(src):
                    fs_ = snd.load_favs(src)
                    for f_ in fs_:
                        if f_.get("items") and not f_.get("skip"):
                            f_["share"] = True
                    snd.save_favs(src, fs_)
                    st.session_state[f"favmsg_{_ck}_lend"] = src
                _lc = st.columns(min(3, len(_lenders)) or 1)
                for _i, (src, n_all, n_closed) in enumerate(_lenders[:3]):
                    _lc[_i].button(f"Mượn {n_all} âm thanh của «{src}»", key=f"lend_{_ck}_{slug(src)}",
                                   on_click=_cho_muon, args=(src,), width="stretch",
                                   help=f"{n_closed} âm thanh của kênh {src} đang chưa cho mượn. Bấm để cho tất cả "
                                        "âm thanh đã gắn sản phẩm được mượn. Chỉ bấm khi âm thanh là của mình / được "
                                        "phép dùng.")
                _lm = st.session_state.pop(f"favmsg_{_ck}_lend", None)
                if _lm:
                    st.success(f"Đã cho mượn âm thanh của «{_lm}». Giờ chọn «Tự động: âm thanh Yêu thích đúng sản "
                               f"phẩm» ở ô Nhạc nền → Áp dụng nhạc.")
            fm = st.session_state.pop(f"favmsg_{_ck}", None)
            if fm:
                (st.success if not fm[1] else st.warning)(
                    f"Âm thanh Yêu thích: đã gán {fm[0]} video"
                    + (f" (trong đó {fm[2]} video mượn âm thanh kênh khác, tắt hẳn âm gốc)" if fm[2] else "") + "."
                    + (f" {fm[1]} video chưa gán được: " + "; ".join(fm[3][:4]) if fm[1] else ""))
            else:
                n_lab = sum(1 for f in favs if f.get("items"))
                n_mute = sum(1 for j in jobs if j.get("keep_audio") is not None and int(j["keep_audio"]) == 0)
                st.caption(f"Âm thanh Yêu thích đúng sản phẩm: chọn «Tự động: âm thanh Yêu thích đúng sản phẩm» rồi Áp dụng "
                           f"nhạc ({len(favs)} âm thanh, {n_lab} cái đã gắn sản phẩm; thiếu thì mượn kênh khác). "
                           f"{n_mute}/{len(jobs)} video đang tắt âm gốc.")

            # ----- Người xem -----
            st.markdown('<div class="sx-grp" style="--c:#0891b2">Người xem</div>', unsafe_allow_html=True)
            _seg("Người xem của video đang chọn", list(VIS), _same("visibility", lambda v: v or "public"), VIS.get,
                 "vis_bulk", lambda ids, v: _bulk(ids, visibility=v),
                 "Ô tô màu = trạng thái của các video đang chọn. Bấm để đổi cho tất cả video đang chọn.")

            # ----- Ảnh bìa -----
            st.markdown('<div class="sx-grp" style="--c:#f59e0b">Ảnh bìa</div>', unsafe_allow_html=True)
            rca = st.columns([1.6, 1.4, 2])
            rca[0].button("Tự gắn ảnh bìa theo sản phẩm", key=f"bthauto_{_ck}", type="primary", width="stretch",
                          disabled=not (sel_ids and themes),
                          on_click=lambda ids=sel_ids, c_=chname, m=f"thmsg_{_ck}": auto_theme_cb(ids, c_, m),
                          help="Mỗi video lấy ảnh trong thư mục ẢNH BÌA trùng tên sản phẩm (vd Kích rễ TC01.png)")
            rca[1].button("Trả về ảnh bìa AI chọn", key=f"baic_{_ck}", disabled=not sel_ids, width="stretch",
                          on_click=lambda ids=sel_ids, m=f"thmsg_{_ck}": ai_cover_cb(ids, m),
                          help="Bỏ ảnh bìa đã đổi / tải lên, dùng lại khung hình thấy rõ sản phẩm nhất")
            rcv = st.columns([2.2, 1.2, 1.2])
            bth = rcv[0].selectbox("Ảnh bìa có sẵn (theme)", themes or [""], key=f"bth_{_ck}", label_visibility="collapsed",
                                   format_func=lambda x: Path(x).name if x else "(chưa có ảnh theme, tải lên bên dưới)")
            rcv[1].button("Áp dụng ảnh bìa", key=f"btha_{_ck}", disabled=not (sel_ids and themes), width="stretch",
                          on_click=lambda ids=sel_ids, v=bth, m=f"thmsg_{_ck}": use_theme_cb(ids, v, m),
                          help="Video đang chọn dùng ảnh này làm ảnh bìa (tool tự chỉnh về đúng khung video)")
            with rcv[2].popover("Thư viện ảnh bìa", width="stretch"):
                tnk = f"thn_{_ck}"
                twk = f"thup_{_ck}_{st.session_state.get(tnk, 0)}"
                st.file_uploader("Thêm ảnh theme (jpg, png, webp)", type=["jpg", "jpeg", "png", "webp"],
                                 accept_multiple_files=True, key=twk, on_change=upload_theme_cb,
                                 args=(twk, tnk, [], f"thmsg_{_ck}"))
                if themes and bth:
                    st.button(f"Bỏ ảnh «{Path(bth).name}» khỏi thư viện", key=f"bthd_{_ck}",
                              on_click=lambda v=bth, m=f"thmsg_{_ck}": del_theme_cb(v, m),
                              help="Cất vào ẢNH BÌA\\_DA_BO (không xoá hẳn). Video đang dùng ảnh này về bìa AI chọn.")
                if ROOT:
                    st.caption(f"Ảnh nằm ở **{cov.cover_dir(ROOT)}** (bỏ ảnh vào đó cũng được). Đặt tên ảnh theo tên sản "
                               "phẩm để tool tự gắn, vd «Kích rễ TC01.png».")
            thm = st.session_state.pop(f"thmsg_{_ck}", None)
            if thm:
                st.info(thm)
            cbp = (S.get("cover_by_product") or {}).get(chname) or {}
            with st.expander(f"Ảnh bìa mặc định theo sản phẩm · đã đặt {sum(1 for v in cbp.values() if v)} sản phẩm"):
                if not themes:
                    st.caption("Thư viện chưa có ảnh: thêm ảnh ở nút Thư viện ảnh bìa trước.")
                names = [""] + [Path(x).name for x in themes]
                for it in S.get("items", []):
                    cur = cbp.get(it["key"], "")
                    opts = names + ([cur] if cur and cur not in names else [])
                    cc = st.columns([1.4, 2.4, 0.6])
                    cc[0].markdown(f"**{it['name']}**")
                    kk = f"cbp_{_ck}_{it['key']}"
                    cc[1].selectbox("Ảnh bìa mặc định", opts, index=opts.index(cur), key=kk,
                                    format_func=lambda x: x or "— Không đặt (dùng khung hình AI chọn)",
                                    label_visibility="collapsed", on_change=save_cover_default,
                                    args=(chname, it["key"], kk))
                    if cur and (cov.cover_dir(ROOT) / cur).exists():
                        try:
                            cc[2].image(cov.thumb(cov.cover_dir(ROOT) / cur), width=46)
                        except Exception:
                            pass
                st.caption("Video của sản phẩm đó (bác chưa tự chọn bìa) tự dùng ảnh này; đổi sản phẩm thì bìa đổi theo. "
                           "Lưu riêng cho từng kênh.")

            # ----- AI -----
            st.markdown('<div class="sx-grp" style="--c:#7c3aed">AI · caption</div>', unsafe_allow_html=True)

            def _redo_cap(ids):
                for i in ids:
                    db.update_job(i, status="analyzing", redo_caption=1, ai_model=default_model())
                    forget(i)
                worker.start()

            r4 = st.columns([1.4, 1.4, 2.6])
            r4[0].button("Viết lại caption", key=f"rcap_{_ck}", disabled=not sel_ids, width="stretch", type="primary",
                         on_click=_redo_cap, args=(sel_ids,),
                         help="AI viết lại caption theo Hướng dẫn trong Cài đặt. Giữ nguyên sản phẩm, ảnh bìa, giờ đăng.")
            r4[1].button("Phân tích lại", key=f"rax_{_ck}", disabled=not sel_ids, width="stretch",
                         on_click=lambda ids=sel_ids: [reanalyze_cb(i) for i in ids],
                         help="Phân tích lại từ đầu (nhận sản phẩm, gắn giỏ, ảnh bìa, caption). Giữ nguyên giờ đăng.")
            r4[2].caption("Mức AI: **" + MODELS.get(default_model(), NO_AI_LABEL) + "** · đổi ở Cài đặt")

        # ----- Từng video -----
        per_page = 10
        pages = max(1, (len(jobs) + per_page - 1) // per_page)
        pg = st.selectbox("Trang", range(1, pages + 1), key=f"pg_{slug(chname)}") if pages > 1 else 1
        for j in jobs[(pg - 1) * per_page: pg * per_page]:
            jid = j["id"]
            if bad_ids and any(p["id"] in bad_ids for p in j["products"]):
                j["products"] = [p for p in j["products"] if p["id"] not in bad_ids]
                db.update_job(jid, products=j["products"])
                forget(jid, ("pr",))
            init_state(j)
            with st.container(border=True, key=f"card_{jid}"):
                c0, c1, c2, c3 = st.columns([0.3, 1.25, 2.3, 2.6])
                c0.checkbox("chọn", key=k("sel", jid), label_visibility="collapsed")
                with c1:
                    if j.get("cover_path") and Path(j["cover_path"]).exists():
                        try:
                            st.image(cov.thumb(j["cover_path"]), width=170)  # ảnh nhỏ: đỡ nặng giao diện
                        except Exception:
                            st.image(j["cover_path"], width=170)
                        if cov.theme_name(j["cover_path"]):
                            st.caption(("Bìa theme: " if int(j.get("cover_by_user") or 0) else "Bìa mặc định: ")
                                       + cov.theme_name(j["cover_path"]))
                    thm_j = st.session_state.pop(f"thmsg_{jid}", None)
                    if thm_j:
                        st.info(thm_j)
                    with st.popover("Đổi ảnh bìa"):
                        _ai = ana.ai_cover(j)
                        if _ai and j.get("cover_path") != _ai:
                            st.button("Trả về ảnh bìa AI chọn (rõ sản phẩm nhất)", key=f"aic_{jid}", type="primary",
                                      on_click=ai_cover_cb, args=([jid], f"thmsg_{jid}"))
                        st.caption("Chọn khung thấy rõ sản phẩm nhất / có người cầm sản phẩm")
                        fr = j["frames"]
                        for r0 in range(0, len(fr), 5):
                            cc = st.columns(5)
                            for i in range(r0, min(r0 + 5, len(fr))):
                                with cc[i - r0]:
                                    if Path(fr[i]["thumb"]).exists():
                                        st.image(fr[i]["thumb"], width=90)
                                    st.button("Chọn", key=f"cv_{jid}_{i}", on_click=set_cover_cb, args=(jid, i))
                        st.markdown("**Hoặc dùng ảnh bìa có sẵn (theme)**")
                        if themes:
                            tc = st.columns([2, 1])
                            tsel = tc[0].selectbox("Ảnh theme", themes, key=f"th_{jid}", format_func=lambda x: Path(x).name,
                                                   label_visibility="collapsed")
                            tb = tc[0].columns(2)
                            tb[0].button("Dùng ảnh này", key=f"thb_{jid}", on_click=use_theme_cb,
                                         args=([jid], tsel, f"thmsg_{jid}"))
                            tb[1].button("Bỏ khỏi thư viện", key=f"thd_{jid}", on_click=del_theme_cb,
                                         args=(tsel, f"thmsg_{jid}"),
                                         help="Ảnh lỡ tải lên: bỏ khỏi thư viện ẢNH BÌA (cất vào ẢNH BÌA\\_DA_BO). "
                                              "Video đang dùng ảnh này về lại bìa AI chọn.")
                            try:
                                tc[1].image(cov.thumb(tsel), width=80)
                            except Exception:
                                tc[1].caption("(không xem trước được)")
                        tnk = f"thn_{jid}"
                        twk = f"thup_{jid}_{st.session_state.get(tnk, 0)}"
                        st.file_uploader("Tải ảnh lên, dùng luôn cho video này", type=["jpg", "jpeg", "png", "webp"],
                                         key=twk, on_change=upload_theme_cb, args=(twk, tnk, [jid], f"thmsg_{jid}"))
                        dft = cov.default_for(S, chname, j.get("item_key"))
                        if dft and int(j.get("cover_by_user") or 0):
                            st.button(f"Dùng bìa mặc định của sản phẩm ({dft})", key=f"rcv_{jid}",
                                      on_click=reset_cover_cb, args=(jid,))
                    st.caption(Path(j["video_path"]).name)
                    with st.popover("Xem video"):
                        if st.session_state.get(f"play_{jid}"):
                            try:
                                prv = ana.WORK_DIR / str(jid) / "xem_thu.mp4"
                                prv.parent.mkdir(parents=True, exist_ok=True)
                                st.video(make_preview(j["video_path"], str(prv)))
                            except Exception as e:
                                st.error(str(e))
                        else:
                            st.button("Phát", key=f"pl_{jid}",
                                      on_click=lambda i=jid: st.session_state.__setitem__(f"play_{i}", True))
                    with st.popover("Bỏ video"):
                        st.write("Chuyển video này vào thư mục **VIDEO LỖI** và bỏ khỏi danh sách duyệt?")
                        st.button("Xác nhận chuyển", key=f"dx_{jid}", type="primary", on_click=discard_cb, args=(jid,))
                with c2:
                    if not j["frames"]:
                        st.warning("Video này chưa phân tích xong.")
                        st.button("Phân tích lại", key=f"ra_{jid}", on_click=reanalyze_cb, args=(jid,))
                    st.markdown(conf_badge(int(j["confidence"] or 0), j["item_key"], j.get("reviewed")),
                                unsafe_allow_html=True)
                    if j.get("ai_note"):
                        st.caption(j["ai_note"])
                    st.selectbox("Sản phẩm trong video", [""] + list(ITEMS), key=k("it", jid),
                                 format_func=lambda x: ITEMS[x]["name"] if x in ITEMS else "— Không gắn giỏ (video kiến thức) —",
                                 on_change=save_item, args=(jid, chname))
                    if st.session_state[k("it", jid)]:
                        _sel_p = [p["id"] for p in (j.get("products") or [])]
                        _cands = prod.candidates(S, chname, st.session_state[k("it", jid)], _sel_p)
                        st.markdown("**Sản phẩm sẽ gắn** · bấm chọn đúng mã (xem ảnh, giá, shop)")
                        _shn = prod.shop_names(S, chname)
                        _tags, _snm = prod.shop_tags(chname), prod.seller_names(chname)
                        _cmap = {c["id"]: c for c in _cands}
                        if _shn:
                            _sc = st.columns(len(_shn) + (1 if len(_shn) > 1 else 0))
                            _cur_shops = {prod.shop_of(chname, _cmap.get(i, i), _tags, _snm) for i in _sel_p} - {""}
                            for _si, _sn in enumerate(_shn):
                                _sc[_si].button(f"Shop {_sn}", key=f"psh{_si}_{jid}", width="stretch",
                                                type="primary" if _cur_shops == {_sn} else "secondary",
                                                on_click=pick_shop, args=(jid, chname, st.session_state[k("it", jid)], _sn))
                            if len(_shn) > 1:
                                _sc[-1].button("Cả 2 shop", key=f"psa_{jid}", width="stretch",
                                               type="primary" if len(_cur_shops) > 1 else "secondary",
                                               on_click=pick_shop, args=(jid, chname, st.session_state[k("it", jid)], "all"))
                        _pc = st.columns(3)
                        for _n, _p in enumerate(_cands[:6]):
                            with _pc[_n % 3].container(border=True, key=f"pcard_{jid}_{_p['id']}"):
                                _im = prod.image_of(chname, _p["id"]) or (_p.get("image") if str(
                                    _p.get("image", "")).startswith("http") else "")
                                if _im:
                                    st.image(_im, width="stretch")
                                st.markdown(
                                    f"<div style='font-size:12.5px;line-height:1.3'><b>{html_escape(_p.get('name', ''))[:70]}"
                                    f"</b><br>{html_escape(_p.get('price', ''))} · tồn {html_escape(str(_p.get('stock', '')))}"
                                    + (f"<br>Shop: <b>{html_escape(prod.shop_of(chname, _p, _tags, _snm))}</b>"
                                       if prod.shop_of(chname, _p, _tags, _snm) else "")
                                    + f"<br><span style='opacity:.7'>mã …{str(_p['id'])[-6:]}</span></div>",
                                    unsafe_allow_html=True)
                                _on = _p["id"] in _sel_p
                                st.button("Đang gắn ✓" if _on else "Gắn mã này", key=f"pk_{jid}_{_p['id']}",
                                          type="primary" if _on else "secondary", width="stretch",
                                          on_click=toggle_product, args=(jid, chname, _p["id"]))
                        if _tt_rest.get(chname):
                            st.error(f"TikTok đang TẠM KHOÁ quyền gắn sản phẩm của kênh này đến {_tt_rest[chname]} "
                                     "(Account restricted) → video đăng lên sẽ KHÔNG có giỏ / nút Mua. Xem lý do ở "
                                     "TikTok Shop > Tài khoản > Vi phạm.")
                        if len(_sel_p) > 1:
                            st.warning(f"Video đang gắn {len(_sel_p)} sản phẩm. TikTok chỉ hiện 1 giỏ trên video, khách phải "
                                       "bấm vào mới thấy sản phẩm thứ 2; 2 mã của 2 shop khác nhau dễ làm khách không bấm Mua "
                                       "được. Nên gắn 1 mã.")
                        with st.expander("Chọn sản phẩm khác trong Trưng bày"):
                            opts = [p["id"] for p in show] + [i for i in st.session_state[k("pr", jid)] if i not in smap]
                            st.multiselect("Sản phẩm sẽ gắn", opts, key=k("pr", jid),
                                           placeholder="Chọn sản phẩm trong Trưng bày",
                                           format_func=lambda i: prod.label(smap.get(i, {"id": i, "name": "(chưa đồng bộ)"})),
                                           on_change=save_products, args=(jid, chname))
                        cc = st.columns([3, 1])
                        cc[0].text_input("Tên giỏ hàng hiện trên video (tối đa 30 ký tự)", key=k("cart", jid),
                                         max_chars=30, on_change=save, args=(jid, "cart_name", "cart"))
                        cc[1].write("")
                        cc[1].button("Mẫu", key=f"tpl_{jid}", help="Lưu làm tên giỏ mẫu: lần sau kênh này tự dùng tên này",
                                     on_click=save_cart_template,
                                     args=(chname, jid))
                    if int(j["confidence"] or 0) < 60 and not int(j.get("reviewed") or 0):
                        st.checkbox("Tôi đã kiểm tra, sản phẩm đúng rồi", key=k("rev", jid),
                                    on_change=save, args=(jid, "reviewed", "rev", int))
                with c3:
                    st.text_area("Mô tả (caption)", key=k("cap", jid), height=105,
                                 on_change=save, args=(jid, "caption", "cap"))
                    st.text_input("Hashtag (cách nhau dấu phẩy)", key=k("tag", jid),
                                  on_change=save, args=(jid, "hashtags", "tag"))
                    cc = st.columns([1.35, 0.9, 1.25])
                    cc[0].date_input("Ngày đăng", key=k("d", jid), format="DD/MM/YYYY", on_change=save_time, args=(jid,))
                    cc[1].time_input("Giờ", key=k("t", jid), step=300, on_change=save_time, args=(jid,))
                    cc[2].selectbox("Người xem", list(VIS), key=k("vis", jid), format_func=VIS.get,
                                    on_change=save, args=(jid, "visibility", "vis"))
                    if j["scheduled_at"]:
                        st.markdown(f"{datetime.strptime(j['scheduled_at'], FMT):%d/%m %H:%M}"
                                    + golden_tag(j["scheduled_at"]), unsafe_allow_html=True)
                    match = [x for x in fav_opts if j.get("item_key") and j["item_key"] in fav_items.get(x, [])]
                    mus_opts_j = ["none"] + list(amo) + match + [x for x in fav_opts if x not in match] + local_opts
                    if st.session_state[k("mu", jid)] not in mus_opts_j:
                        mus_opts_j = mus_opts_j + [st.session_state[k("mu", jid)]]
                    st.selectbox("Nhạc nền", mus_opts_j, key=k("mu", jid), format_func=lambda x: mus_fmt.get(x, x),
                                 on_change=save_music, args=(jid,))
                    st.checkbox("Giữ âm thanh gốc", key=k("ka", jid), on_change=save, args=(jid, "keep_audio", "ka", int),
                                help="Bỏ tick = tắt tiếng gốc của video (tool tắt trên bản sao, video trong máy giữ nguyên)")
                    if not st.session_state[k("ka", jid)] and st.session_state[k("mu", jid)] == "none":
                        st.warning("Đã tắt âm gốc mà chưa chọn nhạc → video sẽ KHÔNG có tiếng.")
                    mv = st.session_state[k("mu", jid)]
                    src = favfile.get(mv) if mv.startswith("tiktok::") else (mv[7:] if mv.startswith("local::") else None)
                    if src and Path(src).exists():
                        st.audio(src)
                    if mv.startswith("tiktok::") and not int(j.get("music_by_user") or 0):
                        n_alt = sum(1 for f in favs if j.get("item_key") and j["item_key"] in (f.get("items") or [])
                                    and f.get("file"))
                        rb = st.columns([3, 1.1])
                        rb[0].caption("Tool tự gắn âm thanh Yêu thích nói đúng sản phẩm (đã tắt âm gốc). Nghe thử, "
                                      "không ưng thì bấm Bài khác hoặc chọn bài khác ở ô Nhạc nền.")
                        rb[1].button("Bài khác", key=f"nx_{jid}", on_click=next_fav, args=(jid, chname),
                                     disabled=n_alt < 2, help=f"Sản phẩm này có {n_alt} âm thanh Yêu thích")

        # ----- Xác nhận -----
        def confirm(ids, chn=chname):
            bad = []
            for i in ids:
                j = db.get_job(i)
                if needs_check(j):
                    bad.append(f"{Path(j['video_path']).name}: chấm đỏ, chưa tick 'Tôi đã kiểm tra'")
                elif j["item_key"] and not j["products"]:
                    bad.append(f"{Path(j['video_path']).name}: chưa chọn sản phẩm để gắn (hoặc chọn 'Không gắn giỏ')")
                elif j["products"] and not (j["cart_name"] or "").strip():
                    bad.append(f"{Path(j['video_path']).name}: chưa có tên giỏ hàng")
            if bad:
                st.session_state[f"cf_err_{slug(chn)}"] = bad
                return
            now_ = datetime.now()
            try:  # trước khi xác nhận: giữ giờ bác đã xếp, chỉ dời video giờ đã qua / quá sát / trùng giờ
                from core import lich as _l
                _l.sua_gio_hong(S, chn)
            except Exception:
                pass
            if post_now(S, chn) and len(ids) > 1:  # đăng ngay nhiều video: sắp theo thứ tự đăng bác chọn
                ids = [x["id"] for x in sch.order_jobs([db.get_job(i) for i in ids],
                                                        channel_plan(S, chn).get("order", "folder"))]
            for n_, i in enumerate(ids):
                j = db.get_job(i)
                if post_now(S, chn):  # đăng ngay: giờ đã qua theo đúng thứ tự -> bộ đăng đăng thẳng lần lượt
                    db.update_job(i, scheduled_at=(now_ - timedelta(minutes=len(ids) - n_)).strftime(FMT))
                elif not j["scheduled_at"]:
                    db.update_job(i, scheduled_at=sch.round5(datetime.now()).strftime(FMT))
                db.update_job(i, status="pending")
                stats.record("xac_nhan", j)
                forget(i)
                st.session_state.pop(k("sel", i), None)
            st.session_state[f"cf_ok_{slug(chn)}"] = len(ids)

        cc = st.columns(2)
        cc[0].button(f"Xác nhận đăng {len(sel_ids)} video đã chọn", key=f"cfs_{slug(chname)}",
                     disabled=not sel_ids, on_click=confirm, args=(sel_ids,))
        cc[1].button(f"Xác nhận đăng TẤT CẢ {len(jobs)} video kênh {chname}", key=f"cfa_{slug(chname)}",
                     type="primary", on_click=confirm, args=([j["id"] for j in jobs],))
        for e in st.session_state.pop(f"cf_err_{slug(chname)}", []):
            st.error(e)
        if st.session_state.get(f"cf_ok_{slug(chname)}"):
            st.success(f"Đã xác nhận {st.session_state.pop(f'cf_ok_{slug(chname)}')} video → bộ đăng tự động sẽ "
                       f"tải lên & hẹn giờ trên TikTok. Theo dõi ở tab Hàng chờ.")

# =============================== HÀNG CHỜ ===============================
for _ in _show(tabs[2]):
    from core import queue_ui
    queue_ui.render(S, ROOT)

# =============================== KÊNH & SẢN PHẨM ===============================
for _ in _show(tabs[3]):
    st.subheader("Thư mục gốc")
    c1, c2, c3 = st.columns([4, 1, 1])
    root_new = c1.text_input("Thư mục gốc chứa video", ROOT, key="root_in")
    c2.write("")
    c2.write("")
    if c2.button("Chọn", key="pick_root"):
        f = pick_folder("Chọn thư mục gốc")
        if f:
            S["root_folder"] = f
            save_settings(S)
            st.rerun()
    c3.write("")
    c3.write("")
    if c3.button("Mở thư mục", disabled=not ROOT):
        open_folder(ROOT)

    st.subheader("Danh sách kênh")
    ch_df = st.data_editor(pd.DataFrame(S.get("channels") or [], columns=["name", "handle", "enabled", "profile_dir"]),
                           num_rows="dynamic", hide_index=True, width="stretch", key="ch_ed",
                           column_config={"name": "Tên kênh (= tên thư mục)", "handle": "@ tên TikTok",
                                          "enabled": st.column_config.CheckboxColumn("Dùng", default=True),
                                          "profile_dir": "Thư mục hồ sơ trình duyệt (để trống = tự tạo)"})
    if st.button("Lưu kênh & tạo thư mục", type="primary"):
        if chs.check_root(root_new):
            st.error(chs.check_root(root_new))
            st.stop()
        S["root_folder"] = root_new.strip()
        S["channels"] = [{"name": str(r["name"]).strip(), "handle": str(r.get("handle") or "").strip().lstrip("@"),
                          "enabled": bool(r.get("enabled") if r.get("enabled") is not None else True),
                          "profile_dir": str(r.get("profile_dir") or "").strip()}
                         for r in ch_df.fillna("").to_dict("records") if str(r["name"]).strip()]
        save_settings(S)
        made = chs.ensure_structure(S["root_folder"], S["channels"]) if S["root_folder"] else []
        st.success(f"Đã lưu. Tạo mới {len(made)} thư mục.")
        st.rerun()

    from core import chrome_kenh as _ck
    _ckon = st.toggle("Đăng bằng **Chrome của kênh** (cửa sổ Chrome mở sẵn, tool mở tab trong đó, đăng xong để nguyên)",
                      value=_ck.enabled(S), key="ck_on",
                      help="Bật: mỗi kênh 1 cửa sổ Chrome thật, mở 1 lần rồi để đó; tool không mở/tắt trình duyệt mới "
                           "cho từng video. Tắt: cách cũ (tool tự mở trình duyệt riêng rồi tắt sau mỗi việc).")
    if _ckon != _ck.enabled(S):
        S["chrome_kenh"] = bool(_ckon)
        save_settings(S)
        st.rerun()
    if _ckon:
        st.info("Mỗi kênh có **1 cửa sổ Chrome riêng** (hồ sơ riêng của kênh, đã có sẵn đăng nhập). Bấm **Mở Chrome của "
                "kênh** 1 lần rồi cứ để cửa sổ đó (thu nhỏ cũng được). Tool mở tab trong đó để đăng, xong tự đóng tab. "
                "Bác vào TikTok Studio, đăng nhập, xem bài ngay trong cửa sổ này. Tắt cửa sổ thì lần đăng sau tool tự "
                "mở lại. Biểu tượng ngoài màn hình (bấm **Tạo biểu tượng** lại 1 lần) cũng mở đúng cửa sổ này.")
    else:
        st.info("Mỗi kênh dùng **1 trình duyệt riêng** (hồ sơ Chrome riêng). Đăng nhập 1 lần, tool nhớ mãi. "
                "Khi tool đang đăng cho kênh nào thì KHÔNG mở biểu tượng của kênh đó.")
    for c in S.get("channels", []):
        n = c["name"]
        pdir = profile_dir(S, n)
        sc = prod.load_showcase(n)
        favs = favorites(n)
        logged = any(pdir.iterdir())
        with st.expander(f"{'' if logged else ''} {n}  ·  @{c.get('handle') or '?'}  ·  {len(sc['products'])} sản phẩm "
                         f"trưng bày  ·  {len(favs)} âm thanh yêu thích" + ("  ·  đang bận" if is_busy(n) else "")):
            st.caption(f"Hồ sơ trình duyệt: `{pdir}`")
            if _ckon:
                _an = _ck.is_hidden(n)
                _o = _ck.is_open(n) and not _an  # đang có cửa sổ hiện trên màn hình
                cc_ = st.columns([1.3, 3])
                if cc_[0].button("Mở Chrome của kênh" if not _o else "Chrome của kênh đang mở", key=f"ck_{slug(n)}",
                                 type="primary" if not _o else "secondary", disabled=_o or is_busy(n)):
                    from core.tiktok import chrome_exe as _cx
                    if not _cx():
                        st.error("Máy chưa cài Google Chrome. Cài Chrome rồi bấm lại.")
                    elif _ck.open_chrome(S, n, _cx()):
                        st.toast(f"Đã mở Chrome của kênh {n}.")
                    else:
                        st.error("Chưa mở được. Nếu đang có cửa sổ Chrome của kênh này mở bằng biểu tượng cũ, bác tắt "
                                 "cửa sổ đó rồi bấm lại.")
                cc_[1].caption("Đang mở cửa sổ: tool đăng bằng cửa sổ này (mở tab, xong đóng tab)." if _o else
                               "Đang chạy ẩn để đăng (không hiện trên màn hình). Bấm nút để mở cửa sổ xem / đăng nhập."
                               if _an else
                               "Chưa mở: tới lượt đăng tool tự mở chạy ẩn (bật «Hiện trình duyệt khi đăng» ở Hàng chờ "
                               "nếu muốn xem). Bấm nút để mở cửa sổ ngay.")
            b = st.columns(5)
            if b[0].button("Đăng nhập TikTok", key=f"lg_{slug(n)}"):
                spawn(["--login", n])
                st.info("Đã mở trình duyệt. Đăng nhập xong bấm nút vàng trên trang.")
            if b[1].button("Tạo biểu tượng", key=f"sc_{slug(n)}"):
                ok, err = make_shortcut(n)
                st.success("Đã tạo biểu tượng ngoài màn hình.") if ok else st.error(f"Không tạo được: {err}")
            _mm = handle_mismatch(n)
            if _mm:
                m1, m2 = st.columns([3, 1.3])
                m1.warning(f"Trình duyệt kênh này đang đăng nhập **@{_mm[0]}**, nhưng ô @ tên TikTok ghi **@{_mm[1]}**.")
                if m2.button(f"Dùng @{_mm[0]}", key=f"fixh_{slug(n)}", type="primary"):
                    c["handle"] = _mm[0]
                    save_settings(S)
                    st.rerun()
            if b[2].button("Đồng bộ Trưng bày", key=f"ss_{slug(n)}"):
                spawn(["--sync-showcase", n])
                st.info("Đang mở trình duyệt đọc Trưng bày sản phẩm (không đăng gì). Xong bấm Làm mới.")
            if b[3].button("Đồng bộ âm thanh Yêu thích", key=f"sf_{slug(n)}"):
                spawn(["--sync-sounds", n])
                st.info("Đang đọc mục Yêu thích + tải đoạn nghe thử. Xong bấm Làm mới.")
            if b[4].button("Chụp giao diện (báo lỗi)", key=f"in_{slug(n)}",
                           help="Khi TikTok đổi giao diện làm tool bấm sai, bấm cái này rồi gửi gói báo cáo ở tab Nhật ký"):
                spawn(["--inspect", n])
            if sc["synced_at"]:
                st.caption(f"Trưng bày đồng bộ lúc {sc['synced_at']}")
            from core.tiktok import restriction as _rst
            if _rst(n):
                st.error(f"TikTok đang TẠM KHOÁ quyền gắn sản phẩm của kênh này đến **{_rst(n)}** (Account restricted). "
                         "Video đăng trong thời gian này không gắn được giỏ / không hiện nút Mua. Bác mở TikTok Shop "
                         "(shop.tiktok.com/streamer/account/violation) để xem lý do và kháng nghị nếu bị nhầm.")
            if sc["products"]:
                with st.expander("Shop của từng sản phẩm (để chọn shop lúc duyệt)"):
                    _sel = prod.sellers(n)
                    if _sel:
                        # Trưng bày đồng bộ bản mới có mã người bán -> bác chỉ đặt tên cho từng người bán 1 lần
                        _sn = prod.seller_names(n)
                        _smap = {p["id"]: p for p in sc["products"]}
                        with st.form(f"shseller_{slug(n)}", border=True):
                            st.markdown("**Bước 1 · Đặt tên shop cho từng người bán** (app tự nhóm sản phẩm theo "
                                        "người bán, nhìn ảnh rồi gõ tên shop bác dễ nhận ra)")
                            _vals = {}
                            for _k, _cnt, _ids in _sel:
                                _c = st.columns([2.2, 1.6, 2])
                                _ims = [prod.image_of(n, i) for i in _ids[:3]]
                                _ims = [x for x in _ims if x]
                                if _ims:
                                    _c[0].image(_ims, width=56)
                                _c[1].markdown(f"**{_cnt} sản phẩm**<br><span style='font-size:12px;opacity:.75'>"
                                               + ("Cửa hàng của kênh" if _k == "cua_hang" else f"người bán …{_k[-5:]}")
                                               + "<br>" + html_escape(_smap.get(_ids[0], {}).get("name", "")[:40])
                                               + "</span>", unsafe_allow_html=True)
                                _vals[_k] = _c[2].text_input("Tên shop", _sn.get(_k, ""), key=f"sln_{slug(n)}_{_k}",
                                                             placeholder="vd: Toàn Cầu", label_visibility="collapsed")
                            if st.form_submit_button("Lưu tên shop", type="primary"):
                                prod.save_seller_names(n, _vals)
                                _nl = []
                                # tên shop = tên vừa đặt + tên còn đang ghi riêng cho sản phẩm (đổi tên không để lại tên cũ)
                                for v in list(_vals.values()) + list(prod.shop_tags(n).values()):
                                    if v.strip() and v.strip() not in _nl and v.strip() not in ("Shop 1", "Shop 2"):
                                        _nl.append(v.strip())
                                S.setdefault("channel_shops", {})[n] = _nl
                                save_settings(S)
                                st.session_state.pop(f"shed_{slug(n)}", None)
                                st.rerun()
                        _b2 = "**Bước 2 (không bắt buộc) · Sửa shop riêng từng sản phẩm** nếu app nhóm chưa đúng"
                    else:
                        st.caption("Trưng bày đồng bộ bằng bản cũ chưa có mã người bán: bấm **Đồng bộ Trưng bày** lại "
                                   "để app tự nhóm theo shop, hoặc tự đặt tên shop ở đây.")
                        _old = [x for x in prod.shop_names(S, n) if x not in ("Shop 1", "Shop 2")]
                        # Bước 1: đặt tên shop (trong khung form: gõ không làm tải lại trang)
                        with st.form(f"shname_{slug(n)}", border=True):
                            st.markdown("**Bước 1 · Đặt tên shop** (gõ tên bác dễ nhận ra, vd: Toàn Cầu, Mai Vàng)")
                            _fc = st.columns(3)
                            _in = [_fc[i].text_input(f"Shop thứ {i + 1}", _old[i] if i < len(_old) else "",
                                                     key=f"shn{i}_{slug(n)}", placeholder="Để trống nếu không có")
                                   for i in range(3)]
                            if st.form_submit_button("Lưu tên shop", type="primary"):
                                _nl = [x.strip() for x in _in if x.strip()]
                                _tg = prod.shop_tags(n)
                                # đổi tên shop -> sản phẩm đã ghi tên cũ chuyển theo tên mới
                                _ren = {o: _in[i].strip() for i, o in enumerate(_old[:3]) if _in[i].strip()}
                                for _i, _ph in enumerate(("Shop 1", "Shop 2")):
                                    if _i < len(_nl) and _ph not in _nl:
                                        _ren[_ph] = _nl[_i]
                                prod.save_shop_tags(n, {k_: _ren.get(v, v) for k_, v in _tg.items()
                                                        if _ren.get(v, v) in _nl})
                                S.setdefault("channel_shops", {})[n] = _nl
                                save_settings(S)
                                st.session_state.pop(f"shed_{slug(n)}", None)
                                st.rerun()
                        _b2 = "**Bước 2 · Chọn shop cho từng sản phẩm** (nhìn ảnh, bấm ô cột Shop)"
                    _nl = prod.shop_names(S, n)
                    _nl = [x for x in _nl if x not in ("Shop 1", "Shop 2")] or _nl
                    if not _nl:
                        st.info("Đặt tên shop ở Bước 1 và bấm «Lưu tên shop» trước, rồi mới chọn shop cho sản phẩm.")
                    else:
                        _tg, _snm = prod.shop_tags(n), prod.seller_names(n)
                        _df = pd.DataFrame([{"Ảnh": prod.thumb_uri(n, p["id"]) or None,
                                             "Sản phẩm": p.get("name", "")[:80], "Giá": p.get("price", ""),
                                             "Mã": "…" + str(p["id"])[-6:], "id": str(p["id"]),
                                             "Shop": (prod.shop_of(n, p, _tg, _snm) if prod.shop_of(n, p, _tg, _snm)
                                                      in _nl else "Chưa chọn")} for p in sc["products"]])
                        # Bước 2: chọn shop từng sản phẩm. Trong form: chọn bao nhiêu ô cũng không tải lại / mờ
                        # trang, bấm «Lưu shop» 1 lần ở cuối.
                        with st.form(f"shtag_{slug(n)}", border=False):
                            st.markdown(_b2 + ", xong bấm **Lưu shop**")
                            _ed = st.data_editor(_df, hide_index=True, width="stretch", key=f"shed_{slug(n)}",
                                                 row_height=64, disabled=["Ảnh", "Sản phẩm", "Giá", "Mã"],
                                                 column_order=["Ảnh", "Shop", "Sản phẩm", "Giá", "Mã"],
                                                 column_config={
                                                     "Ảnh": st.column_config.ImageColumn("Ảnh", width=70),
                                                     "Sản phẩm": st.column_config.TextColumn("Sản phẩm", width="large"),
                                                     "Mã": st.column_config.TextColumn("Mã", width=80),
                                                     "Shop": st.column_config.SelectboxColumn(
                                                         "Shop (bấm để chọn)", options=["Chưa chọn"] + _nl,
                                                         width=180, required=True)})
                            if st.form_submit_button("Lưu shop", type="primary"):
                                # chỉ ghi riêng sản phẩm bác chọn KHÁC với shop theo người bán
                                _goc = {p["id"]: prod.shop_of(n, p, {}, _snm) for p in sc["products"]}
                                prod.save_shop_tags(n, {r["id"]: ("" if r["Shop"] in (None, "Chưa chọn") else r["Shop"])
                                                        for r in _ed.to_dict("records")
                                                        if (r["Shop"] if r["Shop"] != "Chưa chọn" else "")
                                                        != _goc.get(r["id"], "")})
                                st.success("Đã lưu shop cho sản phẩm.")

            st.markdown("**Ghép sản phẩm nhận diện với sản phẩm trong Trưng bày + tên giỏ hàng mẫu**")
            if not sc["products"]:
                st.warning("Chưa đồng bộ Trưng bày → bấm Đồng bộ Trưng bày trước.")
            mp = prod.mapping(S, n)
            smap = {p["id"]: p for p in prod.usable(sc["products"], S)}
            new_map = {}
            for it in S.get("items", []):
                cc = st.columns([1.3, 1.2, 3])
                cc[0].markdown(f"**{it['name']}**")
                cart = cc[1].text_input("Tên giỏ", mp[it["key"]]["cart"], max_chars=30, key=f"mc_{slug(n)}_{it['key']}",
                                        label_visibility="collapsed")
                ids = cc[2].multiselect("ID", list(smap) + [i for i in mp[it["key"]]["ids"] if i not in smap],
                                        default=mp[it["key"]]["ids"], key=f"mi_{slug(n)}_{it['key']}",
                                        format_func=lambda i: prod.label(smap.get(i, {"id": i, "name": "(chưa đồng bộ)"})),
                                        label_visibility="collapsed", placeholder="Chọn sản phẩm trong Trưng bày")
                new_map[it["key"]] = {"cart": cart, "ids": ids}
            bb = st.columns(2)
            if bb[0].button("Lưu ghép sản phẩm", key=f"svm_{slug(n)}", type="primary"):
                S.setdefault("channel_products", {})[n] = new_map
                save_settings(S)
                st.success("Đã lưu.")
            if bb[1].button("Gợi ý lại theo từ khoá", key=f"rsm_{slug(n)}"):
                S.setdefault("channel_products", {})[n] = {k_: {"cart": v["cart"]} for k_, v in new_map.items()}
                save_settings(S)
                for it in S.get("items", []):
                    st.session_state.pop(f"mi_{slug(n)}_{it['key']}", None)
                st.rerun()

    st.subheader("Danh mục sản phẩm cần nhận diện trong video")
    st.caption("AI dựa vào 'Đặc điểm' + ảnh mẫu để nhận ra sản phẩm. 'Từ khoá' dùng để tự tìm sản phẩm trong Trưng bày "
               "và nhận diện theo tên file khi không dùng AI.")
    it_df = st.data_editor(pd.DataFrame(S["items"], columns=["key", "name", "hints", "keywords", "cart"]),
                           num_rows="dynamic", hide_index=True, width="stretch", key="it_ed",
                           column_config={"key": "Mã (không dấu)", "name": "Tên sản phẩm", "hints": "Đặc điểm nhận dạng",
                                          "keywords": "Từ khoá", "cart": "Tên giỏ mặc định"})
    if st.button("Lưu danh mục"):
        S["items"] = [{kk: str(v).strip() for kk, v in r.items()} for r in it_df.fillna("").to_dict("records")
                      if str(r["key"]).strip() and str(r["name"]).strip()]
        save_settings(S)
        st.success("Đã lưu.")
        st.rerun()
    with st.expander("Ảnh mẫu sản phẩm (không bắt buộc, giúp AI nhận diện chuẩn hơn)"):
        cols = st.columns(3)
        for i, it in enumerate(S["items"]):
            with cols[i % 3]:
                ref = REF_DIR / f"{it['key']}.jpg"
                st.markdown(f"**{it['name']}**")
                if ref.exists():
                    st.image(str(ref), width=140)
                up = st.file_uploader("Ảnh chụp thật sản phẩm", type=["jpg", "jpeg", "png"], key=f"ref_{it['key']}")
                if up is not None:
                    from PIL import Image
                    Image.open(up).convert("RGB").save(ref, "JPEG", quality=88)
                    st.success("Đã lưu ảnh mẫu.")

# =============================== NHẠC NỀN ===============================
for _ in _show(tabs[4]):
    st.subheader(f"Nhạc trên máy (thư mục {FOLDER_MUSIC})")
    if ROOT:
        if st.button("Mở thư mục nhạc"):
            open_folder(str(Path(ROOT) / FOLDER_MUSIC))
        mf = chs.music_files(ROOT)
        if not mf:
            st.info(f"Chép file .mp3 vào `{Path(ROOT) / FOLDER_MUSIC}` là dùng được.")
        for m in mf:
            c1, c2 = st.columns([1, 2])
            c1.write(m.name)
            c2.audio(str(m))
        st.caption("Video có gắn giỏ hàng nên dùng nhạc trong thư viện TikTok (mục Yêu thích). Nhạc ngoài dễ bị "
                   "TikTok tắt tiếng / bóp vì bản quyền.")
    st.subheader("Nhạc TikTok tự động (không cần chuẩn bị gì)")
    st.markdown("""Lúc đăng, tool mở mục **Âm thanh** của TikTok và tự chọn 1 trong 3 bài đầu (bỏ qua các bài
"original sound" vì thường là giọng nói người khác), rồi hạ nhạc nhỏ để nghe rõ giọng bác.
- **Nhạc TikTok đề xuất**: bài TikTok gợi ý cho video, hay theo xu hướng.
- **Nhạc thương mại 'Không giới hạn'**: kho nhạc TikTok cho phép dùng cho bán hàng → **nên dùng cho video có giỏ**,
  ít bị tắt tiếng vì bản quyền.
- **Tự động (khuyên dùng)**: video có giỏ → nhạc thương mại, video kiến thức không giỏ → nhạc đề xuất.
- **Tìm nhạc theo từ khoá**: sửa từ khoá ở tab Cài đặt.

Bài nào được chọn sẽ ghi ở cột *Kết quả* trong tab Hàng chờ. Thêm nhạc lỗi thì tool vẫn đăng (không nhạc).""")
    st.subheader("Âm thanh Yêu thích → gắn đúng sản phẩm")
    st.markdown("""Bấm **Đồng bộ** để tool lấy danh sách Yêu thích của kênh và **tải trọn bài để nghe thử**. Sau đó tool
**nghe lời nói trong từng âm thanh** (bộ nghe giọng nói Whisper chạy trên máy, miễn phí) và **tự gắn sản phẩm** khi nghe
thấy tên sản phẩm. Bác nghe thử, sửa lại nếu sai. Ở tab Duyệt bấm **Gán âm thanh Yêu thích đúng sản phẩm**, mỗi
video sẽ lấy đúng âm thanh của sản phẩm đó và tắt âm gốc. Nghe thử lần cuối rồi mới Xác nhận đăng.""")

    def _save_fav(chn, fid, idx, field, wkey):
        favs_ = snd.load_favs(chn)
        for i_, f_ in enumerate(favs_):
            if (f_.get("id") == fid) if fid else (i_ == idx):  # âm thanh cũ chưa có mã số -> theo thứ tự
                f_[field] = st.session_state[wkey]
                if field == "items":  # bác xoá hết sản phẩm = "không nói về sản phẩm nào" (tool không tự gắn lại)
                    f_["items_by"] = "user" if f_[field] else "none"
        snd.save_favs(chn, favs_)

    for c in S.get("channels", []):
        cn = c["name"]
        try:
            snd.quick_label(cn, S)  # âm thanh đã nghe ra chữ mà chưa có sản phẩm -> dò ngay theo chữ
        except Exception:
            pass
        favs_c = snd.load_favs(cn)
        n_file = sum(1 for f in favs_c if f.get("file"))
        n_lab = sum(1 for f in favs_c if f.get("items"))
        with st.expander(f"{cn} · {len(favs_c)} âm thanh · {n_file} nghe thử được · {n_lab} đã gắn sản phẩm",
                         expanded=bool(favs_c) and n_lab < len(favs_c)):
            b1, b2, b3 = st.columns(3)
            if b1.button("Đồng bộ Yêu thích", key=f"fsync_{slug(cn)}",
                         help="Mở trình duyệt kênh, đọc mục Yêu thích, tải file nghe thử rồi tự nghe để gắn sản phẩm"):
                spawn(["--sync-sounds", cn])
                st.info("Đang đồng bộ... xem tiến độ ở tab Nhật ký. Xong thì bấm F5.")
            if b2.button("Nghe lại & gắn sản phẩm", key=f"flab_{slug(cn)}", disabled=not n_file,
                         help="Nghe lại tất cả âm thanh (giữ nguyên những cái bác đã tự sửa)"):
                spawn(["--label-sounds", cn])
                st.info("Đang nghe... xem tiến độ ở tab Nhật ký. Xong thì bấm F5.")
            flt = b3.selectbox("Xem", ["all", "none"] + list(ITEMS), key=f"fflt_{slug(cn)}",
                               format_func=lambda x: {"all": "Tất cả", "none": "Chưa gắn sản phẩm"}.get(
                                   x, "Sản phẩm: " + ITEMS.get(x, {}).get("name", x)))
            if not favs_c:
                st.caption("Chưa có. Bấm Đồng bộ Yêu thích.")
                _lend = [c2["name"] for c2 in S.get("channels", []) if c2["name"] != cn
                         and any(f.get("file") for f in snd.load_favs(c2["name"]))]
                if _lend:
                    st.info("Kênh này không có âm thanh Yêu thích (TikTok giấu với tài khoản doanh nghiệp / có bán hàng). "
                            "Tool sẽ **mượn âm thanh đúng sản phẩm của kênh khác** (ghép vào video, tắt âm gốc) nếu kênh "
                            "đó cho mượn: mở kênh " + ", ".join(f"**{x}**" for x in _lend)
                            + " bên dưới, bấm **Cho kênh khác mượn tất cả**.")
            elif any(f.get("file") for f in favs_c):
                _nsh = sum(1 for f in favs_c if f.get("file") and snd.is_shared(f, S))
                sh1, sh2 = st.columns([1.5, 3])
                if sh1.button("Cho kênh khác mượn tất cả", key=f"fshall_{slug(cn)}",
                              help="Kênh không có âm thanh Yêu thích riêng (doanh nghiệp / có bán hàng) sẽ mượn âm thanh "
                                   "đúng sản phẩm của kênh này. Chỉ bấm khi các âm thanh là của mình / được phép dùng."):
                    favs_all = snd.load_favs(cn)
                    for f in favs_all:
                        if not f.get("skip"):
                            f["share"] = True
                    snd.save_favs(cn, favs_all)
                    for i_f, f in enumerate(favs_all):  # ô tick từng bài hiện đúng sau khi bấm
                        st.session_state.pop(f"fshare_{slug(cn)}_{f.get('id') or f'i{i_f}'}", None)
                    st.rerun()
                sh2.caption(f"{_nsh}/{sum(1 for f in favs_c if f.get('file'))} âm thanh đang cho kênh khác mượn.")
            n_old = sum(1 for f in favs_c if not f.get("id"))
            if n_old:
                st.warning(f"{n_old} âm thanh từ lần đồng bộ cũ chưa có mã số nên chưa nghe thử được và lúc đăng dễ chọn "
                           "nhầm bài trùng tên. Bấm **Đồng bộ Yêu thích** để cập nhật.")
            _shown = [(i_f, f) for i_f, f in enumerate(favs_c)
                      if not ((flt == "none" and (f.get("items") or []))
                              or (flt not in ("all", "none") and flt not in (f.get("items") or [])))]
            _per = 12  # mỗi trang 12 âm thanh: đỡ nặng máy (mỗi âm thanh là 1 trình phát)
            _np = max(1, (len(_shown) + _per - 1) // _per)
            _pg = st.pills("Trang", list(range(1, _np + 1)), key=f"fpg_{slug(cn)}_{flt}", default=1) if _np > 1 else 1
            _pg = _pg or 1
            for i_f, f in _shown[(_pg - 1) * _per: _pg * _per]:
                its = f.get("items") or []
                fid = f.get("id") or ""
                kid = fid or f"i{i_f}"  # khoá riêng cho từng ô (2 bài trùng tên không bị lỗi)
                c1, c2, c3 = st.columns([1.3, 1.4, 1.3])
                c1.markdown(f"**{f.get('title')}**  \n{f.get('artist', '')} · {f.get('duration', '')}"
                            + ({"auto": "  \ntool tự gắn (nghe thấy tên sản phẩm)", "ai": "  \nAI đoán theo lời nói, nên nghe lại"}
                               .get(f.get("items_by"), "") if its else ""))
                if f.get("transcript"):
                    c1.caption("" + f["transcript"][:160] + ("…" if len(f["transcript"]) > 160 else ""))
                elif f.get("transcript") == "":
                    c1.caption("(không có lời nói, chỉ có nhạc)")
                if f.get("file") and Path(f["file"]).exists():
                    c2.audio(f["file"])
                else:
                    c2.caption("(chưa tải được file nghe thử, bấm Đồng bộ)")
                wk = f"fit_{slug(cn)}_{kid}_{'-'.join(its)}"  # nhãn đổi (tool vừa gắn) -> ô chọn hiện đúng, không giữ giá trị cũ
                if wk not in st.session_state:
                    st.session_state[wk] = [x for x in its if x in ITEMS]
                c3.multiselect("Âm thanh này nói về", list(ITEMS), key=wk, format_func=lambda x: ITEMS[x]["name"],
                               on_change=_save_fav, args=(cn, fid, i_f, "items", wk), placeholder="Chưa gắn sản phẩm")
                sk = f"fskip_{slug(cn)}_{kid}"
                if sk not in st.session_state:
                    st.session_state[sk] = bool(f.get("skip"))
                c3.checkbox("Không dùng âm thanh này", key=sk, on_change=_save_fav, args=(cn, fid, i_f, "skip", sk))
                shk = f"fshare_{slug(cn)}_{kid}"
                if shk not in st.session_state:
                    st.session_state[shk] = snd.is_shared(f, S)
                c3.checkbox("Cho phép kênh khác dùng", key=shk, on_change=_save_fav, args=(cn, fid, i_f, "share", shk),
                            help="Kênh không có âm thanh Yêu thích riêng (vd tài khoản doanh nghiệp) sẽ mượn âm thanh "
                                 "này, ghép sẵn vào video và tắt hẳn âm gốc. Chỉ tick âm thanh của mình / được phép.")

# =============================== CÀI ĐẶT ===============================
for _ in _show(tabs[5]):
    from core import tg_ui
    with st.container(border=True):
        tg_ui.render_settings(S)
    st.subheader("Cập nhật")
    st.caption(f"Phiên bản đang dùng: {upd.local_version()}. Tool tải bản mới từ GitHub, kiểm tra mã từng file, chờ "
               "hết video đang đăng rồi mới thay. Dữ liệu (đăng nhập kênh, khoá AI, hàng chờ, thống kê) không bị đụng tới.")
    u1, u2 = st.columns([2, 1])
    u1.text_input("Mã đọc GitHub (không bắt buộc)", S.get("github_token", ""), type="password",
                  key="gh_token_set", on_change=save_ui, args=("github_token", "gh_token_set"),
                  placeholder="github_pat_...", help="Tạo ở github.com → Settings → Developer settings → "
                  "Fine-grained tokens, chỉ chọn kho sonixdangvideo, quyền Contents: Read-only. Không gửi mã này cho ai.")
    _chs = list(upd.CHANNELS)
    u2.selectbox("Kênh cập nhật", _chs, index=_chs.index(S.get("update_channel", "main"))
                 if S.get("update_channel", "main") in _chs else 0, format_func=upd.CHANNELS.get,
                 key="upd_ch_set", on_change=save_ui, args=("update_channel", "upd_ch_set"),
                 help="Thử nghiệm: nhận tính năng mới sớm hơn, có thể còn lỗi.")
    b1, b2, b3 = st.columns(3)
    if b1.button("Kiểm tra cập nhật", icon=":material/sync:", width="stretch"):
        try:
            st.session_state["upd_info"] = upd.check(S)
        except upd.UpdateError as e:
            st.session_state["upd_info"] = None
            st.error(str(e))
    _inf = st.session_state.get("upd_info")
    if _inf:
        if _inf["newer"] or _inf["changed"]:
            st.success(f"Có bản **{_inf['latest']}** (đang dùng {_inf['current']}) · {len(_inf['changed'])} file thay đổi."
                       + (" Có thêm thư viện mới, tool sẽ tự cài." if _inf["deps"] else ""))
            if _inf["notes"]:
                st.markdown(_inf["notes"])
            if b2.button("Tải và cập nhật ngay", type="primary", icon=":material/download:", width="stretch"):
                try:
                    with st.status("Đang tải bản mới...", expanded=True) as _stt:
                        _bar = st.progress(0.0)
                        _stage = upd.download(_inf, S, lambda i, n, name: _bar.progress(i / max(n, 1), text=name))
                        _stt.update(label="Đang thay file...")
                        upd.apply(_inf, _stage)
                        _stt.update(label="Xong. Tool sẽ khởi động lại", state="complete")
                    st.session_state.pop("upd_info", None)
                    new_version_cached.clear()
                    upd.restart_later(os.getpid(), pip=_inf["deps"])
                    st.success("Đã cập nhật. Bộ đăng sẽ chờ xong video đang đăng (nếu có) rồi cả tool tự khởi động lại; "
                               "cửa sổ này tự kết nối lại sau khoảng 30 giây.")
                except upd.UpdateError as e:
                    st.error(str(e))
                except Exception as e:  # lỗi lạ (mạng đứt...) -> báo dễ hiểu, không hiện bảng lỗi đỏ
                    st.error(f"Cập nhật chưa xong ({type(e).__name__}: {str(e)[:150]}). Chưa thay file nào, tool vẫn "
                             "dùng bình thường. Bấm cập nhật lại; file đã tải được giữ lại, lần sau tải tiếp.")
        else:
            st.info(f"Đang dùng bản mới nhất ({_inf['current']}).")
    if upd.last_backup():
        with b3.popover("Quay lại bản trước", icon=":material/undo:", width="stretch"):
            st.write("Trả lại các file của lần cập nhật gần nhất, rồi tự khởi động lại tool.")
            if st.button("Quay lại", type="primary", key="upd_rb"):
                try:
                    _v = upd.rollback()
                    new_version_cached.clear()
                    upd.restart_later(os.getpid())
                    st.success(f"Đã quay lại bản {_v}. Tool đang khởi động lại.")
                except upd.UpdateError as e:
                    st.error(str(e))
    st.divider()
    st.subheader("Claude API key (không bắt buộc)")
    st.caption("Tool đã chuyển sang Gemini miễn phí để nhận diện + viết caption; không cần Claude key nữa. Ô này giữ lại "
               "cho ai đã có key cũ.")
    with st.expander("API key là gì, lấy ở đâu? (bấm để xem hướng dẫn)"):
        st.markdown("""
**API key** là "chìa khoá" để tool gọi AI Claude. Trả tiền theo lượt dùng, **tách riêng** với gói Claude chat.
1. Vào **https://console.anthropic.com** → đăng nhập bằng Gmail.
2. Menu **Billing** (thanh toán) → **Buy credits** (nạp tiền) → nạp **5 USD** (~130.000đ) bằng thẻ Visa/Mastercard.
   Nên đặt **Spend limit** (giới hạn chi tiêu) ~10 USD/tháng.
3. Menu **API Keys** → **Create Key** → đặt tên `SonixDangVideo` → **Copy** (key bắt đầu bằng `sk-ant-`, chỉ hiện 1 lần).
4. Dán vào ô dưới đây → **Lưu cài đặt**. Xong!

Không gửi key cho ai, không dán vào chat. Key nằm trong thư mục `data` trên máy bác, không bị đóng gói khi chia sẻ tool.""")
    key = st.text_input("API key", S.get("anthropic_api_key", ""), type="password", placeholder="sk-ant-...")
    st.subheader("Gemini API key (AI của Google, có gói MIỄN PHÍ)")
    with st.expander("Lấy Gemini API key miễn phí thế nào? (bấm để xem)"):
        st.markdown("""
Gói Gemini trong app chat (Gemini Advanced/Google AI) **không dùng được cho tool**. Tool cần **Gemini API key** riêng,
lấy miễn phí, không cần thẻ:
1. Vào **https://aistudio.google.com/apikey** → đăng nhập Gmail.
2. Bấm **Create API key** (Tạo khoá API) → **Copy** (key bắt đầu bằng `AIza...`).
3. Dán vào ô dưới → **Lưu cài đặt** → ở **Mức AI mặc định** chọn **Gemini 3.5 Flash-Lite**.

Lưu ý gói miễn phí: Google giới hạn **số lượt mỗi phút và mỗi ngày** (xem ở aistudio.google.com/rate-limit), và
**Google được dùng nội dung gửi lên (ảnh khung hình video) để cải thiện sản phẩm của họ**.
Không dán key vào chat. Key nằm trong thư mục `data` trên máy bác.""")
    gkey = st.text_input("Gemini API key", S.get("gemini_api_key", ""), type="password", placeholder="AIza...")
    AI_DEFAULT_OPTS = list(MODELS) + [NO_AI]
    model = st.selectbox("Mức AI mặc định", AI_DEFAULT_OPTS,
                         format_func=lambda m: MODELS.get(m, NO_AI_LABEL),
                         index=AI_DEFAULT_OPTS.index(S["ai_model"]) if S.get("ai_model") in AI_DEFAULT_OPTS else 0,
                         help="Mức được chọn sẵn ở Bước 2 mỗi lần phân tích. Chọn 'Không dùng AI' để không tốn tiền.")
    tags = st.text_input("Hashtag luôn gắn", S.get("default_hashtags", ""))
    excl = st.text_input("Không gắn sản phẩm có nhãn (cách nhau dấu phẩy)",
                         ", ".join(S.get("exclude_tags", ["HÀNG TẶNG", "LIVESTREAM"])),
                         help="Sản phẩm tên bắt đầu bằng [HÀNG TẶNG...] hay [LIVESTREAM] sẽ không tự ghép, không hiện để chọn")
    st.subheader("Hướng dẫn AI viết caption")
    cg1, cg2 = st.columns([3, 1])
    cguide = cg1.text_area("Hướng dẫn chung (AI làm theo cho mọi kênh)", S.get("caption_guide", ""), height=150,
                           placeholder="Ví dụ:\n- Caption 2-3 dòng, ngắn gọn, dễ đọc.\n"
                                       "- Dòng 1 hỏi đúng nỗi lo của bà con (vàng lá, thối rễ, rụng trái...).\n"
                                       "- Dòng 2 nêu 1 lợi ích chính của sản phẩm.\n"
                                       "- Dòng cuối mời bấm giỏ hàng vàng.\n- Tối đa 1 emoji.")
    cmax = cg2.number_input("Độ dài tối đa (ký tự)", 50, 2200, int(S.get("caption_max_chars", 150)), 10,
                            help="AI viết dài hơn 1,3 lần mức này thì tool tự cắt ở cuối câu gần nhất")
    with st.expander("Hướng dẫn riêng từng kênh (không bắt buộc)"):
        cg_by = {c["name"]: st.text_area(c["name"], (S.get("caption_guide_by_channel") or {}).get(c["name"], ""),
                                         key=f"cg_{slug(c['name'])}", height=80)
                 for c in S.get("channels", [])}
    st.caption("Sửa xong bấm **Lưu cài đặt**. Video đã phân tích: vào tab Duyệt, chọn video → **Viết lại "
               "caption** (giữ nguyên sản phẩm, ảnh bìa, giờ đăng).")
    st.subheader("Nhạc nền TikTok")
    m1, m2 = st.columns(2)
    amo_s = {"none": "Không thêm nhạc", **auto_music_opts()}
    dmus = m1.selectbox("Nhạc mặc định cho video mới", list(amo_s), format_func=amo_s.get,
                        index=list(amo_s).index(S.get("default_music", "auto::smart"))
                        if S.get("default_music", "auto::smart") in amo_s else 0)
    mdb = m2.slider("Âm lượng nhạc TikTok khi video có giọng nói (dB)", -30, 0, int(S.get("tt_music_db", -14)), 1,
                    help="0 = to bằng bài gốc. -14 = nhỏ làm nền, nghe rõ giọng bác. Video không có tiếng thì giữ 0.")
    dka = st.toggle("Video mới: giữ âm thanh gốc", bool(S.get("default_keep_audio", False)),
                    help="Tắt (mặc định): video mới tự TẮT tiếng gốc, chỉ còn nhạc. Đổi từng video ở tab Duyệt.")
    afs = st.toggle("Tự gắn âm thanh Yêu thích đúng sản phẩm khi duyệt", bool(S.get("auto_fav_sound", True)),
                    help="Video nào có sản phẩm đã có âm thanh Yêu thích nói về nó (tab Nhạc nền) thì tool gắn sẵn "
                         "âm thanh đó và tắt âm gốc. Bác nghe thử ở tab Duyệt, đổi bài nào thì tool để nguyên bài đó.")
    mkw = st.text_input("Từ khoá tìm nhạc (cách nhau dấu phẩy)", ", ".join(S.get("music_keywords", [])),
                        help="Mỗi từ khoá thành 1 lựa chọn 'Tự động: tìm nhạc ...' khi duyệt video")
    st.subheader("Giờ vàng")
    gh = st.text_input("Khung giờ vàng (HH:MM, cách nhau dấu phẩy)", ", ".join(S["golden_hours"]))
    st.subheader("Cách tool đăng TikTok")
    o = st.columns(3)
    confirm_cb = o[0].toggle("Dừng trên TikTok cho tôi xem lại trước khi bấm Đăng",
                             S.get("tt_confirm_before_post", False),
                             help="Tắt (mặc định): duyệt trong tab Duyệt là đủ, tool tự bấm Đăng/Lên lịch, không hỏi lại. "
                                  "Bật: tool dừng ở trang TikTok chờ bác bấm nút vàng ĐĂNG LUÔN cho từng video.")
    ask_cb = o[1].toggle("Bước nào tool không làm được thì nhờ tôi làm tay", S.get("tt_ask_on_fail", True))
    head_cb = o[2].toggle("Chạy ẩn trình duyệt", S.get("tt_headless", False),
                          help="Ẩn thì không nhờ làm tay được. Chỉ bật khi tool đã chạy ổn định.")
    o = st.columns(3)
    fast_cb = o[0].toggle("Đăng nhanh", S.get("tt_fast", True),
                          help="Rút ngắn thời gian chờ giữa các bước khi đăng. Nếu thấy tool hay bấm hụt thì tắt đi.")
    gap0, gap1 = (S.get("tt_gap_seconds") or [10, 25])[:2]
    gap_a = o[1].number_input("Nghỉ giữa 2 video: từ (giây)", 0, 600, int(gap0),
                              help="Tool nghỉ ngẫu nhiên trong khoảng này rồi mới tải video kế tiếp")
    gap_b = o[2].number_input("đến (giây)", 0, 900, int(gap1))
    o = st.columns(3)
    ahead = o[0].number_input("Hẹn giờ TikTok tối đa (ngày)", 1, 30, int(S.get("tt_max_ahead_days", 10)))
    vol = o[1].slider("Âm lượng nhạc nền (nhạc trên máy)", 0.05, 0.6, float(S.get("music_volume", 0.15)), 0.05)
    vis_d = o[2].selectbox("Người xem mặc định", list(VIS), format_func=VIS.get,
                           index=list(VIS).index(S.get("default_visibility", "public")))
    disc_d = st.selectbox("Khai báo nội dung bài đăng (mặc định)", list(DISC), format_func=DISC.get,
                          index=list(DISC).index(S.get("default_disclosure", "own_brand")),
                          help="Tool tự bật 'Khai báo nội dung bài đăng' và tick ô này cho mọi video")
    st.subheader("App trên máy tính & mở trên điện thoại")
    a1, a2 = st.columns(2)
    if a1.button("Tạo biểu tượng Sonix Auto (màn hình + menu Start)"):
        ok, err = desktop.create_shortcuts()
        st.success("Đã tạo biểu tượng. Từ giờ bấm đúp biểu tượng là mở tool.") if ok else st.error(err)
    auto = a2.toggle("Tự bật tool (chạy nền) mỗi khi mở máy", desktop.is_autostart(),
                     help="Bật để tới giờ hẹn vẫn tự đăng dù bác quên mở tool")
    if auto != desktop.is_autostart():
        ok, err = desktop.set_autostart(auto)
        st.success("Đã lưu.") if ok else st.error(err)
    l1, l2 = st.columns(2)
    lan = l1.toggle("Cho mở tool trên điện thoại / máy khác cùng Wi-Fi", S.get("lan_access", False))
    pin = l2.text_input("Mã PIN khi mở từ máy khác (nên đặt 4-6 số)", S.get("app_pin", ""), type="password")
    if lan:
        st.caption(f"Địa chỉ mở trên điện thoại: **http://{desktop.local_ip()}:{desktop.PORT}** · Đổi xong bấm "
                   "Lưu cài đặt, rồi Tắt hẳn tool và mở lại biểu tượng. Lần đầu Windows hỏi cho phép mạng → chọn "
                   "Cho phép (Allow).")
    if st.button("Lưu cài đặt", type="primary"):
        try:
            golden = []
            for x in gh.split(","):
                if x.strip():
                    datetime.strptime(x.strip(), "%H:%M")
                    golden.append(x.strip())
            S.update(exclude_tags=[x.strip() for x in excl.split(",") if x.strip()])
            S.update(caption_guide=cguide.strip(), caption_max_chars=int(cmax),
                     caption_guide_by_channel={kk: v.strip() for kk, v in cg_by.items() if v.strip()})
            S.update(default_keep_audio=bool(dka), auto_fav_sound=bool(afs))
            S.update(default_music=dmus, tt_music_db=int(mdb),
                     music_keywords=[x.strip() for x in mkw.split(",") if x.strip()])
            S.update(gemini_api_key=gkey.strip())
            S.update(anthropic_api_key=key.strip(), ai_model=model, default_hashtags=tags, golden_hours=golden,
                     tt_confirm_before_post=confirm_cb, tt_ask_on_fail=ask_cb, tt_headless=head_cb,
                     tt_fast=bool(fast_cb), tt_gap_seconds=[int(min(gap_a, gap_b)), int(max(gap_a, gap_b))],
                     tt_max_ahead_days=int(ahead), music_volume=float(vol), default_visibility=vis_d,
                     default_disclosure=disc_d, lan_access=bool(lan), app_pin=pin.strip())
            save_settings(S)
            st.success("Đã lưu!")
            st.rerun()
        except ValueError:
            st.error("Giờ vàng sai định dạng. Ví dụ đúng: 05:45, 11:30, 19:30")

# =============================== FACEBOOK ===============================
for _ in _show(tabs[6]):
    from core import fb_ui
    fb_ui.render(S)

# =============================== TỔNG HỢP ===============================
for _ in _show(TAB_TONGHOP):
    _h = st.columns([14, 1])
    _h[0].header("Tổng hợp theo ngày")
    with _h[1]:
        ui.help_pop("Mỗi ngày tự tính lại từ 0 lúc 0:00, ngày cũ được lưu để bác xem lại. Số liệu những ngày trước "
                    "khi có mục này được dựng lại gần đúng từ hàng chờ.")
    _td = date.today()
    _first = stats.first_day() or _td
    today_panel()
    h1, h2 = st.columns([1, 3])
    _day = h1.date_input("Chọn ngày", _td, min_value=min(_first, _td), max_value=_td, format="DD/MM/YYYY", key="th_day")
    _dd = stats.day_detail(_day.isoformat())
    _kinds = list(stats.KINDS)
    _cols = {"phan_tich": "var(--sx-blue)", "xac_nhan": "var(--sx-purple)", "hen_gio": "var(--sx-cyan)",
             "loi": "var(--sx-danger)"}
    h2.markdown(ui.tiles_html([(stats.KINDS[k_], _dd[k_]["total"], _cols[k_]) for k_ in _kinds], cols=4),
                unsafe_allow_html=True)
    _chs = sorted({c_ for k_ in _kinds for c_ in _dd[k_]["channels"]} | {c["name"] for c in CHANNELS})
    _its = {}
    for k_ in _kinds:
        for it_, v_ in _dd[k_]["items"].items():
            _its.setdefault(item_name(it_), {}).setdefault(k_, 0)
            _its[item_name(it_)][k_] += v_
    t1, t2 = st.columns(2)
    with t1.container(border=True, key="card_th_kenh"):
        st.subheader("Theo kênh")
        st.markdown(ui.matrix_html("Kênh", [stats.KINDS[k_] for k_ in _kinds],
                                   [(c_, [_dd[k_]["channels"].get(c_, 0) for k_ in _kinds]) for c_ in _chs]),
                    unsafe_allow_html=True)
    with t2.container(border=True, key="card_th_sp"):
        st.subheader("Theo sản phẩm")
        st.markdown(ui.matrix_html("Sản phẩm", [stats.KINDS[k_] for k_ in _kinds],
                                   [(n_, [v_.get(k_, 0) for k_ in _kinds]) for n_, v_ in
                                    sorted(_its.items(), key=lambda x: -sum(x[1].values()))]),
                    unsafe_allow_html=True)
    with st.container(border=True, key="card_th_7ngay"):
        st.subheader("7 ngày tới ngày đã chọn")
        _m = st.pills("Xem", _kinds, default="hen_gio", format_func=stats.KINDS.get, key="th_metric")
        _ser = stats.series(_m or "hen_gio", _day, 7)
        st.bar_chart(pd.DataFrame({"Số video": [n for _x, n in _ser]},
                                  index=[f"{_x[8:10]}/{_x[5:7]}" for _x, _n in _ser]),
                     color="#6d28d9", height=260, x_label="", y_label="")

# =============================== BÁO LỖI ADMIN ===============================
for _ in _show(tabs[8]):
    from core import tg_ui
    tg_ui.render_bao_loi(S, "up")
