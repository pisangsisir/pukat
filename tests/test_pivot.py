"""Uji Lajur 2 Peta Bandar. Jaringan situs di sini SINTETIS."""
import unittest
from types import SimpleNamespace

from pukat import basis, loket
from pukat.lajur import pivot

MMH3_RUJUKAN = [(b"", 0, 0), (b"foo", 0, -156908512), (b"hello", 0, 613153351), (b"", 1, 1364076727),
                (b"The quick brown fox jumps over the lazy dog", 0, 0x2E4FF723),
                (b"aaaa", 0x9747B28C, 0x5A97808A), (b"Hello, world!", 0x9747B28C, 0x24884CBA)]

TEMPLAT = ("<html><head><title>{t}</title><link rel='shortcut icon' href='/ikon.png'>"
           "<script src='/js/app.js'></script><script src='https://code.jquery.com/jquery.js'></script>"
           "<script>gtag('config','G-ABC123XYZ9');</script></head><body>"
           + "<div><p>slot gacor</p></div>" * 12 + "</body></html>")


class JaringanPalsu:
    """Peladen tiruan: 6 cermin satu bandar + 1 situs lain yang hanya berbagi blok IP."""
    CERMIN = [f"https://cermin{i}.test/" for i in range(6)]

    def __init__(self):
        self.minta = []

    def ambil(self, tautan, **kw):
        self.minta.append((tautan, kw))
        inang = tautan.split("/")[2]
        lain = inang == "lain.test"
        if tautan.endswith("/ikon.png") or tautan.endswith("/favicon.ico"):
            badan = b"IKON-LAIN" if lain else b"\x89PNG-IKON-BANDAR"
        elif tautan.endswith("/js/app.js"):
            badan = b"var lain=1" if lain else b"var bandar=42;"
        else:
            badan = (b"<p>toko</p>" if lain else TEMPLAT.format(t=inang).encode())
        return SimpleNamespace(tautan=tautan, status=200, badan=badan, teks=badan.decode(errors="replace"))

    def sertifikat(self, inang):
        if inang == "cermin0.test":
            return {"subjectAltName": (("DNS", "cermin0.test"), ("DNS", "saudara-baru.test"), ("DNS", "*.cadangan.test"))}
        return {"subjectAltName": (("DNS", inang),)}

    def resolusi(self, inang):
        return ["203.0.113.7"]


class UjiPivot(unittest.TestCase):
    def setUp(self):
        self.kon = basis.buka(":memory:")
        self.addCleanup(self.kon.close)
        self.peng = JaringanPalsu()
        self.id = [loket.simpan_kandidat(self.kon, t, 1)[0] for t in JaringanPalsu.CERMIN + ["https://lain.test/"]]

    def test_mmh3(self):
        for data, seed, harapan in MMH3_RUJUKAN:
            self.assertEqual(pivot.mmh3_32(data, seed), harapan, data)

    def test_ekstrak_sidik(self):
        sidik, saudara = pivot.ekstrak_sidik(self.peng, "https://cermin0.test/")
        jenis = {j for j, _ in sidik}
        self.assertEqual(jenis, {"gtm", "dom", "favicon", "js", "san", "asn"})
        self.assertIn(("gtm", "G-ABC123XYZ9"), sidik)
        self.assertEqual(sorted(saudara), ["cadangan.test", "saudara-baru.test"])
        self.assertFalse(any("jquery" in t for t, _ in self.peng.minta))        # CDN umum tidak di-hash
        self.assertTrue(all(kw.get("verifikasi") for _, kw in self.peng.minta))

    def test_lima_cermin_dua_jenis_dan_bandar(self):
        hasil = [pivot.pivot(self.kon, self.peng, i) for i in self.id]
        self.assertEqual(hasil[0]["baru"], 2)                                     # saudara SAN masuk Loket
        baru = self.kon.execute("SELECT kanonik, lajur FROM kandidat WHERE lajur=2 ORDER BY kanonik").fetchall()
        self.assertEqual([tuple(b) for b in baru], [("cadangan.test", 2), ("saudara-baru.test", 2)])

        c = pivot.cermin(self.kon, self.id[0])
        self.assertEqual(len(c), 5)                                               # >= 5 cermin
        self.assertTrue(all(x["n"] >= 2 for x in c))                              # lewat >= 2 jenis sidik
        self.assertNotIn("lain.test", [x["kanonik"] for x in c])                  # blok IP saja tidak cukup

        self.assertEqual(pivot.kelompokkan(self.kon), 1)
        anggota = self.kon.execute("SELECT COUNT(DISTINCT kandidat_id) FROM sidik WHERE bandar_id IS NOT NULL").fetchone()[0]
        self.assertEqual(anggota, 6)
        self.assertEqual(pivot.kelompokkan(self.kon), 1)                          # bisa dibangun ulang


class UjiPlatform(unittest.TestCase):
    def test_platform_tanpa_pivot_san(self):
        class Peng(JaringanPalsu):
            def sertifikat(self, inang):
                raise AssertionError("SAN platform bersama tidak boleh dipivot")
        sidik, saudara = pivot.ekstrak_sidik(Peng(), "https://bandar.github.io/slot/")
        self.assertEqual(saudara, [])
        self.assertNotIn("san", {j for j, _ in sidik})



class UjiPerluasKorban(unittest.TestCase):
    def test_korban_dan_perluasan(self):
        kon = basis.buka(":memory:")
        self.addCleanup(kon.close)
        loket.simpan_kandidat(kon, "http://satebakar.korban.test/", 4, skor=0.9, kategori="judol",
                              bukti={"cname": "satebakar.korban.test"})
        loket.simpan_kandidat(kon, "https://bandar.github.io/x/", 4, skor=0.9, kategori="judol",
                              bukti={"cname": "slotresmi.test"})                 # domain judol sendiri, bukan korban
        loket.simpan_kandidat(kon, "http://x.lain.github.io/", 4, skor=0.9, kategori="judol",
                              bukti={"cname": "x.lain.github.io"})              # platform bersama
        self.assertEqual(pivot.korban_terbukti(kon), ["korban.test"])

        class Peng:
            def ambil(self, t, **kw):
                self.t = t
                return SimpleNamespace(status=200, teks="http://satebakar.korban.test/\nhttp://ikanbakar.korban.test/a\n"
                                                           "https://www.korban.test/\nhttp://korban.test/\nhttp://lain.test/")
        peng = Peng()
        r = pivot.perluas_korban(kon, peng, "korban.test")
        self.assertIn("url=*.korban.test", peng.t)
        self.assertEqual((r["subdomain"], r["baru"]), (2, 1))                   # satebakar sudah ada
        b = kon.execute("SELECT lajur, bukti_json FROM kandidat WHERE kanonik='ikanbakar.korban.test'").fetchone()
        self.assertEqual(b["lajur"], 2)


if __name__ == "__main__":
    unittest.main()
