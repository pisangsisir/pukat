"""Uji pengimpor Lajur 4. Hasil pencarian di sini SINTETIS."""
import json
import types
import unittest

from pukat import basis
from pukat.lajur import parasit


class UjiParasit(unittest.TestCase):
    def setUp(self):
        self.kon = basis.buka(":memory:")
        self.addCleanup(self.kon.close)

    def test_impor(self):
        hasil = [
            {"url": "https://dinas.contoh.go.id/", "title": "SLOT88 : Situs Slot Gacor Maxwin", "description": ""},
            {"url": "https://www.dinas.contoh.go.id", "title": "SLOT88 lagi", "description": "slot gacor maxwin"},
            {"url": "https://bpsdm.contoh.go.id/?id=toto.togel", "title": "TOTO.TOGEL #A1 BPSDMD", "description": "situs toto"},
            {"url": "https://jurnal.contoh.ac.id/1", "title": "Penegakan Hukum Terhadap Perjudian Togel Online",
             "description": "togel online slot"},
            {"url": "https://dinas.contoh.go.id:8080/", "title": "slot gacor maxwin", "description": ""},
            {"url": "https://pemda.contoh.go.id/", "title": "Selamat datang di portal resmi", "description": ""},
        ]
        n = parasit.impor(self.kon, hasil, "uji")
        self.assertEqual(n, {"baru": 2, "sudah_ada": 1, "ditolak": 3})
        baris = self.kon.execute("SELECT kanonik, lajur, skor, bukti_json FROM kandidat ORDER BY id").fetchall()
        self.assertEqual([b["kanonik"] for b in baris], ["dinas.contoh.go.id", "bpsdm.contoh.go.id"])
        self.assertTrue(all(b["lajur"] == 4 and b["skor"] is None for b in baris))
        self.assertTrue(json.loads(baris[1]["bukti_json"])["pantulan_kueri"])


class _Peladen:
    """Situs .go.id tiruan (SINTETIS) yang sitemap-nya disusupi halaman judol."""
    HALAMAN = {
        "https://dinas.contoh.go.id/robots.txt": "User-agent: *\nSitemap: https://dinas.contoh.go.id/peta-indeks.xml\n",
        "https://dinas.contoh.go.id/peta-indeks.xml":
            "<sitemapindex><sitemap><loc>https://dinas.contoh.go.id/peta-1.xml</loc></sitemap>"
            "<sitemap><loc>https://dinas.contoh.go.id/peta-2.xml.gz</loc></sitemap></sitemapindex>",
        "https://dinas.contoh.go.id/peta-1.xml":
            "<urlset><url><loc>https://dinas.contoh.go.id/berita/rapat-koordinasi</loc></url>"
            "<url><loc><![CDATA[https://dinas.contoh.go.id/wp-content/slot-gacor-maxwin/]]></loc></url>"
            "<url><loc>https://dinas.contoh.go.id/produk/raja99-login</loc></url>"
            "<url><loc>https://dinas.contoh.go.id:8443/slot88/</loc></url></urlset>",
    }

    def __init__(self):
        self.minta = []

    def ambil(self, tautan, **kw):
        self.minta.append((tautan, kw))
        isi = self.HALAMAN.get(tautan)
        return types.SimpleNamespace(status=200 if isi else 404, teks=isi or "")


class UjiSitemap(unittest.TestCase):
    def test_audit_sitemap(self):
        kon = basis.buka(":memory:")
        self.addCleanup(kon.close)
        peng = _Peladen()
        r = parasit.audit_sitemap(kon, peng, "dinas.contoh.go.id")
        self.assertEqual((r["temuan"], r["baru"]), (2, 2))          # porta ditolak, .gz dilewati
        kanonik = sorted(x[0] for x in kon.execute("SELECT kanonik FROM kandidat"))
        self.assertEqual(kanonik, ["dinas.contoh.go.id/produk/raja99-login",
                                   "dinas.contoh.go.id/wp-content/slot-gacor-maxwin"])
        self.assertFalse(any(t.endswith(".gz") for t, _ in peng.minta))
        # sitemap diambil dalam mode jelajah (robots.txt dihormati), bukan mode verifikasi
        self.assertTrue(all(not kw.get("verifikasi") for t, kw in peng.minta if "peta" in t))


class UjiPages(unittest.TestCase):
    def test_impor_pages_bukti_jujur(self):
        kon = basis.buka(":memory:")
        self.addCleanup(kon.close)
        n = parasit.impor_pages(kon, [
            {"url": "https://bandar.github.io/kingdom88/", "title": "bandar/kingdom88 index.html",
             "description": "teks apa pun dari panen", "cname": None, "kueri": "q"},
            {"url": "https://slotresmi.test/", "title": "x/y index.html", "cname": "slotresmi.test"},
            {"url": "https://1.2.3.4/", "title": "z/z index.html"}])
        self.assertEqual(n, {"baru": 2, "sudah_ada": 0, "ditolak": 1})
        b = json.loads(kon.execute("SELECT bukti_json FROM kandidat WHERE kanonik='bandar.github.io/kingdom88'").fetchone()[0])
        self.assertEqual((b["repo"], b["berkas"], b["sumber"]), ("bandar/kingdom88", "index.html", "github-pages"))
        self.assertNotIn("teks apa pun", json.dumps(b))


if __name__ == "__main__":
    unittest.main()
