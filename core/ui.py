"""Giao diện Sonix Đăng Video: màu, nền, kiểu khung, sáng/tối, ảnh đại diện, ô số liệu.

Font (Montserrat cho tiêu đề, Be Vietnam Pro cho chữ thường) khai báo trong .streamlit/config.toml.
"""
import base64
import io
import json

from .config import BASE_DIR, DATA_DIR

APP_TITLE = "Sonix Auto"  # gồm 2 mục: Sonix Up Video (đăng) + Sonix Edit Video (dựng)
STATIC_DIR = BASE_DIR / "static"        # Streamlit phục vụ thư mục này ở /app/static/
BG_FILE = STATIC_DIR / "nen_rieng.jpg"  # ảnh nền riêng của bác (không đóng gói khi chia sẻ)
AVATAR = BASE_DIR / "assets" / "sonix.png"  # ảnh cố định cạnh tên app (đã bỏ chức năng đổi ảnh)

# Mẫu nền: (tên, các vệt màu (x%, y%, màu rgba) cho giao diện sáng, cho giao diện tối)
BACKGROUNDS = {
    "xanh_tim": ("Xanh dương – tím (mặc định)",
                 [(0, 0, "59,130,246,.30"), (100, 15, "139,92,246,.30"), (50, 100, "14,165,233,.18")],
                 [(0, 0, "37,99,235,.45"), (100, 15, "124,58,237,.42"), (50, 100, "14,165,233,.22")]),
    "dai_duong": ("Đại dương",
                  [(0, 0, "6,182,212,.28"), (100, 30, "59,130,246,.26"), (40, 100, "45,212,191,.22")],
                  [(0, 0, "8,145,178,.42"), (100, 30, "29,78,216,.42"), (40, 100, "13,148,136,.30")]),
    "hoang_hon": ("Hoàng hôn",
                  [(0, 0, "244,114,182,.26"), (100, 10, "251,146,60,.24"), (60, 100, "139,92,246,.24")],
                  [(0, 0, "190,24,93,.40"), (100, 10, "194,65,12,.34"), (60, 100, "109,40,217,.40")]),
    "dong_lua": ("Đồng lúa",
                 [(0, 0, "74,222,128,.26"), (100, 20, "250,204,21,.22"), (40, 100, "45,212,191,.20")],
                 [(0, 0, "21,128,61,.40"), (100, 20, "161,98,7,.32"), (40, 100, "15,118,110,.32")]),
    "dem_tim": ("Đêm tím",
                [(0, 0, "99,102,241,.32"), (100, 0, "168,85,247,.32"), (50, 100, "79,70,229,.30")],
                [(0, 0, "67,56,202,.55"), (100, 0, "126,34,206,.50"), (50, 100, "30,27,75,.70")]),
    "tron": ("Trơn (không hiệu ứng)", [], []),
    "anh_rieng": ("Ảnh của bác (tải lên bên dưới)", [], []),
}
CARDS = {"kinh": "Kính mờ", "trong": "Trong suốt", "dac": "Mặc định (nền đặc)"}

PAL = {  # bảng màu theo giao diện
    "light": {"base": "#f4f5fb", "text": "#151629", "muted": "#4a4e6c", "line": "rgba(30,30,80,.14)",
              "blue": "#1d4ed8", "purple": "#6d28d9", "cyan": "#0e7490", "danger": "#be123c", "ok": "#047857",
              "card": {"kinh": "rgba(255,255,255,.62)", "trong": "rgba(255,255,255,.20)", "dac": "#ffffff"},
              "veil": "rgba(244,245,251,.55)"},
    "dark": {"base": "#0b0b14", "text": "#eef0ff", "muted": "#aab0cf", "line": "rgba(255,255,255,.13)",
             "blue": "#7cb0ff", "purple": "#b99bff", "cyan": "#67d8ea", "danger": "#ff8aa3", "ok": "#45e0a0",
             "card": {"kinh": "rgba(22,24,44,.58)", "trong": "rgba(22,24,44,.20)", "dac": "#15162a"},
             "veil": "rgba(11,11,20,.55)"},
}


def mode(settings) -> str:
    return "dark" if settings.get("ui_theme") == "dark" else "light"


