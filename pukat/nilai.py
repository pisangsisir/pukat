"""Juru Nilai tingkat aturan: deterministik, murah, alasan terbaca manusia.

Tingkat AI (zona ragu 0,45–0,80) menyusul di langkah 8.
"""
import argparse
import csv
import hashlib
import json
import re
import sys
import unicodedata
from urllib.parse import unquote
from functools import lru_cache
from html.parser import HTMLParser
from urllib.parse import urlsplit

from .basis import AKAR, AMBANG
from .loket import AMBANG_KIRIM, AMBANG_TINJAU

FOLDER_LEKSIKON = AKAR / "leksikon"
BATAS_TEKS = 5 * 1024 * 1024   # = BATAS_BADAN ambil.py; halaman judol sering punya <head> raksasa

# Bobot dirancang agar >= 0,80 butuh beberapa sinyal bebas sekaligus, bukan satu sinyal kuat.
BOBOT = {
    "judul_1": 0.20, "judul_2": 0.30,     # istilah di <title>/<meta>
    "judul_4": 0.40,                      # >= 4 istilah berbeda: halaman pintu bertemplat toko (judul kuat, isi tipis); 28 Nov
    "isi_2": 0.15, "isi_5": 0.25,         # jumlah istilah berbeda di teks terlihat
    "rtp": 0.15,                          # RTP live / pola gacor
    "setor": 0.15,                        # deposit/withdraw + bank/dompet digital
    "kontak": 0.10,                       # wa.me / t.me
    "tombol": 0.10,                       # tombol daftar/masuk
    "domain": 0.10,                       # istilah di nama domain
    "merek": 0.10,                        # merek+angka di judul (SLOT88), hanya bila ada istilah judol
    "sembunyi": 0.15,                     # istilah judol di blok tersembunyi CSS (ciri suntikan)
    "berita": -0.40,                      # halaman tentang judol, bukan situs judol
}

RE_RTP = re.compile(r"\brtp\b|\bpola (?:gacor|main|slot)\b")
RE_SETOR = re.compile(r"\b(?:deposit|depo|withdraw|wd|min(?:imal)? depo)\b")
RE_BANK = re.compile(r"\b(?:bca|bri|bni|mandiri|cimb|danamon|dana|ovo|gopay|linkaja|shopeepay|qris|pulsa)\b")
RE_KONTAK = re.compile(r"(?:wa\.me|api\.whatsapp\.com|whatsapp\.com/send|t\.me|telegram\.me)/", re.I)
RE_TOMBOL = re.compile(r"^\s*(?:daftar|masuk|login|register|daftar sekarang|login sekarang)\b", re.I)
RE_BERITA = re.compile(r"\b(?:berita|kominfo|komdigi|pemberantasan|satgas|ditangkap|tersangka|polisi|"
                       r"polda|polres|diblokir|pemblokiran|bahaya judi|kecanduan|wartawan|redaksi)\b")
RE_SEMBUNYI = re.compile(r"display\s*:\s*none|visibility\s*:\s*hidden|opacity\s*:\s*0(?:\.0*)?\s*(?:;|$)|"
                         r"font-size\s*:\s*0(?:px)?\s*(?:;|$)|(?:left|top)\s*:\s*-\d{3,}")
_KOSONG = {"img", "br", "hr", "input", "meta", "link", "source", "wbr", "area", "base", "col", "embed"}
RE_CEK_UA = re.compile(r"navigator\.userAgent[^;]{0,200}?(?:googlebot|bingbot|bot|crawl|spider|slurp)|"
                       r"(?:googlebot|bingbot|crawl|spider)[^;]{0,200}?navigator\.userAgent", re.I | re.S)
RE_SUNTIK = re.compile(r"document\.write|innerHTML|insertAdjacentHTML|<iframe|createElement\(\s*['\"]iframe|"
                       r"location\.(?:href|replace)", re.I)
