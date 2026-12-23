"""Lajur 1 — Arus Sertifikat: sadap log Certificate Transparency (RFC 6962) langsung.

crt.sh tidak dipakai: robots.txt-nya `Disallow: /`. Log dibaca lewat API RFC 6962
(get-sth, get-entries) melalui ambil.py, jadi batas laju 1 req/dtk/log dan robots.txt berlaku.
Kursor per log disimpan di tabel `kursor`; proses aman dihentikan dan dilanjutkan.

    python -m pukat.lajur.arus --putaran 60
"""
import argparse
import base64
import fcntl
import json
import re
import time

from .. import basis, loket
from ..nilai import RE_MEREK, muat_leksikon, rapikan_unicode

LAJUR = 1
# Log RFC 6962 yang usable per 27 Nov 2026 dan robots.txt-nya mengizinkan (Cloudflare: robots 403 -> dilewati)
LOG_BAWAAN = (
    "https://elephant2026h2.ct.sectigo.com/",
    "https://tiger2026h2.ct.sectigo.com/",
    "https://wyvern.ct.digicert.com/2026h2/",
    "https://sphinx.ct.digicert.com/2026h2/",
)
# Log static-ct dengan ekstensi "names tiles" (JSON per baris, 256 entri/tile), diukur 28 Nov:
# Sycamore ±16 entri/dtk, Tuscolo ±22 -> 1 tile per 11-16 dtk, jadi 100% isi log terbaca pada laju sopan
LOG_TILED = (
    "https://mon.sycamore.ct.letsencrypt.org/2026h2/",
    "https://mon.willow.ct.letsencrypt.org/2026h2/",
    "https://tuscolo2026h2.skylight.geomys.org/",
)
MAKS_TILE_TERTINGGAL = 200  # ±50 menit; lebih dari ini -> lompat ke depan (utamakan kesegaran)
UKURAN_AMBIL = 256          # entri per get-entries; log boleh mengembalikan lebih sedikit
MAKS_TERTINGGAL = 50_000    # lebih dari ini di belakang ekor -> lompat ke depan (utamakan kesegaran)
AMBANG_SIMPAN = basis.AMBANG["simpan_ct"]   # skor nama minimum untuk disimpan sebagai kandidat
TLD_MURAH = {"xyz", "top", "site", "online", "vip", "icu", "shop", "store", "live", "fun", "cc", "lol",
             "pro", "club", "win", "bet", "asia", "click", "link", "life", "world", "me", "co", "biz", "info"}
OID_SAN = b"\x06\x03\x55\x1d\x11"


# --- DER minimal: cukup untuk mengambil dNSName dari SubjectAltName ----------
def _tlv(b: bytes, i: int) -> tuple[int, int, int]:
    """(tag, awal_nilai, akhir_nilai) elemen DER di posisi i."""
    tag, n = b[i], b[i + 1]
    i += 2
    if n & 0x80:
        k = n & 0x7F
        n = int.from_bytes(b[i:i + k], "big")
        i += k
    return tag, i, i + n


def _anak(b: bytes, awal: int, akhir: int):
    i = awal
    while i < akhir:
        tag, a, z = _tlv(b, i)
        yield tag, a, z
        i = z


def _nama_san(tbs: bytes) -> list[str]:
    _, a, z = _tlv(tbs, 0)                      # SEQUENCE TBSCertificate
    for tag, ea, ez in _anak(tbs, a, z):
        if tag != 0xA3:                         # [3] extensions
            continue
        _, sa, sz = _tlv(tbs, ea)               # SEQUENCE OF Extension
        for _, xa, xz in _anak(tbs, sa, sz):
            if tbs[xa:xa + len(OID_SAN)] != OID_SAN:
                continue
            for t, va, vz in _anak(tbs, xa, xz):
                if t == 0x04:                   # OCTET STRING berisi GeneralNames
                    _, ga, gz = _tlv(tbs, va)
                    return [tbs[na:nz].decode("ascii", "replace").lower()
                            for t2, na, nz in _anak(tbs, ga, gz) if t2 == 0x82]   # [2] dNSName
    return []