def _blobs(spots):
    return ", ".join(f"radial-gradient(900px 640px at {x}% {y}%, rgba({c}), transparent 62%)" for x, y, c in spots)


# Màu riêng của từng tab (theo thứ tự tab): tab đang mở tô màu đó, tab khác có gạch màu nhỏ
TAB_COLORS = ["#2563eb,#06b6d4", "#7c3aed,#db2777", "#0d9488,#22c55e", "#f59e0b,#ef4444", "#16a34a,#84cc16",
              "#db2777,#f97316", "#475569,#6366f1", "#1877f2,#38bdf8", "#64748b,#94a3b8", "#dc2626,#f97316"]
# Màu + mô tả riêng của từng mục chính (thanh điều hướng đầu trang)
NAV_COLORS = {"home": ("#16a34a", "#84cc16", "Khu vườn vui vẻ: việc trong ngày và các khu làm việc"),
              "tiktok": ("#ec4899", "#06b6d4", "Đăng video TikTok tự động, hàng chờ, kênh và sản phẩm"),
              "facebook": ("#1877f2", "#38bdf8", "Đăng bài, Reels, nhóm; theo dõi tương tác và trả lời khách"),
              "shopee": ("#f97316", "#facc15", "Shopee Video: hàng chờ, duyệt, hẹn giờ"),
              "youtube": ("#ef4444", "#f97316", "YouTube Shorts: hàng chờ, duyệt, hẹn giờ"),
              "edit": ("#7c3aed", "#6366f1", "Dựng video bằng CapCut, lồng tiếng, xuất hàng loạt"),
              "reup": ("#0d9488", "#0ea5e9", "Tìm video Douyin dễ lên xu hướng, dịch, lồng tiếng Việt, che phụ đề gốc"),
              "quanly": ("#475569", "#6366f1", "Cài đặt, nhật ký chạy và báo lỗi cho Admin"),
              "kho": ("#0d9488", "#22c55e", "1 video đăng nhiều nơi: chọn video, tích nơi đăng, xem đã lên đâu")}


def nav_css(sec) -> str:
    """Tô màu cả app theo mục đang mở (nút nhấn, tab, lựa chọn) + mỗi nút điều hướng 1 màu riêng."""
    a, b, _d = NAV_COLORS.get(sec, NAV_COLORS["tiktok"])
    keys = list(NAV_COLORS)
    nav = "".join(
        f'.st-key-sx_nav [data-testid="stButtonGroup"] button:nth-child({i + 1}){{box-shadow:inset 0 -3px 0 {c[0]}66}}'
        for i, c in enumerate(NAV_COLORS[k] for k in keys))
    return (f"<style>:root{{--sx-grad:linear-gradient(135deg,{a},{b})}}"
            f'.st-key-sx_nav button[aria-checked="true"],.st-key-sx_nav [data-testid="stBaseButton-segmented_controlActive"]'
            f'{{background:linear-gradient(135deg,{a},{b})!important;box-shadow:0 6px 18px {a}55!important}}'
            f"{nav}"
            f".sx-hero{{display:flex;align-items:center;gap:12px;margin:0;padding:8px 18px 8px 10px;border-radius:18px;"
            f"background:linear-gradient(135deg,{a},{b});box-shadow:0 10px 26px {a}40;color:#fff}}"
            f".sx-hero .ic{{width:42px;height:42px;flex:0 0 42px;border-radius:12px;display:grid;place-items:center;font-size:24px;"
            f"background:rgba(255,255,255,.25)}}.sx-hero .ic:has(.ico){{background:none;box-shadow:0 3px 10px rgba(0,0,0,.2)}}"
            f".sx-hero .t{{font-family:Montserrat,sans-serif;font-weight:800;font-size:1.15rem;line-height:1.1;color:#fff;text-transform:uppercase;letter-spacing:.3px}}"
            f".sx-hero .s{{font-size:12.5px;color:rgba(255,255,255,.9)}}"
            # --- cả trang trong khu mang tông màu của khu: thanh mục, tiêu đề, khung, hộp mở rộng, vệt sáng nền ---
            f'[data-testid="stTabs"] [role="tablist"] [data-testid="stTab"]{{box-shadow:inset 0 -3px 0 {a}55!important}}'
            f'[data-testid="stTabs"] [role="tablist"] [data-testid="stTab"][aria-selected="true"]'
            f'{{background:linear-gradient(135deg,{a},{b})!important;box-shadow:0 6px 16px {a}40!important}}'
            f'[data-testid="stTabs"] [role="tablist"]{{border-top:3px solid {a}}}'
            f'[data-testid="stMainBlockContainer"] h2{{position:relative;padding-left:16px;font-size:1.55rem!important}}'
            f'[data-testid="stMainBlockContainer"] h2::before{{content:"";position:absolute;left:0;top:.18em;bottom:.18em;width:6px;'
            f'border-radius:6px;background:linear-gradient(180deg,{a},{b})}}'
            f'[data-testid="stVerticalBlockBorderWrapper"]:has(> div > [data-testid="stVerticalBlock"]),'
            f'[data-testid="stExpander"] details{{border-radius:18px!important;border-color:{a}38!important}}'
            f'[data-testid="stExpander"] details{{border-left:4px solid {a}!important}}'
            f'.stApp::after{{content:"";position:fixed;top:-18%;left:18%;width:64%;height:46%;pointer-events:none;z-index:0;'
            f'background:radial-gradient(ellipse at center,{a}26,transparent 70%)}}</style>')


