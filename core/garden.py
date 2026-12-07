"""Khu vườn vui vẻ: tranh SVG có nhân vật hoạt hình (vẽ riêng cho Sonix Auto).

Mỗi mục lớn của app là 1 khu trong vườn, có 1 nhân vật làm việc. Nhân vật đổi dáng theo tình trạng thật:
working = đang có việc, idle = rảnh, sleep = bộ đăng đang tắt. Bong bóng thoại hiện số liệu thật.
"""
from html import escape

# key khu -> (tên khu, màu chính, màu phụ)
ZONES = {
    "tiktok": ("Vườn TikTok", "#ec4899", "#06b6d4"),
    "facebook": ("Vườn Facebook", "#1877f2", "#38bdf8"),
    "shopee": ("Vườn Shopee", "#f97316", "#facc15"),
    "edit": ("Xưởng Dựng Phim", "#7c3aed", "#6366f1"),
    "quanly": ("Ban quản lý vườn", "#475569", "#94a3b8"),
}

CSS = """
<style>
.sx-garden{position:relative;border-radius:22px;overflow:hidden;border:1px solid var(--sx-line);
  box-shadow:0 10px 30px rgba(30,30,80,.14);line-height:0;background:#bae6fd}
.sx-garden svg{width:100%;height:auto;display:block}
.sx-garden a,.sx-garden a:hover,.sx-garden a *{cursor:pointer;text-decoration:none!important}
.sx-garden a:hover .zone{filter:brightness(1.08) drop-shadow(0 4px 8px rgba(0,0,0,.25))}
.gd-cloud{animation:gdcloud 60s linear infinite}
@keyframes gdcloud{from{transform:translateX(-140px)}to{transform:translateX(1200px)}}
.ch-bob{animation:chbob 1.1s ease-in-out infinite;transform-origin:0 30px;transform-box:fill-box}
.ch-sway{animation:chsway 3.2s ease-in-out infinite;transform-origin:0 30px;transform-box:fill-box}
.ch-head-w{animation:chnod .9s ease-in-out infinite;transform-origin:0 -4px;transform-box:fill-box}
.ch-arm-w{animation:charm .5s ease-in-out infinite alternate;transform-origin:0 0;transform-box:fill-box}
.ch-arm-v{animation:charm 1s ease-in-out infinite alternate-reverse;transform-origin:0 0;transform-box:fill-box}
.ch-z{animation:chz 2.6s ease-in infinite;opacity:0}
@keyframes chbob{0%,100%{transform:translateY(0)}50%{transform:translateY(-2.5px)}}
@keyframes chsway{0%,100%{transform:rotate(-1.5deg)}50%{transform:rotate(1.5deg)}}
@keyframes chnod{0%,100%{transform:rotate(0)}50%{transform:rotate(5deg)}}
@keyframes charm{from{transform:rotate(-14deg)}to{transform:rotate(14deg)}}
@keyframes chz{0%{opacity:0;transform:translate(0,0)}25%{opacity:1}100%{opacity:0;transform:translate(14px,-26px)}}
.gd-plant{animation:gdplant 4s ease-in-out infinite;transform-box:fill-box;transform-origin:50% 100%}
@keyframes gdplant{0%,100%{transform:rotate(-3deg)}50%{transform:rotate(3deg)}}
.gd-bub text{font:600 12.5px 'Be Vietnam Pro',sans-serif;fill:#1e1b4b}
.gd-name text{font:800 13px Montserrat,sans-serif;fill:#fff;letter-spacing:.02em}
@media (prefers-reduced-motion:reduce){.sx-garden *{animation:none!important}}
</style>
"""


def _wrap(text, n=20):
    words, lines, cur = text.split(), [], ""
    for w in words:
        if len(cur) + len(w) + 1 > n and cur:
            lines.append(cur)
            cur = w
        else:
            cur = (cur + " " + w).strip()
    if cur:
        lines.append(cur)
    return lines[:3]


def bubble(x, y, text, tail="down"):
    """Bong bóng thoại; (x, y) = chỗ đuôi chỉ vào."""
    lines = _wrap(text)
    w = max(len(l) for l in lines) * 7.2 + 22
    h = len(lines) * 16 + 14
    bx, by = x - w / 2, y - h - 10
    txt = "".join(f'<text x="{x}" y="{by + 19 + i * 16}" text-anchor="middle">{escape(l)}</text>'
                  for i, l in enumerate(lines))
    return (f'<g class="gd-bub"><path d="M{x - 6},{by + h} L{x},{y} L{x + 6},{by + h} Z" fill="#fff"/>'
            f'<rect x="{bx}" y="{by}" width="{w}" height="{h}" rx="12" fill="#fff" stroke="rgba(30,27,75,.15)"/>'
            f'<path d="M{x - 5},{by + h - 1} L{x},{y - 1} L{x + 5},{by + h - 1}" fill="#fff"/>{txt}</g>')


