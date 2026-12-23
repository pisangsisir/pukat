import unittest

from pukat import basis, loket


class UjiNormalisasi(unittest.TestCase):
    def test_sepadan(self):
        for t in ("http://Situs.COM/", "https://www.situs.com", "https://situs.com/?ref=1",
                  "https://situs.com/#x"):
            self.assertEqual(loket.normalisasi(t), "situs.com", t)

    def test_jalur_peka_huruf(self):
        hasil = {loket.normalisasi(f"https://situs.com/{j}") for j in ("a", "A", "b")}
        self.assertEqual(hasil, {"situs.com/a", "situs.com/A", "situs.com/b"})


class UjiKelayakan(unittest.TestCase):
    def test_layak(self):
        for t in ("https://situs.com", "http://sub.situs.co.id/a/b?x=1", "https://desa.go.id/slot88/"):
            self.assertIsNone(loket.periksa(t), t)

    def test_ditolak(self):
        kasus = {
            "ftp://situs.com": "skema",
            "situs.com": "skema",
            "https://situs.com:8443/": "porta",
            "https://situs.com:/": "porta",
            "https://user:pw@situs.com": "pengguna",
            "https://1.2.3.4/": "IP",
            "https://[::1]/": "IP",
            "http://2130706433/": "IP",
            "http://0x7f.1/": "IP",
            "http://localhost/": "localhost",
            "http://api.localhost/": "localhost",
            "https://situs.com/" + "a" * 300: "300",
            "https:///jalur": "kosong",
        }
        for t, kata in kasus.items():
            alasan = loket.periksa(t)
            self.assertIsNotNone(alasan, t)
            self.assertIn(kata, alasan, t)


class UjiBukuBesar(unittest.TestCase):
    def setUp(self):
        self.kon = basis.buka(":memory:")
        self.addCleanup(self.kon.close)

    def test_kanonik_unik(self):
        a, baru_a = loket.simpan_kandidat(self.kon, "https://www.Situs.com/", 1, skor=0.9, kategori="judol")
        b, baru_b = loket.simpan_kandidat(self.kon, "http://situs.com?ref=2", 2)
        self.assertEqual((a, baru_a, baru_b), (b, True, False))

    def test_tolak_tidak_layak(self):
        with self.assertRaises(ValueError):
            loket.simpan_kandidat(self.kon, "https://1.2.3.4/", 1)

    def test_antrean_dan_kirim(self):
        ok = {"alasan_singkat": "Judol: judul/meta: slot gacor."}
        tinggi, _ = loket.simpan_kandidat(self.kon, "https://a.com", 1, skor=0.95, kategori="judol", bukti=ok)
        loket.simpan_kandidat(self.kon, "https://b.com", 1, skor=0.85, kategori="judol", bukti=ok)
        loket.simpan_kandidat(self.kon, "https://c.com", 1, skor=0.6, kategori="judol", bukti=ok)
        loket.simpan_kandidat(self.kon, "https://d.com", 1, skor=0.99, kategori="bukan", bukti=ok)
        # Lampiran A: Tak terbaca dan alasan kosong tidak masuk antrean kirim
        loket.simpan_kandidat(self.kon, "https://mati.com", 1, skor=0.97, kategori="judol",
                              bukti={**ok, "tak_terbaca": {"sebab": "HTTP 404", "pada": "2026-11-28T09:00:00+07:00"}})
        loket.simpan_kandidat(self.kon, "https://tanpa-alasan.com", 1, skor=0.96, kategori="judol", bukti={})
        self.assertEqual([r["kanonik"] for r in loket.antrean_kirim(self.kon)], ["a.com", "b.com"])
        self.assertEqual([r["kanonik"] for r in loket.antrean_tinjau(self.kon)], ["c.com"])

        e = loket.catat_kirim(self.kon, tinggi, "isa")
        self.assertEqual([r["kanonik"] for r in loket.antrean_kirim(self.kon)], ["b.com"])
        with self.assertRaises(ValueError):
            loket.catat_kirim(self.kon, tinggi, "isa")
        # HTTPS tak sah diurutkan terakhir dan diberi peringatan; HTTPS sah dikirim dalam bentuk https://
        loket.simpan_kandidat(self.kon, "http://http-saja.com", 1, skor=0.99, kategori="judol", bukti={**ok, "https": "tak_valid"})
        loket.simpan_kandidat(self.kon, "http://bisa-https.com", 1, skor=0.80, kategori="judol", bukti={**ok, "https": "valid"})
        urut = loket.antrean_kirim(self.kon)
        self.assertEqual([r["kanonik"] for r in urut], ["b.com", "bisa-https.com", "http-saja.com"])
        self.assertTrue(loket.teks_salin(urut[1]).startswith("https://bisa-https.com"))
        self.assertIn("PERINGATAN: HTTPS tidak sah", loket.teks_salin(urut[2]))
        salin = loket.teks_salin(loket.antrean_kirim(self.kon)[0])
        self.assertIn("https://b.com", salin)
        self.assertIn("Kategori: judol | Alasan: Judol: judul/meta: slot gacor.", salin)
        loket.perbarui_status(self.kon, e, "ditolak", "bukan judol")
        with self.assertRaises(ValueError):
            loket.perbarui_status(self.kon, e, "menang")


if __name__ == "__main__":
    unittest.main()