_HERO_ICON = {"tiktok": "tiktok", "facebook": "facebook", "shopee": "shopee", "youtube": "youtube", "edit": "capcut", "reup": "reup", "kho": "📦"}


def hero_html(sec, title) -> str:
    """Biển tiêu đề của khu: nền màu của khu + biểu tượng thương hiệu."""
    from . import home_ui
    ico = home_ui._ic(_HERO_ICON[sec]) if sec in _HERO_ICON else "🧰"
    return (home_ui._icon_css() + f'<div class="sx-hero"><i class="ic">{ico}</i><div><div class="t">{title}</div>'
            f'<div class="s">{NAV_COLORS.get(sec, NAV_COLORS["tiktok"])[2]}</div></div></div>')


# nền: vài vệt màu nhẹ cố định (xanh, tím, ngọc, cam) cho app có màu mà vẫn dễ đọc
AURORA = {"light": [(0, 0, "59,130,246,.22"), (100, 10, "168,85,247,.20"), (85, 100, "20,184,166,.16"),
                    (10, 95, "251,146,60,.14")],
          "dark": [(0, 0, "37,99,235,.40"), (100, 10, "147,51,234,.36"), (85, 100, "13,148,136,.26"),
                   (10, 95, "234,88,12,.20")]}


def css(settings, actual=None) -> str:
    m = actual if actual in ("light", "dark") else mode(settings)  # theo giao diện ĐANG HIỆN
    p = PAL[m]
    card, blur = "kinh", 16
    layer = (f".stApp::before{{content:'';position:fixed;inset:-10%;z-index:0;pointer-events:none;"
             f"background:{_blobs(AURORA[m])}}}")
    tabs_css = "".join(
        f'[data-testid="stTab"]:nth-child({i + 1})[aria-selected="true"]{{background:linear-gradient(135deg,{c})!important}}'
        f'[data-testid="stTab"]:nth-child({i + 1}){{box-shadow:inset 0 -3px 0 {c.split(",")[0]}55!important}}'
        for i, c in enumerate(TAB_COLORS))
    glass = (f"background:var(--sx-card)!important;border:1px solid var(--sx-line)!important;"
             f"backdrop-filter:blur({blur}px) saturate(140%);-webkit-backdrop-filter:blur({blur}px) saturate(140%);")
    return f"""<style>
:root{{--sx-base:{p['base']};--sx-text:{p['text']};--sx-muted:{p['muted']};--sx-line:{p['line']};
--sx-card:{p['card'][card]};--sx-blue:{p['blue']};--sx-purple:{p['purple']};--sx-cyan:{p['cyan']};
--sx-danger:{p['danger']};--sx-ok:{p['ok']};--sx-grad:linear-gradient(135deg,#2563eb,#7c3aed)}}
.stApp{{background:var(--sx-base)!important}}
{layer}
[data-testid="stAppViewContainer"],[data-testid="stMain"],[data-testid="stHeader"]{{background:transparent!important}}
[data-testid="stAppViewContainer"]{{position:relative;z-index:1}}
[data-testid="stMainBlockContainer"]{{padding:1.3rem clamp(14px,2.2vw,44px) 2rem;max-width:min(100%,2400px)}}
[data-testid="stHeader"]{{height:0!important;min-height:0!important;visibility:hidden}}
section[data-testid="stSidebar"]{{{glass}border-width:0 1px 0 0!important}}
section[data-testid="stSidebar"] > div{{background:transparent!important}}
h1,h2,h3{{letter-spacing:-.02em}}
[data-testid="stCaptionContainer"],[data-testid="stCaptionContainer"] p{{font-style:italic;font-weight:300}}
/* thanh mục */
[data-testid="stTabs"] [role="tablist"]{{{glass}border-radius:18px;padding:6px;gap:4px;flex-wrap:wrap;
  box-shadow:0 8px 28px rgba(40,40,110,.10)}}
[data-testid="stTab"]{{border-radius:12px;padding:7px 12px;margin:0!important;transition:background .2s}}
[data-testid="stTab"] p{{font-weight:700;font-size:13px;white-space:nowrap;text-transform:uppercase;letter-spacing:.3px}}
[data-testid="stTab"]:hover{{background:rgba(99,102,241,.10)}}
[data-testid="stTab"][aria-selected="true"]{{background:var(--sx-grad)!important}}
[data-testid="stTab"][aria-selected="true"] p{{color:#fff!important}}
[data-testid="stTabs"] [role="tablist"]::after,[data-testid="stTabs"] [role="tablist"]::before{{display:none!important}}
[data-testid="stTab"]{{border-bottom:0!important}}
[data-testid="stTabs"] [role="tablist"] > div:not([data-testid="stTab"]){{display:none!important}}
[data-testid="stTab"]::after,[data-testid="stTab"]::before{{display:none!important}}
{tabs_css}
/* nút / lựa chọn ĐANG CHỌN: tô màu như tab đang mở */
[data-testid="stButtonGroup"] button[aria-checked="true"],[data-testid="stBaseButton-segmented_controlActive"],
[data-testid="stBaseButton-pillsActive"]{{background:var(--sx-grad)!important;color:#fff!important;
  border-color:transparent!important;box-shadow:0 6px 16px rgba(124,58,237,.28)}}
[data-testid="stButtonGroup"] button[aria-checked="true"] *,[data-testid="stBaseButton-segmented_controlActive"] p,
[data-testid="stBaseButton-pillsActive"] p{{color:#fff!important}}
/* nút đang khoá (chưa chọn video...): mờ đi, không nhầm là bấm được */
button:disabled,[data-testid="stBaseButton-primary"]:disabled{{opacity:.42!important;box-shadow:none!important;
  filter:grayscale(.4)}}
/* nhóm thao tác có màu riêng */
.sx-grp{{display:flex;align-items:center;gap:8px;font-family:Montserrat,sans-serif;font-weight:800;font-size:12.5px;
  letter-spacing:.06em;text-transform:uppercase;margin:14px 0 2px;color:var(--sx-text)}}
.sx-grp::before{{content:'';width:10px;height:10px;border-radius:3px;background:var(--c)}}
.sx-grp::after{{content:'';flex:1;height:1px;background:linear-gradient(90deg,var(--c),transparent);opacity:.5}}
/* thẻ, khung, hộp mở rộng, bảng nổi */
[class*="st-key-card_"],[data-testid="stExpander"] details,[data-testid="stPopoverBody"]{{{glass}border-radius:20px!important;
  box-shadow:0 10px 30px rgba(40,40,110,.08)}}
[class*="st-key-card_"]{{padding:18px!important}}
/* nút */
[data-testid="stBaseButton-primary"]{{background:var(--sx-grad)!important;border:0!important;color:#fff!important;
  box-shadow:0 8px 22px rgba(124,58,237,.30);transition:filter .2s,transform .2s}}
[data-testid="stBaseButton-primary"]:hover{{filter:brightness(1.1);transform:translateY(-1px)}}
[data-testid="stBaseButton-secondary"],[data-testid="stPopoverButton"]{{{glass}}}
[data-testid="stBaseButton-secondary"]:hover,[data-testid="stPopoverButton"]:hover{{border-color:var(--sx-purple)!important;color:var(--sx-purple)!important}}
/* các khối riêng của app */
.sx-brand{{display:flex;align-items:center;gap:12px;margin:-6px 0 4px}}
.sx-brand img{{width:58px;height:58px;border-radius:50%;object-fit:cover;box-shadow:0 0 0 2px #7c3aed,0 0 0 5px rgba(37,99,235,.30)}}
.sx-name{{font-family:Montserrat,sans-serif;font-weight:800;font-size:21px;line-height:1.12;color:var(--sx-text)}}
.sx-note{{font-style:italic;font-weight:300;color:var(--sx-muted);font-size:12.5px;margin-top:3px}}
.sx-pill{{display:flex;align-items:center;gap:10px;border-radius:999px;padding:0 16px;height:2.5rem;box-sizing:border-box;margin:0;font-size:13.5px;font-weight:600;
  border:1px solid var(--sx-line);background:var(--sx-card)}}
[data-testid="stElementContainer"]:has(.sx-pill){{height:2.5rem!important;min-height:2.5rem}}
/* hàng có ô nhập + nút đứng cạnh nhau: canh theo đáy để không lệch */
[data-testid="stTabs"] [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] > [data-testid="stVerticalBlock"] > [data-testid="stElementContainer"]:only-child [data-testid="stTextInput"]),[data-testid="stTabs"] [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] > [data-testid="stVerticalBlock"] > [data-testid="stElementContainer"]:only-child [data-testid="stSelectbox"]),[data-testid="stTabs"] [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] > [data-testid="stVerticalBlock"] > [data-testid="stElementContainer"]:only-child [data-testid="stNumberInput"]),[data-testid="stTabs"] [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] > [data-testid="stVerticalBlock"] > [data-testid="stElementContainer"]:only-child [data-testid="stDateInput"]),[data-testid="stTabs"] [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] > [data-testid="stVerticalBlock"] > [data-testid="stElementContainer"]:only-child [data-testid="stTimeInput"]),[data-testid="stTabs"] [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] > [data-testid="stVerticalBlock"] > [data-testid="stElementContainer"]:only-child [data-testid="stMultiSelect"]){{align-items:flex-end!important}}
.sx-dot{{width:9px;height:9px;border-radius:50%;flex:0 0 9px}}
.sx-ok .sx-dot{{background:var(--sx-ok);animation:sxpulse 1.8s ease-in-out infinite}}
.sx-bad{{color:var(--sx-danger)}} .sx-bad .sx-dot{{background:var(--sx-danger)}}
@keyframes sxpulse{{0%,100%{{box-shadow:0 0 0 0 rgba(69,224,160,.55)}}50%{{box-shadow:0 0 0 7px rgba(69,224,160,0)}}}}
.sx-day{{display:flex;justify-content:space-between;align-items:flex-end;margin-top:6px}}
.sx-day b{{font-family:Montserrat,sans-serif;font-weight:800;font-size:16px}}
.sx-tiles{{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;margin:8px 0 6px}}
.sx-tile{{border-radius:16px;padding:12px 14px;border:1px solid var(--sx-line);background:var(--sx-card)}}
.sx-tile .l{{font-size:12.5px;font-weight:600;color:var(--sx-muted)}}
.sx-tile .v{{font-family:Montserrat,sans-serif;font-size:30px;font-weight:800;line-height:1.15}}
.sx-tbl{{width:100%;border-collapse:collapse;font-size:13.5px}}
.sx-tbl td{{padding:6px 2px;border-top:1px solid var(--sx-line)}} .sx-tbl td.n{{text-align:right;font-weight:800;font-family:Montserrat,sans-serif}}
.sx-tbl th{{text-align:left;font-size:12px;color:var(--sx-muted);font-weight:600;padding:8px 2px 2px}}
[data-testid="stButtonGroup"] button{{padding:2px 12px;min-height:30px}}
[data-testid="stButtonGroup"] p{{font-size:13px}}
.gold{{background:rgba(124,58,237,.12);color:var(--sx-purple);border-radius:8px;padding:1px 8px;font-weight:700}}
.conf-g{{color:var(--sx-ok);font-weight:700}}.conf-y{{color:#b45309;font-weight:700}}.conf-r{{color:var(--sx-danger);font-weight:700}}
.sx-cdot{{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:5px;vertical-align:baseline}}
.sx-cdot.g{{background:#10b981}}.sx-cdot.y{{background:#f59e0b}}.sx-cdot.r{{background:#e11d48}}
</style>"""


