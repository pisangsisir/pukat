"""Uji Lajur 3 (halaman SINTETIS)."""
import json
import types
import unittest

from pukat import basis, loket
from pukat.lajur import cermin

PINTU = """<html><head><meta http-equiv="refresh" content="3;url=https://pintu-satu.test/?ref=pintu"></head><body>
<script>setTimeout(function(){window.location.href = "https://toto-dua.test/daftar?aff=99";}, 500)</script>
<a href="https://bet-tiga.test/?ref=freshslot">DAFTAR SEKARANG</a>
<a href="https://slot88gacor.test/">Klik</a>
<a href="https://github.com/pembuat">repo</a>
<a href="https://www.instagram.com/x">IG</a>
<a href="https://contoh-berita.test/artikel">baca juga</a>
<a href="https://korban.go.id/wp-content/slot-gacor/?id=1">situs slot gacor</a>
<a href="/halaman-lain">dalam</a></body></html>"""


class UjiCermin(unittest.TestCase):
    def test_target_keluar(self):
        t = dict(cermin.target_keluar("https://pintu.github.io/x/", PINTU))
        self.assertEqual(t, {"https://pintu-satu.test/": "pengalih", "https://toto-dua.test/daftar": "pengalih",
                             "https://bet-tiga.test/": "tautan", "https://slot88gacor.test/": "tautan",
                             "https://korban.go.id/wp-content/slot-gacor/": "tautan"})

    def test_panen_luring(self):
        kon = basis.buka(":memory:")
        self.addCleanup(kon.close)
        loket.simpan_kandidat(kon, "https://pintu.github.io/x/", 4, skor=0.9, kategori="judol")
        loket.simpan_kandidat(kon, "https://rendah.test/", 4, skor=0.1, kategori="bukan")
        cache = {"https://pintu.github.io/x/": types.SimpleNamespace(tautan="https://pintu.github.io/x/", status=200, teks=PINTU)}

        class Peng:
            def _baca_cache(self, t):
                return cache.get(t)
        n = cermin.panen(kon, Peng())
        self.assertEqual((n["halaman"], n["baru"]), (1, 5))
        b = json.loads(kon.execute("SELECT bukti_json FROM kandidat WHERE kanonik='pintu-satu.test'").fetchone()[0])
        self.assertEqual((b["sumber"], b["induk"]), ("cermin:pengalih", "pintu.github.io/x"))
        self.assertEqual(kon.execute("SELECT lajur FROM kandidat WHERE kanonik='bet-tiga.test'").fetchone()[0], 3)


if __name__ == "__main__":
    unittest.main()
