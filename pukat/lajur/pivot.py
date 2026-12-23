"""Lajur 2 — Peta Bandar: dari satu situs terbukti, cari yang sedarah lewat sidik jari.

Sidik: favicon (mmh3 gaya Shodan), ID Analytics/GTM, SAN sertifikat, blok IP, hash berkas .js,
kerangka DOM. Disimpan ke `sidik`, dikelompokkan ke `bandar`. Nama saudara di SAN sertifikat
diumpankan ke Loket sebagai kandidat baru (lajur 2). Semua jaringan lewat ambil.py.

    python -m pukat.lajur.pivot --dari situs.com      # ambil sidik + saudara SAN
    python -m pukat.lajur.pivot --cermin situs.com    # kueri balik di korpus sendiri
    python -m pukat.lajur.pivot --kelompokkan
"""
import argparse
import base64
import hashlib
import re
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

from .. import basis, loket

LAJUR = 2
JENIS_KUAT = ("favicon", "gtm", "js", "san", "dom")   # 'asn' (blok IP) terlalu umum untuk dihitung
MAKS_SAN = 50              # sertifikat dengan SAN lebih banyak = sertifikat bersama CDN, bukan keluarga
MIN_TAG_DOM = 30           # halaman terlalu kecil (halaman galat) membuat kerangka DOM bertabrakan
MAKS_JS = 3
CDN_UMUM = ("cdnjs.cloudflare.com", "cdn.jsdelivr.net", "ajax.googleapis.com", "unpkg.com", "code.jquery.com",
            "www.googletagmanager.com", "www.google-analytics.com", "www.gstatic.com", "static.cloudflareinsights.com",
            "stackpath.bootstrapcdn.com", "maxcdn.bootstrapcdn.com", "cdn.jsdelivr.com")
# Platform hosting bersama: sertifikatnya wildcard milik platform, jadi SAN bukan tanda keluarga
PLATFORM = ("github.io", "pages.dev", "vercel.app", "netlify.app", "web.app", "firebaseapp.com",
            "workers.dev", "blogspot.com", "wordpress.com", "glitch.me", "onrender.com", "herokuapp.com")
RE_GTM = re.compile(r"\b(?:GTM-[A-Z0-9]{4,9}|UA-\d{4,10}-\d{1,4}|G-[A-Z0-9]{8,12})\b")


# --- MurmurHash3 x86_32 (sama dengan mmh3.hash), tanpa dependensi --------------
def mmh3_32(data: bytes, seed: int = 0) -> int:
    M = 0xFFFFFFFF
    c1, c2 = 0xCC9E2D51, 0x1B873593

    def rotl(x, r):
        return ((x << r) | (x >> (32 - r))) & M

    h, n = seed & M, len(data)
    for i in range(0, n - n % 4, 4):
        k = int.from_bytes(data[i:i + 4], "little")
        k = rotl((k * c1) & M, 15) * c2 & M
        h = (rotl(h ^ k, 13) * 5 + 0xE6546B64) & M
    ekor, k = data[n - n % 4:], 0
    for j in range(len(ekor) - 1, -1, -1):
        k = (k << 8) | ekor[j]
    if ekor:
        h ^= rotl((k * c1) & M, 15) * c2 & M
    h ^= n
    h = ((h ^ (h >> 16)) * 0x85EBCA6B) & M
    h = ((h ^ (h >> 13)) * 0xC2B2AE35) & M
    h ^= h >> 16
    return h - (1 << 32) if h & 0x80000000 else h


def hash_favicon(isi: bytes) -> str:
    """Bentuk yang dipakai Shodan: mmh3 atas base64 bergaris baru tiap 76 karakter."""
    return str(mmh3_32(base64.encodebytes(isi)))