def theme_script(settings) -> str:
    """Giữ đúng sáng/tối bác chọn (mặc định SÁNG kể cả khi Windows để chế độ tối)."""
    want = json.dumps("Dark" if mode(settings) == "dark" else "Light")
    return f"""<script>
(function(){{try{{
 var P = window.parent, k = 'stActiveTheme-' + P.location.pathname + '-v2', want = {json.dumps(want)};
 if (P.localStorage.getItem(k) === want) return;
 var rk = 'sx_theme_reload_' + want, last = +(P.sessionStorage.getItem(rk) || 0);
 if (Date.now() - last < 4000) return;   // chống tải lại liên tục
 P.sessionStorage.setItem(rk, Date.now());
 P.localStorage.setItem(k, want); P.location.reload();
}}catch(e){{}}}})();
</script>"""


def avatar_uri(size=116) -> str:
    try:
        from PIL import Image
        im = Image.open(AVATAR)
        im.thumbnail((size, size))
        buf = io.BytesIO()
        im.save(buf, "PNG")
        return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
    except Exception:
        return ""


def brand_html(uri: str) -> str:
    img = f'<img src="{uri}" alt="Ảnh đại diện">' if uri else ""
    return (f'<div class="sx-brand">{img}<div><div class="sx-name">{APP_TITLE}</div>'
            f'<div class="sx-note">Đăng TikTok tự động · dựng video CapCut</div></div></div>')


