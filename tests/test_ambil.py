import json
import os
import socket
import socketserver
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest import mock
import threading
import time
import unittest
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from pukat import ambil
from pukat.ambil import Pengambil, Terlarang, TujuanDitolak

HIT = Counter()
ROBOTS = {"status": 200, "isi": b"User-agent: *\nDisallow: /rahasia\n"}   # diubah per uji


class Peladen(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _balas(self, kode, isi=b"", **header):
        self.send_response(kode)
        for k, v in header.items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(isi)))
        self.end_headers()
        self.wfile.write(isi)

    def do_GET(self):
        HIT[self.path] += 1
        HIT["ua"] = self.headers["User-Agent"]
        p = self.path
        if p == "/robots.txt":
            if ROBOTS["status"] in (301, 302):
                self._balas(ROBOTS["status"], Location=ROBOTS.get("lokasi", "/robots-pindah.txt"))
            else:
                self._balas(ROBOTS["status"], ROBOTS["isi"] if ROBOTS["status"] == 200 else b"")
        elif p == "/robots-pindah.txt":
            self._balas(200, b"User-agent: *\nDisallow: /rahasia\n")
        elif p == "/gzip":
            self._balas(200, __import__("gzip").compress(b'{"DNS":["slot88.test"]}\n'), **{"Content-Encoding": "gzip"})
        elif p == "/rentan":
            self._balas(503) if HIT[p] <= 2 else self._balas(200, b"pulih")
        elif p == "/lambat":
            time.sleep(1)
            self._balas(200, b"telat")
        elif p == "/alih":
            self._balas(302, Location="/tujuan")
        elif p == "/putar":
            self._balas(302, Location="/putar")
        elif p == "/alih-dalam":
            self._balas(302, Location=f"http://127.0.0.1:{self.server.server_port}/rahasia-dalam")
        elif p == "/alih-rusak":
            self._balas(302, Location="http://[")
        elif p == "/alih-inang-rusak":
            self._balas(302, Location="http://a..b/x")
        elif p == "/alih-aksara":
            self._balas(302, Location="/tujuan-\xc3\xa9")     # byte UTF-8 mentah, seperti dikirim sebagian server
        else:
            self._balas(200, f"halo {p}".encode(), **{"Content-Type": "text/html; charset=utf-8"})


class PeladenCepat(ThreadingHTTPServer):
    def server_bind(self):
        # HTTPServer.server_bind memanggil getfqdn(); reverse DNS di macOS bisa 35 detik
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