def chibi(x, y, state="idle", outfit="#4ade80", hat="green", skin="#ffdcc4", camo=False, scale=1.0,
          prop=None, delay=0.0, flip=False):
    """Nhân vật chibi đứng tại (x, y) = bàn chân. state: working | idle | sleep."""
    sc = -scale if flip else scale
    body_cls = {"working": "ch-bob", "idle": "ch-sway", "sleep": ""}[state]
    head_cls = "ch-head-w" if state == "working" else ""
    arm_cls = "ch-arm-w" if state == "working" else ("ch-arm-v" if state == "idle" else "")
    dly = f"animation-delay:-{delay}s"
    camo_p = ""
    if camo:
        camo_p = ('<g opacity=".55"><ellipse cx="-9" cy="-20" rx="6" ry="4" fill="#3f4f2a"/>'
                  '<ellipse cx="8" cy="-12" rx="7" ry="4" fill="#2f3b20"/><ellipse cx="-3" cy="-5" rx="5" ry="3" fill="#8b7d4a"/>'
                  '<ellipse cx="9" cy="-26" rx="4" ry="3" fill="#8b7d4a"/></g>')
    hats = {
        "green": ('<ellipse cx="0" cy="-58" rx="27" ry="6" fill="#15803d"/><path d="M-19,-58 Q-18,-80 0,-80 Q18,-80 19,-58 Z" '
                  'fill="#16a34a"/><rect x="-19" y="-63" width="38" height="5" fill="#14532d" opacity=".55"/>'),
        "straw": ('<path d="M-30,-56 Q0,-92 30,-56 Q0,-62 -30,-56 Z" fill="#facc15" stroke="#a16207" stroke-width="1.6"/>'
                  '<path d="M-14,-64 L-8,-58 M0,-72 L0,-60 M14,-64 L8,-58" stroke="#a16207" stroke-width="1.2" fill="none"/>'),
        "cap": ('<path d="M-22,-56 Q-22,-78 0,-78 Q22,-78 22,-56 Z" fill="#2563eb"/><path d="M8,-58 Q30,-58 34,-52 Q16,-52 8,-54 Z" '
                'fill="#1d4ed8"/>'),
        "bow": ('<path d="M-22,-62 Q-22,-82 0,-82 Q22,-82 22,-62 Q10,-70 0,-70 Q-10,-70 -22,-62 Z" fill="#5b3a29"/>'
                '<path d="M-3,-80 L-14,-90 L-14,-76 Z M3,-80 L14,-90 L14,-76 Z" fill="#f43f5e"/>'),
        "none": '<path d="M-22,-62 Q-22,-82 0,-82 Q22,-82 22,-62 Q10,-72 0,-72 Q-10,-72 -22,-62 Z" fill="#3b2a20"/>',
    }
    props_svg = {
        "phone": '<rect x="17" y="-20" width="9" height="15" rx="2" fill="#0f172a" stroke="#fff" stroke-width="1"/>',
        "can": ('<path d="M18,-14 L30,-14 L28,-2 L20,-2 Z" fill="#38bdf8" stroke="#075985" stroke-width="1.4"/>'
                '<path d="M30,-12 L40,-18" stroke="#075985" stroke-width="2.4"/>'),
        "bag": '<rect x="16" y="-14" width="16" height="13" rx="3" fill="#f97316" stroke="#9a3412" stroke-width="1.4"/>',
        "clap": ('<rect x="16" y="-18" width="17" height="13" rx="1.5" fill="#1e1b4b"/><path d="M16,-18 L33,-22 L33,-17 L16,-13 Z" '
                 'fill="#fff" stroke="#1e1b4b"/>'),
        "flag": '<path d="M24,-6 L24,-44" stroke="#78350f" stroke-width="2"/><path d="M24,-44 L42,-38 L24,-32 Z" fill="#ef4444"/>',
        "wave": "",
    }.get(prop or "", "")
    eyes = ('<path d="M-11,-47 Q-8,-44 -5,-47 M5,-47 Q8,-44 11,-47" stroke="#3a2a57" stroke-width="2" fill="none" '
            'stroke-linecap="round"/>') if state == "sleep" else (
        '<ellipse cx="-8" cy="-46" rx="3.2" ry="4.2" fill="#3a2a57"/><ellipse cx="8" cy="-46" rx="3.2" ry="4.2" fill="#3a2a57"/>'
        '<circle cx="-9" cy="-48" r="1.3" fill="#fff"/><circle cx="7" cy="-48" r="1.3" fill="#fff"/>')
    mouth = ('<ellipse cx="0" cy="-37" rx="2" ry="2.4" fill="#e8798f"/>' if state == "sleep"
             else '<path d="M-4,-38 Q0,-33 4,-38" stroke="#3a2a57" stroke-width="1.8" fill="none" stroke-linecap="round"/>')
    zzz = ('<g class="ch-z"><text x="14" y="-62" font-size="13" font-weight="800" fill="#6366f1">Z</text></g>'
           '<g class="ch-z" style="animation-delay:-1.3s"><text x="20" y="-70" font-size="10" font-weight="800" '
           'fill="#818cf8">z</text></g>') if state == "sleep" else ""
    return (f'<g transform="translate({x},{y}) scale({sc},{abs(sc)})">'
            f'<ellipse cx="0" cy="2" rx="22" ry="5" fill="rgba(0,0,0,.18)"/>'
            f'<g class="{body_cls}" style="{dly}">'
            f'<rect x="-10" y="-8" width="8" height="12" rx="3.5" fill="#44403c"/><rect x="2" y="-8" width="8" height="12" rx="3.5" fill="#44403c"/>'
            f'<path d="M-17,-8 C-19,-24 -14,-36 -8,-37 Q0,-39 8,-37 C14,-36 19,-24 17,-8 Z" fill="{outfit}" stroke="#4a3868" '
            f'stroke-width="1.8" stroke-linejoin="round"/>{camo_p}'
            f'<g class="{arm_cls}" style="{dly}"><path d="M-15,-32 C-24,-24 -22,-14 -17,-9" stroke="{outfit}" stroke-width="7" '
            f'fill="none" stroke-linecap="round"/><circle cx="-17" cy="-9" r="4" fill="{skin}"/></g>'
            f'<path d="M15,-32 C24,-24 22,-14 17,-9" stroke="{outfit}" stroke-width="7" fill="none" stroke-linecap="round"/>'
            f'<circle cx="17" cy="-9" r="4" fill="{skin}"/>{props_svg}'
            f'<g class="{head_cls}" style="{dly}">'
            f'<circle cx="-23" cy="-45" r="4" fill="{skin}"/><circle cx="23" cy="-45" r="4" fill="{skin}"/>'
            f'<ellipse cx="0" cy="-46" rx="23" ry="21" fill="{skin}" stroke="#4a3868" stroke-width="1.8"/>'
            f'{eyes}<ellipse cx="-14" cy="-39" rx="4.2" ry="2.6" fill="#ff9db5" opacity=".65"/>'
            f'<ellipse cx="14" cy="-39" rx="4.2" ry="2.6" fill="#ff9db5" opacity=".65"/>{mouth}{hats.get(hat, hats["none"])}'
            f'</g></g>{zzz}</g>')