RE_URL = re.compile(r"https?://[^\s\"'<>()\\]+", re.I)
# Penanda sasaran Indonesia: kata fungsi bahasa Indonesia + rupiah + metode bayar lokal
RE_ID = re.compile(r"\b(?:yang|dengan|untuk|dari|terpercaya|daftar|sekarang|mudah|resmi|rupiah|idr|qris|"
                   r"dana|ovo|gopay|bca|bri|bni|mandiri|indonesia|terbaik|hari ini)\b")
MIN_PENANDA_ID = AMBANG["penanda_id"]
RE_ANGKA_PANJANG = re.compile(r"\d(?:[\s.-]?\d){7,}")
# Nama merek judol: kata + angka "hoki" (SLOT88, SAKTI77, RAJA99, GARUDA138, IDAMANTOTO4D)
RE_MEREK = re.compile(r"\b[a-z]{3,14}(?:88|77|99|138|168|189|212|303|365|777|787|888|4d|123|69|55|33|128|388|889)\b")
RE_TAK_TERLIHAT = re.compile("[​-‏‪-‮⁠-⁤﻿­]")
# Huruf Kiril/Yunani yang mirip Latin, dipakai untuk mengelabui penyaring
_MIRIP = str.maketrans("авсеһіјкмнорѕтухԁɡӏαβεικνορτυχω",
                       "abcehijkmhopstyxdglabeikvoptuxw")


def rapikan_unicode(teks: str) -> str:
    """Huruf hias, huruf mirip, dan karakter tak terlihat -> huruf Latin kecil biasa."""
    teks = unicodedata.normalize("NFKC", teks)
    teks = RE_TAK_TERLIHAT.sub("", teks).lower().translate(_MIRIP)
    return "".join(c for c in unicodedata.normalize("NFKD", teks) if not unicodedata.combining(c))


@lru_cache(maxsize=None)
def muat_leksikon(nama: str) -> tuple[str, ...]:
    baris = (FOLDER_LEKSIKON / f"{nama}.txt").read_text(encoding="utf-8").splitlines()
    return tuple(sorted({b.strip().lower() for b in baris if b.strip() and not b.startswith("#")}))


@lru_cache(maxsize=None)
def _pola(nama: str) -> re.Pattern | None:
    istilah = muat_leksikon(nama)
    if not istilah:
        return None
    return re.compile(r"\b(?:" + "|".join(re.escape(i) for i in sorted(istilah, key=len, reverse=True)) + r")\b")


def cocok(nama: str, teks: str) -> set[str]:
    p = _pola(nama)
    return set(p.findall(teks)) if p else set()


def samarkan(teks: str) -> str:
    """Nomor rekening/telepon: tampilkan 4 digit terakhir saja (etika butir 5)."""
    def ganti(m):
        digit = re.sub(r"\D", "", m.group())
        return "•" * (len(digit) - 4) + digit[-4:]
    return RE_ANGKA_PANJANG.sub(ganti, teks)


