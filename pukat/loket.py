"""Loket: normalisasi, penyaring kelayakan, buku besar, antrean prioritas."""
import ipaddress
import json
import re
import sqlite3
from urllib.parse import urlsplit

from .basis import AMBANG, sekarang

AMBANG_KIRIM = AMBANG["kirim"]
AMBANG_TINJAU = AMBANG["tinjau"]
PANJANG_MAKS = 300
STATUS = ("menunggu", "valid", "duplikat", "ditolak")


def normalisasi(tautan: str) -> str:
    """Bentuk kanonik untuk pemeriksaan duplikat. Harus persis seperti panitia."""
    u = urlsplit(tautan.strip())
    inang = u.netloc.lower()
    if inang.startswith("www."):
        inang = inang[4:]
    jalur = u.path
    if jalur.endswith("/"):
        jalur = jalur[:-1]
    return inang + jalur          # kueri dan fragmen dibuang; jalur apa adanya


def periksa(tautan: str) -> str | None:
    """Alasan penolakan, atau None bila tautan layak dikirim."""
    tautan = tautan.strip()
    if len(tautan) > PANJANG_MAKS:
        return f"lebih dari {PANJANG_MAKS} karakter"
    u = urlsplit(tautan)
    if u.scheme.lower() not in ("http", "https"):
        return "skema bukan http/https"
    if "@" in u.netloc:
        return "ada nama pengguna/sandi"
    if ":" in u.netloc.rsplit("]", 1)[-1]:
        return "ada porta"
    inang = u.hostname or ""
    if not inang:
        return "inang kosong"
    try:
        ipaddress.ip_address(inang)
        return "alamat IP"
    except ValueError:
        pass
    # bentuk IP terselubung yang tetap dibaca peramban: 2130706433, 0x7f.1
    if all(re.fullmatch(r"\d+|0x[0-9a-f]*", label) for label in inang.split(".")):
        return "alamat IP"
    if inang == "localhost" or inang.endswith(".localhost"):
        return "localhost"
    return None


def simpan_kandidat(kon: sqlite3.Connection, tautan: str, lajur: int, skor=None,
                    kategori=None, alasan=None, bukti=None) -> tuple[int, bool]:
    """Simpan kandidat; kembalikan (id, baru). Kanonik yang sudah ada tidak ditimpa."""
    tolak = periksa(tautan)
    if tolak:
        raise ValueError(f"tautan tidak layak: {tolak}")
    tautan = tautan.strip()
    kanonik = normalisasi(tautan)
    with kon:
        kur = kon.execute(
            "INSERT OR IGNORE INTO kandidat (tautan, kanonik, lajur, skor, kategori, alasan,"
            " bukti_json, ditemukan_pada) VALUES (?,?,?,?,?,?,?,?)",
            (tautan, kanonik, lajur, skor, kategori, alasan,
             json.dumps(bukti, ensure_ascii=False) if bukti is not None else None, sekarang()))
    if kur.rowcount:
        return kur.lastrowid, True
    return kon.execute("SELECT id FROM kandidat WHERE kanonik=?", (kanonik,)).fetchone()[0], False


# Kandidat yang sudah pernah kita kirim (apa pun statusnya) tidak masuk antrean lagi:
# Duplikat berarti tautan dipegang tim lain; Ditolak berarti juri sudah menilai bukan.
_BELUM_DIKIRIM = "NOT EXISTS (SELECT 1 FROM entri e WHERE e.kandidat_id = k.id)"
# Lampiran A: Tak terbaca tidak masuk antrean kirim; alasan kosong berarti tidak dikirim
_LAYAK_KIRIM = ("json_extract(k.bukti_json, '$.tak_terbaca') IS NULL"
                " AND COALESCE(json_extract(k.bukti_json, '$.alasan_singkat'), '') <> ''")
