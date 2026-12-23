"""Uji Papan Kita (data SINTETIS) dan uji penjaga: angka di dokumen = hasil pembangkitan dari data/hasil.json."""
import csv
import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pukat import basis, loket, papan

OK = {"alasan_singkat": "Judol: judul/meta: slot gacor."}


class UjiPapan(unittest.TestCase):
    def setUp(self):
        self.kon = basis.buka(":memory:")
        self.addCleanup(self.kon.close)
        s = lambda t, lajur, skor, bukti=OK, kat="judol": loket.simpan_kandidat(self.kon, t, lajur, skor=skor, kategori=kat, bukti=bukti)[0]
        self.a = s("https://a.test/", 1, 0.9)
        self.b = s("https://b.test/", 1, 0.85)
        s("https://c.test/", 1, 0.6)
        s("https://d.test/", 1, 0.2, kat="bukan")
        s("https://e.test/", 4, 0.95, {**OK, "sumber": "sitemap", "tak_terbaca": {"sebab": "HTTP 404", "pada": "x"}})
        loket.simpan_kandidat(self.kon, "https://f.test/", 4, bukti={"sumber": "sitemap"})

    def test_data_hidup_dan_peladen_lokal(self):
        import urllib.request
        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "uji papan.db"                      # spasi di jalur: uri baca-saja harus tetap jalan
            kon = basis.buka(db)
            loket.simpan_kandidat(kon, "https://a.test/", 1, skor=0.9, kategori="judol", bukti=OK)
            kon.commit()
            h = papan.data_hidup(kon)
            self.assertEqual([r["kanonik"] for r in h["antrean_teratas"]], ["a.test"])
            self.assertEqual(h["sebaran_skor"], [{"ember": 18, "lajur": 1, "n": 1}])
            kon.close()
            p = papan.peladen(db, porta=0)
            self.addCleanup(p.server_close)
            self.assertEqual(p.server_address[0], "127.0.0.1")
            import threading
            threading.Thread(target=p.handle_request).start()
            api = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{p.server_address[1]}/api").read())
            self.assertEqual(api["praloket_per_lajur"]["1"]["antrean_kirim"], 1)
            self.assertNotIn("http", api["antrean_teratas"][0].get("alasan") or "")

    def test_halaman_hidup_tanpa_aset_luar(self):
        isi = papan.HALAMAN_HIDUP.read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"""(?:src|href)=["']https?://""", isi))
        self.assertIn("esc(r.kanonik)", isi)                    # domain dari situs tak dipercaya selalu di-escape

    def test_praloket(self):
        h = papan.laporan(self.kon)
        l1, l4 = h["praloket_per_lajur"]["1"], h["praloket_per_lajur"]["4"]
        self.assertEqual((l1["total"], l1["antrean_kirim"], l1["tinjau"], l1["arsip"]), (4, 2, 1, 1))
        self.assertEqual((l4["total"], l4["antrean_kirim"], l4["tak_terbaca"], l4["belum_terambil"]), (2, 0, 1, 1))
        self.assertEqual(h["praloket_per_sumber"]["sitemap"]["total"], 2)

    def test_entri_presisi_dan_duplikat(self):
        e1 = loket.catat_kirim(self.kon, self.a, "isa")
        e2 = loket.catat_kirim(self.kon, self.b, "isa")
        loket.perbarui_status(self.kon, e1, "valid")
        loket.perbarui_status(self.kon, e2, "ditolak", "bukan judol")
        p = papan.laporan(self.kon)["entri"]["per_lajur"]["1"]
        self.assertEqual(p["presisi"], {"n": 1, "N": 2, "nilai": 0.5})
        self.assertEqual(p["rasio_duplikat"]["N"], 2)

    def test_sampel_draf_dan_manusia_terpisah(self):
        with tempfile.TemporaryDirectory() as d:
            berkas = Path(d) / "sampel.csv"
            with open(berkas, "w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, ["id", "lajur", "skor_saat_kunci", "draf_label", "label_manusia"])
                w.writeheader()
                w.writerow({"id": 1, "lajur": 1, "skor_saat_kunci": 0.9, "draf_label": "judol", "label_manusia": "bukan"})
                w.writerow({"id": 2, "lajur": 1, "skor_saat_kunci": 0.85, "draf_label": "judol", "label_manusia": ""})
                w.writerow({"id": 3, "lajur": 1, "skor_saat_kunci": 0.3, "draf_label": "bukan", "label_manusia": "bukan"})
            kunci = Path(d) / "kunci.json"
            kunci.write_text(json.dumps({"ids": [1, 2, 3], "sha256_ids": __import__("hashlib").sha256(b"1,2,3").hexdigest()}))
            with mock.patch.object(papan, "SAMPEL", berkas), mock.patch.object(papan, "KUNCI", kunci):
                s = papan.laporan(self.kon)["sampel_lapor"]
                self.assertTrue(s["kunci_utuh"])
                kunci.write_text(json.dumps({"ids": [1, 2, 4], "sha256_ids": "x"}))   # sampel diubah diam-diam
                self.assertFalse(papan.laporan(self.kon)["sampel_lapor"]["kunci_utuh"])
        self.assertEqual((s["baris"], s["antrean_dalam_sampel"], s["berlabel_manusia"]), (3, 2, 2))
        self.assertEqual(s["presisi_manusia_per_lajur"]["1"], {"n": 0, "N": 1, "nilai": 0.0})
        self.assertEqual(s["presisi_draf_claude_per_lajur"]["1"], {"n": 2, "N": 2, "nilai": 1.0})
        self.assertIn("draf Claude (belum sah)", papan.blok_angka({**papan.laporan(self.kon), "sampel_lapor": s}))

    def test_blok_selalu_n_dari_N(self):
        blok = papan.blok_angka(papan.laporan(self.kon))
        self.assertIn("2 dari 4", blok)
        self.assertNotRegex(blok, r"\d+(?:[.,]\d+)?\s*%")          # tanpa persentase telanjang


class UjiHtml(unittest.TestCase):
    def test_html_tanpa_tautan_judi_dan_berangka(self):
        kon = basis.buka(":memory:")
        self.addCleanup(kon.close)
        loket.simpan_kandidat(kon, "https://slot88gacor.test/", 1, skor=0.9, kategori="judol", bukti=OK)
        loket.simpan_kandidat(kon, "https://b.test/", 4, skor=0.2, kategori="bukan", bukti=OK)
        teks = papan.html(papan.laporan(kon))
        self.assertIn("1 dari 1", teks)
        self.assertNotIn("slot88gacor", teks)          # tidak ada nama/tautan kandidat di papan
        self.assertNotIn("<a ", teks)
        self.assertNotIn("http", teks.replace("http-equiv", ""))   # tanpa aset atau tautan luar


class UjiPenjaga(unittest.TestCase):
    """Gagal bila angka di dokumen tidak sama byte demi byte dengan pembangkitan dari data/hasil.json."""

    def test_dokumen_sesuai_hasil(self):
        if not papan.HASIL.exists():
            self.skipTest("data/hasil.json belum ada; jalankan python -m pukat.papan --laporan")
        h = json.loads(papan.HASIL.read_text(encoding="utf-8"))
        for d in papan.DOKUMEN:
            blok = re.search(re.escape(papan.MULAI) + r".*?" + re.escape(papan.AKHIR), d.read_text(encoding="utf-8"), re.S)
            self.assertIsNotNone(blok, d.name)
            self.assertEqual(blok.group(0), papan.blok_angka(h),
                             f"{d.name} basi: jalankan python -m pukat.papan --tulis-dokumen")


if __name__ == "__main__":
    unittest.main()
