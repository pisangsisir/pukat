"""Uji Lajur 1. Sertifikat dan log CT di sini SINTETIS (DER dirakit tangan)."""
import base64
import types
import json
import os
import tempfile
import unittest

from pukat import basis
from pukat.lajur import arus


def _der(tag: int, isi: bytes) -> bytes:
    n = len(isi)
    panjang = bytes([n]) if n < 0x80 else bytes([0x80 | ((n.bit_length() + 7) // 8)]) + n.to_bytes((n.bit_length() + 7) // 8, "big")
    return bytes([tag]) + panjang + isi


def _tbs(nama: list[str]) -> bytes:
    san = _der(0x30, b"".join(_der(0x82, n.encode()) for n in nama))
    ekst = _der(0x30, arus.OID_SAN + _der(0x04, san))
    return _der(0x30, b"".join([
        _der(0xA0, _der(0x02, b"\x02")), _der(0x02, b"\x01"), _der(0x30, b""), _der(0x30, b""),
        _der(0x30, b""), _der(0x30, b""), _der(0x30, b""), _der(0xA3, _der(0x30, ekst))]))


def leaf_precert(nama):
    tbs = _tbs(nama)
    return base64.b64encode(b"\x00\x00" + b"\x00" * 8 + b"\x00\x01" + b"\x11" * 32
                            + len(tbs).to_bytes(3, "big") + tbs + b"\x00\x00").decode()


def leaf_x509(nama):
    sert = _der(0x30, _tbs(nama) + _der(0x30, b"") + _der(0x03, b"\x00"))
    return base64.b64encode(b"\x00\x00" + b"\x00" * 8 + b"\x00\x00"
                            + len(sert).to_bytes(3, "big") + sert + b"\x00\x00").decode()


class _J:
    def __init__(self, data):
        self.status, self.teks = 200, json.dumps(data)


class LogPalsu:
    """Log CT tiruan; mencatat permintaan agar laju dan rentang bisa diperiksa."""
    def __init__(self, entri):
        self.entri, self.minta = entri, []

    def ambil(self, tautan, **kw):
        self.minta.append((tautan, kw))
        if tautan.endswith("get-sth"):
            return _J({"tree_size": len(self.entri)})
        q = dict(p.split("=") for p in tautan.split("?")[1].split("&"))
        return _J({"entries": [{"leaf_input": e} for e in self.entri[int(q["start"]):int(q["end"]) + 1]]})


class UjiArus(unittest.TestCase):
    def test_urai_san(self):
        self.assertEqual(arus.nama_dari_entri(leaf_precert(["slot88gacor.xyz", "www.a.com"])),
                         ["slot88gacor.xyz", "www.a.com"])
        self.assertEqual(arus.nama_dari_entri(leaf_x509(["Raja99.VIP"])), ["raja99.vip"])
        self.assertEqual(arus.nama_dari_entri(base64.b64encode(b"\x00" * 20).decode()), [])

    def test_skor_nama(self):
        self.assertGreaterEqual(arus.skor_nama("slot88gacor.xyz")[0], 0.5)
        self.assertGreaterEqual(arus.skor_nama("*.toto-macau.top")[0], 0.5)
        for biasa in ("parkingslot.com", "judicial.gov", "fototoko.id", "contoh.com"):
            self.assertLess(arus.skor_nama(biasa)[0], 0.5, biasa)

    def test_sadap_lanjut_dari_kursor(self):
        entri = [leaf_precert([f"biasa{i}.com"]) for i in range(10)]
        entri[3] = leaf_precert(["gacor777.site", "*.gacor777.site"])
        entri[8] = leaf_x509(["slot88resmi.vip"])
        log = LogPalsu(entri)
        with tempfile.TemporaryDirectory() as d:
            db = os.path.join(d, "uji.db")
            kon = basis.buka(db)
            arus.MAKS_TERTINGGAL, lama = 10**9, arus.MAKS_TERTINGGAL
            try:
                # kali pertama mulai dari ekor; paksa mulai 0 lewat kursor agar semua terbaca
                arus.tulis_kursor(kon, "ct:https://log.test/", 0)
                r1 = arus.sadap_log(kon, log, "https://log.test", ukuran=5)
                kon.close()                                   # "proses dihentikan"
                kon = basis.buka(db)                          # "proses dilanjutkan"
                r2 = arus.sadap_log(kon, log, "https://log.test", ukuran=5)
                r3 = arus.sadap_log(kon, log, "https://log.test", ukuran=5)
                kanonik = [r[0] for r in kon.execute("SELECT kanonik FROM kandidat ORDER BY id")]
                lajur = {r[0] for r in kon.execute("SELECT lajur FROM kandidat")}
            finally:
                arus.MAKS_TERTINGGAL = lama
                kon.close()
        self.assertEqual((r1["mulai"], r2["mulai"], r3["entri"]), (0, 5, 0))   # tak ada yang terbaca dua kali
        self.assertEqual(kanonik, ["gacor777.site", "slot88resmi.vip"])
        self.assertEqual(lajur, {1})
        self.assertTrue(all(kw.get("cache") is False for _, kw in log.minta))

    def test_tertinggal_lompat_ke_ekor(self):
        log = LogPalsu([leaf_precert(["a.com"])] * 100)
        kon = basis.buka(":memory:")
        self.addCleanup(kon.close)
        arus.tulis_kursor(kon, "ct:https://log.test/", 0)
        arus.MAKS_TERTINGGAL, lama = 50, arus.MAKS_TERTINGGAL
        try:
            r = arus.sadap_log(kon, log, "https://log.test", ukuran=10)
        finally:
            arus.MAKS_TERTINGGAL = lama
        self.assertEqual((r["mulai"], r["dilompati"]), (90, 90))


class LogTiledPalsu:
    """Log static-ct tiruan (SINTETIS): checkpoint + names tiles."""
    def __init__(self, ukuran, nama_per_tile):
        self.ukuran, self.nama, self.minta = ukuran, nama_per_tile, []

    def ambil(self, tautan, **kw):
        self.minta.append((tautan, kw))
        if tautan.endswith("/checkpoint"):
            return types.SimpleNamespace(status=200, teks=f"log.test/2026h2\n{self.ukuran}\nAAAA\n")
        n = int(tautan.split("/tile/names/")[1].replace("x", "").replace("/", ""))
        baris = [json.dumps({"Timestamp": 1, "DNS": self.nama.get(n, ["biasa.com"])})] + \
                [json.dumps({"Timestamp": 1, "IP": ["192.0.2.1"]})] * 255
        return types.SimpleNamespace(status=200, teks="\n".join(baris))


class UjiArusTiled(unittest.TestCase):
    def setUp(self):
        self.kon = basis.buka(":memory:")
        self.addCleanup(self.kon.close)

    def test_jalur_tile(self):
        self.assertEqual(arus.jalur_tile(1234067), "x001/x234/067")
        self.assertEqual(arus.jalur_tile(67), "067")

    def test_baca_lanjut_dan_berhenti_di_tile_parsial(self):
        log = LogTiledPalsu(ukuran=256 * 3 + 100, nama_per_tile={1: ["slot88gacor.xyz", "*.slot88gacor.xyz"], 2: ["raja99-login.vip"]})
        arus.tulis_kursor(self.kon, "ct-tiled:https://log.test/", 1)
        r1 = arus.sadap_tiled(self.kon, log, "https://log.test")
        r2 = arus.sadap_tiled(self.kon, log, "https://log.test")
        r3 = arus.sadap_tiled(self.kon, log, "https://log.test")      # tile 3 masih parsial -> tidak dibaca
        self.assertEqual((r1["tile"], r1["entri"], r2["tile"], r3["entri"]), (1, 256, 2, 0))
        self.assertEqual(sorted(x[0] for x in self.kon.execute("SELECT kanonik FROM kandidat")),
                         ["raja99-login.vip", "slot88gacor.xyz"])
        b = json.loads(self.kon.execute("SELECT bukti_json FROM kandidat WHERE kanonik='slot88gacor.xyz'").fetchone()[0])
        self.assertEqual((b["sumber"], b["indeks"]), ("ct", 256))
        self.assertTrue(all(kw.get("cache") is False for _, kw in log.minta))
        self.assertFalse(any(".p/" in t for t, _ in log.minta))           # tile parsial tidak pernah diminta

    def test_mulai_dari_ekor_dan_lompat_bila_tertinggal(self):
        log = LogTiledPalsu(ukuran=256 * 1000, nama_per_tile={})
        self.assertEqual(arus.sadap_tiled(self.kon, log, "https://log.test")["tile"], 999)
        arus.tulis_kursor(self.kon, "ct-tiled:https://log.test/", 10)
        r = arus.sadap_tiled(self.kon, log, "https://log.test")
        self.assertEqual((r["tile"], r["dilompati"]), (999, (999 - 10) * 256))


if __name__ == "__main__":
    unittest.main()
