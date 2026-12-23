"""Uji Peta Jaringan (data SINTETIS)."""
import re
import unittest

from pukat import basis, jaringan, loket, papan

OK = {"alasan_singkat": "Judol: slot gacor."}


class UjiJaringan(unittest.TestCase):
    def test_klaster_lipat_dan_relasi(self):
        kon = basis.buka(":memory:")
        self.addCleanup(kon.close)
        s = lambda t, lajur, skor=None, kat=None, **b: loket.simpan_kandidat(kon, t, lajur, skor=skor, kategori=kat, bukti=b)
        s("https://ladang.test/artikel/1", 4, 0.9, "judol", **OK)
        for i in range(3):                                     # 3 daun siap kirim + 4 daun mati -> 1 simpul "+4"
            s(f"https://uang{i}.test/", 3, 0.95, "judol", induk="ladang.test/artikel/1", sumber="cermin:tautan", **OK)
        for i in range(4):
            s(f"https://mati{i}.test/", 3, induk="ladang.test/artikel/1", sumber="cermin:tautan", tak_terbaca={"sebab": "x"})
        # rantai bandar: akun -> repo -> halaman ber-CNAME subdomain korban; korban -> subdomain Wayback
        s("https://sate.korban.test/", 4, 0.9, "judol", sumber="github-pages", repo="bandar/sate", cname="sate.korban.test", **OK)
        s("https://ikan.korban.test/", 2, 0.85, "judol", sumber="wayback", induk="korban.test", **OK)
        s("https://sendiri.test/", 1, 0.9, "judol", **OK)        # tanpa kerabat: bukan klaster

        g = jaringan.graf(kon)
        k = {x["hub"]: x for x in g["klaster"]}
        self.assertEqual(set(k), {"ladang.test/artikel/1", "korban.test"})
        self.assertEqual((k["ladang.test/artikel/1"]["ukuran"], k["ladang.test/artikel/1"]["kirim"]), (8, 4))
        ladang = g["graf"]["ladang.test/artikel/1"]
        ikat = [x for x in ladang["simpul"] if x["tipe"] == "ikat"]
        self.assertEqual([(x["n"], x["status"]) for x in ikat], [(4, "mati")])
        self.assertEqual(len(ladang["simpul"]), 5)                       # induk + 3 uang + 1 ikat
        bandar = {(t["a"], t["b"], t["jenis"]) for t in g["graf"]["korban.test"]["tepi"]}
        self.assertIn(("akun:bandar", "repo:bandar/sate", "repo"), bandar)
        self.assertIn(("korban.test", "sate.korban.test", "subdomain"), bandar)
        self.assertIn(("korban.test", "ikan.korban.test", "subdomain"), bandar)

    def test_halaman_jaringan_aman(self):
        isi = papan.HALAMAN_JARINGAN.read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"""(?:src|href)=["']https?://""", isi))   # tanpa aset/tautan luar
        self.assertNotIn("<a href=\"${", isi)                                  # domain tidak pernah jadi tautan
        self.assertIn("esc(nama(s.id))", isi)


if __name__ == "__main__":
    unittest.main()