class _Pengurai(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.judul, self.meta, self.teks, self.tautan, self.tombol = [], [], [], [], []
        self._lewati = 0
        self._di_judul = False
        self._di_tombol = 0
        self.tersembunyi, self.iframe_sembunyi, self.skrip = [], [], []
        self._di_skrip = False
        self._sembunyi = []      # tumpukan nama tag yang disembunyikan lewat CSS

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        gaya = (a.get("style") or "").lower()
        if tag == "iframe" and (RE_SEMBUNYI.search(gaya) or a.get("width") == "0" or a.get("height") == "0"):
            self.iframe_sembunyi.append(a.get("src") or "")
        elif tag not in _KOSONG and (RE_SEMBUNYI.search(gaya) or "hidden" in a):
            self._sembunyi.append(tag)
            self.tersembunyi.append("")
        if tag in ("script", "style", "noscript", "template"):
            self._lewati += 1
            self._di_skrip = tag == "script"
            if self._di_skrip:
                self.skrip.append("")
        elif tag == "title":
            self._di_judul = True
        elif tag == "meta" and (a.get("name") or a.get("property") or "").lower() in (
                "description", "keywords", "og:title", "og:description", "twitter:title"):
            self.meta.append(a.get("content") or "")
        elif tag in ("a", "button"):
            self._di_tombol += 1
            self.tombol.append("")
            if a.get("href"):
                self.tautan.append(a["href"])

    def handle_endtag(self, tag):
        # shortcut: tag sejenis bersarang di dalam blok tersembunyi menutupnya lebih awal; cukup untuk suntikan
        if self._sembunyi and self._sembunyi[-1] == tag:
            self._sembunyi.pop()
        if tag in ("script", "style", "noscript", "template") and self._lewati:
            self._lewati -= 1
        elif tag == "title":
            self._di_judul = False
        elif tag in ("a", "button") and self._di_tombol:
            self._di_tombol -= 1

    def handle_data(self, data):
        if self._lewati:
            if self._di_skrip and self.skrip:
                self.skrip[-1] += data
            return
        if self._di_judul:
            self.judul.append(data)
        else:
            self.teks.append(data)
        if self._di_tombol and self.tombol:
            self.tombol[-1] += data
        if self._sembunyi and self.tersembunyi:
            self.tersembunyi[-1] += " " + data


def _rapikan(potongan) -> str:
    return re.sub(r"\s+", " ", " ".join(potongan)).strip()


def cloaking_skrip(skrip: list[str]) -> list[str]:
    """URL muatan dari skrip yang menyajikan konten khusus perayap (cloaking sisi klien).

    Contoh nyata: if(/Googlebot/i.test(navigator.userAgent)) document.write("<iframe src=...slot88.txt>")
    Dideteksi dari HTML yang diterima pengunjung biasa; PUKAT tidak menyamar sebagai Googlebot.
    """
    muatan = []
    for s in skrip:
        if RE_CEK_UA.search(s) and RE_SUNTIK.search(s):
            muatan += RE_URL.findall(unquote(s))
    return sorted(set(muatan))


def urai(html: str) -> dict:
    p = _Pengurai()
    try:
        p.feed(html[:BATAS_TEKS])
        p.close()
    except Exception:   # HTML rusak: pakai apa yang sudah terurai
        pass
    return {"judul": _rapikan(p.judul), "meta": _rapikan(p.meta), "teks": _rapikan(p.teks),
            "tautan": p.tautan, "tombol": [_rapikan([t]) for t in p.tombol if t.strip()],
            "tersembunyi": _rapikan(p.tersembunyi), "iframe_sembunyi": p.iframe_sembunyi,
            "skrip": p.skrip}


def nilai(tautan: str, html: str, lajur: int | None = None) -> dict:
    """Putusan tingkat aturan: {tautan, skor, kategori, alasan, bukti}."""
    h = urai(html)
    kepala = rapikan_unicode(f"{h['judul']} {h['meta']}")
    isi = rapikan_unicode(h["teks"])
    inang = (urlsplit(tautan).hostname or "").lower()
    skor, alasan = 0.0, []

    def tambah(kunci, ket):
        nonlocal skor
        skor = round(skor + BOBOT[kunci], 2)   # tanpa pembulatan 0,2+0,25+0,15+0,1+0,1 = 0,7999... lolos ambang
        alasan.append(f"{ket} ({BOBOT[kunci]:+.2f})")

    j_kepala = cocok("judol", kepala)
    if len(j_kepala) >= 4:
        tambah("judul_4", f"judul/meta: {', '.join(sorted(j_kepala)[:5])}")
    elif len(j_kepala) >= 2:
        tambah("judul_2", f"judul/meta: {', '.join(sorted(j_kepala)[:5])}")
    elif j_kepala:
        tambah("judul_1", f"judul/meta: {', '.join(j_kepala)}")

    j_isi = cocok("judol", isi)
    if len(j_isi) >= 5:
        tambah("isi_5", f"{len(j_isi)} istilah judol di isi")
    elif len(j_isi) >= 2:
        tambah("isi_2", f"{len(j_isi)} istilah judol di isi")

    merek = RE_MEREK.findall(kepala)
    if merek and j_kepala:
        tambah("merek", f"nama merek+angka di judul: {', '.join(sorted(set(merek))[:3])}")

    j_sembunyi = cocok("judol", rapikan_unicode(h["tersembunyi"]))
    if j_sembunyi or any(cocok("judol", rapikan_unicode(u)) for u in h["iframe_sembunyi"]):
        tambah("sembunyi", f"istilah judol di blok tersembunyi CSS: {', '.join(sorted(j_sembunyi)[:3]) or 'iframe'}")

    if RE_RTP.search(isi) or RE_RTP.search(kepala):
        tambah("rtp", "ada RTP/pola main")
    if RE_SETOR.search(isi) and RE_BANK.search(isi):
        tambah("setor", "deposit/withdraw lewat bank/dompet digital")
    if any(RE_KONTAK.search(t) for t in h["tautan"]):
        tambah("kontak", "tautan WhatsApp/Telegram")
    if any(RE_TOMBOL.match(t) for t in h["tombol"]):
        tambah("tombol", "tombol daftar/masuk")

    akar = [i for i in muat_leksikon("judol") + muat_leksikon("merek") if len(i) >= 4 and " " not in i]
    di_domain = sorted({i for i in akar if i in inang.replace("-", "")})
    if di_domain:
        tambah("domain", f"nama domain memuat {', '.join(di_domain[:3])}")

    berita = set(RE_BERITA.findall(isi))
    if len(berita) >= 2:
        tambah("berita", f"konteks berita/penindakan: {', '.join(sorted(berita)[:4])}")

    muatan = cloaking_skrip(h["skrip"])
    if not (j_kepala or j_isi or di_domain):
        # tombol, WA, dan bank ada di toko biasa; tanpa istilah judol jangan sampai zona ragu
        skor = min(skor, AMBANG_TINJAU - 0.05)
        alasan.append("tak ada istilah judol (skor dibatasi)")

    if muatan:
        # halaman induk tampil bersih bagi juri -> tinjau manusia; yang layak kirim adalah URL muatannya
        skor = max(skor, 0.5)
        alasan.append(f"cloaking: skrip menyajikan konten khusus perayap dari {', '.join(muatan[:2])}")

    penanda_id = len(set(RE_ID.findall(f"{kepala} {isi}")))
    if skor >= AMBANG_KIRIM and penanda_id < MIN_PENANDA_ID:
        # lomba: web ilegal di Indonesia; judol asing ditahan di tinjau sampai panitia menjawab
        skor = AMBANG_KIRIM - 0.01
        alasan.append(f"sasaran Indonesia lemah ({penanda_id} penanda bahasa/pembayaran)")

    p_semua = cocok("pinjol", f"{kepala} {isi}")
    skor = round(min(1.0, max(0.0, skor)), 2)
    if skor < AMBANG_TINJAU and len(p_semua) >= 3 and len(berita) < 2:
        # shortcut: pinjol hanya dari jumlah istilah, ditahan di zona tinjau sampai panitia
        # menjawab soal cakupan tema; penipuan menunggu tingkat AI (langkah 8)
        skor = round(min(AMBANG_KIRIM - 0.01, 0.25 + 0.1 * len(p_semua)), 2)
        alasan = [f"{len(p_semua)} istilah pinjol: {', '.join(sorted(p_semua)[:5])}"]
        kategori = "pinjol"
    else:
        kategori = "judol" if skor >= AMBANG_TINJAU else "bukan"

    # satu kalimat untuk juri, hanya dari sinyal positif yang benar-benar ditemukan
    positif = [re.sub(r" \([+-]\d+\.\d\d\)$", "", x) for x in alasan if "(+" in x][:3]
    singkat = f"{kategori.capitalize()}: {'; '.join(positif)}." if positif and kategori != "bukan" else ""
    return {
        "tautan": tautan, "skor": skor, "kategori": kategori, "lajur": lajur,
        "alasan": "; ".join(alasan) or "tak ada sinyal",
        "bukti": {"judul": samarkan(h["judul"][:200]), "cuplikan": samarkan(h["teks"][:500]),
                  "muatan_cloaking": muatan, "penanda_id": penanda_id, "alasan_singkat": singkat},
    }


# --- evaluasi presisi -----------------------------------------------------
def evaluasi(baris) -> dict:
    """baris: iterable (label, putusan). Positif = skor >= AMBANG_KIRIM. Benar = label bukan 'bukan'."""
    tp = fp = fn = tn = 0
    salah = []
    for label, p in baris:
        positif, benar = p["skor"] >= AMBANG_KIRIM, label != "bukan"
        tp += positif and benar
        fp += positif and not benar
        fn += benar and not positif
        tn += not positif and not benar
        if positif != benar:
            salah.append((label, p))
    return {"tp": tp, "fp": fp, "fn": fn, "tn": tn,
            "presisi": tp / (tp + fp) if tp + fp else None,
            "cakupan": tp / (tp + fn) if tp + fn else None, "salah": salah}


def _cek_https(peng, tautan_http: str) -> str:
    """'valid' bila versi https:// terambil dengan sertifikat sah, selain itu 'tak_valid'."""
    try:
        j = peng.ambil("https://" + tautan_http.split("://", 1)[1], verifikasi=True)
        return "valid" if j.status < 400 else "tak_valid"
    except OSError:      # termasuk ssl.SSLError: sertifikat tidak cocok/kedaluwarsa
        return "tak_valid"


def nilai_kandidat(kon, peng, kandidat_id: int) -> dict:
    """Ambil halaman kandidat, simpan putusan ke basis data, dan umpankan muatan cloaking ke Loket."""
    from . import loket
    from .basis import sekarang
    k = kon.execute("SELECT tautan, kanonik, lajur, bukti_json FROM kandidat WHERE id=?", (kandidat_id,)).fetchone()
    lama = json.loads(k["bukti_json"] or "{}")

    def tak_terbaca(sebab, pada):
        # Tak terbaca: tidak masuk antrean kirim, tidak dibuang; skor lama dibiarkan apa adanya
        lama["tak_terbaca"] = {"sebab": sebab, "pada": pada}
        with kon:
            kon.execute("UPDATE kandidat SET bukti_json=? WHERE id=?", (json.dumps(lama, ensure_ascii=False), kandidat_id))
        return {"kanonik": k["kanonik"], "status": "tak terbaca", "sebab": sebab, "skor": None, "muatan_baru": 0}

    try:
        j = peng.ambil(k["tautan"], verifikasi=True)
    except OSError as e:
        return tak_terbaca(f"galat jaringan: {type(e).__name__}", sekarang())
    if j.status >= 400:
        return tak_terbaca(f"HTTP {j.status}", j.diambil_pada)
    p = nilai(j.tautan, j.teks, lajur=k["lajur"])
    lama.pop("tak_terbaca", None)
    # Peramban modern memaksa HTTPS; subdomain bajakan sering hanya hidup lewat HTTP (diukur 28 Nov: 33 dari 60 antrean)
    https = "valid" if j.tautan.lower().startswith("https://") else _cek_https(peng, j.tautan)
    bukti = {**lama, **p["bukti"], "status_http": j.status, "tautan_akhir": j.tautan,
             "diambil_pada": j.diambil_pada, "hash_html": hashlib.sha256(j.badan).hexdigest(),
             "ua": getattr(peng, "ua", None), "https": https}
    with kon:   # hidup_terakhir = saat halaman benar-benar terambil, bukan saat dinilai ulang dari cache
        kon.execute("UPDATE kandidat SET skor=?, kategori=?, alasan=?, bukti_json=?, hidup_terakhir=? WHERE id=?",
                    (p["skor"], p["kategori"], p["alasan"], json.dumps(bukti, ensure_ascii=False), j.diambil_pada, kandidat_id))
    baru = 0
    for m in p["bukti"]["muatan_cloaking"]:
        if not loket.periksa(m):
            baru += loket.simpan_kandidat(kon, m, k["lajur"], bukti={"sumber": "muatan cloaking", "induk": k["kanonik"]})[1]
    return {"kanonik": k["kanonik"], "status": j.status, "skor": p["skor"], "muatan_baru": baru}


def _utama(argv=None):
    ap = argparse.ArgumentParser(prog="python -m pukat.nilai", description="Juru Nilai tingkat aturan")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--tautan", help="nilai satu tautan")
    g.add_argument("--uji", metavar="CSV", help="ukur presisi pada CSV berkolom tautan,label")
    g.add_argument("--basis", action="store_true", help="nilai kandidat di basis data yang belum berskor")
    ap.add_argument("--lajur", type=int, help="dengan --basis: hanya lajur ini")
    ap.add_argument("--coba-ulang", action="store_true", help="dengan --basis: ikut ambil ulang yang Tak terbaca")
    a = ap.parse_args(argv)

    if a.uji:
        with open(a.uji, newline="", encoding="utf-8") as f:
            data = [(r["label"].strip().lower(), r["tautan"].strip())
                    for r in csv.DictReader(f) if (r.get("tautan") or "").strip()]
        if not data:
            sys.exit(f"{a.uji} belum berisi data. Isi baris: tautan,label,catatan "
                     "(label: judol | pinjol | penipuan | bukan)")

    from .ambil import Pengambil
    try:
        peng = Pengambil()
    except RuntimeError as e:
        sys.exit(str(e))

    def ambil_nilai(t):
        j = peng.ambil(t, verifikasi=True)
        if j.status >= 400:
            raise OSError(f"HTTP {j.status}")   # mati/diblokir: bukan bahan ukur presisi
        return nilai(j.tautan, j.teks)

    if a.basis:
        from . import basis
        kon = basis.buka()
        n, dicoba = 0, set()
        sql = ("SELECT id FROM kandidat WHERE skor IS NULL" + (" AND lajur=?" if a.lajur else "")
               + ("" if a.coba_ulang else " AND json_extract(bukti_json, '$.tak_terbaca') IS NULL") + " ORDER BY id")
        while True:   # muatan cloaking yang baru masuk ikut dinilai pada putaran berikutnya
            ids = [r[0] for r in kon.execute(sql, (a.lajur,) if a.lajur else ()) if r[0] not in dicoba]
            if not ids:
                break
            dicoba |= set(ids)
            for i in ids:
                try:
                    r = nilai_kandidat(kon, peng, i)
                except Exception as e:
                    r = {"id": i, "galat": str(e)[:80]}
                n += 1
                print(r, flush=True)
        print(f"dinilai: {n}")
        return

    if a.tautan:
        p = ambil_nilai(a.tautan)
        print(f"{p['skor']:.2f}  {p['kategori']}\n{p['alasan']}\njudul: {p['bukti']['judul']}")
        return

    hasil, gagal = [], 0
    for label, t in data:
        try:
            hasil.append((label, ambil_nilai(t)))
        except Exception as e:
            gagal += 1
            print(f"gagal ambil {t}: {e}", file=sys.stderr)
    e = evaluasi(hasil)
    pres = f"{e['presisi']:.2f}" if e["presisi"] is not None else "n/a"
    cak = f"{e['cakupan']:.2f}" if e["cakupan"] is not None else "n/a"
    print(f"sampel: {len(hasil)} dari {len(data)} (gagal ambil {gagal})")
    print(f"presisi @>= {AMBANG_KIRIM}: {pres}  ({e['tp']} dari {e['tp'] + e['fp']})")
    print(f"cakupan: {cak}  ({e['tp']} dari {e['tp'] + e['fn']})")
    for label, p in e["salah"]:
        print(f"  SALAH label={label} skor={p['skor']:.2f} {p['tautan']}\n        {p['alasan']}")


if __name__ == "__main__":
    _utama()