class UjiAmbil(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = PeladenCepat(("127.0.0.1", 0), Peladen)
        cls.srv.daemon_threads = True
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.dasar = f"http://127.0.0.1:{cls.srv.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def setUp(self):
        HIT.clear()
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def baru(self, **k):
        k.setdefault("jeda", 0.01)
        k.setdefault("jeda_ulang", 0.01)
        k.setdefault("izinkan_internal", True)      # server tiruan di 127.0.0.1
        return Pengambil(folder_cache=self.tmp.name, kontak="uji@contoh.test", **k)

    def test_wajib_kontak(self):
        with mock.patch.dict(os.environ, {}, clear=True), \
             mock.patch("pukat.ambil.AKAR", Path(self.tmp.name)), \
             mock.patch("pukat.ambil._muat_env.__defaults__", (Path(self.tmp.name) / ".env",)):
            with self.assertRaises(RuntimeError):
                Pengambil(folder_cache=self.tmp.name, kontak="")
            (Path(self.tmp.name) / ".env").write_text("# komentar\nPUKAT_KONTAK='env@contoh.test'\n")
            self.assertIn("env@contoh.test", Pengambil(folder_cache=self.tmp.name).ua)
        for palsu in ("pukat-riset@domainmu.tld", "ALAMAT_ASLIMU", "a@example.com", "bukan-kontak"):
            with self.assertRaises(RuntimeError, msg=palsu):
                Pengambil(folder_cache=self.tmp.name, kontak=palsu)

    def test_batas_laju_jam_palsu(self):
        tidur = []
        p = Pengambil(folder_cache=self.tmp.name, kontak="x@contoh.test", jam=lambda: 0.0, tidur=tidur.append)
        for inang in ("a", "a", "b", "a"):
            p._tunggu_giliran(inang)
        self.assertEqual(tidur, [1.0, 2.0])   # inang b tidak menunggu

    def test_batas_laju_dua_instans_berbagi_giliran(self):
        tidur = []
        buat = lambda: Pengambil(folder_cache=self.tmp.name, kontak="x@contoh.test", jam=lambda: 0.0, tidur=tidur.append)
        p1, p2 = buat(), buat()          # dua instans = dua proses: hanya berbagi folder
        p1._tunggu_giliran("a")
        p2._tunggu_giliran("a")
        p2._tunggu_giliran("b")
        self.assertEqual(tidur, [1.0])

    def test_batas_laju_lintas_proses_nyata(self):
        # Yang dijamin pembatas adalah jarak antar GILIRAN. Jangan mengukur jarak antar saat proses
        # terbangun: penjadwal boleh telat membangunkan, sehingga di mesin sibuk jaraknya tampak memendek.
        skrip = ("import sys,time; sys.path.insert(0, %r); from pukat.ambil import Pengambil\n"
                 "c={}\n"
                 "def jam(): c['kini'], c['tunggu'] = time.time(), 0.0; return c['kini']\n"
                 "def tidur(d): c['tunggu'] = d; time.sleep(d)\n"
                 "p=Pengambil(folder_cache=%r, kontak='x@contoh.test', jeda=0.3, jam=jam, tidur=tidur)\n"
                 "for _ in range(3): p._tunggu_giliran('inang.test'); print(c['kini'] + c['tunggu'], time.time(), flush=True)")
        kode = skrip % (os.getcwd(), self.tmp.name)
        proses = [subprocess.Popen([sys.executable, "-c", kode], stdout=subprocess.PIPE, text=True) for _ in range(2)]
        baris = [tuple(map(float, b.split())) for pr in proses for b in pr.communicate(timeout=30)[0].splitlines()]
        self.assertEqual(len(baris), 6)
        giliran = sorted(g for g, _ in baris)
        selisih = [b - a for a, b in zip(giliran, giliran[1:])]
        self.assertGreaterEqual(min(selisih), 0.3 - 1e-5, selisih)     # dua proses berbagi satu antrean
        for g, bangun in baris:
            self.assertGreaterEqual(bangun, g - 0.02, baris)           # dan benar-benar menunggu gilirannya

    def test_batas_laju_nyata(self):
        p = self.baru(jeda=1.0)
        mulai = time.monotonic()
        for i in range(3):
            p.ambil(f"{self.dasar}/hal{i}", verifikasi=True)
        self.assertGreaterEqual(time.monotonic() - mulai, 1.95)

    def test_cache(self):
        p = self.baru()
        a = p.ambil(self.dasar + "/x", verifikasi=True)
        b = p.ambil(self.dasar + "/x", verifikasi=True)
        self.assertEqual((a.teks, a.dari_cache, b.dari_cache, HIT["/x"]), ("halo /x", False, True, 1))
        self.assertIn("uji@contoh.test", HIT["ua"])
        p.ambil(self.dasar + "/x", verifikasi=True, segar=True)
        self.assertEqual(HIT["/x"], 2)

    def test_cache_membawa_waktu_ambil_asli(self):
        p = self.baru()
        a = p.ambil(self.dasar + "/w", verifikasi=True)
        berkas = p._berkas(self.dasar + "/w")
        d = json.loads(berkas.read_text())
        d["waktu"] = a.diambil - 3600                     # seolah diambil sejam lalu
        berkas.write_text(json.dumps(d))
        b = p.ambil(self.dasar + "/w", verifikasi=True)
        self.assertTrue(b.dari_cache)
        self.assertEqual(b.diambil, a.diambil - 3600)
        self.assertRegex(b.diambil_pada, r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\+07:00$")

    def test_ulang_5xx(self):
        j = self.baru().ambil(self.dasar + "/rentan", verifikasi=True)
        self.assertEqual((j.status, j.badan, HIT["/rentan"]), (200, b"pulih", 3))

    def test_timeout(self):
        with self.assertRaises(OSError):
            self.baru(timeout=0.2, ulang=2).ambil(self.dasar + "/lambat", verifikasi=True)

    def test_pengalihan(self):
        j = self.baru().ambil(self.dasar + "/alih", verifikasi=True)
        self.assertEqual((j.status, j.tautan, j.rantai), (200, self.dasar + "/tujuan", [self.dasar + "/alih"]))

    def test_putaran_berhenti(self):
        j = self.baru().ambil(self.dasar + "/putar", verifikasi=True)
        self.assertEqual((j.status, len(j.rantai)), (302, 10))

    def test_robots(self):
        p = self.baru()
        with self.assertRaises(Terlarang):
            p.ambil(self.dasar + "/rahasia")
        self.assertEqual(HIT["/rahasia"], 0)
        self.assertEqual(p.ambil(self.dasar + "/rahasia", verifikasi=True).status, 200)

    def test_robots_rfc9309(self):
        bawaan = dict(ROBOTS)
        self.addCleanup(ROBOTS.update, bawaan)
        kasus = {403: True,    # 4xx = tak tersedia -> boleh (S3 AccessDenied untuk berkas tak ada)
                 404: True,
                 429: False,   # terlalu banyak permintaan = tak terjangkau -> larang
                 503: False,   # 5xx = tak terjangkau -> larang
                 302: False}   # pengalihan diikuti; robots di tujuan melarang /rahasia
        for status, boleh in kasus.items():
            ROBOTS["status"] = status
            p = self.baru()
            self.assertEqual(p.boleh(self.dasar + "/rahasia"), boleh, status)

    def test_gzip_dibuka(self):
        j = self.baru().ambil(self.dasar + "/gzip", verifikasi=True, cache=False)
        self.assertEqual(j.badan, b'{"DNS":["slot88.test"]}\n')
        self.assertNotIn("content-encoding", j.header)

    def test_skema(self):
        with self.assertRaises(ValueError):
            self.baru().ambil("file:///etc/passwd")

    def test_pengalihan_rusak_tidak_mematikan(self):
        j = self.baru().ambil(self.dasar + "/alih-rusak", verifikasi=True)
        self.assertEqual((j.status, j.rantai), (302, []))
        with self.assertRaises(OSError):            # pemanggil menangkap OSError
            self.baru().ambil(self.dasar + "/alih-inang-rusak", verifikasi=True)

    def test_pengalihan_dan_tautan_beraksara_non_ascii(self):
        p = self.baru()
        j = p.ambil(self.dasar + "/alih-aksara", verifikasi=True)
        self.assertEqual((j.status, j.tautan), (200, self.dasar + "/tujuan-%C3%A9"))
        self.assertEqual(p.ambil(self.dasar + "/kopi-\u00e9", verifikasi=True).badan, b"halo /kopi-%C3%A9")


if __name__ == "__main__":
    unittest.main()


class UjiBadanTerpotong(unittest.TestCase):
    def test_incompleteread_jadi_oserror_setelah_ulang(self):
        import http.client
        import tempfile
        from pukat.ambil import Pengambil
        with tempfile.TemporaryDirectory() as d:
            p = Pengambil(folder_cache=d, kontak="uji@contoh.test", ulang=2, tidur=lambda s: None)
            coba = []

            class Pembuka:
                def open(self, *a, **k):
                    coba.append(1)
                    raise http.client.IncompleteRead(b"x" * 10)
            p._pembuka = Pembuka()
            with self.assertRaises(OSError):
                p.ambil("https://log.test/ct/v1/get-entries", verifikasi=True, cache=False)
            self.assertEqual(len(coba), 2)                      # dicoba ulang dulu, bukan langsung mati


class UjiTujuanInternal(unittest.TestCase):
    """Anti-SSRF: halaman bermusuhan tidak boleh menyuruh PUKAT menyentuh alamat internal.

    Server tiruan hanya ada di 127.0.0.1, jadi nama "publik.uji" diperlakukan sebagai inang publik;
    semua inang lain diperiksa dengan aturan asli.
    """

    @classmethod
    def setUpClass(cls):
        cls.srv = PeladenCepat(("127.0.0.1", 0), Peladen)
        cls.srv.daemon_threads = True
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.porta = cls.srv.server_address[1]
        cls.publik = f"http://publik.uji:{cls.porta}"

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def setUp(self):
        HIT.clear()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        asli = ambil._periksa_tujuan
        self.tambal(mock.patch.object(
            ambil, "_periksa_tujuan", lambda inang: ["127.0.0.1"] if inang in ("publik.uji", "b\u00fccher.uji") else asli(inang)))
        self.tambal(mock.patch.dict(os.environ, {"no_proxy": "*", "NO_PROXY": "*"}))

    def tambal(self, penambal):
        penambal.start()
        self.addCleanup(penambal.stop)

    def baru(self):
        return Pengambil(folder_cache=self.tmp.name, kontak="uji@contoh.test", jeda=0.01, jeda_ulang=0.01)

    def test_klasifikasi_alamat(self):
        for dalam in ("127.0.0.1", "0.0.0.0", "10.1.2.3", "172.16.0.1", "192.168.1.1", "169.254.169.254",
                      "100.64.0.1", "224.0.0.1", "255.255.255.255", "::1", "::", "fe80::1%1", "fc00::1",
                      "ff02::1", "::ffff:127.0.0.1", "64:ff9b::7f00:1", "2002:c0a8:101::1"):
            self.assertFalse(ambil._publik(dalam), dalam)
        for luar in ("8.8.8.8", "1.1.1.1", "2606:4700:4700::1111", "::ffff:8.8.8.8", "64:ff9b::808:808"):
            self.assertTrue(ambil._publik(luar), luar)

    def test_tautan_awal_internal_ditolak(self):
        for inang in ("127.0.0.1", "127.1", "2130706433", "localhost", "[::ffff:127.0.0.1]"):
            with self.assertRaises(TujuanDitolak, msg=inang):
                self.baru().ambil(f"http://{inang}:{self.porta}/rahasia-dalam", verifikasi=True)
        with self.assertRaises(TujuanDitolak):
            self.baru().ambil(f"https://127.0.0.1:{self.porta}/rahasia-dalam", verifikasi=True)
        with self.assertRaises(Terlarang):    # mode jelajah: robots.txt pun tidak boleh diambil
            self.baru().ambil(f"http://127.0.0.1:{self.porta}/rahasia-dalam")
        self.assertEqual(dict(HIT), {})       # tidak satu permintaan pun sampai

    def test_pengalihan_ke_internal_tidak_diikuti(self):
        for verifikasi in (True, False):
            HIT.clear()
            j = self.baru().ambil(self.publik + "/alih-dalam", verifikasi=verifikasi, segar=True)
            self.assertEqual((j.status, j.tautan, j.rantai), (302, self.publik + "/alih-dalam", []))
            self.assertEqual((HIT["/alih-dalam"], HIT["/rahasia-dalam"]), (1, 0))

    def test_robots_dialihkan_ke_internal_atau_berkas(self):
        bawaan = dict(ROBOTS)
        self.addCleanup(lambda: (ROBOTS.clear(), ROBOTS.update(bawaan)))
        for lokasi in (f"http://127.0.0.1:{self.porta}/robots-pindah.txt", "file:///etc/hostname",
                       f"ftp://127.0.0.1:{self.porta}/x", "http://["):
            HIT.clear()
            ROBOTS.update(status=302, lokasi=lokasi)
            self.assertFalse(self.baru().boleh(self.publik + "/hal"), lokasi)
            self.assertEqual(HIT["/robots-pindah.txt"], 0, lokasi)

    def test_sambung_ke_alamat_yang_diperiksa(self):
        """DNS rebinding: jawaban kedua menunjuk internal, tetapi tidak pernah ditanyakan lagi."""
        jawaban = iter(["8.8.8.8", "127.0.0.1"])
        tanya, sambung = [], []

        def resolusi(inang, *a, **k):
            tanya.append(inang)
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (next(jawaban), 0))]

        with mock.patch("socket.getaddrinfo", resolusi), \
             mock.patch("socket.create_connection", lambda tujuan, *a: sambung.append(tujuan)):
            ambil._sambung_publik(("rebind.uji", 80))
        self.assertEqual((tanya, sambung), (["rebind.uji"], [("8.8.8.8", 80)]))

    def test_sertifikat_internal_ditolak(self):
        with self.assertRaises(TujuanDitolak):
            self.baru().sertifikat("127.0.0.1", self.porta)

    def test_lewat_proksi(self):
        proksi = f"http://127.0.0.1:{self.porta}"      # server tiruan bertindak sebagai proksi
        with mock.patch.dict(os.environ, {"http_proxy": proksi, "https_proxy": proksi,
                                          "no_proxy": "", "NO_PROXY": ""}):
            p = self.baru()
            for skema in ("http", "https"):
                with self.assertRaises(TujuanDitolak, msg=skema):
                    p.ambil(f"{skema}://169.254.169.254/latest", verifikasi=True)
            self.assertEqual(dict(HIT), {})            # proksi tidak pernah dimintai
            j = p.ambil("http://publik.uji/lewat", verifikasi=True)
            aksara = p.ambil("http://b\u00fccher.uji/lewat", verifikasi=True)
        self.assertEqual((j.status, j.badan), (200, b"halo http://publik.uji/lewat"))
        self.assertEqual(aksara.badan, b"halo http://b%C3%BCcher.uji/lewat")
