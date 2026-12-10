"""生成 composer 资料页 HTML（对应上游 php/composer.php）。

本地上限：只复刻「看得见的部分」——
  * 头像 / 品牌图（官方 DeepSID_Images_*.zip 已解包进 web/images）
  * 全名、别名（handles）、生卒年、年龄、国家 + 国旗、notable
  * CSDb 外链
不做的：玩家条形图、活跃年份折线（数据在 long tables，且 Chartist JS 依赖
线上统计），以及组的作品表（那是 groups.php 的活）。这两块上游也是先用
spinner 占位、再异步填，本地留同一个占位，视觉上一致。

被 localserve.py 调用：
    composer_page(collection_path) -> {"html": ..., "annex_html": ..., "rating": 0}
"""
import os
import re

# 上游 lib/array.countries.php 的子集：常见国家 → ISO 代码（国旗 png 文件名）
COUNTRIES = {
    "england": "gb", "scotland": "gb", "wales": "gb", "northern ireland": "gb",
    "usa": "us", "united states": "us", "canada": "ca", "germany": "de",
    "netherlands": "nl", "holland": "nl", "belgium": "be", "france": "fr",
    "italy": "it", "spain": "es", "portugal": "pt", "sweden": "se",
    "norway": "no", "denmark": "dk", "finland": "fi", "iceland": "is",
    "poland": "pl", "czech republic": "cz", "czechia": "cz", "slovakia": "sk",
    "hungary": "hu", "romania": "ro", "bulgaria": "bg", "greece": "gr",
    "croatia": "hr", "slovenia": "si", "serbia": "rs", "russia": "ru",
    "ukraine": "ua", "belarus": "by", "lithuania": "lt", "latvia": "lv",
    "estonia": "ee", "austria": "at", "switzerland": "ch", "ireland": "ie",
    "australia": "au", "new zealand": "nz", "japan": "jp", "china": "cn",
    "south korea": "kr", "israel": "il", "turkey": "tr", "south africa": "za",
    "brazil": "br", "argentina": "ar", "mexico": "mx", "chile": "cl",
    "colombia": "co", "peru": "pe", "uruguay": "uy", "india": "in",
    "indonesia": "id", "malaysia": "my", "singapore": "sg", "thailand": "th",
    "vietnam": "vn", "philippines": "ph", "iran": "ir", "kazakhstan": "kz",
}

UPLOAD_FOLDER = "_SID Happens"
EXOTIC_FOLDER = "_Exotic SID Tunes Collection"
CSDB_COMPO_FOLDER = "CSDb Music Competitions"


def _thumb(collection_path, web_dir):
    """上游的缩略图命名规则（composer.php 里那几段 str_replace）。"""
    if UPLOAD_FOLDER in collection_path:
        return "images/composers/_sh.png"
    if "/GROUPS/" in collection_path:
        fn = collection_path.replace("_High Voltage SID Collection/", "")
        fn = fn.replace(" ", "_").lower().replace("/", "_")
        p = os.path.join(web_dir, "images", "composers", fn + ".jpg")
        return "images/composers/" + fn + ".jpg" if os.path.isfile(p) else "images/folder.png"

    fn = collection_path.replace("_High Voltage SID Collection/", "")
    fn = fn.replace("_Compute's Gazette SID Collection/", "cgsc_")
    fn = fn.replace("_Exotic SID Tunes Collection", "estc")
    fn = fn.lower().replace("/", "_")
    p = os.path.join(web_dir, "images", "composers", fn + ".jpg")
    if os.path.isfile(p):
        return "images/composers/" + fn + ".jpg"
    return "images/composer.png"


def _flags(country):
    """给国家名加国旗 img（上游用 preg_replace_callback 逐个词替换）。"""
    out = country
    for name, code in COUNTRIES.items():
        pat = re.compile(r"\b" + re.escape(name) + r"\b", re.I)
        out = pat.sub(lambda m: f'{m.group(0)} <img class="flag" src="images/countries/{code}.png" alt="{code}" />', out)
    return out


