"""Sản phẩm: danh sách trưng bày của từng kênh + cách ghép với sản phẩm AI nhận diện."""
import json
import re
from datetime import datetime

from .config import SHOWCASE_DIR, norm, slug


def showcase_file(channel):
    return SHOWCASE_DIR / f"{slug(channel)}.json"


def load_showcase(channel) -> dict:
    f = showcase_file(channel)
    if f.exists():
        try:
            return json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"synced_at": "", "products": []}


def save_showcase(channel, products):
    SHOWCASE_DIR.mkdir(parents=True, exist_ok=True)
    data = {"synced_at": datetime.now().strftime("%d/%m/%Y %H:%M"), "products": products}
    showcase_file(channel).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


DEFAULT_EXCLUDE = ["HÀNG TẶNG", "LIVESTREAM"]


def excluded(p, tags=None) -> bool:
    """Sản phẩm có nhãn [HÀNG TẶNG...] / [LIVESTREAM] -> không dùng để gắn video."""
    n = norm(p.get("name", ""))
    for t in (DEFAULT_EXCLUDE if tags is None else tags):
        t = norm(t)
        if t and re.search(r"[\[(]\s*" + re.escape(t), n):
            return True
    return False


def usable(products, settings=None) -> list:
    tags = (settings or {}).get("exclude_tags", DEFAULT_EXCLUDE)
    return [p for p in products if not excluded(p, tags)]


def _kw(item):
    return [norm(k) for k in (item.get("keywords") or "").split(",") if k.strip()]


def auto_match(item, showcase_products) -> list:
    """Tìm sản phẩm trưng bày khớp từ khoá của sản phẩm nhận diện (có thể ra 2 cái do 2 giỏ hàng)."""
    kws = _kw(item)
    if not kws:
        return []
    size_kw = [k for k in kws if re.fullmatch(r"\d+\s*(l|lit|ml|kg|g|gr)", k)]   # "1 lit", "5l", "500ml"
    name_kw = [k for k in kws if k not in size_kw]
    if not name_kw:
        name_kw, size_kw = size_kw, []
    allow_combo = any("combo" in k for k in kws)
    hits = [p for p in showcase_products
            if any(k in norm(p.get("name", ""))[:60] for k in name_kw)  # chỉ so phần đầu tên
            and (allow_combo or not norm(p.get("name", "")).startswith("combo"))]
    if size_kw:
        sized = [p for p in hits if any(k in norm(p.get("name", "")) for k in size_kw)]
        if sized:  # tên sản phẩm có ghi dung tích thì lọc theo dung tích
            hits = sized
    return [p["id"] for p in hits]


def mapping(settings, channel) -> dict:
    """{item_key: {"cart": tên giỏ, "ids": [...]}} của 1 kênh, tự gợi ý nếu chưa cài."""
    saved = settings.get("channel_products", {}).get(channel, {})
    show_all = load_showcase(channel)["products"]
    show = usable(show_all, settings)
    ok_ids = {p["id"] for p in show}
    out = {}
    for it in settings.get("items", []):
        m = saved.get(it["key"], {})
        ids = m.get("ids")
        if ids is None:
            ids = auto_match(it, show)
        elif show_all:
            had = bool(ids)
            ids = [i for i in ids if i in ok_ids]  # bỏ hàng tặng / livestream
            if had and not ids:  # mã đã ghép không còn trong Trưng bày (gỡ khỏi giỏ / đồng bộ thiếu) -> gợi ý lại
                ids = auto_match(it, show)
        out[it["key"]] = {"cart": m.get("cart") or it.get("cart") or it["name"][:30], "ids": ids}
    return out


def resolve(settings, channel, item_key, tat_ca=False) -> tuple:
    """Trả về (danh sách sản phẩm [{'id','name'}], tên giỏ) cho 1 sản phẩm nhận diện."""
    if not item_key:
        return [], ""
    m = mapping(settings, channel).get(item_key)
    if not m:
        return [], ""
    names = {p["id"]: p.get("name", "") for p in load_showcase(channel)["products"]}
    # TikTok chỉ hiện 1 giỏ trên video (gắn 2 mã thì mã sau không xem được) -> tự gắn 1 mã; muốn thêm thì bấm ở bước duyệt
    return [{"id": i, "name": names.get(i, "")} for i in (m["ids"] if tat_ca else m["ids"][:1])], m["cart"][:30]


def item_for(settings, channel, products) -> str:
    """Sản phẩm (key) ứng với giỏ hàng đang gắn: giỏ đầu tiên thuộc sản phẩm nào. '' nếu không rõ."""
    ids = [str(p.get("id")) for p in (products or []) if p.get("id")]
    if not ids:
        return ""
    mp = mapping(settings, channel)
    for pid in ids:
        for key, m in mp.items():
            if pid in [str(x) for x in (m.get("ids") or [])]:
                return key
    return ""


