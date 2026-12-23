"""Basis data DEMO berisi data SINTETIS (domain .test), untuk mencoba dasbor tanpa memindai apa pun.

    python -m pukat.demo                  # tulis data/demo.db
    python -m pukat.papan --layani --basis data/demo.db
"""
import argparse
import random
from datetime import datetime, timedelta
from pathlib import Path

from . import basis, loket
from .basis import AKAR, sekarang

KATA = ["gacor", "maxwin", "slot", "toto", "rtp", "scatter", "jackpot", "mahjong", "zeus", "petir"]
OK = "Judol: istilah slot/RTP pada judul dan tombol daftar."
DEMO = AKAR / "data" / "demo.db"


def bangun(jalur: Path = DEMO, benih: int = 7) -> int:
    """Tulis ulang basis demo; kembalikan jumlah kandidat."""
    jalur.parent.mkdir(exist_ok=True)
    jalur.unlink(missing_ok=True)
    r, kon = random.Random(benih), basis.buka(jalur)
    nama = lambda i: f"{r.choice(KATA)}{r.choice(KATA)}{r.randint(1, 999)}-{i}.test"
    skor = lambda: round(min(0.99, max(0.05, r.betavariate(2.2, 1.6))), 3)

    def s(url, lajur, x=None, kat="judol", **b):
        if x is not None and x >= 0.8:
            b.setdefault("alasan_singkat", OK)
        b.setdefault("https", "tak_valid" if r.random() < 0.2 else "valid")
        loket.simpan_kandidat(kon, url, lajur, skor=x, kategori=(kat if x > 0.45 else "bukan") if x else None, bukti=b)

    for i in range(420):                                      # Lajur 1: nama dari log CT
        s(f"https://{nama(i)}/", 1, skor(), **({"tak_terbaca": {"sebab": "HTTP 403"}} if r.random() < 0.15 else {}))
    ladang = "jurnal.kampus-contoh.test/artikel/42"           # halaman suntikan + cermin yang ditautkannya
    s(f"https://{ladang}", 4, 0.93, sumber="dork")
    for i in range(48):
        mati = r.random() < 0.4
        s(f"https://{nama(1000 + i)}/", 3, None if mati else skor(), induk=ladang, sumber="cermin:tautan",
          **({"tak_terbaca": {"sebab": "galat jaringan"}} if mati else {}))
    for i in range(30):                                       # subdomain korban via Wayback
        s(f"https://{r.choice(KATA)}{i}.dinas-contoh.test/", 2, skor(), induk="dinas-contoh.test", sumber="wayback")
    for akun in ("bandar-satu", "bandar-dua"):                # akun -> repo -> halaman GitHub Pages ber-CNAME
        for j in range(9):
            sub = f"{r.choice(KATA)}{j}.sekolah-contoh.test"
            s(f"https://{sub}/", 4, round(r.uniform(0.82, 0.98), 3), sumber="github-pages", repo=f"{akun}/situs-{j}", cname=sub)
    for i in range(90):                                       # parasit lepas
        s(f"https://desa{i}.pemda-contoh.test/wp-content/{r.choice(KATA)}/", 4, skor(), sumber="dork")

    kini = datetime.fromisoformat(sekarang())
    with kon:                                                 # sebar waktu temuan pada 72 jam terakhir
        for (k,) in kon.execute("SELECT id FROM kandidat").fetchall():
            t = (kini - timedelta(minutes=r.betavariate(1.3, 2.5) * 72 * 60)).isoformat(timespec="seconds")
            kon.execute("UPDATE kandidat SET ditemukan_pada=?, hidup_terakhir=? WHERE id=?", (t, t, k))
        for sumber, mnt in (("ct:log-a.test", 2), ("ct:log-b.test", 25), ("ct:log-c.test", 300)):
            kon.execute("INSERT INTO kursor VALUES (?,?,?)", (sumber, str(r.randint(10**6, 10**8)),
                                                               (kini - timedelta(minutes=mnt)).isoformat(timespec="seconds")))
    for k in r.sample([b["id"] for b in loket.antrean_kirim(kon, 500)], 40):
        e = loket.catat_kirim(kon, k, "demo")
        loket.perbarui_status(kon, e, r.choices(["valid", "duplikat", "ditolak", "menunggu"], [6, 2, 1, 2])[0])
    n = kon.execute("SELECT COUNT(*) FROM kandidat").fetchone()[0]
    kon.close()
    return n


if __name__ == "__main__":
    ap = argparse.ArgumentParser(prog="python -m pukat.demo", description="Basis data demo SINTETIS")
    ap.add_argument("--basis", type=Path, default=DEMO)
    a = ap.parse_args()
    print(f"demo: {bangun(a.basis)} kandidat sintetis -> {a.basis}")
    print(f"jalankan: python -m pukat.papan --layani --basis {a.basis}")
