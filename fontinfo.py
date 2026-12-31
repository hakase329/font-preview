"""フォントファイルから名前・バージョン・収録文字などを読み取る。"""
import io
import struct
from pathlib import Path

from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.pointInsidePen import PointInsidePen
from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.ttLib import TTCollection, TTFont, newTable
from fontTools.ttLib.sfnt import SFNTWriter
from fontTools.ttLib.tables._c_m_a_p import CmapSubtable

PARSER_VERSION = 5  # 読み取り内容を変えたら増やす(保存済みの解析結果が作り直される)

NAME_IDS = {
    "copyright": 0, "uniqueId": 3, "trademark": 7, "manufacturer": 8, "designer": 9,
    "description": 10, "vendorUrl": 11, "designerUrl": 12, "license": 13, "licenseUrl": 14,
}
JA_LANG = {(3, 0x411), (1, 11)}
EN_LANG = {(3, 0x409), (1, 0)}
WEIGHTS = {100: "Thin", 200: "ExtraLight", 300: "Light", 400: "Regular", 500: "Medium",
           600: "SemiBold", 700: "Bold", 800: "ExtraBold", 900: "Black"}
# 文字の組み立てに必須、または縦書きで自動適用されるため、画面で切り替えない機能
HIDDEN_FEATURES = {
    "ccmp", "locl", "mark", "mkmk", "rlig", "rclt", "rvrn", "init", "medi", "med2", "fina",
    "fin2", "fin3", "isol", "vert", "vrt2", "vrtr", "vkrn", "curs", "dist", "abvm", "blwm",
    "abvs", "blws", "abvf", "blwf", "half", "haln", "pref", "pres", "pstf", "psts", "akhn",
    "nukt", "rphf", "rkrf", "cjct", "ltra", "ltrm", "rtla", "rtlm", "ljmo", "vjmo", "tjmo",
    "size", "stch", "aalt",
}
HIRAGANA = set(range(0x3042, 0x3094)) | {0x3041}
KATAKANA = set(range(0x30A2, 0x30F4))
LETTERS = set(range(0x41, 0x5B)) | set(range(0x61, 0x7B))
SYMBOL_BLOCKS = [(0x2010, 0x2BFF), (0x3000, 0x303F), (0xE000, 0xF8FF), (0xFE00, 0xFE0F),
                 (0x1F000, 0x1FBFF), (0xF0000, 0x10FFFD)]
# ラテン・ギリシャ・キリル文字の拡張。「英字以外の文字体系」には数えない
WESTERN_BLOCKS = [(0, 0x52F), (0x1C80, 0x1C8F), (0x1D00, 0x1FFF), (0x2C60, 0x2C7F),
                  (0x2DE0, 0x2E7F), (0xA640, 0xA7FF), (0xAB30, 0xAB6F), (0xFB00, 0xFB06)]
PRIVATE_BLOCKS = [(0xE000, 0xF8FF), (0xF0000, 0x10FFFD)]
# 字形がまったく同じでないかを調べる、見間違えやすい文字
CONFUSABLES = ("0OoDQ1lI|!i5S2Z8B6b9gq\\/¥₩'`´‘’\"“”-–—―−_~^.,:;(){}[]"
               "ー一二ニ口ロ力カ夕タへヘ工エ八ハ卜トンソシツ")
MAX_LIGATURES = 4000


def _text(record):
    try:
        return record.toUnicode(errors="replace").replace("\0", "").strip()
    except LookupError:  # 未知の文字コード
        return ""


def _names(font):
    """nameID → {"ja":…, "en":…, "any":…}"""
    names = {}
    table = font.get("name")
    for rec in table.names if table else []:
        text = _text(rec)
        if not text:
            continue
        key = (rec.platformID, rec.langID)
        slot = names.setdefault(rec.nameID, {})
        lang = "ja" if key in JA_LANG else "en" if key in EN_LANG or rec.platformID == 0 else "any"
        # Windows用の名前はMac用より信頼できるので優先する
        if lang not in slot or rec.platformID == 3:
            slot[lang] = text
    return names


def _pick(names, ids, order=("en", "any", "ja")):
    for i in ids:
        for lang in order:
            if names.get(i, {}).get(lang):
                return names[i][lang]
    return ""


