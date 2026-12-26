"""Satu-satunya pintu keluar jaringan: GET saja, batas laju per inang, cache, timeout, UA jujur."""
import base64
import gzip
import io
import fcntl
import hashlib
import http.client
import ipaddress
import json
import os
import re
import socket
import ssl
import string
import threading
import time
import urllib.error
import urllib.request
import urllib.robotparser
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from urllib.parse import quote, unquote, urljoin, urlsplit

from .basis import AKAR, WIB

NAMA_UA = "PUKAT"
BATAS_BADAN = 5 * 1024 * 1024
MAKS_LOMPAT = 10
KODE_ALIH = (301, 302, 303, 307, 308)
KODE_ULANG = (429, 500, 502, 503, 504)
RE_KONTAK_CONTOH = re.compile(r"domainmu|alamat_aslimu|\.tld\b|@example\.|example\.(?:com|org|net)\b", re.I)


class Terlarang(Exception):
    """robots.txt melarang penjelajahan non-verifikasi."""


class TujuanDitolak(OSError):
    """Tujuan mengarah ke alamat internal (loopback, privat, link-local, dan sejenisnya)."""


@dataclass
class Jawaban:
    tautan: str                 # tautan akhir setelah pengalihan
    status: int
    header: dict                # kunci huruf kecil
    badan: bytes
    rantai: list = field(default_factory=list)   # tautan sebelum tautan akhir
    dari_cache: bool = False
    diambil: float = field(default_factory=time.time)   # saat benar-benar diambil dari jaringan (epoch)

    @property
    def diambil_pada(self) -> str:
        """Cap waktu ambil asli, ISO 8601 WIB; untuk jawaban dari cache = waktu ambil semula."""
        return datetime.fromtimestamp(self.diambil, WIB).isoformat(timespec="seconds")

    @property
    def teks(self) -> str:
        jenis = self.header.get("content-type", "")
        charset = jenis.split("charset=")[-1].split(";")[0].strip() if "charset=" in jenis else "utf-8"
        try:
            return self.badan.decode(charset, errors="replace")
        except LookupError:
            return self.badan.decode("utf-8", errors="replace")


class _TanpaAlih(urllib.request.HTTPRedirectHandler):
    def http_error_302(self, *a, **k):
        return None     # pengalihan diikuti manual agar tiap lompatan lewat batas laju
    # urllib tidak perlu mengurai Location: header rusak ("http://[") membuatnya melempar ValueError
    http_error_301 = http_error_303 = http_error_307 = http_error_308 = http_error_302


def _muat_env(berkas=AKAR / ".env") -> None:
    """Baca KUNCI=nilai dari .env tanpa menimpa variabel lingkungan yang sudah ada."""
    try:
        baris = Path(berkas).read_text(encoding="utf-8").splitlines()
    except OSError:
        return
    for b in baris:
        b = b.strip()
        if b and not b.startswith("#") and "=" in b:
            k, v = b.split("=", 1)
            if v.strip():
                os.environ.setdefault(k.strip(), v.strip().strip("\"'"))


def _cek_skema(tautan: str) -> None:
    if urlsplit(tautan).scheme.lower() not in ("http", "https"):
        raise ValueError(f"skema tidak diizinkan: {tautan}")


def _ascii(teks: str | bytes) -> str:
    """Escape spasi dan byte non-ASCII seperti peramban; tautan ASCII biasa tidak berubah."""
    return quote(teks, safe=string.punctuation)


def _lompatan(dari: str, lokasi: str) -> str | None:
    """Tujuan pengalihan bila layak diikuti (http/https dan bisa diurai), selain itu None."""
    try:
        berikut = urljoin(dari, _ascii(lokasi.encode("latin-1")))   # http.client membaca header sbg latin-1
        return berikut if urlsplit(berikut).scheme.lower() in ("http", "https") else None
    except ValueError:      # mis. Location "http://[" dari halaman bermusuhan
        return None


# --- penjaga tujuan (anti-SSRF) -------------------------------------------
# Halaman yang dipanen dikendalikan pihak bermusuhan: tautan atau pengalihannya bisa menunjuk ke
# 127.0.0.1, jaringan rumah/kantor, atau layanan metadata awan. Hanya alamat publik yang disambung.
_NAT64 = ipaddress.ip_network("64:ff9b::/96")