def _focus_html(focus1, focus2):
    """上游把 PRO/SCENER 之类做成右上角的小标记。"""
    bits = []
    if focus1 and focus1 != "NONE":
        bits.append(f"/{focus1}")
    if focus2 and focus2 not in ("NONE", ""):
        bits.append(f"/{focus2}")
    if not bits:
        return ""
    return ('<span class="folder-focus" style="position:absolute;right:0;top:2px;font-size:12px;'
            'color:#999;">' + "".join(bits) + "</span>")


def composer_page(collection_path, web_dir, db_one):
    """返回 composer.php 同构的三个字段。"""
    raw_name = collection_path.rstrip("/").rsplit("/", 1)[-1]
    throttle = 0

    row = db_one("SELECT * FROM composers WHERE collection_path=? LIMIT 1", (collection_path,))
    # CGSC / HVSC 的同一作曲家可能是两条记录，按 folders_map 互指（上游叫 cross folder）
    cross = ""

    name = row["full_name"] if row else raw_name
    handles = (row["handles"] if row else "") or ""
    notable = (row["notable"] if row else "") or ""
    country = (row["country"] if row else "") or ""
    born = (row["date_birth"] if row else "0000-00-00") or "0000-00-00"
    died = ((row["date_death"] if row else "0000-00-00") or "0000-00-00")[:4]
    csdb_type = (row["csdb_type"] if row else "scener") or "scener"
    csdb_id = (row["csdb_id"] if row else 0) or 0
    brand_light = (row["brand_light"] if row else "") or ""
    brand_dark = (row["brand_dark"] if row else "") or ""
    focus1 = (row["focus1"] if row else "") or ""
    focus2 = (row["focus2"] if row else "") or ""
    short_name = (row["short_name"] if row else "") or ""
    short_handle = (row["short_handle"] if row else "") or ""

    if name == "?":
        name = '<small class="u1">?</small>?<small class="u2">?</small>'
        throttle = 1

    handles_html = handles.replace(
        ", ", ', <img class="arrow" src="images/composer_arrowright.svg" alt="" '
              'style="position:relative;top:1px;" />')
    notable_html = notable.replace(
        "[#]", '<img class="inline-icon icon-editor" src="images/composer_editor.svg" '
               'title="Music editor" alt="">')

    yb = int(born[:4]) if born[:4].isdigit() else 0
    yd = int(died) if died.isdigit() else 0
    age_death = f" ({yd - yb})" if yb and yd else ""
    age_now = f" ({__import__('datetime').date.today().year - yb})" if yb and not age_death else ""
    died_txt = "<i>Unknown date</i>" if died == "1970" else died

    thumb = _thumb(collection_path, web_dir)
    country_html = _flags(country)

    # ---- 主资料页 ----
    html = (
        '<table style="border:none;margin-bottom:0;"><tr>'
        '<td style="position:relative;padding:0;border:none;width:184px;">'
        f'<img class="composer" src="{thumb}" alt="" /></td>'
        '<td style="position:relative;vertical-align:top;">'
        f'<h2 style="margin-top:0;{"margin-bottom:-1px;" if handles else "margin-bottom:6px;"}">'
        f'{name}{_focus_html(focus1, focus2)}</h2>'
        + (f'<h3 style="margin-top:0;margin-bottom:7px;">{handles_html}</h3>' if handles else "")
        + ('<span class="line folder-rating"></span>'
           if collection_path not in (EXOTIC_FOLDER, CSDB_COMPO_FOLDER, UPLOAD_FOLDER) else "")
        + (f'<span class="line"><img class="icon cake" src="images/composer_cake.svg" '
           f'title="Born" alt="" />{born[:4]}{age_now}</span>' if born != "0000-00-00" else "")
        + (f'<span class="line"><img class="icon stone" src="images/composer_stone.svg" '
           f'title="Died" alt="" style="position:relative;top:3px;height:18px;margin-right:5px;" />'
           f'{died_txt}{age_death}</span>' if died != "0000" else "")
        + cross
        + (('<span class="notable"><img class="icon cstar" src="images/composer_star.svg" '
            'title="Notable" alt="" style="top:-1px;" />'
            f'<b style="position:relative;top:-5px;">{notable_html}&nbsp;</b></span>')
           if notable_html else "")
        + (f'<span style="position:absolute;left:10px;bottom:10px;">'
           f'<img class="icon earth" src="images/composer_earth.svg" title="Country" alt="" />'
           f'{country_html}</span>' if country else "")
        + (f'<img id="brand-light" class="brand" src="images/brands/{brand_light}" '
           f'alt="{brand_light}" style="display:none;" />' if brand_light else "")
        + (f'<img id="brand-dark" class="brand" src="images/brands/{brand_dark}" '
           f'alt="{brand_dark}" style="display:none;" />' if brand_dark else "")
        + '</td></tr></table>'
        # 作品/组表格占位（上游同样是先放 spinner，再异步填 groups.php）
        + ('<div id="groups-box"><table id="table-groups" class="tight top" '
           'style="min-width:100%;font-size:14px;margin-top:5px;"><tr>'
           '<td id="table-message" class="topline bottomline leftline rightline" '
           'style="height:30px;padding:0 !important;text-align:center;">'
           '<div class="no-profile">No profile data</div></td></tr></table></div>'
           if collection_path not in (CSDB_COMPO_FOLDER, EXOTIC_FOLDER, UPLOAD_FOLDER) else "")
        + '<div class="corner-icons"><div id="profilechange" style="'
        + (f"left:-153" if csdb_id else "right:-3") + 'px;"></div>'
        + (f'<a href="http://csdb.chordian.net/?type={csdb_type}&id={csdb_id}" '
           'title="See this at CSDb" target="_blank"><svg class="outlink" fill="none" '
           'stroke-linecap="round" stroke-linejoin="round" stroke-width="2" '
           'viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg">'
           '<path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/>'
           '<polyline points="15 3 21 3 21 9"/><line x1="10" x2="21" y1="14" y2="3" />'
           '</svg></a>' if csdb_id else "")
        + "</div>"
    )

    # ---- annex 侧栏 ----
    if row:
        clink_name = short_name or name
        clink_handle = short_handle
        if clink_name == "?":
            clink_handle = ""
            clink_name = short_handle or (handles.split(",")[-1] if handles else "")
        elif not clink_handle or clink_handle == "&nbsp;":
            clink_handle = handles.split(",")[-1] if handles else ""

        annex_html = (
            f'<h3 class="ellipsis" style="width:229px;margin-bottom:0;" title="{name}">'
            f'{clink_name}</h3>'
            f'<h4 class="ellipsis" style="width:229px;margin-top:0;" title="{handles}">'
            f'{clink_handle}</h4>'
            + (f'<img class="composer" src="{thumb}" alt="" />' if ".jpg" in thumb else thumb)
            + '<span class="folder-rating"></span>'
            + '<div class="annex-condensed" style="position:relative;float:right;top:-4px;">'
            + (f'<span class="annex-born">Born {born[:4]}</span>' if born != "0000-00-00" else "")
            + (f'<span class="annex-died">Died {died_txt}</span>' if died != "0000" else "")
            + "</div>"
            + (f'<br /><div class="annex-condensed" style="width:100%;margin-top:4px;">'
               f'<img class="icon earth" style="top:4px;" src="images/composer_earth.svg" '
               f'title="Country" alt="" /><span>{country}</span>'
               f'<div style="float:right;margin-top:4px;">{_focus_html(focus1, focus2)}</div>'
               '</div>' if country else "")
        )
    else:
        annex_html = '<div class="annexMsg">No profile to show.</div>'

    return {"html": html, "annex_html": annex_html, "rating": 0}