def pill_html(ok: bool) -> str:
    return (f'<div class="sx-pill {"sx-ok" if ok else "sx-bad"}"><span class="sx-dot"></span>'
            f'Bộ đăng tự động: {"đang chạy" if ok else "chưa chạy"}</div>')


def tiles_html(tiles, cols=2) -> str:
    """tiles: [(nhãn, số, màu css)]"""
    return f'<div class="sx-tiles" style="grid-template-columns:repeat({cols},minmax(0,1fr))">' + "".join(
        f'<div class="sx-tile"><div class="l">{lb}</div><div class="v" style="color:{c}">{v}</div></div>'
        for lb, v, c in tiles) + "</div>"


def table_html(title_a, rows) -> str:
    """rows: [(tên, số)] -> bảng nhỏ 2 cột."""
    body = "".join(f'<tr><td>{a}</td><td class="n">{n}</td></tr>' for a, n in rows) or \
        '<tr><td colspan="2"><i>Chưa có</i></td></tr>'
    return f'<table class="sx-tbl"><tr><th>{title_a}</th><th style="text-align:right">Số video</th></tr>{body}</table>'


def save_bg(data: bytes):
    """Lưu ảnh nền riêng (thu nhỏ còn tối đa 1920px cho nhẹ)."""
    from PIL import Image, ImageOps
    im = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
    im.thumbnail((1920, 1920))
    STATIC_DIR.mkdir(parents=True, exist_ok=True)
    im.save(BG_FILE, "JPEG", quality=85)