def _read_format4(raw, offset):
    """不備のある対応表(format 4)を、テーブル内で読める範囲だけ解釈する。コードポイント → グリフ番号"""
    count = struct.unpack_from(">H", raw, offset + 6)[0] // 2
    ends_at = offset + 14
    starts_at = ends_at + 2 * count + 2
    deltas_at, ranges_at = starts_at + 2 * count, starts_at + 4 * count
    result = {}
    for i in range(count):
        end, start, delta, shift = (struct.unpack_from(">H", raw, at + 2 * i)[0]
                                    for at in (ends_at, starts_at, deltas_at, ranges_at))
        for code in range(start, end + 1):
            if shift in (0, 0xFFFF):
                gid = (code + delta) & 0xFFFF
            else:
                at = ranges_at + 2 * i + shift + 2 * (code - start)
                if at + 2 > len(raw):
                    continue
                gid = struct.unpack_from(">H", raw, at)[0]
                gid = (gid + delta) & 0xFFFF if gid else 0
            if gid:
                result[code] = gid
    result.pop(0xFFFF, None)  # 終端の目印
    return result


def _subtables(font):
    """(対応表, {コードポイント: グリフ名}, 不備があったか)を順に返す。"""
    if "cmap" not in font:
        return
    try:
        order = font.getGlyphOrder()
    except Exception:  # 字形名を持たないフォントは対応表から名前を作るので、対応表が不備だと失敗する
        order = [f"glyph{i:05d}" for i in range(font["maxp"].numGlyphs)]
        font.setGlyphOrder(order)
    known = set(order)
    for index, sub in enumerate(font["cmap"].tables):
        if sub.format == 14 or not (sub.isUnicode() or (sub.platformID, sub.platEncID) == (3, 0)):
            continue
        try:
            mapping, broken = dict(sub.cmap), False
        except Exception:
            if sub.format != 4:
                raise
            raw = font.reader["cmap"]
            offset = struct.unpack_from(">L", raw, 4 + 8 * index + 4)[0]
            mapping = {c: order[g] if g < len(order) else "" for c, g in _read_format4(raw, offset).items()}
            broken = True
        yield sub, mapping, known, broken


def _cmap(font):
    """(コードポイント → グリフ名, 記号用cmapだけのフォントか, 見つかった不備の説明)"""
    cmap, symbol, dropped, broken = {}, {}, set(), False
    for sub, mapping, known, bad in _subtables(font):
        broken |= bad
        good = {c: n for c, n in mapping.items() if n in known}
        dropped |= mapping.keys() - good.keys()
        (cmap if sub.isUnicode() else symbol).update(good)
    dropped -= cmap.keys() | symbol.keys()
    damage = []
    if broken:
        damage.append("文字と字形の対応表が範囲外を参照しているため、読める部分だけを使っています")
    if dropped:
        codes = " ".join(f"U+{c:04X}" for c in sorted(dropped)[:20])
        damage.append(f"存在しない字形を指している{len(dropped)}字を除外しました: {codes}{' …' if len(dropped) > 20 else ''}")
    is_symbol = bool(symbol) and not cmap
    if is_symbol:
        cmap = dict(symbol)
        # ブラウザは U+0020〜00FF を U+F020〜F0FF に読み替えて表示する
        for code, name in symbol.items():
            if 0xF020 <= code <= 0xF0FF:
                cmap.setdefault(code - 0xF000, name)
    return {c: n for c, n in cmap.items() if n != ".notdef" and c < 0x110000
            and not 0xD800 <= c <= 0xDFFF}, is_symbol, damage


def _ranges(codes):
    out = []
    for code in sorted(codes):
        if out and out[-1] == code - 1:
            out[-1] = code
        else:
            out += [code, code]
    return out


def _letters_drawn(font, cmap):
    """A・a・H に輪郭があるか。アイコンフォントは英字が空のことが多い。"""
    try:
        glyphs = font.getGlyphSet()
        for code in (0x41, 0x61, 0x48):
            if code in cmap:
                pen = BoundsPen(glyphs)
                glyphs[cmap[code]].draw(pen)
                if pen.bounds:
                    return True
        return False
    except Exception:
        return True  # 画像だけのフォントなど、判定できない場合は英字ありとみなす


