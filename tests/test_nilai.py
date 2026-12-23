"""Uji Juru Nilai tingkat aturan. Semua halaman di sini SINTETIS, ditulis tangan untuk uji."""
import json
import unittest

from pukat import nilai as jn

JUDOL = """<html><head><title>SLOT88 Situs Slot Gacor Maxwin Hari Ini</title>
<meta name="description" content="Link alternatif slot online terpercaya, bonus new member 100">
<script>var slot = 'abaikan';</script></head><body>
<a href="/daftar">DAFTAR</a> <button>LOGIN</button>
<h2>RTP Live Slot Gacor</h2><p>Pragmatic Play, PG Soft, Mahjong Ways, Gates of Olympus, scatter hitam, jackpot x500</p>
<p>Deposit via BCA, DANA, OVO. Minimal depo 10rb, withdraw cepat. Rek 1234567890123</p>
<a href="https://wa.me/6281234567890">Hubungi CS</a></body></html>"""

PARASIT = """<html><head><title>Slot Gacor Gampang Menang Maxwin - Desa Sukamaju</title></head><body>
<p>Situs slot online gacor, pola gacor hari ini, RTP slot tertinggi, scatter, jackpot, bonus new member.</p>
<a href="https://amp.contoh.test/">Daftar sekarang</a></body></html>"""

BERITA = """<html><head><title>Polisi Tangkap Bandar Judi Online Slot Gacor</title></head><body>
<p>Redaksi: Polda menetapkan tersangka bandar judi online. Kominfo telah melakukan pemblokiran
ribuan situs slot. Satgas pemberantasan judi online mengingatkan bahaya judi dan kecanduan.</p>
</body></html>"""

TOKO = """<html><head><title>Toko Sepatu Murah</title></head><body>
<a href="/masuk">Masuk</a><p>Bayar lewat BCA atau OVO. Deposit saldo dompet. Diskon akhir tahun.</p>
<a href="https://wa.me/628111">CS</a></body></html>"""

PINJOL = """<html><head><title>Pinjaman Online Cepat Cair</title></head><body>
<p>Dana cepat cair, cukup KTP saja, tanpa BI checking, bunga rendah, limit pinjaman 10 juta.</p>
</body></html>"""