def preview_html(key) -> str:
    """Ô màu xem trước 1 mẫu nền (cho phần Cài đặt)."""
    light = BACKGROUNDS[key][1]
    cols = ", ".join("rgba(" + c.rsplit(",", 1)[0] + ",.75)" for _x, _y, c in light) if light else "#eceefa, #eceefa"
    return (f'<div style="height:54px;border-radius:12px;border:1px solid rgba(30,30,80,.14);'
            f'background:linear-gradient(135deg, {cols})"></div>')


def matrix_html(first, heads, rows) -> str:
    """Bảng: cột đầu là tên (kênh/sản phẩm), các cột sau là số theo từng loại việc."""
    th = "".join(f'<th style="text-align:right">{h}</th>' for h in heads)
    body = "".join("<tr><td>" + a + "</td>" + "".join(f'<td class="n">{v or "–"}</td>' for v in vals) + "</tr>"
                   for a, vals in rows) or f'<tr><td colspan="{len(heads) + 1}"><i>Chưa có việc nào</i></td></tr>'
    return f'<table class="sx-tbl"><tr><th>{first}</th>{th}</tr>{body}</table>'


def help_pop(text, label="Hướng dẫn", wide=False):
    """Nút dấu chấm hỏi: mô tả / hướng dẫn ẩn đi, bấm vào mới hiện (đỡ chiếm chỗ làm việc)."""
    import streamlit as st
    with st.popover("", icon=":material/help:", help=label, width="content"):
        st.markdown(text)