# HTTPS sah dulu: entri yang tidak bisa dibuka di peramban juri berisiko Ditolak
_URUT = ("ORDER BY (COALESCE(json_extract(k.bukti_json, '$.https'), 'valid') = 'tak_valid'), "
         "k.skor DESC, COALESCE(k.hidup_terakhir, k.ditemukan_pada) DESC")


def antrean_kirim(kon, batas: int = 100) -> list[sqlite3.Row]:
    return kon.execute(
        f"SELECT k.* FROM kandidat k WHERE k.skor >= ? AND k.kategori != 'bukan'"
        f" AND {_BELUM_DIKIRIM} AND {_LAYAK_KIRIM} {_URUT} LIMIT ?", (AMBANG_KIRIM, batas)).fetchall()


def antrean_tinjau(kon, batas: int = 100) -> list[sqlite3.Row]:
    return kon.execute(
        f"SELECT k.* FROM kandidat k WHERE k.skor >= ? AND k.skor < ?"
        f" AND {_BELUM_DIKIRIM} {_URUT} LIMIT ?", (AMBANG_TINJAU, AMBANG_KIRIM, batas)).fetchall()


def catat_kirim(kon, kandidat_id: int, oleh: str) -> int:
    """Catat bahwa manusia sudah menekan Kirim. Menolak kiriman ganda."""
    if not oleh.strip():
        raise ValueError("dikirim_oleh wajib diisi")
    if kon.execute("SELECT 1 FROM entri WHERE kandidat_id=? AND status IN ('menunggu','valid')",
                   (kandidat_id,)).fetchone():
        raise ValueError("kandidat ini sudah memegang tautan; kirim ulang = Duplikat")
    with kon:
        return kon.execute(
            "INSERT INTO entri (kandidat_id, dikirim_pada, dikirim_oleh, status) VALUES (?,?,?,?)",
            (kandidat_id, sekarang(), oleh.strip(), "menunggu")).lastrowid


def perbarui_status(kon, entri_id: int, status: str, alasan_panitia: str | None = None) -> None:
    if status not in STATUS:
        raise ValueError(f"status tidak dikenal: {status}")
    with kon:
        if not kon.execute("UPDATE entri SET status=?, alasan_panitia=?, diperbarui_pada=? WHERE id=?",
                           (status, alasan_panitia, sekarang(), entri_id)).rowcount:
            raise KeyError(entri_id)


def teks_salin(baris) -> str:
    """Bentuk salin-tempel satu entri untuk formulir panitia: tautan, kategori, alasan, bukti."""
    b = json.loads(baris["bukti_json"] or "{}")
    tautan = baris["tautan"]
    if b.get("https") == "valid" and tautan.startswith("http://"):
        tautan = "https://" + tautan[7:]          # kirim bentuk yang terbuka di peramban juri
    peringatan = "\nPERINGATAN: HTTPS tidak sah; buka manual di peramban sebelum kirim" if b.get("https") == "tak_valid" else ""
    return (f"{tautan}\n"
            f"Kategori: {baris['kategori']} | Alasan: {b.get('alasan_singkat') or '-'}\n"
            f"Diambil {b.get('diambil_pada', '-')} WIB | SHA-256 HTML {b.get('hash_html', '-')} | PUKAT lajur {baris['lajur']}"
            f"{peringatan}")


def _utama(argv=None):
    import argparse
    from . import basis
    ap = argparse.ArgumentParser(prog="python -m pukat.loket", description="Antrean kirim siap salin")
    ap.add_argument("--antrean", type=int, default=20, metavar="N", help="tampilkan N entri teratas")
    a = ap.parse_args(argv)
    kon = basis.buka()
    baris = antrean_kirim(kon, a.antrean)
    for i, r in enumerate(baris, 1):
        print(f"[{i}] skor {r['skor']:.2f}\n{teks_salin(r)}\n")
    print(f"{len(baris)} entri ditampilkan. Manusia yang menekan Kirim; catat dengan catat_kirim() setelahnya.")


if __name__ == "__main__":
    _utama()