def nama_dari_entri(leaf_input_b64: str) -> list[str]:
    """Nama domain di SAN dari satu MerkleTreeLeaf (sertifikat x509 maupun precert)."""
    leaf = base64.b64decode(leaf_input_b64)
    jenis = int.from_bytes(leaf[10:12], "big")
    try:
        if jenis == 0:                          # x509_entry: Certificate -> TBSCertificate
            n = int.from_bytes(leaf[12:15], "big")
            sert = leaf[15:15 + n]
            _, a, _ = _tlv(sert, 0)
            _, ta, tz = _tlv(sert, a)
            tbs = sert[a:tz]
        elif jenis == 1:                        # precert_entry: issuer_key_hash(32) + TBSCertificate
            n = int.from_bytes(leaf[44:47], "big")
            tbs = leaf[47:47 + n]
        else:
            return []
        return _nama_san(tbs)
    except (IndexError, ValueError):
        return []


# --- skor nama inang (pola phishing_catcher, disetel untuk judol) ------------
def skor_nama(inang: str) -> tuple[float, list[str]]:
    h = rapikan_unicode(inang.lstrip("*.")).rstrip(".")
    badan, _, tld = h.rpartition(".")
    datar = re.sub(r"[^a-z0-9]", "", badan)
    skor, alasan = 0.0, []
    istilah = sorted({i.replace(" ", "") for i in muat_leksikon("judol")
                      if len(i.replace(" ", "")) >= 4 and i.replace(" ", "") in datar})
    if istilah:
        skor += 0.4 + 0.1 * min(len(istilah) - 1, 2)
        alasan.append(f"istilah judol: {', '.join(istilah[:3])}")
    if any(RE_MEREK.fullmatch(lab) for lab in re.split(r"[.-]", badan)):
        skor += 0.4
        alasan.append("label merek+angka")
    akar = [m for m in muat_leksikon("merek") if m in datar]
    if akar:
        skor += 0.3
        alasan.append(f"akar merek: {', '.join(akar[:3])}")
    if tld in TLD_MURAH:
        skor += 0.1
        alasan.append(f"TLD murah .{tld}")
    return round(min(1.0, skor), 2), alasan


# --- penyadap ----------------------------------------------------------------
def _json(peng, tautan: str):
    j = peng.ambil(tautan, segar=True, cache=False)
    if j.status != 200:
        raise OSError(f"HTTP {j.status} dari {tautan}")
    return json.loads(j.teks)


def baca_kursor(kon, sumber: str) -> int | None:
    r = kon.execute("SELECT posisi FROM kursor WHERE sumber=?", (sumber,)).fetchone()
    return int(r[0]) if r else None


def tulis_kursor(kon, sumber: str, posisi: int) -> None:
    with kon:
        kon.execute("INSERT INTO kursor (sumber, posisi, diperbarui_pada) VALUES (?,?,?) "
                    "ON CONFLICT(sumber) DO UPDATE SET posisi=excluded.posisi, diperbarui_pada=excluded.diperbarui_pada",
                    (sumber, str(posisi), basis.sekarang()))


def _simpan_nama(kon, nama_nama, log: str, indeks: int, hasil: dict) -> None:
    """Saring nama dari satu entri CT; simpan yang lolos skor nama sebagai kandidat lajur 1."""
    for nama in {n.lower().lstrip("*.") for n in nama_nama}:
        hasil["nama"] += 1
        skor, alasan = skor_nama(nama)
        tautan = f"https://{nama}/"
        if skor < AMBANG_SIMPAN or loket.periksa(tautan):
            continue
        _, baru = loket.simpan_kandidat(kon, tautan, LAJUR, bukti={
            "sumber": "ct", "log": log, "indeks": indeks, "skor_nama": skor, "alasan_nama": "; ".join(alasan)})
        hasil["baru"] += baru


def jalur_tile(n: int) -> str:
    """Indeks tile -> jalur static-ct: 1234067 -> x001/x234/067."""
    kelompok = []
    while True:
        kelompok.insert(0, f"{n % 1000:03d}")
        n //= 1000
        if not n:
            break
    return "/".join(["x" + k for k in kelompok[:-1]] + kelompok[-1:])


