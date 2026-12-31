"""本物のfonts/とdata/には触れず、一時フォルダで動作を確かめる。"""
import os
import shutil
import struct
import sys
import tempfile
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTCollection, TTFont
from fontTools.ttLib.sfnt import SFNTWriter
from fontTools.ttLib.tables.DefaultTable import DefaultTable

from app import create_app


def make_font(path, version="1.000", name="Test Font", chars=None, blank=(), widths=None, shapes=None):
    chars = chars if chars is not None else [chr(c) for c in (*range(65, 91), *range(97, 123))]
    order = [".notdef", *(f"g{ord(c):X}" for c in chars)]
    pen = TTGlyphPen(None)
    for i, pt in enumerate([(0, 0), (0, 500), (400, 500)]):
        (pen.lineTo if i else pen.moveTo)(pt)
    pen.closePath()
    shape, empty = pen.glyph(), TTGlyphPen(None).glyph()
    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder(order)
    fb.setupCharacterMap({ord(c): f"g{ord(c):X}" for c in chars})
    fb.setupGlyf({g: empty if g in {f"g{ord(c):X}" for c in blank} else shape for g in order})
    for c, contours in (shapes or {}).items():
        pen = TTGlyphPen(None)
        for contour in contours:
            for i, pt in enumerate(contour):
                (pen.lineTo if i else pen.moveTo)(pt)
            pen.closePath()
        fb.font["glyf"][f"g{ord(c):X}"] = pen.glyph()
    wide = {f"g{ord(c):X}": w for c, w in (widths or {}).items()}
    fb.setupHorizontalMetrics({g: (wide.get(g, 500), 0) for g in order})
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    ps = name.replace(" ", "") + "-Regular"
    fb.setupNameTable({"familyName": name, "styleName": "Regular", "fullName": name, "psName": ps,
                       "version": f"Version {version}"})
    fb.setupOS2()
    fb.setupPost()
    path.parent.mkdir(parents=True, exist_ok=True)
    fb.save(path)


class AppTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.fonts = self.tmp / "fonts"
        self.start()

    def start(self):
        self.client = create_app(self.fonts, self.tmp / "data").test_client()

    def listing(self):
        return self.client.get("/api/fonts").get_json()

    def only(self):
        fonts = self.listing()["fonts"]
        self.assertEqual(len(fonts), 1)
        return self.client.get("/api/fonts/" + fonts[0]["id"]).get_json()

    def comment(self, font, text):
        r = self.client.put(f"/api/fonts/{font['id']}/comment", json={"comment": text})
        self.assertEqual(r.status_code, 200)

    def test_sample_until_font_added(self):
        data = self.listing()
        self.assertTrue(data["sample"])
        self.assertEqual(data["fonts"][0]["familyEn"], "Noto Sans JP")
        self.assertEqual(data["fonts"][0]["kind"], "japanese")
        make_font(self.fonts / "a.ttf")
        self.assertFalse(self.listing()["sample"])
        self.assertEqual(self.only()["family"], "Test Font")

    def test_comment_survives_overwrite_and_restart(self):
        make_font(self.fonts / "a.ttf", "1.000")
        before = self.only()
        self.comment(before, "見出し向き\n2行目")
        make_font(self.fonts / "a.ttf", "2.000")
        after = self.only()
        self.assertEqual(after["version"], "Version 2.000")
        self.assertEqual(after["comment"], "見出し向き\n2行目")
        self.assertEqual(after["commentVersion"], "Version 1.000")
        self.assertNotEqual(before["token"], after["token"])
        self.start()
        self.assertEqual(self.only()["comment"], "見出し向き\n2行目")

    def test_comment_survives_broken_or_missing_moment(self):
        make_font(self.fonts / "a.ttf")
        self.comment(self.only(), "メモ")
        (self.fonts / "a.ttf").write_bytes(b"\0\1\0\0broken")
        data = self.listing()
        self.assertEqual((len(data["errors"]), data["orphans"]), (1, []))
        (self.fonts / "a.ttf").unlink()
        self.assertEqual(self.listing()["orphans"][0]["comment"], "メモ")
        make_font(self.fonts / "a.ttf", "3.000")
        self.assertEqual(self.only()["comment"], "メモ")

    def test_comment_follows_renamed_file(self):
        make_font(self.fonts / "Test-1.0.ttf", "1.000")
        self.comment(self.only(), "メモ")
        (self.fonts / "Test-1.0.ttf").unlink()
        make_font(self.fonts / "sub/Test-2.0.ttf", "2.000")
        self.assertEqual(self.only()["comment"], "メモ")
        self.assertEqual(self.listing()["orphans"], [])

    def test_comment_not_moved_to_known_copy(self):
        make_font(self.fonts / "a.ttf")
        self.comment(self.only(), "メモ")
        make_font(self.fonts / "b.ttf")
        self.listing()
        (self.fonts / "a.ttf").unlink()
        self.assertEqual(self.only()["comment"], "")
        make_font(self.fonts / "a.ttf")
        self.assertEqual({f["file"]: f["hasComment"] for f in self.listing()["fonts"]}, {"a.ttf": True, "b.ttf": False})

    def test_kinds(self):
        letters = [chr(c) for c in (*range(65, 91), *range(97, 123))]
        icons = [chr(c) for c in range(0xE000, 0xE040)]
        kana = [chr(c) for c in range(0x3041, 0x3097)]
        make_font(self.fonts / "latin.ttf", name="L")
        make_font(self.fonts / "nerd.ttf", name="N", chars=letters + icons * 1)
        make_font(self.fonts / "icon.ttf", name="I", chars=letters + icons, blank=letters)
        make_font(self.fonts / "kana.ttf", name="K", chars=kana)
        make_font(self.fonts / "arabic.ttf", name="A", chars=letters + [chr(c) for c in range(0x620, 0x660)])
        self.assertEqual({f["family"]: f["kind"] for f in self.listing()["fonts"]},
                         {"L": "latin", "N": "latin", "I": "symbol", "K": "japanese", "A": "other"})

    def test_widths_and_code_shapes(self):
        ascii_ = [chr(c) for c in range(0x20, 0x7F)]
        box = lambda x, y, w, h: [(x, y), (x, y + h), (x + w, y + h), (x + w, y)]
        back = [[(0, 700), (80, 700), (400, 0), (320, 0)]]
        yen = [[(0, 700), (80, 700), (200, 400), (320, 700), (400, 700), (240, 350), (240, 0), (160, 0), (160, 350)]]
        ring = [box(0, 0, 400, 700), box(80, 80, 240, 540)[::-1]]
        make_font(self.fonts / "m.ttf", name="M", chars=ascii_ + ["あ"], widths={"あ": 1000},
                  shapes={"\\": back, "O": ring, "0": ring + [box(160, 300, 80, 80)]})
        make_font(self.fonts / "a.ttf", name="A", chars=ascii_, widths={"|": 300}, shapes={"\\": yen, "0": ring, "O": ring})
        make_font(self.fonts / "p.ttf", name="P", chars=ascii_ + ["¥"], widths={"i": 200}, shapes={"\\": yen, "¥": yen,
                  "O": ring, "0": [box(0, 0, 80, 700), box(320, 0, 80, 700), box(100, 0, 200, 60)]})  # ステンシル体
        make_font(self.fonts / "few.ttf", name="F", chars=["A", "あ"])
        info = {f["family"]: self.client.get("/api/fonts/" + f["id"]).get_json() for f in self.listing()["fonts"]}
        self.assertEqual({k: (v["widths"] or {}).get("kind") for k, v in info.items()},
                         {"M": "mono", "A": "alnum", "P": "proportional", "F": None})
        self.assertEqual(info["M"]["widths"]["ratio"], 2)
        self.assertEqual({k: v["code"]["backslash"] for k, v in info.items()},
                         {"M": "backslash", "A": "other", "P": "yen", "F": None})
        self.assertEqual((info["M"]["code"]["zeroMarked"], info["A"]["code"]["zeroMarked"],
                          info["P"]["code"]["zeroMarked"]), (True, False, False))
        self.assertIn("0O", info["A"]["code"]["same"])

    def test_formats_and_collection(self):
        make_font(self.tmp / "x.ttf", name="First")
        make_font(self.tmp / "y.ttf", name="Second")
        self.fonts.mkdir(exist_ok=True)
        for flavor in ("woff", "woff2"):
            font = TTFont(self.tmp / "x.ttf")
            font.flavor = flavor
            font.save(self.fonts / f"x.{flavor}")
        collection = TTCollection()
        collection.fonts = [TTFont(self.tmp / "x.ttf"), TTFont(self.tmp / "y.ttf")]
        collection.save(self.fonts / "z.ttc")
        fonts = self.listing()["fonts"]
        self.assertEqual(sorted(f["family"] for f in fonts), ["First", "First", "First", "Second"])
        second = next(f for f in fonts if f["family"] == "Second")
        r = self.client.get(f"/font/{second['id']}?v={second['token']}")
        self.assertEqual((r.status_code, r.mimetype), (200, "font/ttf"))
        self.assertIn("max-age=31536000", r.headers["Cache-Control"])
        (self.tmp / "out.ttf").write_bytes(r.data)
        self.assertEqual(TTFont(self.tmp / "out.ttf")["name"].getDebugName(1), "Second")

    def test_repair_broken_cmap(self):
        path = self.fonts / "a.ttf"
        make_font(path, chars=list("ABCDEF"))
        # A-C:正常 / D:存在しない字形999 / E-F:Fだけ宣言した長さの外を参照 / 終端
        ends, starts = [0x43, 0x44, 0x46, 0xFFFF], [0x41, 0x44, 0x45, 0xFFFF]
        deltas, offsets = [(1 - 0x41) & 0xFFFF, 999 - 0x44, 0, 1], [0, 0, 4, 0]
        words = [*ends, 0, *starts, *deltas, *offsets, 5, 6]
        length = 14 + 2 * len(words) - 2
        raw = struct.pack(">HHHHL", 0, 1, 3, 1, 12) + struct.pack(">7H", 4, length, 0, 8, 8, 2, 0)
        raw += struct.pack(f">{len(words)}H", *words)
        font = TTFont(path)
        font["cmap"] = table = DefaultTable("cmap")
        table.data = raw
        font.save(path)
        original = path.read_bytes()
        info = self.only()
        self.assertEqual(info["ranges"], [0x41, 0x43, 0x45, 0x46])
        self.assertEqual(len(info["damage"]), 2)
        self.assertIn("U+0044", info["damage"][1])
        url = f"/font/{info['id']}?v={info['token']}"
        self.assertEqual(self.client.get(url).data, original)
        (self.tmp / "fixed.ttf").write_bytes(self.client.get(url + "&repair=1").data)
        fixed = TTFont(self.tmp / "fixed.ttf")
        self.assertEqual(sorted(map(chr, fixed.getBestCmap())), list("ABCEF"))
        self.assertEqual(fixed["glyf"]["g41"], TTFont(path)["glyf"]["g41"])
        self.assertEqual(path.read_bytes(), original)

    def test_repair_short_loca(self):
        path = self.fonts / "a.ttf"
        make_font(path)
        font = TTFont(path)
        tables = {t: font.reader[t] for t in font.reader.keys()}
        size = 2 if font["head"].indexToLocFormat == 0 else 4
        full, tables["loca"] = tables["loca"], tables["loca"][:-size]
        with path.open("wb") as f:
            writer = SFNTWriter(f, len(tables))
            for tag, data in tables.items():
                writer[tag] = data
            writer.close()
        info = self.only()
        self.assertEqual(len(info["damage"]), 1)
        (self.tmp / "fixed.ttf").write_bytes(self.client.get(f"/font/{info['id']}?v={info['token']}&repair=1").data)
        self.assertEqual(TTFont(self.tmp / "fixed.ttf").reader["loca"], full)

    def test_bad_requests(self):
        make_font(self.fonts / "a.ttf")
        url = f"/api/fonts/{self.only()['id']}/comment"
        for body in ({}, {"comment": 1}, [], {"comment": "あ" * 20001}):
            self.assertEqual(self.client.put(url, json=body).status_code, 400)
        self.assertEqual(self.client.put("/api/fonts/none/comment", json={"comment": "x"}).status_code, 404)
        self.assertEqual(self.client.get("/font/none").status_code, 404)
        self.assertEqual(self.client.get("/font/..%2f..%2fapp.py").status_code, 404)

    def test_bad_filename(self):
        make_font(self.fonts / "a.ttf")
        shutil.copy(self.fonts / "a.ttf", os.fsencode(self.fonts) + b"/\x83t.ttf")
        data = self.listing()
        self.assertEqual((len(data["fonts"]), len(data["errors"])), (1, 1))


if __name__ == "__main__":
    unittest.main()