def _publik(alamat: str) -> bool:
    ip = ipaddress.ip_address(alamat.split("%")[0])
    if ip.version == 6:     # IPv4 yang dibungkus IPv6 dinilai dari isinya
        dalam = ip.ipv4_mapped or ip.sixtofour
        if dalam is None and ip in _NAT64:
            dalam = ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
        ip = dalam or ip
    return ip.is_global and not ip.is_multicast


def _periksa_tujuan(inang: str) -> list[str]:
    """Semua alamat inang; TujuanDitolak bila salah satunya bukan alamat publik."""
    alamat = [a[4][0] for a in socket.getaddrinfo(inang, None, proto=socket.IPPROTO_TCP)]
    if not all(map(_publik, alamat)):
        raise TujuanDitolak(f"tujuan internal ditolak: {inang} -> {', '.join(sorted(set(alamat)))}")
    return alamat


def _sambung_publik(tujuan, timeout=socket._GLOBAL_DEFAULT_TIMEOUT, source_address=None):
    """Pengganti socket.create_connection: periksa dulu, lalu sambung ke alamat yang SAMA
    (tanpa resolusi DNS kedua, jadi DNS rebinding tidak bisa menyelip di antaranya)."""
    inang, porta = tujuan
    galat = OSError(f"tidak ada alamat untuk {inang}")
    for alamat in _periksa_tujuan(inang):
        try:
            return socket.create_connection((alamat, porta), timeout, source_address)
        except OSError as e:
            galat = e
    raise galat


class _KoneksiHTTP(http.client.HTTPConnection):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self._create_connection = _sambung_publik     # dipakai HTTPConnection.connect()


class _KoneksiHTTPS(http.client.HTTPSConnection):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self._create_connection = _sambung_publik     # TLS tetap memverifikasi nama inang aslinya


def _periksa_lewat_proksi(req) -> None:
    """Periksa nama inang yang akan disambung proksi (netloc yang sudah di-decode, seperti urllib)."""
    _periksa_tujuan(urlsplit("//" + unquote(urlsplit(req.full_url).netloc)).hostname)


class _Penjaga(urllib.request.HTTPHandler, urllib.request.HTTPSHandler):
    """Menggantikan penangan HTTP(S) bawaan, jadi berlaku untuk setiap permintaan dan lompatan."""

    def http_open(self, req):
        if req.has_proxy():          # proksi yang menyambung: periksa tujuan sebelum dikirim
            _periksa_lewat_proksi(req)
            return self.do_open(http.client.HTTPConnection, req)
        return self.do_open(_KoneksiHTTP, req)

    def https_open(self, req):
        if req._tunnel_host:         # lewat proksi (CONNECT)
            _periksa_lewat_proksi(req)
            return self.do_open(http.client.HTTPSConnection, req, context=self._context)
        return self.do_open(_KoneksiHTTPS, req, context=self._context)