def label(p) -> str:
    price = f" · {p['price']}" if p.get("price") else ""
    return f"{p.get('name', '')[:55]}{price} · …{str(p['id'])[-6:]}"


def image_of(channel, pid) -> str:
    """Ảnh sản phẩm trưng bày đã tải về máy ('' nếu chưa có)."""
    f = SHOWCASE_DIR / slug(channel) / f"{pid}.jpg"
    return str(f) if f.exists() and f.stat().st_size > 500 else ""


def candidates(settings, channel, item_key, selected=()) -> list:
    """Các sản phẩm trưng bày có thể gắn cho 1 sản phẩm nhận diện: đang gắn + gợi ý theo từ khoá (mọi shop, mọi dung
    tích đúng). Trả về danh sách dict sản phẩm (đủ tên, giá, tồn, shop, ảnh)."""
    show_all = load_showcase(channel)["products"]
    smap = {p["id"]: p for p in show_all}
    it = next((x for x in settings.get("items", []) if x["key"] == item_key), None)
    ids = list(selected)
    if it:
        ids += mapping(settings, channel).get(item_key, {}).get("ids", [])
        ids += auto_match(it, usable(show_all, settings))
    out, seen = [], set()
    for i in ids:
        if i in seen:
            continue
        seen.add(i)
        out.append(smap.get(i) or {"id": i, "name": "(chưa đồng bộ Trưng bày)"})
    return out


def shops(channel) -> list:
    """Tên các shop có trong Trưng bày (nếu lúc đồng bộ đọc được tên shop)."""
    return sorted({p["shop"] for p in load_showcase(channel)["products"] if p.get("shop")})


# ------------------------------- shop của từng sản phẩm -------------------------------
# TikTok không trả tên shop trong danh sách Trưng bày -> bác ghi tên shop cho từng sản phẩm 1 lần (lưu riêng, đồng bộ
# lại Trưng bày không mất).
def _shop_file(channel):
    return SHOWCASE_DIR / f"{slug(channel)}_shop.json"


