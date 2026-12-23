"""Lajur 3 — Daftar Cermin Sendiri: domain "uang" yang diserahkan situs judol sendiri.

Sumber tahap ini: halaman judol yang sudah terambil. Halaman pintu mengalihkan pengunjung (JS atau
meta refresh) dan menautkan tombol daftar/login ke domain uang. Diambil LURING dari cache ambil.py;
hasilnya kandidat lajur 3 yang kemudian dinilai Juru Nilai seperti kandidat lain.

    python -m pukat.lajur.cermin --panen
"""
import argparse
import json
import re
from urllib.parse import urljoin, urlsplit

from .. import basis, loket
from ..nilai import RE_TOMBOL, cocok, rapikan_unicode
from .arus import skor_nama

LAJUR = 3
RE_ALIH_JS = re.compile(r"""location(?:\.href)?\s*(?:=|\.replace\(|\.assign\()\s*["'](https?://[^"'\s]+)""", re.I)
RE_META = re.compile(r"""<meta[^>]+http-equiv=["']?refresh["']?[^>]*content=["'][^"']*?url=([^"'>\s]+)""", re.I)
RE_JANGKAR = re.compile(r"""<a\b[^>]*?href=["'](https?://[^"'#\s]+)["'][^>]*>(.*?)</a>""", re.I | re.S)
RE_TAG = re.compile(r"<[^>]+>")
RE_AJAKAN = re.compile(r"\b(?:daftar|login|masuk|link alternatif|alternatif|akses|situs resmi|main sekarang)\b", re.I)
# Inang umum yang bukan domain uang (CDN, media sosial, platform)
UMUM = ("github.com", "github.io", "google.", "gstatic.com", "googleapis.com", "facebook.com", "instagram.com",
        "twitter.com", "x.com", "youtube.com", "tiktok.com", "linkedin.com", "pinterest.", "wa.me", "whatsapp.",
        "t.me", "telegram.", "cloudflare", "jsdelivr", "wordpress.org", "w3.org", "schema.org", "apple.com",
        "shopify.com", "squarespace.com", "wix.com", "bootstrapcdn", "fontawesome", "envato", "creativecommons.org")


def target_keluar(tautan_induk: str, html: str) -> list[tuple[str, str]]:
    """(tautan tujuan tanpa kueri, jenis) dari pengalih JS/meta dan tombol ajakan ke inang lain."""
    induk = (urlsplit(tautan_induk).hostname or "").lower()
    hasil = {}

    def tambah(url, jenis):
        u = urlsplit(urljoin(tautan_induk, url))
        h = (u.hostname or "").lower()
        if u.scheme in ("http", "https") and h and h != induk and not any(x in h for x in UMUM):
            # jalur dipertahankan (ladang tautan menunjuk halaman suntikan tertentu); kueri = kode rujukan, dibuang
            hasil.setdefault(f"{u.scheme}://{h}{u.path or '/'}", jenis)

    for m in RE_ALIH_JS.findall(html) + RE_META.findall(html):
        tambah(m, "pengalih")
    for href, isi in RE_JANGKAR.findall(html):
        teks = rapikan_unicode(RE_TAG.sub(" ", isi))
        h = (urlsplit(href).hostname or "").lower()
        # ladang tautan memakai istilah judol sebagai teks jangkar; tombol ajakan dan nama inang judol juga dihitung
        if cocok("judol", teks) or RE_AJAKAN.search(teks) or RE_TOMBOL.match(teks.strip()) or skor_nama(h)[0] >= 0.4:
            tambah(href, "tautan")
    return sorted(hasil.items())


def panen(kon, peng, skor_min: float = 0.45) -> dict:
    """Panen luring dari halaman berskor >= skor_min yang ada di cache."""
    hitung = {"halaman": 0, "target": 0, "baru": 0}
    for r in kon.execute("SELECT tautan, kanonik FROM kandidat WHERE skor >= ? ORDER BY skor DESC", (skor_min,)).fetchall():
        j = peng._baca_cache(r["tautan"])
        if j is None or j.status >= 400:
            continue
        hitung["halaman"] += 1
        for tautan, jenis in target_keluar(j.tautan, j.teks):
            hitung["target"] += 1
            if loket.periksa(tautan):
                continue
            _, baru = loket.simpan_kandidat(kon, tautan, LAJUR, bukti={"sumber": f"cermin:{jenis}", "induk": r["kanonik"]})
            hitung["baru"] += baru
    return hitung


def _utama(argv=None):
    ap = argparse.ArgumentParser(prog="python -m pukat.lajur.cermin")
    ap.add_argument("--panen", action="store_true", required=True, help="panen luring dari cache halaman judol")
    ap.parse_args(argv)
    from ..ambil import Pengambil
    print(panen(basis.buka(), Pengambil(ttl=10**12)))


if __name__ == "__main__":
    _utama()