class _Kerangka(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tag, self.ikon, self.skrip = [], [], []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        self.tag.append(tag)
        if tag == "link" and "icon" in (a.get("rel") or "").lower() and a.get("href"):
            self.ikon.append(a["href"])
        elif tag == "script" and a.get("src"):
            self.skrip.append(a["src"])


def _inang(tautan: str) -> str:
    return (urlsplit(tautan).hostname or "").lower()


def ekstrak_sidik(peng, tautan: str) -> tuple[list[tuple[str, str]], list[str]]:
    """(daftar (jenis, nilai), nama saudara dari SAN). Halaman diambil dalam mode verifikasi."""
    j = peng.ambil(tautan, verifikasi=True)
    html, dasar = j.teks, j.tautan
    k = _Kerangka()
    try:
        k.feed(html)
    except Exception:
        pass
    sidik = [("gtm", g) for g in sorted(set(RE_GTM.findall(html)))]

    if len(k.tag) >= MIN_TAG_DOM:
        sidik.append(("dom", hashlib.sha256(" ".join(k.tag[:400]).encode()).hexdigest()[:16]))

    for href in (k.ikon[:1] or ["/favicon.ico"]):
        f = peng.ambil(urljoin(dasar, href), verifikasi=True)
        if f.status == 200 and f.badan:
            sidik.append(("favicon", hash_favicon(f.badan)))

    skrip = [urljoin(dasar, s) for s in k.skrip if _inang(urljoin(dasar, s)) not in CDN_UMUM]
    for s in skrip[:MAKS_JS]:
        f = peng.ambil(s, verifikasi=True)
        if f.status == 200 and f.badan:
            sidik.append(("js", hashlib.sha256(f.badan).hexdigest()))

    inang = _inang(dasar)
    saudara = []
    san = []
    if not inang.endswith(PLATFORM):
        try:
            san = sorted({v.lower().lstrip("*.") for t, v in peng.sertifikat(inang).get("subjectAltName", ()) if t == "DNS"})
        except OSError:
            pass
    if 1 < len(san) <= MAKS_SAN:
        sidik.append(("san", hashlib.sha256("\n".join(san).encode()).hexdigest()[:16]))
        saudara = [n for n in san if n != inang and n != inang.removeprefix("www.")]

    for ip in peng.resolusi(inang)[:2]:
        if ":" not in ip:
            # shortcut: blok /24 sebagai pengganti ASN; ganti dengan pencarian ASN bila ada sumber pasif yang sah
            sidik.append(("asn", "blok24:" + ".".join(ip.split(".")[:3])))
    return sorted(set(sidik)), saudara


def simpan_sidik(kon, kandidat_id: int, sidik) -> None:
    with kon:
        kon.execute("DELETE FROM sidik WHERE kandidat_id=?", (kandidat_id,))
        kon.executemany("INSERT INTO sidik (kandidat_id, jenis, nilai) VALUES (?,?,?)",
                        [(kandidat_id, j, n) for j, n in sidik])


def cermin(kon, kandidat_id: int, min_jenis: int = 2) -> list[dict]:
    """Kueri balik: kandidat lain yang berbagi >= min_jenis jenis sidik kuat."""
    tanda = ",".join("?" * len(JENIS_KUAT))
    baris = kon.execute(f"""
        SELECT k.id, k.kanonik, COUNT(DISTINCT s2.jenis) AS n, GROUP_CONCAT(DISTINCT s2.jenis) AS jenis
        FROM sidik s1 JOIN sidik s2 ON s1.jenis = s2.jenis AND s1.nilai = s2.nilai AND s2.kandidat_id != s1.kandidat_id
        JOIN kandidat k ON k.id = s2.kandidat_id
        WHERE s1.kandidat_id = ? AND s1.jenis IN ({tanda})
        GROUP BY k.id HAVING n >= ? ORDER BY n DESC, k.id""", (kandidat_id, *JENIS_KUAT, min_jenis)).fetchall()
    return [dict(b) for b in baris]


def kelompokkan(kon, min_jenis: int = 2) -> int:
    """Bangun ulang tabel bandar: komponen terhubung dari pasangan yang berbagi >= min_jenis jenis kuat."""
    tanda = ",".join("?" * len(JENIS_KUAT))
    pasangan = kon.execute(f"""
        SELECT s1.kandidat_id, s2.kandidat_id FROM sidik s1
        JOIN sidik s2 ON s1.jenis = s2.jenis AND s1.nilai = s2.nilai AND s1.kandidat_id < s2.kandidat_id
        WHERE s1.jenis IN ({tanda}) GROUP BY s1.kandidat_id, s2.kandidat_id
        HAVING COUNT(DISTINCT s1.jenis) >= ?""", (*JENIS_KUAT, min_jenis)).fetchall()
    induk: dict[int, int] = {}

    def akar(x):
        while induk.setdefault(x, x) != x:
            induk[x] = induk[induk[x]]
            x = induk[x]
        return x

    for a, b in pasangan:
        induk[akar(a)] = akar(b)
    grup: dict[int, list[int]] = {}
    for x in list(induk):
        grup.setdefault(akar(x), []).append(x)
    with kon:
        kon.execute("UPDATE sidik SET bandar_id = NULL")
        kon.execute("DELETE FROM bandar")
        for anggota in grup.values():
            nama = kon.execute("SELECT kanonik FROM kandidat WHERE id=?", (min(anggota),)).fetchone()[0]
            bid = kon.execute("INSERT INTO bandar (nama, catatan) VALUES (?,?)",
                              (f"jaringan {nama}", f"{len(anggota)} anggota, >= {min_jenis} jenis sidik")).lastrowid
            kon.execute(f"UPDATE sidik SET bandar_id=? WHERE kandidat_id IN ({','.join('?' * len(anggota))})",
                        (bid, *anggota))
    return len(grup)


def pivot(kon, peng, kandidat_id: int) -> dict:
    """Ambil sidik satu kandidat, simpan, dan umpankan saudara SAN ke Loket."""
    induk = kon.execute("SELECT tautan, kanonik FROM kandidat WHERE id=?", (kandidat_id,)).fetchone()
    sidik, saudara = ekstrak_sidik(peng, induk["tautan"])
    simpan_sidik(kon, kandidat_id, sidik)
    baru = 0
    for nama in saudara:
        tautan = f"https://{nama}/"
        if loket.periksa(tautan):
            continue
        _, b = loket.simpan_kandidat(kon, tautan, LAJUR, bukti={"sumber": "san", "induk": induk["kanonik"]})
        baru += b
    return {"kandidat": induk["kanonik"], "sidik": len(sidik), "saudara": len(saudara), "baru": baru}


# --- perluasan domain korban dangling DNS lewat arsip Wayback (CDX) -----------
CDX = "https://web.archive.org/cdx/search/cdx?url=*.{d}&fl=original&collapse=urlkey&limit=2000"


def domain_induk(inang: str) -> str:
    # shortcut: dua label terakhir; salah untuk sufiks seperti .co.uk/.co.id, perbaiki dengan daftar sufiks publik bila perlu
    return ".".join(inang.split(".")[-2:])


def korban_terbukti(kon, skor_min: float = 0.8) -> list[str]:
    """Domain induk dari kandidat judol ber-CNAME (dibajak lewat dangling DNS), di luar platform bersama."""
    hasil = set()
    for (c,) in kon.execute("SELECT json_extract(bukti_json, '$.cname') FROM kandidat WHERE skor >= ? "
                            "AND json_extract(bukti_json, '$.cname') IS NOT NULL", (skor_min,)):
        c = c.lower().strip(".")
        if c.count(".") >= 2 and not c.endswith(PLATFORM):      # subdomain milik domain sah, bukan domain judol sendiri
            hasil.add(domain_induk(c))
    return sorted(hasil)


def perluas_korban(kon, peng, domain: str) -> dict:
    """Subdomain domain korban yang pernah diarsipkan Wayback -> kandidat lajur 2 (dinilai ulang lewat ambil.py)."""
    j = peng.ambil(CDX.format(d=domain))          # mode jelajah: robots.txt dihormati
    if j.status != 200:
        raise OSError(f"HTTP {j.status} dari CDX {domain}")
    inang = {}
    for baris in j.teks.splitlines():
        u = urlsplit(baris.strip())
        h = (u.hostname or "").lower()
        if u.scheme in ("http", "https") and h.endswith("." + domain) and not h.startswith("www."):
            inang.setdefault(h, u.scheme)
    baru = 0
    for h, skema in sorted(inang.items()):
        tautan = f"{skema}://{h}/"
        if not loket.periksa(tautan):
            baru += loket.simpan_kandidat(kon, tautan, LAJUR, bukti={"sumber": "wayback", "induk": domain})[1]
    return {"domain": domain, "subdomain": len(inang), "baru": baru}


def _utama(argv=None):
    ap = argparse.ArgumentParser(prog="python -m pukat.lajur.pivot")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dari", metavar="KANONIK")
    g.add_argument("--cermin", metavar="KANONIK")
    g.add_argument("--kelompokkan", action="store_true")
    g.add_argument("--perluas-korban", action="store_true", help="subdomain domain korban dangling DNS via Wayback")
    a = ap.parse_args(argv)
    kon = basis.buka()
    if a.kelompokkan:
        print(f"{kelompokkan(kon)} jaringan bandar")
        return
    if a.perluas_korban:
        from ..ambil import Pengambil
        peng = Pengambil(timeout=60)              # CDX lambat (±11 dtk per kueri, diukur 28 Nov)
        for d in korban_terbukti(kon):
            try:
                print(perluas_korban(kon, peng, d), flush=True)
            except OSError as e:
                print(f"lewati {d}: {e}", flush=True)
        return
    r = kon.execute("SELECT id FROM kandidat WHERE kanonik=?", (loket.normalisasi(a.dari or a.cermin),)).fetchone()
    if not r:
        raise SystemExit("kanonik belum ada di tabel kandidat")
    if a.cermin:
        for c in cermin(kon, r[0]):
            print(f"{c['n']} jenis ({c['jenis']})  {c['kanonik']}")
        return
    from ..ambil import Pengambil
    print(pivot(kon, Pengambil(), r[0]))


if __name__ == "__main__":
    _utama()