def shop_tags(channel) -> dict:
    try:
        return json.loads(_shop_file(channel).read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_shop_tags(channel, tags: dict):
    SHOWCASE_DIR.mkdir(parents=True, exist_ok=True)
    _shop_file(channel).write_text(json.dumps({k: v for k, v in tags.items() if v}, ensure_ascii=False, indent=1),
                                   encoding="utf-8")


def _seller_file(channel):
    return SHOWCASE_DIR / f"{slug(channel)}_nguoi_ban.json"


def _home_seller(products) -> str:
    """Mã người bán của shop kênh: người bán có nhiều sản phẩm nhất trong thẻ «Cửa hàng của tôi»."""
    c = {}
    for p in products:
        if p.get("source") == "Cửa hàng của tôi" and p.get("seller_id"):
            c[str(p["seller_id"])] = c.get(str(p["seller_id"]), 0) + 1
    return max(c, key=c.get) if c else ""


def seller_names(channel, saved_only=False, _ben_ngoai=True) -> dict:
    """{mã người bán: tên shop}. Ngoài tên bác đặt, app tự đoán: nhóm người bán chưa có tên mà bác đã ghi shop cho
    vài sản phẩm của nhóm đó -> cả nhóm lấy tên được ghi nhiều nhất; 'cua_hang' đi theo người bán của shop kênh."""
    try:
        saved = json.loads(_seller_file(channel).read_text(encoding="utf-8"))
    except Exception:
        saved = {}
    if saved_only:
        return saved
    names = {k: v for k, v in saved.items() if v}
    ps = load_showcase(channel)["products"]
    tags = shop_tags(channel)
    votes = {}
    for p in ps:
        k, t = seller_key(p), tags.get(str(p["id"]), "")
        if k and t:
            votes.setdefault(k, {}).setdefault(t, 0)
            votes[k][t] += 1
    for k, v in votes.items():
        if k not in names:
            names[k] = max(v, key=v.get)
    home = _home_seller(ps)
    if home:
        if names.get("cua_hang") and not names.get(home):
            names[home] = names["cua_hang"]
        elif names.get(home) and not names.get("cua_hang"):
            names["cua_hang"] = names[home]
    # còn đúng 1 nhóm chưa có tên và kênh còn đúng 1 tên shop chưa dùng -> nhóm đó là shop còn lại
    nhom = {k if not (k == "cua_hang" and home) else home for k in (seller_key(p) for p in ps) if k}
    trong = [k for k in nhom if not names.get(k)]
    if len(trong) == 1:
        try:
            from .config import load_settings
            ds = [x.strip() for x in load_settings().get("channel_shops", {}).get(channel, []) or [] if x.strip()]
        except Exception:
            ds = []
        con = [x for x in ds if x not in names.values() and x not in ("Shop 1", "Shop 2")]
        if len(con) == 1:
            names[trong[0]] = con[0]
            trong = []
    if trong and _ben_ngoai:
        # cùng 1 người bán TikTok ở kênh khác đã có tên shop -> dùng tên hay gặp nhất
        try:
            from .config import load_settings
            khac = [c.get("name") for c in load_settings().get("channels", []) if c.get("name") and c.get("name") != channel]
        except Exception:
            khac = []
        dem = {}
        for kn in khac:
            for k, v in seller_names(kn, _ben_ngoai=False).items():
                if k in trong and v:
                    dem.setdefault(k, {}).setdefault(v, 0)
                    dem[k][v] += 1
        for k, v in dem.items():
            names[k] = max(v, key=v.get)
    return names


def save_seller_names(channel, names: dict):
    SHOWCASE_DIR.mkdir(parents=True, exist_ok=True)
    _seller_file(channel).write_text(json.dumps({k: v.strip() for k, v in names.items() if v and v.strip()},
                                                ensure_ascii=False, indent=1), encoding="utf-8")


def seller_key(p) -> str:
    """Người bán của sản phẩm: mã người bán TikTok, sản phẩm shop của kênh thì 'cua_hang'. '' nếu chưa rõ
    (Trưng bày đồng bộ bằng bản cũ)."""
    if p.get("seller_id"):
        return str(p["seller_id"])
    return "cua_hang" if p.get("source") == "Cửa hàng của tôi" else ""


def sellers(channel) -> list:
    """[(mã người bán, số sản phẩm, [id vài sản phẩm mẫu])], nhiều sản phẩm nhất trước."""
    g, ps = {}, load_showcase(channel)["products"]
    home = _home_seller(ps)
    for p in ps:
        k = seller_key(p)
        if k == "cua_hang" and home:
            k = home  # sản phẩm «Cửa hàng của tôi» chưa có mã người bán = cùng shop của kênh
        if k:
            g.setdefault(k, []).append(p["id"])
    return sorted(((k, len(v), v[:4]) for k, v in g.items()), key=lambda x: -x[1])


def shop_of(channel, p, tags=None, names=None) -> str:
    """Shop của sản phẩm: bác ghi riêng cho sản phẩm > tên bác đặt cho người bán > tên shop đọc được."""
    pid = p["id"] if isinstance(p, dict) else p
    t = (shop_tags(channel) if tags is None else tags).get(str(pid), "")
    if t or not isinstance(p, dict):
        return t
    k = seller_key(p)
    if k:
        n = (seller_names(channel) if names is None else names).get(k, "")
        if n:
            return n
    return p.get("shop", "")


def shop_names(settings, channel) -> list:
    """Tên các shop của kênh: bác đặt ở Kênh & sản phẩm + tên đã ghi cho sản phẩm."""
    names = [s.strip() for s in (settings.get("channel_shops", {}).get(channel) or []) if s.strip()]
    for v in seller_names(channel).values():
        if v and v not in names:
            names.append(v)
    if names:
        return names
    for v in list(shop_tags(channel).values()) + shops(channel):
        if v and v not in names:
            names.append(v)
    return names


def pick_by_shop(settings, channel, item_key, shop) -> list:
    """Sản phẩm [{'id','name'}] gắn cho video theo shop: shop = tên 1 shop, hoặc 'all' (mỗi shop 1 mã).
    Không có mã nào của shop đó -> []."""
    tags, sn = shop_tags(channel), seller_names(channel)
    cands = [p for p in candidates(settings, channel, item_key) if p.get("name") != "(chưa đồng bộ Trưng bày)"]
    out, seen_shop = [], set()
    for p in cands:
        s = shop_of(channel, p, tags, sn)
        if shop == "all":
            if s and s not in seen_shop:
                seen_shop.add(s)
                out.append(p)
        elif s == shop:
            out.append(p)
            break
    return [{"id": p["id"], "name": p.get("name", "")} for p in out]


_THUMB = {}


def thumb_uri(channel, pid, size=96) -> str:
    """Ảnh nhỏ của sản phẩm dạng data URI (để hiện trong bảng). '' nếu chưa có ảnh."""
    f = image_of(channel, pid)
    if not f:
        return ""
    key = (f, size)
    if key not in _THUMB:
        import base64
        import io
        try:
            from PIL import Image
            im = Image.open(f).convert("RGB")
            im.thumbnail((size, size))
            buf = io.BytesIO()
            im.save(buf, "JPEG", quality=80)
            _THUMB[key] = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
        except Exception:
            _THUMB[key] = ""
    return _THUMB[key]