class Pengambil:
    def __init__(self, folder_cache=AKAR / "data" / "cache", ttl=6 * 3600, timeout=15.0,
                 ulang=3, jeda=1.0, jeda_ulang=1.0, kontak=None,
                 jam=time.time, tidur=time.sleep,     # jam dinding: dibagi lintas proses
                 izinkan_internal=False):             # HANYA untuk uji dengan server tiruan di 127.0.0.1
        if not kontak:
            _muat_env()
            kontak = os.environ.get("PUKAT_KONTAK")
        if not kontak:
            raise RuntimeError("Isi PUKAT_KONTAK=<surel/URL yang bisa dihubungi> di berkas .env "
                               "(salin dari .env.example) untuk User-Agent jujur")
        if RE_KONTAK_CONTOH.search(kontak) or not ("@" in kontak or kontak.startswith("http")):
            raise RuntimeError(f"PUKAT_KONTAK={kontak!r} masih alamat contoh atau bukan surel/URL. "
                               "Ganti dengan kontak asli yang kamu pantau di berkas .env")
        self.ua = f"{NAMA_UA}/0.1 (OSINT pasif, GET publik saja; kontak: {kontak})"
        self.folder = Path(folder_cache)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.ttl, self.timeout, self.ulang = ttl, timeout, max(1, ulang)
        self.jeda, self.jeda_ulang = jeda, jeda_ulang
        self.jam, self.tidur = jam, tidur
        self._giliran = self.folder / "_giliran"     # satu berkas per inang, dibagi semua proses PUKAT
        self._giliran.mkdir(exist_ok=True)
        self._kunci = threading.Lock()
        self._robots: dict[str, urllib.robotparser.RobotFileParser | None] = {}
        penjaga = () if izinkan_internal else (_Penjaga(),)
        self._pembuka = urllib.request.build_opener(_TanpaAlih, *penjaga)
        self._sambung = socket.create_connection if izinkan_internal else _sambung_publik

    # --- batas laju -------------------------------------------------------
    def _tunggu_giliran(self, inang: str) -> None:
        """Pesan slot per inang di bawah flock: berlaku lintas utas dan lintas proses. Tidur di luar kunci."""
        berkas = self._giliran / (hashlib.sha256(inang.encode()).hexdigest()[:32] + ".giliran")
        with self._kunci, open(berkas, "a+") as f:
            fcntl.flock(f, fcntl.LOCK_EX)         # proses lain untuk inang yang sama menunggu di sini
            f.seek(0)
            try:
                terakhir = float(f.read() or "-inf")
            except ValueError:
                terakhir = float("-inf")
            kini = self.jam()
            slot = max(kini, terakhir + self.jeda)
            f.seek(0)
            f.truncate()
            f.write(repr(slot))
            f.flush()
        if slot > kini:
            self.tidur(slot - kini)

    # --- satu permintaan dengan percobaan ulang -----------------------------
    def _satu(self, tautan: str) -> tuple[int, dict, bytes]:
        inang = (urlsplit(tautan).hostname or "").lower()
        minta = urllib.request.Request(_ascii(tautan), method="GET", headers={
            "User-Agent": self.ua, "Accept": "text/html,application/xhtml+xml,*/*;q=0.8"})
        for ke in range(self.ulang):
            terakhir = ke == self.ulang - 1
            self._tunggu_giliran(inang)
            try:
                with self._pembuka.open(minta, timeout=self.timeout) as r:
                    header = {k.lower(): v for k, v in r.headers.items()}
                    badan = r.read(BATAS_BADAN)
                    if header.get("content-encoding", "").lower() == "gzip":
                        # static-ct: log boleh mengirim gzip tanpa negosiasi; batas berlaku juga setelah dibuka
                        badan = gzip.GzipFile(fileobj=io.BytesIO(badan)).read(BATAS_BADAN)
                        header.pop("content-encoding")
                    return r.status, header, badan
            except urllib.error.HTTPError as e:
                with e:
                    if e.code in KODE_ULANG and not terakhir:
                        self.tidur(self.jeda_ulang * 2 ** ke)
                        continue
                    return e.code, {k.lower(): v for k, v in e.headers.items()}, e.read(BATAS_BADAN)
            except (OSError, http.client.HTTPException) as e:   # URLError, timeout, putus, badan terpotong
                sebab = getattr(e, "reason", e)      # URLError membungkus galat dari connect()
                if isinstance(sebab, TujuanDitolak):
                    raise sebab from None            # bukan galat sementara: jangan dicoba ulang
                if terakhir:
                    # pemanggil menangkap OSError; IncompleteRead dari log CT pernah mematikan penyadap
                    raise e if isinstance(e, OSError) else OSError(f"respons terputus: {e!r}") from e
                self.tidur(self.jeda_ulang * 2 ** ke)
            except ValueError as e:          # inang rusak ("a..b"); setelah OSError karena galat sertifikat juga ValueError
                raise OSError(f"tautan tidak bisa diminta: {e}") from e
        raise AssertionError("tak terjangkau")

    # --- robots.txt -------------------------------------------------------
    def boleh(self, tautan: str) -> bool:
        u = urlsplit(tautan)
        asal = f"{u.scheme}://{u.netloc}"
        if asal not in self._robots:
            # RFC 9309 §2.3.1: 2xx diurai; 3xx diikuti <= 5 lompatan; 4xx (kecuali 429) = tak tersedia -> boleh;
            # 5xx, 429, galat jaringan = tak terjangkau -> anggap larang semua
            rp = urllib.robotparser.RobotFileParser()
            lokasi, status, badan = asal + "/robots.txt", 0, b""
            try:
                for _ in range(6):
                    status, header, badan = self._satu(lokasi)
                    if status not in KODE_ALIH or not header.get("location"):
                        break
                    if not (berikut := _lompatan(lokasi, header["location"])):
                        break          # tidak diikuti; status 3xx -> robots dianggap tak terjangkau
                    lokasi = berikut
            except OSError:
                status = 0
            if 200 <= status < 300:
                rp.parse(badan.decode("utf-8", errors="replace").splitlines())
            elif 400 <= status < 500 and status != 429:
                rp = None
            else:
                rp.disallow_all = True
            self._robots[asal] = rp
        rp = self._robots[asal]
        return rp is None or rp.can_fetch(NAMA_UA, tautan)

    # --- cache ------------------------------------------------------------
    def _berkas(self, tautan: str) -> Path:
        return self.folder / (hashlib.sha256(tautan.encode()).hexdigest() + ".json")

    def _baca_cache(self, tautan: str) -> Jawaban | None:
        f = self._berkas(tautan)
        try:
            d = json.loads(f.read_text())
        except (OSError, ValueError):
            return None
        if time.time() - d["waktu"] > self.ttl:
            return None
        return Jawaban(d["tautan"], d["status"], d["header"], base64.b64decode(d["badan"]),
                       d["rantai"], dari_cache=True, diambil=d["waktu"])

    def _tulis_cache(self, awal: str, j: Jawaban) -> None:
        f = self._berkas(awal)
        sementara = f.with_suffix(".tmp")
        sementara.write_text(json.dumps({
            "tautan": j.tautan, "status": j.status, "header": j.header, "rantai": j.rantai,
            "badan": base64.b64encode(j.badan).decode(), "waktu": j.diambil}))
        os.replace(sementara, f)

    # --- pintu utama ------------------------------------------------------
    def ambil(self, tautan: str, verifikasi: bool = False, segar: bool = False, cache: bool = True) -> Jawaban:
        """GET dengan pengalihan manual (maks 10 lompatan).

        verifikasi=True: memeriksa satu halaman kandidat, robots.txt tidak dicek.
        verifikasi=False: penjelajahan, robots.txt dihormati.
        """
        _cek_skema(tautan)
        if cache and not segar and (j := self._baca_cache(tautan)):
            return j
        if not verifikasi and not self.boleh(tautan):
            raise Terlarang(tautan)
        rantai, kini = [], tautan
        status, header, badan = self._satu(kini)
        while status in KODE_ALIH and header.get("location") and len(rantai) < MAKS_LOMPAT:
            berikut = _lompatan(kini, header["location"])
            if not berikut or (not verifikasi and not self.boleh(berikut)):
                break
            try:
                status, header, badan = self._satu(berikut)
            except TujuanDitolak:
                break      # jawaban pengalihan dikembalikan apa adanya; tujuannya tidak disentuh
            rantai.append(kini)
            kini = berikut
        j = Jawaban(kini, status, header, badan, rantai)
        if cache:
            self._tulis_cache(tautan, j)
        return j

    # --- DNS dan sertifikat TLS (tetap lewat batas laju per inang) ----------
    def resolusi(self, inang: str) -> list[str]:
        """Alamat IP inang (DNS biasa, pasif)."""
        self._tunggu_giliran(inang.lower())
        try:
            return sorted({a[4][0] for a in socket.getaddrinfo(inang, 443, proto=socket.IPPROTO_TCP)})
        except OSError:
            return []

    def sertifikat(self, inang: str, porta: int = 443) -> dict:
        """Sertifikat TLS yang disodorkan inang (jabat tangan biasa, sama seperti peramban)."""
        self._tunggu_giliran(inang.lower())
        konteks = ssl.create_default_context()
        with self._sambung((inang, porta), timeout=self.timeout) as s:
            with konteks.wrap_socket(s, server_hostname=inang) as t:
                return t.getpeercert() or {}