def _kind(font, cmap, is_symbol):
    codes = set(cmap)
    if len(codes & HIRAGANA) >= len(HIRAGANA) * 0.9 or len(codes & KATAKANA) >= len(KATAKANA) * 0.9:
        return "japanese"
    if is_symbol:
        return "symbol"
    os2 = font.get("OS/2")
    if os2 is not None:
        panose = getattr(os2, "panose", None)
        if (os2.sFamilyClass >> 8) == 12 or (panose and panose.bFamilyType == 5):
            return "symbol"
    def count(blocks):
        return sum(1 for c in codes if any(a <= c <= b for a, b in blocks))

    symbols, private = count(SYMBOL_BLOCKS), count(PRIVATE_BLOCKS)
    others = len(codes) - symbols - count(WESTERN_BLOCKS)
    if LETTERS <= codes and _letters_drawn(font, cmap):
        # 私用領域は数えない(Nerd Fontsのようにアイコンを足した英字フォントがあるため)
        if symbols - private > len(codes) * 0.6:
            return "symbol"
        return "other" if others > (len(codes) - private) * 0.4 else "latin"
    return "symbol" if symbols >= others else "other"


def _features(font):
    tags = set()
    for name in ("GSUB", "GPOS"):
        table = font.get(name)
        feature_list = getattr(getattr(table, "table", None), "FeatureList", None)
        if feature_list:
            tags |= {r.FeatureTag for r in feature_list.FeatureRecord}
    return sorted(t for t in tags - HIDDEN_FEATURES if t.isascii() and t.isalnum())


def _ligatures(font, cmap):
    """アイコンフォント用に、合字として呼び出せる名前("home" など)を集める。"""
    reverse = {}
    for code, name in sorted(cmap.items(), reverse=True):
        reverse[name] = chr(code)
    gsub = font.get("GSUB")
    lookups = getattr(getattr(gsub, "table", None), "LookupList", None)
    words = set()
    for lookup in lookups.Lookup if lookups else []:
        for sub in lookup.SubTable:
            sub = getattr(sub, "ExtSubTable", sub)
            for first, ligs in getattr(sub, "ligatures", {}).items():
                for lig in ligs:
                    parts = [reverse.get(g) for g in [first, *lig.Component]]
                    if len(parts) >= 2 and all(p and p.isascii() for p in parts):
                        words.add("".join(parts))
    return sorted(words)[:MAX_LIGATURES]


def _widths(font, cmap):
    """文字幅の種類。post.isFixedPitchは実際と違うことがあるので、字送りの値から判定する。"""
    if "hmtx" not in font:
        return None
    metrics = font["hmtx"].metrics

    def advances(codes):
        return {c: metrics[cmap[c]][0] for c in codes if cmap.get(c) in metrics}

    alnum = advances([*range(0x30, 0x3A), *LETTERS])
    if len(alnum) < 62:
        return None
    ascii_ = advances(range(0x20, 0x7F))
    digits = {alnum[c] for c in range(0x30, 0x3A)}
    if len(set(ascii_.values())) == 1:
        kind = "mono"
    else:
        kind = "alnum" if len(set(alnum.values())) == 1 else "proportional"
    kana = set(advances(HIRAGANA | KATAKANA).values())
    kanji = set(advances(range(0x4E00, 0xA000)).values())
    half = next(iter(alnum.values())) if kind != "proportional" else None
    full = next(iter(kana)) if len(kana) == 1 else None
    return {
        "kind": kind,
        "digitsEqual": len(digits) == 1,
        "kana": None if not kana else "mono" if len(kana) == 1 else "proportional",
        "kanji": None if not kanji else "mono" if len(kanji) == 1 else "proportional",
        "ratio": round(full / half, 3) if half and full else None,
    }