class UjiNilai(unittest.TestCase):
    def test_judol_lolos_ambang_kirim(self):
        p = jn.nilai("https://slot88gacor.test/", JUDOL)
        self.assertGreaterEqual(p["skor"], 0.80, p["alasan"])
        self.assertEqual(p["kategori"], "judol")
        for kata in ("judul/meta", "RTP", "deposit", "WhatsApp", "tombol", "nama domain"):
            self.assertIn(kata, p["alasan"])

    def test_parasit_pemerintah(self):
        p = jn.nilai("https://sukamaju.desa.id/wp-content/slot/", PARASIT)
        self.assertGreaterEqual(p["skor"], 0.80, p["alasan"])

    def test_berita_tidak_dikirim(self):
        p = jn.nilai("https://berita.test/judol", BERITA)
        self.assertLess(p["skor"], 0.45, p["alasan"])
        self.assertEqual(p["kategori"], "bukan")

    def test_toko_bukan(self):
        p = jn.nilai("https://sepatu.test/", TOKO)
        self.assertLess(p["skor"], 0.45, p["alasan"])

    def test_pinjol(self):
        p = jn.nilai("https://pinjam.test/", PINJOL)
        self.assertEqual(p["kategori"], "pinjol", p["alasan"])
        self.assertGreaterEqual(p["skor"], 0.45)
        self.assertLess(p["skor"], 0.80)   # pinjol masuk tinjau manusia, belum langsung kirim

    def test_tanpa_istilah_judol_dibatasi(self):
        html = TOKO + '<p>RTP mesin 90%</p><a href="https://t.me/x">tg</a>'
        self.assertLess(jn.nilai("https://sepatu.test/", html)["skor"], 0.45)

    def test_huruf_hias_dan_mirip(self):
        # 𝐒𝐋𝐎𝐓 (huruf matematis), "gасоr" dengan а/с/о Kiril, maxwin disisipi zero-width
        self.assertEqual(jn.rapikan_unicode("𝐒𝐋𝐎𝐓 gасоr max​win"), "slot gacor maxwin")
        html = "<title>𝐒𝐋𝐎𝐓 𝐆𝐀𝐂𝐎𝐑 max​win</title>"
        self.assertIn("judul/meta", jn.nilai("https://a.test/", html)["alasan"])

    def test_merek_angka(self):
        p = jn.nilai("https://desa.go.id/", "<title>SAKTI77 : Link Situs Slot Gacor</title>")
        self.assertIn("sakti77", p["alasan"])
        # merek+angka tanpa istilah judol tidak dihitung
        self.assertNotIn("merek", jn.nilai("https://a.test/", "<title>Promo Toko77 Akhir Tahun</title>")["alasan"])

    def test_isi_tersembunyi(self):
        html = ("<title>Dinas Pendidikan Kabupaten</title><p>Pengumuman PPDB</p>"
                '<div style="position:absolute;left:-9999px"><a href="https://x.test">slot gacor</a> maxwin</div>'
                '<p>Kontak dinas</p><iframe src="https://slot88.test/" width="0" height="0"></iframe>')
        p = jn.nilai("https://disdik.contoh.go.id/", html, lajur=4)
        self.assertRegex(p["alasan"], r"blok tersembunyi CSS: .*maxwin")
        self.assertEqual(p["lajur"], 4)
        bersih = jn.nilai("https://disdik.contoh.go.id/", '<div style="display:none">menu</div><p>slot waktu</p>')
        self.assertNotIn("tersembunyi", bersih["alasan"])

    def test_cloaking_skrip(self):
        # pola nyata (diringkas) dari halaman jurnal yang disusupi, 27 Nov 2026
        html = ('<title>Jurnal Kampus</title><p>vol. 26</p><script>if(/Googlebot/i.test(navigator.userAgent))'
                'document.write(decodeURIComponent("<iframe src=https://jurnal-x.pages.dev/slot88.txt '
                'style=position:fixed></iframe>"));</script>')
        p = jn.nilai("https://jurnal.contoh.ac.id/", html)
        self.assertEqual(p["bukti"]["muatan_cloaking"], ["https://jurnal-x.pages.dev/slot88.txt"])
        self.assertEqual((p["skor"], p["kategori"]), (0.5, "judol"))
        self.assertIn("cloaking", p["alasan"])
        # skrip biasa yang membaca userAgent tanpa menyuntik konten tidak dihitung
        biasa = '<script>var m=/Mobile/.test(navigator.userAgent); var slot=1;</script>'
        self.assertEqual(jn.nilai("https://a.test/", biasa)["bukti"]["muatan_cloaking"], [])

    def test_judol_asing_ditahan_di_tinjau(self):
        asing = ("<title>Royal Slots - Live Casino &amp; Free Spin Jackpot</title><a href='/r'>Register</a>"
                 "<p>slot online live casino jackpot free spin sportsbook poker scatter. RTP 97%. "
                 "Deposit via Visa, withdraw fast.</p>")
        p = jn.nilai("https://royalslots.test/", asing)
        self.assertEqual(p["skor"], 0.79, p["alasan"])
        self.assertIn("sasaran Indonesia lemah", p["alasan"])
        self.assertGreaterEqual(jn.nilai("https://slot88gacor.test/", JUDOL)["bukti"]["penanda_id"], 5)

    def test_tepi_ambang_pembulatan(self):
        # 0,20 + 0,25 + 0,15 + 0,10 + 0,10 = 0,7999... dalam float; dulu lolos ke antrean (galat audit 27 Nov)
        html = ("<title>Royal casino</title><a href='/r'>Register</a>"
                "<p>slot online, live casino, jackpot, sportsbook, poker. RTP 97%.</p>")
        p = jn.nilai("https://royal-casino.test/", html)
        self.assertEqual(p["bukti"]["penanda_id"], 0)
        self.assertEqual(p["skor"], 0.79, p["alasan"])
        self.assertIn("sasaran Indonesia lemah", p["alasan"])

    def test_nilai_kandidat_pakai_waktu_ambil_asli(self):
        from pukat import basis, loket
        from pukat.ambil import Jawaban
        kon = basis.buka(":memory:")
        self.addCleanup(kon.close)
        kid, _ = loket.simpan_kandidat(kon, "https://slot88gacor.test/", 1, bukti={"sumber": "ct"})

        class Peng:
            def ambil(self, tautan, **kw):
                return Jawaban(tautan, 200, {"content-type": "text/html"}, JUDOL.encode(), dari_cache=True,
                               diambil=1795700000.0)      # waktu ambil lama dari cache
        r = jn.nilai_kandidat(kon, Peng(), kid)
        baris = kon.execute("SELECT skor, hidup_terakhir, bukti_json FROM kandidat WHERE id=?", (kid,)).fetchone()
        self.assertEqual(r["skor"], baris["skor"])
        self.assertGreaterEqual(baris["skor"], 0.80)
        harapan = Jawaban("x", 200, {}, b"", diambil=1795700000.0).diambil_pada
        self.assertEqual(baris["hidup_terakhir"], harapan)       # bukan waktu sekarang
        bukti = json.loads(baris["bukti_json"])
        self.assertEqual((bukti["sumber"], bukti["diambil_pada"]), ("ct", harapan))   # bukti lama tidak hilang

    def test_tak_terbaca_dan_paket_bukti(self):
        import hashlib
        from pukat import basis, loket
        from pukat.ambil import Jawaban
        kon = basis.buka(":memory:")
        self.addCleanup(kon.close)
        kid, _ = loket.simpan_kandidat(kon, "https://slot88gacor.test/", 1, bukti={"sumber": "ct"})

        class Peng:
            ua = "PUKAT/uji"
            hasil = None
            def ambil(self, tautan, **kw):
                if isinstance(self.hasil, Exception):
                    raise self.hasil
                return self.hasil
        peng = Peng()
        baca = lambda: json.loads(kon.execute("SELECT bukti_json FROM kandidat WHERE id=?", (kid,)).fetchone()[0])

        peng.hasil = Jawaban("https://slot88gacor.test/", 404, {}, b"", diambil=1795700000.0)
        self.assertEqual(jn.nilai_kandidat(kon, peng, kid)["status"], "tak terbaca")
        self.assertEqual(baca()["tak_terbaca"]["sebab"], "HTTP 404")
        self.assertEqual(baca()["sumber"], "ct")                                   # bukti lama utuh

        peng.hasil = TimeoutError("habis waktu")
        jn.nilai_kandidat(kon, peng, kid)
        self.assertEqual(baca()["tak_terbaca"]["sebab"], "galat jaringan: TimeoutError")

        peng.hasil = Jawaban("https://slot88gacor.test/", 200, {"content-type": "text/html"}, JUDOL.encode())
        r = jn.nilai_kandidat(kon, peng, kid)
        b = baca()
        self.assertNotIn("tak_terbaca", b)                                          # terbaca lagi
        self.assertEqual(b["hash_html"], hashlib.sha256(JUDOL.encode()).hexdigest())
        self.assertEqual(b["ua"], "PUKAT/uji")
        self.assertTrue(b["alasan_singkat"].startswith("Judol: judul/meta:"), b["alasan_singkat"])
        self.assertNotIn("(+", b["alasan_singkat"])                                # tanpa bobot internal
        self.assertGreaterEqual(r["skor"], 0.8)

    def test_cek_https(self):
        from pukat.ambil import Jawaban
        class Peng:
            def __init__(self, hasil): self.hasil, self.minta = hasil, []
            def ambil(self, t, **kw):
                self.minta.append(t)
                if isinstance(self.hasil, Exception): raise self.hasil
                return self.hasil
        ok = Peng(Jawaban("https://a.test/", 200, {}, b""))
        self.assertEqual(jn._cek_https(ok, "http://a.test/x"), "valid")
        self.assertEqual(ok.minta, ["https://a.test/x"])
        import ssl
        self.assertEqual(jn._cek_https(Peng(ssl.SSLCertVerificationError("cert")), "http://a.test/"), "tak_valid")
        self.assertEqual(jn._cek_https(Peng(Jawaban("https://a.test/", 404, {}, b"")), "http://a.test/"), "tak_valid")

    def test_alasan_singkat_kosong_untuk_bukan(self):
        self.assertEqual(jn.nilai("https://sepatu.test/", TOKO)["bukti"]["alasan_singkat"], "")

    def test_halaman_pintu_judul_kuat_isi_tipis(self):
        # pola nyata (diringkas): template toko, judul judol kuat, isi hanya keranjang belanja
        html = ("<title>DANA TOTO | Link Situs Toto Danatoto Resmi Slot Gacor Bandar Togel Online</title>"
                "<p>Skip to content Search Cart Item added to your cart View cart Check out Continue shopping Daftar</p>")
        p = jn.nilai("https://ftp.contoh.test/danatoto", html)
        self.assertIn("(+0.40)", p["alasan"])
        # berita dengan judul kaya istilah tetap tertahan oleh penalti berita
        self.assertLess(jn.nilai("https://berita.test/", BERITA)["skor"], 0.45)

    def test_skrip_diabaikan(self):
        self.assertNotIn("abaikan", jn.urai(JUDOL)["teks"])

    def test_html_rusak_dan_kosong(self):
        self.assertEqual(jn.nilai("https://a.test/", "")["kategori"], "bukan")
        jn.nilai("https://a.test/", "<html><title>slot<<<</ti")

    def test_samarkan(self):
        p = jn.nilai("https://slot88gacor.test/", JUDOL)
        self.assertNotIn("1234567890123", p["bukti"]["cuplikan"])
        self.assertIn("•••••••••0123", p["bukti"]["cuplikan"])
        self.assertEqual(jn.samarkan("hp 0812-3456-7890"), "hp ••••••••7890")

    def test_evaluasi(self):
        e = jn.evaluasi([("judol", {"skor": 0.9}), ("bukan", {"skor": 0.85}),
                         ("judol", {"skor": 0.3}), ("bukan", {"skor": 0.1})])
        self.assertEqual((e["tp"], e["fp"], e["fn"], e["tn"], e["presisi"]), (1, 1, 1, 1, 0.5))


if __name__ == "__main__":
    unittest.main()
