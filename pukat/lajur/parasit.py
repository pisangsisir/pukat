"""Lajur 4 — Parasit Pemerintah: halaman judol suntikan di .go.id/.ac.id/.sch.id lewat SEO poisoning.

Tahap ini: mengimpor hasil dork (url, judul, cuplikan) dari mesin pencari ke tabel kandidat.
Halamannya sendiri belum dikunjungi; skor diisi Juru Nilai setelah diambil lewat ambil.py.

    python -m pukat.lajur.parasit impor data/arsip/dork_*.json
"""
import argparse
import json
import re
import sys
from urllib.parse import unquote, urlsplit

from .. import basis, loket
from ..ambil import Terlarang
from ..nilai import RE_MEREK, cocok, rapikan_unicode

LAJUR = 4

DORK = (
    '"slot gacor" site:go.id',
    '"slot88" OR "slot777" site:go.id',
    '"toto togel" OR "situs toto" site:go.id',
    '"slot gacor maxwin" site:ac.id OR site:sch.id',
    '"togel" OR "slot thailand" site:ac.id',
    '"link alternatif" slot site:go.id',
    '"rtp live" site:go.id',
)

# Riset/skripsi tentang judi memuat istilah yang sama, tapi bukan halaman judol.
RE_RISET = re.compile(r"penegakan hukum|tindak pidana|perjudian|penanggulangan|modus operandi|"
                      r"pasca pandemi|kepolisian dalam|upaya .*menanggulangi", re.I)


def layak_arsip(judul: str, cuplikan: str) -> str | None:
    """Alasan menolak hasil pencarian sebagai kandidat, atau None bila layak diarsipkan."""
    teks = rapikan_unicode(f"{judul} {cuplikan}")
    if RE_RISET.search(teks):
        return "riset/berita tentang judi"
    if len(cocok("judol", teks)) >= 2 or (cocok("judol", teks) and RE_MEREK.search(teks)):
        return None
    return "sinyal judol lemah di judul/cuplikan"


def impor(kon, hasil: list[dict], kueri: str = "") -> dict:
    """hasil: [{url, title, description}]. Kembalikan hitungan baru/lama/ditolak."""
    hitung = {"baru": 0, "sudah_ada": 0, "ditolak": 0}
    for h in hasil:
        tautan, judul, cuplikan = h.get("url", ""), h.get("title", ""), h.get("description", "")
        if loket.periksa(tautan) or layak_arsip(judul, cuplikan):
            hitung["ditolak"] += 1
            continue
        bukti = {
            "sumber": "mesin pencari", "kueri": h.get("kueri", kueri),
            "judul": judul[:200], "cuplikan": cuplikan[:500],
            # muatan judol ada di kueri URL; kanonik panitia membuang kueri, jadi
            # yang terkirim = halaman induk yang mungkin bersih -> rawan Ditolak
            "pantulan_kueri": bool(urlsplit(tautan).query),
        }
        _, baru = loket.simpan_kandidat(kon, tautan, LAJUR, bukti=bukti)
        hitung["baru" if baru else "sudah_ada"] += 1
    return hitung


# --- audit sitemap: halaman suntikan sering didaftarkan sendiri ke sitemap agar cepat terindeks ---
LOKASI_SITEMAP = ("/sitemap.xml", "/sitemap_index.xml", "/wp-sitemap.xml")   # lokasi baku, bukan tebakan jalur
RE_LOC = re.compile(r"<loc>\s*(?:<!\[CDATA\[)?\s*([^<\s\]]+)", re.I)
RE_PETA_ROBOTS = re.compile(r"^\s*sitemap:\s*(\S+)", re.I | re.M)
MAKS_PETA, MAKS_PER_INANG = 30, 20      # batas sopan; sisa temuan dicatat jumlahnya saja (etika 4: tanpa pemompaan)


def jalur_judol(tautan: str) -> list[str]:
    """Istilah judol / merek+angka di jalur dan kueri URL."""
    u = urlsplit(tautan)
    teks = re.sub(r"[^a-z0-9]+", " ", rapikan_unicode(unquote(f"{u.path} {u.query}")))
    return sorted(cocok("judol", teks) | set(RE_MEREK.findall(teks)))