# Lucian UX/UI Prompt #447 · MIT License (c) 2026 Seokwoooo · https://lucianlabs.dev/uxui-prompt/#447
_U447_CSS = """<style>
[data-testid="stElementContainer"]:has(.u447){height:2.5rem!important;min-height:2.5rem;overflow:visible}
.u447{position:relative;width:176px;height:74px;zoom:.54;margin:0 0 0 auto;display:block;--u447-spring:cubic-bezier(.34,1.45,.64,1);--u447-ease:cubic-bezier(.2,.8,.2,1)}
.u447-b{position:relative;width:176px;height:74px;padding:0;border:0;border-radius:37px;overflow:hidden;isolation:isolate;background:#4FA8F7;box-shadow:inset 0 3px 7px rgba(0,0,0,.28),inset 0 -1px 2px rgba(255,255,255,.25),0 0 0 1px rgba(0,0,0,.06),0 10px 24px -14px rgba(20,40,90,.55);transition:transform .45s var(--u447-spring);cursor:pointer}
.u447-b:active{transform:scale(.97)}
.u447 .u447-b:focus-visible{outline:2px solid #6A57F2;outline-offset:4px}
.u447-b>*{position:absolute;pointer-events:none}
.u447-sky{inset:0;background:linear-gradient(180deg,#3E97EC,#86C8FF);transition:opacity .6s}
.u447-ngt{inset:0;opacity:0;background:linear-gradient(180deg,#151840,#2C3170);transition:opacity .6s}
.u447-halo{left:6px;top:6px;width:62px;height:62px;transition:transform .75s var(--u447-spring)}
.u447-halo i{position:absolute;left:50%;top:50%;border-radius:50%;background:rgba(255,255,255,.12);transform:translate(-50%,-50%)}
.u447-halo i:nth-child(1){width:96px;height:96px}
.u447-halo i:nth-child(2){width:132px;height:132px;background:rgba(255,255,255,.09)}
.u447-halo i:nth-child(3){width:170px;height:170px;background:rgba(255,255,255,.06)}
.u447-cl{right:-14px;bottom:-16px;width:136px;height:68px;transition:transform .6s var(--u447-ease) .05s}
.u447-cl g{animation:u447-drift 7s ease-in-out infinite alternate}
.u447-cl g+g{animation-duration:5.5s}
@keyframes u447-drift{to{transform:translateX(-5px)}}
.u447-sr{left:16px;top:8px;width:90px;height:58px;opacity:0;transform:translateY(-36px);transition:transform .6s var(--u447-ease),opacity .4s}
.u447-sr path,.u447-sr circle{fill:#FFFFFF;transform-box:fill-box;transform-origin:center;animation:u447-tw 2.4s ease-in-out infinite}
.u447-sr :nth-child(2n){animation-delay:-.8s}
.u447-sr :nth-child(3n){animation-delay:-1.6s}
@keyframes u447-tw{50%{opacity:.45;transform:scale(.7)}}
.u447-th{left:6px;top:6px;width:62px;height:62px;border-radius:50%;background:radial-gradient(circle at 35% 30%,#FFE27A,#FFC21F 60%,#F2A900);box-shadow:0 4px 8px rgba(0,0,0,.28),inset -3px -4px 6px rgba(190,110,0,.35),inset 3px 3px 5px rgba(255,255,255,.45);transition:transform .75s var(--u447-spring)}
.u447-th::before{content:"";position:absolute;inset:0;border-radius:50%;background:radial-gradient(circle at 35% 30%,#F4F3FA,#D6D3E6 65%,#B9B5CF);box-shadow:inset -3px -4px 6px rgba(70,64,110,.35),inset 3px 3px 5px rgba(255,255,255,.6);opacity:0;transition:opacity .45s .1s}
.u447-th svg{position:absolute;inset:0;width:62px;height:62px}
.u447-th circle{fill:#A9A4C4;opacity:0;transform-box:fill-box;transform-origin:center;transform:scale(0);transition:opacity .3s,transform .5s var(--u447-spring)}
.u447-th circle:nth-child(2){transition-delay:.06s}
.u447-th circle:nth-child(3){transition-delay:.12s}
.u447-b[aria-checked="true"] .u447-ngt{opacity:1}
.u447-b[aria-checked="true"] .u447-halo{transform:translateX(102px)}
.u447-b[aria-checked="true"] .u447-th{transform:translateX(102px) rotate(200deg)}
.u447-b[aria-checked="true"] .u447-th::before{opacity:1}
.u447-b[aria-checked="true"] .u447-th circle{opacity:1;transform:none;transition-delay:.25s}
.u447-b[aria-checked="true"] .u447-cl{transform:translateY(56px);transition-delay:0s}
.u447-b[aria-checked="true"] .u447-sr{opacity:1;transform:none;transition-delay:.15s}
@media (prefers-reduced-motion:reduce){.u447,.u447 *,.u447 *::before,.u447 *::after{animation-duration:.001ms!important;animation-iteration-count:1!important;transition-duration:.001ms!important}}
.st-key-top_theme{position:absolute!important;width:1px!important;height:1px!important;overflow:hidden!important;opacity:0!important;pointer-events:none!important}
</style>"""