def _center_inked(glyphs, name, points):
    """字の中央付近に塗りがあるか。ドット文字は隙間があるので何点か調べる。"""
    xs, ys = [x for x, _ in points], [y for _, y in points]
    width, height = max(xs) - min(xs), max(ys) - min(ys)
    for dx in (0, -0.06, 0.06, -0.12, 0.12):
        for dy in (0, -0.05, 0.05, -0.1, 0.1):
            pen = PointInsidePen(glyphs, (min(xs) + width * (0.5 + dx), min(ys) + height * (0.5 + dy)))
            glyphs[name].draw(pen)
            if pen.getResult():
                return True
    return False


def _code_shapes(font, cmap):
    """\\ の形、0 と O の区別、見間違えやすい文字のうち字形が同一のものを調べる。"""
    result = {"backslash": None, "zeroMarked": None, "same": []}
    try:
        glyphs = font.getGlyphSet()
    except Exception:
        return result  # 輪郭を持たないフォント
    shapes = {}
    for ch in CONFUSABLES:
        if ord(ch) not in cmap:
            continue
        try:
            pen = DecomposingRecordingPen(glyphs)
            glyphs[cmap[ord(ch)]].draw(pen)
        except Exception:
            continue
        points = [p for _, args in pen.value for p in args if p is not None]
        if not points:
            continue
        left = min(x for x, _ in points)
        key = tuple((op, tuple(p and (round(p[0] - left), round(p[1])) for p in args))
                    for op, args in pen.value)
        shapes[ch] = (key, points)
    groups = {}
    for ch, (key, *_) in shapes.items():
        groups.setdefault(key, []).append(ch)
    result["same"] = ["".join(g) for g in groups.values() if len(g) > 1]
    if "0" in shapes and "O" in shapes:
        # 斜線や点があれば0の中央が塗られている。輪郭の数だけでは筆文字やステンシル体を誤判定する
        result["zeroMarked"] = (_center_inked(glyphs, cmap[0x30], shapes["0"][1])
                                and not _center_inked(glyphs, cmap[0x4F], shapes["O"][1]))
    if "\\" in shapes:
        key, points = shapes["\\"]
        if "¥" in shapes and shapes["¥"][0] == key:
            result["backslash"] = "yen"
        elif "₩" in shapes and shapes["₩"][0] == key:
            result["backslash"] = "won"
        else:
            # バックスラッシュなら上端は左寄り、下端は右寄り。円記号は左右対称に近い
            xs, ys = [x for x, _ in points], [y for _, y in points]
            band = (max(ys) - min(ys)) * 0.15
            top = [x for x, y in points if y >= max(ys) - band]
            bottom = [x for x, y in points if y <= min(ys) + band]
            shift = sum(bottom) / len(bottom) - sum(top) / len(top)
            result["backslash"] = "backslash" if shift > (max(xs) - min(xs)) * 0.35 else "other"
    return result


def _describe(font, suffix):
    names = _names(font)
    cmap, is_symbol, damage = _cmap(font)
    if _fixed_loca(font):
        damage.append("字形の位置を示す表の終端が欠けていたため、補いました")
    kind = _kind(font, cmap, is_symbol)
    ja_first = ("ja", "en", "any")
    family = _pick(names, (16, 1), ja_first)
    style = _pick(names, (17, 2))
    os2, head = font.get("OS/2"), font.get("head")
    weight = getattr(os2, "usWeightClass", None)
    axes, instances = [], []
    if "fvar" in font:
        for a in font["fvar"].axes:
            axes.append({"tag": a.axisTag, "min": a.minValue, "default": a.defaultValue,
                         "max": a.maxValue,
                         "name": _pick(names, (a.axisNameID,)) or a.axisTag})
        for i in font["fvar"].instances:
            instances.append({"name": _pick(names, (i.subfamilyNameID,)),
                              "coords": dict(i.coordinates)})
    color = [t for t in ("COLR", "SVG ", "CBDT", "sbix") if t in font]
    revision = getattr(head, "fontRevision", None)
    kanji = sum(1 for c in cmap if 0x4E00 <= c <= 0x9FFF)
    return {
        "family": family,
        "familyEn": _pick(names, (16, 1)),
        "style": style,
        "fullName": _pick(names, (4,), ja_first),
        "psName": _pick(names, (6,)),
        # nameテーブルに無い場合はheadの改訂番号で補う
        "version": _pick(names, (5,)) or (f"{revision:.3f}" if revision is not None else ""),
        **{key: _pick(names, (i,), ja_first) for key, i in NAME_IDS.items()},
        "kind": kind,
        "weight": weight,
        "weightName": WEIGHTS.get(weight, ""),
        "italic": bool(getattr(os2, "fsSelection", 0) & 1),
        "widths": _widths(font, cmap) if kind != "symbol" else None,
        "code": _code_shapes(font, cmap if kind != "symbol" else {}),
        "unitsPerEm": getattr(head, "unitsPerEm", None),
        "glyphCount": font["maxp"].numGlyphs if "maxp" in font else None,
        "charCount": len(cmap),
        "kanjiCount": kanji,
        "format": suffix.lstrip(".").upper(),
        "outline": "CFF" if "CFF " in font or "CFF2" in font else
                   "TrueType" if "glyf" in font else "ビットマップ",
        "color": [t.strip() for t in color],
        "axes": axes,
        "instances": instances,
        "features": _features(font),
        "vertical": "vmtx" in font,
        "damage": damage,
        "ranges": _ranges(cmap),
        "ligatures": _ligatures(font, cmap) if kind == "symbol" else [],
    }