def _plants(x, y, n, color="#22c55e", gap=16):
    out = []
    for i in range(n):
        px = x + i * gap
        out.append(f'<g class="gd-plant" style="animation-delay:-{i * .7}s"><path d="M{px},{y} Q{px - 6},{y - 12} {px - 9},{y - 15} '
                    f'M{px},{y} Q{px + 6},{y - 14} {px + 9},{y - 17} M{px},{y} L{px},{y - 20}" stroke="{color}" '
                    f'stroke-width="3" fill="none" stroke-linecap="round"/></g>')
    return "".join(out)


def _link(key, inner, name, color, x, y, href=True):
    bw = len(name) * 8.4 + 26
    badge = (f'<g class="gd-name" transform="translate({x},{y})"><rect x="{-bw / 2}" y="-17" width="{bw}" height="24" rx="12" '
             f'fill="{color}" stroke="#fff" stroke-width="2"/><text x="0" y="0" text-anchor="middle">{escape(name)}</text></g>')
    g = f'<g class="zone">{inner}</g>{badge}'
    return f'<a href="?go={key}" target="_self">{g}</a>' if href else g


def scene(states, bubbles, night=False, avatar_hat="green"):
    """states: {khu: working|idle|sleep}; bubbles: {khu|'main': text}. Trả về HTML (style + svg)."""
    st = lambda k: states.get(k, "idle")  # noqa: E731
    sky = ("#0f172a", "#4c1d95") if night else ("#7dd3fc", "#e0f2fe")
    cl = "#fff" if not night else "#a5b4fc"
    parts = [f'<svg viewBox="0 0 1060 520" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="Khu vườn vui vẻ">',
             f'<defs><linearGradient id="gsky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{sky[0]}"/>'
             f'<stop offset="1" stop-color="{sky[1]}"/></linearGradient>'
             '<linearGradient id="ggr" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#86efac"/>'
             '<stop offset="1" stop-color="#4ade80"/></linearGradient></defs>',
             '<rect width="1060" height="520" fill="url(#gsky)"/>']
    if night:
        parts.append('<circle cx="930" cy="70" r="30" fill="#f1f5f9"/><circle cx="942" cy="62" r="27" fill="#312e81" opacity=".55"/>')
        parts += [f'<circle cx="{x}" cy="{y}" r="1.8" fill="#fff" opacity=".8"/>' for x, y in
                  ((120, 50), (260, 90), (420, 40), (600, 70), (760, 36), (860, 110), (1010, 40), (60, 120))]
    else:
        parts.append('<circle cx="930" cy="76" r="34" fill="#fde047"/><circle cx="930" cy="76" r="52" fill="#fde047" opacity=".25"/>')
    for i, (cx, cy, w) in enumerate(((60, 60, 100), (320, 110, 70), (640, 50, 90), (880, 140, 60))):
        parts.append(f'<g class="gd-cloud" style="animation-delay:-{i * 14}s"><rect x="{cx}" y="{cy}" width="{w}" height="22" rx="11" '
                     f'fill="{cl}" opacity=".85"/><rect x="{cx + 18}" y="{cy - 10}" width="{w * .5}" height="20" rx="10" fill="{cl}" '
                     f'opacity=".85"/></g>')
    # đồi + đất
    parts.append('<path d="M0,250 Q220,190 420,240 T820,230 T1060,250 L1060,520 L0,520 Z" fill="#a7f3d0"/>'
                 '<path d="M0,290 Q260,250 520,285 T1060,280 L1060,520 L0,520 Z" fill="url(#ggr)"/>'
                 '<path d="M0,430 Q500,395 1060,432 L1060,520 L0,520 Z" fill="#65a30d" opacity=".35"/>'
                 '<path d="M120,520 Q300,440 530,420 T980,380" stroke="#d6b88a" stroke-width="26" fill="none" stroke-linecap="round" '
                 'opacity=".75"/>')

    # --- Vườn TikTok: nhà kính hồng ---
    tt = ('<rect x="70" y="250" width="190" height="105" fill="#fce7f3" stroke="#be185d" stroke-width="3"/>'
          '<path d="M60,252 L165,200 L270,252 Z" fill="#ec4899" stroke="#be185d" stroke-width="3"/>'
          '<path d="M105,252 L105,355 M165,252 L165,355 M225,252 L225,355" stroke="#f9a8d4" stroke-width="2"/>'
          '<rect x="137" y="300" width="56" height="55" fill="#be185d" opacity=".25"/>' + _plants(88, 352, 9, "#16a34a", 18) +
          '<rect x="145" y="214" width="40" height="22" rx="5" fill="#0f172a"/><path d="M160,219 L172,225 L160,231 Z" fill="#fff"/>')
    parts.append(_link("tiktok", tt, ZONES["tiktok"][0], ZONES["tiktok"][1], 165, 378))
    parts.append(chibi(300, 372, st("tiktok"), "#f472b6", "cap", prop="phone", delay=0.0))
    # --- Vườn Facebook: giàn cây xanh dương ---
    fb = ('<rect x="330" y="285" width="190" height="72" rx="8" fill="#92400e" opacity=".8"/>'
          '<path d="M330,285 L330,240 M520,285 L520,240 M330,240 Q425,212 520,240" stroke="#1d4ed8" stroke-width="6" fill="none" '
          'stroke-linecap="round"/>' + _plants(345, 352, 10, "#22c55e", 18) +
          '<circle cx="425" cy="236" r="19" fill="#1877f2" stroke="#fff" stroke-width="3"/>'
          '<path d="M416,241 L416,230 L421,225 L423,230 L431,230 Q434,231 433,234 L431,240 Q430,243 427,243 L418,243 Z" fill="#fff"/>')
    parts.append(_link("facebook", fb, ZONES["facebook"][0], ZONES["facebook"][1], 425, 378))
    parts.append(chibi(560, 372, st("facebook"), "#60a5fa", "straw", prop="can", delay=0.4, flip=True))
    # --- Vườn Shopee: quầy chợ cam ---
    sp = ('<rect x="640" y="285" width="150" height="70" fill="#ffedd5" stroke="#c2410c" stroke-width="3"/>'
          '<path d="M625,258 L805,258 L790,290 L640,290 Z" fill="#f97316" stroke="#c2410c" stroke-width="3"/>'
          '<path d="M655,258 L650,290 M685,258 L685,290 M715,258 L715,290 M745,258 L745,290 M775,258 L780,290" stroke="#fff" '
          'stroke-width="9" opacity=".7"/><rect x="660" y="312" width="28" height="22" rx="3" fill="#fb923c"/>'
          '<rect x="700" y="312" width="28" height="22" rx="3" fill="#facc15"/><rect x="740" y="312" width="28" height="22" rx="3" '
          'fill="#fb923c"/><path d="M700,230 L735,230 L742,258 L693,258 Z" fill="#fff" stroke="#c2410c" stroke-width="2.4"/>'
          '<text x="717" y="250" text-anchor="middle" font-size="14" font-weight="800" fill="#ea580c">S</text>')
    parts.append(_link("shopee", sp, ZONES["shopee"][0], ZONES["shopee"][1], 715, 378))
    parts.append(chibi(825, 372, st("shopee"), "#fdba74", "bow", prop="bag", delay=0.8))
    # --- Xưởng dựng phim: nhà tím ---
    ed = ('<rect x="885" y="250" width="125" height="105" fill="#ede9fe" stroke="#5b21b6" stroke-width="3"/>'
          '<path d="M875,252 L947,215 L1020,252 Z" fill="#7c3aed" stroke="#5b21b6" stroke-width="3"/>'
          '<rect x="918" y="288" width="60" height="38" rx="4" fill="#1e1b4b"/><path d="M940,296 L960,307 L940,318 Z" fill="#a5b4fc"/>'
          '<rect x="930" y="326" width="36" height="29" fill="#5b21b6" opacity=".5"/>')
    parts.append(_link("edit", ed, ZONES["edit"][0], ZONES["edit"][1], 940, 378))
    # --- Ban quản lý: chòi nhỏ phía sau ---
    ql = ('<rect x="450" y="165" width="105" height="52" fill="#e2e8f0" stroke="#475569" stroke-width="2.6"/>'
          '<path d="M442,167 L502,134 L562,167 Z" fill="#64748b" stroke="#475569" stroke-width="2.6"/>'
          '<rect x="485" y="188" width="34" height="29" fill="#475569"/><path d="M502,134 L502,112 L526,120 L502,128" fill="#ef4444" '
          'stroke="#7f1d1d" stroke-width="1.4"/><circle cx="470" cy="188" r="7" fill="#fde68a"/><circle cx="535" cy="188" r="7" fill="#fde68a"/>')
    parts.append(_link("quanly", ql, ZONES["quanly"][0], ZONES["quanly"][1], 502, 104))
    parts.append(chibi(598, 215, st("quanly"), "#cbd5e1", "none", prop="flag", scale=.7, delay=1.2))
    # --- nhân vật chính (bác Sơn): mũ xanh + đồ rằn ri như trong video ---
    parts.append(chibi(560, 514, "idle", "#6b7a45", avatar_hat, camo=True, scale=1.15, prop="wave", delay=0.3))
    parts.append(chibi(1032, 385, st("edit"), "#c4b5fd", "none", prop="clap", scale=.8, delay=1.6, flip=True))
    # bụi hoa phía trước
    for x in (30, 250, 470, 640, 800, 1020):
        parts.append(f'<g transform="translate({x},505)"><circle cx="0" cy="-8" r="5" fill="#fb7185"/><circle cx="9" cy="-4" r="5" '
                     f'fill="#fbbf24"/><circle cx="-9" cy="-3" r="5" fill="#f472b6"/><circle cx="0" cy="-2" r="3" fill="#fef08a"/></g>')
    # bong bóng
    anchors = {"tiktok": (165, 188), "facebook": (545, 304), "shopee": (717, 222), "edit": (948, 205),
               "quanly": (630, 190), "main": (560, 432)}
    for k, t in bubbles.items():
        if t and k in anchors:
            parts.append(bubble(anchors[k][0], anchors[k][1], t))
    parts.append("</svg>")
    return CSS + '<div class="sx-garden">' + "".join(parts) + "</div>"