_U447_BODY = ('<div class="u447"><button type="button" class="u447-b" role="switch" aria-checked="{on}" aria-label="Chế độ tối">'
    '<span class="u447-sky"></span><span class="u447-ngt"></span>'
    '<svg class="u447-sr" viewBox="0 0 90 58" aria-hidden="true"><path d="M14 9Q14 14 19 14Q14 14 14 19Q14 14 9 14Q14 14 14 9Z"/><path d="M42 6Q42 10 46 10Q42 10 42 14Q42 10 38 10Q42 10 42 6Z"/><path d="M28 31Q28 35 32 35Q28 35 28 39Q28 35 24 35Q28 35 28 31Z"/><path d="M60 23Q60 26 63 26Q60 26 60 29Q60 26 57 26Q60 26 60 23Z"/><circle cx="7" cy="31" r="1.3"/><circle cx="50" cy="42" r="1.1"/><circle cx="68" cy="10" r="1.3"/><circle cx="36" cy="51" r="1"/><circle cx="76" cy="38" r="1"/></svg>'
    '<span class="u447-halo"><i></i><i></i><i></i></span>'
    '<svg class="u447-cl" viewBox="0 0 136 68" aria-hidden="true"><g fill="#CFE7FF"><circle cx="34" cy="46" r="18"/><circle cx="58" cy="36" r="20"/><circle cx="86" cy="40" r="18"/><circle cx="110" cy="28" r="21"/><circle cx="132" cy="40" r="18"/></g><g fill="#FFFFFF"><circle cx="22" cy="60" r="16"/><circle cx="46" cy="52" r="18"/><circle cx="74" cy="56" r="18"/><circle cx="98" cy="46" r="19"/><circle cx="124" cy="54" r="19"/></g></svg>'
    '<span class="u447-th"><svg viewBox="0 0 62 62" aria-hidden="true"><circle cx="22" cy="24" r="6.5"/><circle cx="40" cy="38" r="8"/><circle cx="39" cy="18" r="3.6"/></svg></span>'
    '</button></div>')


def theme_switch_html(dark: bool) -> str:
    """Công tắc sáng/tối ngày-đêm (bấm thì JS ở app.py bấm nút Streamlit ẩn 'top_theme')."""
    return _U447_CSS + _U447_BODY.replace("{on}", "true" if dark else "false")