def read_faces(path):
    """1ファイルに入っている全フォントの情報を返す(TTC/OTCは複数)。"""
    path = Path(path)
    suffix = path.suffix.lower()
    with path.open("rb") as f:
        magic = f.read(4)
    if magic == b"ttcf":
        with TTCollection(str(path), lazy=True) as collection:
            return [_describe(font, suffix) for font in collection.fonts]
    with TTFont(str(path), lazy=True) as font:
        return [_describe(font, suffix)]


def _rebuild_cmap(font):
    """実在する字形だけを指す対応表を作り、バイト列で返す。"""
    cmap, symbol = {}, {}
    for sub, mapping, known, _ in _subtables(font):
        target = cmap if sub.isUnicode() else symbol
        target.update({c: n for c, n in mapping.items() if n in known and c != 0xFFFF})
    tables = []

    def add(fmt, encoding, mapping):
        sub = CmapSubtable.newSubtable(fmt)
        sub.platformID, sub.platEncID, sub.language, sub.cmap = 3, encoding, 0, mapping
        tables.append(sub)

    if symbol and not cmap:
        add(4, 0, symbol)
    else:
        add(4, 1, {c: n for c, n in cmap.items() if c <= 0xFFFF})
        if any(c > 0xFFFF for c in cmap):
            add(12, 10, cmap)
    table = newTable("cmap")
    table.tableVersion, table.tables = 0, tables
    return table.compile(font)


def _fixed_loca(font):
    """字形の位置表(loca)の終端が1件だけ欠けていれば、補ったバイト列を返す。問題なければNone。"""
    if "loca" not in font or "glyf" not in font:
        return None
    raw, end = font.reader["loca"], len(font.reader["glyf"])
    short = font["head"].indexToLocFormat == 0
    size = 2 if short else 4
    if len(raw) != font["maxp"].numGlyphs * size or (short and end > 0x1FFFE):
        return None
    # 最後の字形の終わりは、字形データ全体の末尾
    return raw + struct.pack(">H" if short else ">L", end // 2 if short else end)


def extract_face(path, index, repair=False):
    """1書体だけのファイルを作る(ブラウザはTTC/OTCの2書体目以降を直接読めない)。
    repairなら文字と字形の対応表(と、欠けていれば字形の位置表の終端)を直し、ほかの表は元のバイト列のまま組み立てる。"""
    with TTFont(str(path), fontNumber=index, lazy=True) as font:
        buf = io.BytesIO()
        if repair:
            tables = {tag: font.reader[tag] for tag in font.reader.keys() if tag != "DSIG"}
            tables["cmap"] = _rebuild_cmap(font)
            loca = _fixed_loca(font)
            if loca:
                tables["loca"] = loca
            writer = SFNTWriter(buf, len(tables), font.sfntVersion)
            for tag, data in tables.items():
                writer[tag] = data
            writer.close()
        else:
            font.save(buf, reorderTables=None)
        return buf.getvalue()