def sadap_tiled(kon, peng, log: str) -> dict:
    """Satu putaran pada satu log static-ct: baca satu names tile penuh berikutnya."""
    log = log.rstrip("/") + "/"
    sumber = f"ct-tiled:{log}"
    j = peng.ambil(log + "checkpoint", segar=True, cache=False)
    if j.status != 200:
        raise OSError(f"HTTP {j.status} dari {log}checkpoint")
    penuh = int(j.teks.splitlines()[1]) // 256        # baris 2 checkpoint = ukuran pohon; hanya tile penuh dibaca
    n = baca_kursor(kon, sumber)
    lompat = 0
    if n is None:
        n = max(0, penuh - 1)                          # kali pertama: tile penuh terakhir
    elif penuh - n > MAKS_TILE_TERTINGGAL:
        lompat, n = (penuh - 1 - n) * 256, penuh - 1
    hasil = {"log": log, "tile": n, "entri": 0, "nama": 0, "baru": 0, "dilompati": lompat}
    if n >= penuh:
        return hasil
    t = peng.ambil(f"{log}tile/names/{jalur_tile(n)}", segar=True, cache=False)
    if t.status != 200:
        raise OSError(f"HTTP {t.status} dari names tile {n}")
    baris = [json.loads(b) for b in t.teks.splitlines() if b.strip()]
    for k, e in enumerate(baris):
        _simpan_nama(kon, e.get("DNS") or [], log, n * 256 + k, hasil)
    hasil["entri"] = len(baris)
    tulis_kursor(kon, sumber, n + 1)                   # simpan setelah tile tersimpan
    return hasil


def sadap_log(kon, peng, log: str, ukuran: int = UKURAN_AMBIL) -> dict:
    """Satu putaran pada satu log. Kembalikan ringkasan."""
    log = log.rstrip("/") + "/"
    sumber = f"ct:{log}"
    ukuran_pohon = int(_json(peng, log + "ct/v1/get-sth")["tree_size"])
    mulai = baca_kursor(kon, sumber)
    lompat = 0
    if mulai is None:
        mulai = max(0, ukuran_pohon - ukuran)              # kali pertama: mulai dari ekor
    elif ukuran_pohon - mulai > MAKS_TERTINGGAL:
        lompat = ukuran_pohon - ukuran - mulai              # tertinggal: lompat ke depan, catat celahnya
        mulai = ukuran_pohon - ukuran
    hasil = {"log": log, "mulai": mulai, "entri": 0, "nama": 0, "baru": 0, "dilompati": lompat}
    if mulai >= ukuran_pohon:
        return hasil
    akhir = min(mulai + ukuran, ukuran_pohon) - 1
    entri = _json(peng, f"{log}ct/v1/get-entries?start={mulai}&end={akhir}").get("entries", [])
    for k, e in enumerate(entri):
        _simpan_nama(kon, nama_dari_entri(e["leaf_input"]), log, mulai + k, hasil)
    hasil["entri"] = len(entri)
    tulis_kursor(kon, sumber, mulai + len(entri))           # simpan setelah batch tersimpan
    return hasil


def _utama(argv=None):
    ap = argparse.ArgumentParser(prog="python -m pukat.lajur.arus")
    ap.add_argument("--putaran", type=int, default=1, help="jumlah putaran (0 = terus sampai Ctrl-C)")
    ap.add_argument("--log", action="append", help="URL log RFC 6962 (boleh berulang)")
    ap.add_argument("--tiled", action="append", help="awalan pemantauan log static-ct (boleh berulang)")
    a = ap.parse_args(argv)
    from ..ambil import Pengambil
    kunci = open(basis.AKAR / "data" / "arus.kunci", "w")
    try:
        # dua penyadap sekaligus = 2 req/dtk per log; batas laju ambil.py hanya berlaku di dalam satu proses
        fcntl.flock(kunci, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise SystemExit("penyadap CT lain sedang berjalan; hentikan dulu (batas 1 req/dtk per log)")
    peng, kon = Pengambil(), basis.buka()
    tugas = [(sadap_log, l) for l in (a.log or LOG_BAWAAN)] + [(sadap_tiled, l) for l in (a.tiled or LOG_TILED)]
    n = 0
    try:
        while a.putaran == 0 or n < a.putaran:
            for fungsi, l in tugas:
                try:
                    print(fungsi(kon, peng, l), flush=True)
                except (OSError, ValueError, KeyError, IndexError) as e:
                    print(f"lewati {l}: {e}", flush=True)
            n += 1
            time.sleep(1)
    except KeyboardInterrupt:
        print("dihentikan; kursor tersimpan")


if __name__ == "__main__":
    _utama()