def audit_sitemap(kon, peng, inang: str) -> dict:
    """Baca sitemap publik satu inang; simpan URL berjalur judol sebagai kandidat lajur 4."""
    dasar = f"https://{inang}"
    antre = [dasar + l for l in LOKASI_SITEMAP]
    try:
        r = peng.ambil(dasar + "/robots.txt", verifikasi=True)
        if r.status == 200:
            antre = RE_PETA_ROBOTS.findall(r.teks) + antre
    except OSError:
        pass
    dilihat, temuan = set(), {}
    while antre and len(dilihat) < MAKS_PETA:
        peta = antre.pop(0)
        if peta in dilihat or peta.endswith(".gz"):    # shortcut: sitemap .gz dilewati; tambah gzip bila sering muncul
            continue
        dilihat.add(peta)
        try:
            j = peng.ambil(peta)                        # mode jelajah: robots.txt dihormati
        except (OSError, Terlarang, ValueError):
            continue
        if j.status != 200:
            continue
        loc = RE_LOC.findall(j.teks)
        if "<sitemapindex" in j.teks[:2000].lower():
            antre += [l for l in loc if l not in dilihat]
            continue
        for l in loc:
            if (istilah := jalur_judol(l)) and not loket.periksa(l):
                temuan.setdefault(l, (peta, istilah))
    hasil = {"inang": inang, "peta": len(dilihat), "temuan": len(temuan), "baru": 0}
    for l, (peta, istilah) in list(temuan.items())[:MAKS_PER_INANG]:
        _, baru = loket.simpan_kandidat(kon, l, LAJUR, bukti={
            "sumber": "sitemap", "peta": peta, "istilah_jalur": istilah[:5], "total_temuan_inang": len(temuan)})
        hasil["baru"] += baru
    return hasil


def impor_pages(kon, data: list[dict]) -> dict:
    """Impor hasil panen GitHub Pages (pencarian kode). Tanpa saring judul: Juru Nilai yang memutuskan
    setelah halaman diambil. Bukti hanya fakta dari API: repo + jalur berkas + CNAME."""
    hitung = {"baru": 0, "sudah_ada": 0, "ditolak": 0}
    for h in data:
        if loket.periksa(h["url"]):
            hitung["ditolak"] += 1
            continue
        repo, _, jalur = h.get("title", "").partition(" ")
        _, baru = loket.simpan_kandidat(kon, h["url"], LAJUR, bukti={
            "sumber": "github-pages", "repo": repo, "berkas": jalur, "cname": h.get("cname"), "kueri": h.get("kueri")})
        hitung["baru" if baru else "sudah_ada"] += 1
    return hitung


def _utama(argv=None):
    ap = argparse.ArgumentParser(prog="python -m pukat.lajur.parasit")
    sub = ap.add_subparsers(dest="perintah", required=True)
    i = sub.add_parser("impor", help="impor berkas JSON hasil dork")
    i.add_argument("berkas", nargs="+")
    i.add_argument("--pages", action="store_true", help="berkas hasil panen GitHub Pages")
    sub.add_parser("dork", help="cetak daftar dork")
    sm = sub.add_parser("sitemap", help="audit sitemap publik inang")
    sm.add_argument("--inang", nargs="*", default=[])
    sm.add_argument("--berkas", help="berkas teks, satu inang per baris (mis. salinan manual arsip defacement)")
    sm.add_argument("--dari-basis", action="store_true", help="semua inang kandidat lajur 4 di basis data")
    a = ap.parse_args(argv)
    if a.perintah == "dork":
        print("\n".join(DORK))
        return
    kon = basis.buka()
    if a.perintah == "sitemap":
        from ..ambil import Pengambil
        inang = list(a.inang)
        if a.berkas:
            inang += [b.strip().split("/")[0] for b in open(a.berkas, encoding="utf-8") if b.strip() and not b.startswith("#")]
        if a.dari_basis:
            inang += [r[0].split("/")[0] for r in kon.execute("SELECT kanonik FROM kandidat WHERE lajur=?", (LAJUR,))]
        peng = Pengambil()
        for i in dict.fromkeys(x.lower().removeprefix("www.") for x in inang if x):
            print(audit_sitemap(kon, peng, i), flush=True)
        return
    for b in a.berkas:
        with open(b, encoding="utf-8") as f:
            data = json.load(f)
        print(b, impor_pages(kon, data) if a.pages else impor(kon, data))
    n = kon.execute("SELECT COUNT(*) FROM kandidat WHERE lajur=?", (LAJUR,)).fetchone()[0]
    print(f"kandidat lajur {LAJUR} di basis data: {n}")


if __name__ == "__main__":
    sys.exit(_utama())
