import json
import os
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

from pukat.ambil import Pengambil, Terlarang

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
                self._balas(ROBOTS["status"], Location="/robots-pindah.txt")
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
        skrip = ("import sys,time; sys.path.insert(0, %r); from pukat.ambil import Pengambil;"
                 "p=Pengambil(folder_cache=%r, kontak='x@contoh.test', jeda=0.3)\n"
                 "for _ in range(3): p._tunggu_giliran('inang.test'); print(repr(time.time()), flush=True)")
        kode = skrip % (os.getcwd(), self.tmp.name)
        proses = [subprocess.Popen([sys.executable, "-c", kode], stdout=subprocess.PIPE, text=True) for _ in range(2)]
        waktu = sorted(float(x) for pr in proses for x in pr.communicate(timeout=30)[0].split())
        self.assertEqual(len(waktu), 6)
        selisih = [b - a for a, b in zip(waktu, waktu[1:])]
        self.assertGreaterEqual(min(selisih), 0.25, selisih)   # 0,3 dtk dikurangi toleransi jam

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
