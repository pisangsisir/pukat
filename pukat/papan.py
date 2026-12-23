"""Papan Kita: satu-satunya sumber angka. Semua angka dibangkitkan dari basis data, tidak diketik tangan.

    python -m pukat.papan --laporan          # tulis data/hasil.json + ringkasan n dari N
    python -m pukat.papan --tulis-dokumen    # perbarui blok angka di BATASAN.md dari data/hasil.json
    python -m pukat.papan --layani           # Papan Kita hidup di http://127.0.0.1:8787 (baca-saja, lokal)
"""
import argparse
from pathlib import Path
import csv
import hashlib
import json
import os
import re
import sqlite3
import threading
import time
from collections import Counter
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import basis, loket
from .basis import AKAR, WIB, sekarang
from .loket import AMBANG_KIRIM, AMBANG_TINJAU

HASIL = AKAR / "data" / "hasil.json"
SAMPEL = AKAR / "data" / "sampel_lapor.csv"
KUNCI = AKAR / "data" / "sampel_lapor.kunci.json"
DOKUMEN = (AKAR / "BATASAN.md",)
MULAI, AKHIR = "<!-- angka:mulai (dibangkitkan papan.py; jangan disunting) -->", "<!-- angka:akhir -->"
POSITIF = {"judol", "pinjol", "penipuan"}

_TAK = "json_extract(bukti_json, '$.tak_terbaca') IS NOT NULL"
_LAYAK = ("json_extract(bukti_json, '$.tak_terbaca') IS NULL"
          " AND COALESCE(json_extract(bukti_json, '$.alasan_singkat'), '') <> ''")


def _praloket(kon, kolom: str) -> dict:
    """Sebaran kandidat per kelompok (lajur atau sumber)."""
    sql = f"""SELECT {kolom} AS k, COUNT(*) AS total,
        SUM(skor IS NOT NULL AND NOT ({_TAK})) AS dinilai,
        SUM(skor >= ? AND kategori != 'bukan' AND {_LAYAK}) AS antrean_kirim,
        SUM(skor >= ? AND skor < ? AND NOT ({_TAK})) AS tinjau,
        SUM(skor < ? AND NOT ({_TAK})) AS arsip,
        SUM({_TAK}) AS tak_terbaca,
        SUM(skor IS NULL AND NOT ({_TAK})) AS belum_terambil
        FROM kandidat GROUP BY k ORDER BY k"""
    return {str(r["k"]): {c: r[c] or 0 for c in r.keys() if c != "k"}
            for r in kon.execute(sql, (AMBANG_KIRIM, AMBANG_TINJAU, AMBANG_KIRIM, AMBANG_TINJAU))}


def _entri(kon) -> dict:
    """Metrik CLAUDE.md §5.3 dari buku besar pengiriman."""
    per_lajur = {}
    for r in kon.execute("""SELECT k.lajur, COUNT(*) n, SUM(e.status='valid') v, SUM(e.status='duplikat') d,
            SUM(e.status='ditolak') t, SUM(e.status='menunggu') m FROM entri e JOIN kandidat k ON k.id=e.kandidat_id
            GROUP BY k.lajur"""):
        v, d, t, n = r["v"] or 0, r["d"] or 0, r["t"] or 0, r["n"]
        per_lajur[str(r["lajur"])] = {
            "terkirim": n, "valid": v, "duplikat": d, "ditolak": t, "menunggu": r["m"] or 0,
            "presisi": {"n": v, "N": v + t, "nilai": round(v / (v + t), 3) if v + t else None},
            "rasio_duplikat": {"n": d, "N": n, "nilai": round(d / n, 3) if n else None}}
    per_jam = {f"{r[0]}:00": r[1] for r in kon.execute(
        "SELECT substr(dikirim_pada, 1, 13), COUNT(*) FROM entri GROUP BY 1 ORDER BY 1")}
    menit = sorted(r[0] for r in kon.execute(
        "SELECT (julianday(e.dikirim_pada) - julianday(k.ditemukan_pada)) * 1440 FROM entri e "
        "JOIN kandidat k ON k.id = e.kandidat_id") if r[0] is not None)
    median = round(menit[len(menit) // 2], 1) if menit else None
    return {"per_lajur": per_lajur, "terkirim_per_jam": per_jam, "median_menit_temu_ke_kirim": median}


def _sampel() -> dict | None:
    """Presisi antrean kirim pada sampel lapor terkunci: label manusia dan draf Claude dilaporkan terpisah."""
    if not SAMPEL.exists():
        return None
    with open(SAMPEL, newline="", encoding="utf-8") as f:
        baris = list(csv.DictReader(f))

    def presisi(kolom):
        per = {}
        for r in baris:
            lab = (r.get(kolom) or "").strip().lower()
            # diblokir / tak_terbaca / ragu bukan putusan: tidak masuk N, dilaporkan terpisah
            if lab not in POSITIF | {"bukan"} or float(r["skor_saat_kunci"]) < AMBANG_KIRIM:
                continue
            p = per.setdefault(r["lajur"], {"n": 0, "N": 0})
            p["N"] += 1
            p["n"] += lab in POSITIF
        for p in per.values():
            p["nilai"] = round(p["n"] / p["N"], 3)
        return per
    ids = sorted(int(r["id"]) for r in baris)
    kunci = json.loads(KUNCI.read_text(encoding="utf-8")) if KUNCI.exists() else {}
    utuh = bool(kunci) and ids == kunci.get("ids") and \
        hashlib.sha256(",".join(map(str, ids)).encode()).hexdigest() == kunci.get("sha256_ids")
    return {"kunci_utuh": utuh, "baris": len(baris), "antrean_dalam_sampel": sum(float(r["skor_saat_kunci"]) >= AMBANG_KIRIM for r in baris),
            "berlabel_manusia": sum(bool((r.get("label_manusia") or "").strip()) for r in baris),
            "presisi_manusia_per_lajur": presisi("label_manusia"),
            "presisi_draf_claude_per_lajur": presisi("draf_label"),
            "presisi_peramban_per_lajur": presisi("label_peramban"),
            "peramban_antrean": dict(Counter((r.get("label_peramban") or "belum").strip() for r in baris
                                             if float(r["skor_saat_kunci"]) >= AMBANG_KIRIM)),
            "peramban_judol_terlewat": {"n": sum(1 for r in baris if float(r["skor_saat_kunci"]) < AMBANG_KIRIM
                                                 and (r.get("label_peramban") or "").strip() in POSITIF),
                                        "N": sum(1 for r in baris if (r.get("label_peramban") or "").strip() in POSITIF)}}


def laporan(kon) -> dict:
    jendela = kon.execute("SELECT MIN(ditemukan_pada), MAX(ditemukan_pada), MAX(hidup_terakhir) FROM kandidat").fetchone()
    return {
        "dibangkitkan_pada": sekarang(),
        "jendela": {"temuan_pertama": jendela[0], "temuan_terakhir": jendela[1], "ambil_terakhir": jendela[2]},
        "ambang": basis.AMBANG,
        "praloket_per_lajur": _praloket(kon, "lajur"),
        "praloket_per_sumber": _praloket(kon, "COALESCE(json_extract(bukti_json, '$.sumber'), 'dork')"),
        "entri": _entri(kon),
        "temuan_per_jam": {f"{r[0]}:00": r[1] for r in kon.execute(
            "SELECT substr(ditemukan_pada, 1, 13), COUNT(*) FROM kandidat GROUP BY 1 ORDER BY 1")},
        "sampel_lapor": _sampel(),
    }


def _nN(n, N) -> str:
    return f"{n} dari {N}"


def blok_angka(h: dict) -> str:
    """Blok markdown untuk dokumen, dibangkitkan dari hasil.json saja."""
    j = h["jendela"]
    baris = [MULAI, f"Jendela: temuan {j['temuan_pertama']} s.d. {j['temuan_terakhir']}; ambil terakhir {j['ambil_terakhir']}.", "",
             "| Lajur | Kandidat | Antrean kirim | Tinjau | Arsip | Tak terbaca | Belum terambil |", "|---|---|---|---|---|---|---|"]
    for lajur, p in h["praloket_per_lajur"].items():
        baris.append(f"| {lajur} | {p['total']} | {_nN(p['antrean_kirim'], p['total'])} | {p['tinjau']} | {p['arsip']} "
                     f"| {p['tak_terbaca']} | {p['belum_terambil']} |")
    s = h["sampel_lapor"]
    baris.append("")
    if not s:
        baris.append("Sampel lapor: belum dikunci.")
    else:
        baris.append(f"Sampel lapor {'terkunci (utuh)' if s['kunci_utuh'] else 'TIDAK UTUH: jangan dipakai melapor'}: {s['baris']} baris, {s['antrean_dalam_sampel']} dari antrean kirim; "
                     f"berlabel manusia {_nN(s['berlabel_manusia'], s['baris'])}.")
        for nama, kunci in (("manusia", "presisi_manusia_per_lajur"),
                            ("diperiksa Claude di peramban atas delegasi pengguna", "presisi_peramban_per_lajur"),
                            ("draf Claude (belum sah)", "presisi_draf_claude_per_lajur")):
            isi = "; ".join(f"lajur {l}: {_nN(p['n'], p['N'])}" for l, p in sorted(s[kunci].items())) or "belum ada"
            baris.append(f"- Presisi antrean, label {nama}: {isi}.")
    if s and s.get("peramban_antrean"):
        pa = s["peramban_antrean"]
        baris.append(f"- Antrean di sampel menurut peramban: terlihat judol {_nN(pa.get('judol', 0), s['antrean_dalam_sampel'])}; "
                     f"tak terbaca {pa.get('tak_terbaca', 0)}; diblokir {pa.get('diblokir', 0)}; bukan {pa.get('bukan', 0)}.")
        t = s["peramban_judol_terlewat"]
        baris.append(f"- Judol terlihat di luar zona kirim (terlewat): {_nN(t['n'], t['N'])}.")
    terkirim = sum(p["terkirim"] for p in h["entri"]["per_lajur"].values())
    baris += [f"- Entri terkirim ke panitia: {terkirim}.", AKHIR]
    return "\n".join(baris)


NAMA_LAJUR = {"1": "Arus Sertifikat", "2": "Peta Bandar", "3": "Daftar Cermin", "4": "Parasit",
              "5": "Rantai Pengalihan", "6": "Sapuan Nama", "7": "Sapuan Peladen"}
HTML = AKAR / "data" / "papan.html"


def _e(x) -> str:
    return str(x).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def html(h: dict) -> str:
    """Papan Kita: halaman statis baca-saja dari hasil.json. Tanpa aset luar, tanpa tautan ke situs judi."""
    pl = h["praloket_per_lajur"]
    jml = lambda k: sum(p[k] for p in pl.values())
    total = jml("total")
    terkirim = sum(p["terkirim"] for p in h["entri"]["per_lajur"].values())
    valid = sum(p["valid"] for p in h["entri"]["per_lajur"].values())
    ubin = [("Antrean kirim", f"{jml('antrean_kirim')}", f"dari {total} kandidat"),
            ("Tinjau manusia", f"{jml('tinjau')}", "skor 0,45–0,79"),
            ("Tak terbaca", f"{jml('tak_terbaca')}", "gagal diambil; tidak dikirim"),
            ("Terkirim / Valid", f"{terkirim} / {valid}", "buku besar entri")]

    def batang(n, N, lebar=160):
        w = 0 if not N else max(2 if n else 0, round(lebar * n / N))
        return (f'<svg class="b" width="{lebar}" height="10" role="img" aria-label="{n} dari {N}">'
                f'<rect class="jalur" width="{lebar}" height="10" rx="4"/>'
                f'<rect class="isi" width="{w}" height="10" rx="4"><title>{n} dari {N}</title></rect></svg>')

    def tabel(judul, data, nama=lambda k: k):
        baris = "".join(
            f"<tr><td>{_e(nama(k))}</td><td class='n'>{p['total']}</td><td>{batang(p['antrean_kirim'], p['total'])} "
            f"<span class='nN'>{p['antrean_kirim']} dari {p['total']}</span></td><td class='n'>{p['tinjau']}</td>"
            f"<td class='n'>{p['arsip']}</td><td class='n'>{p['tak_terbaca']}</td><td class='n'>{p['belum_terambil']}</td></tr>"
            for k, p in data.items())
        return (f"<h2>{judul}</h2><table><thead><tr><th></th><th class='n'>Kandidat</th><th>Antrean kirim</th>"
                f"<th class='n'>Tinjau</th><th class='n'>Arsip</th><th class='n'>Tak terbaca</th><th class='n'>Belum</th>"
                f"</tr></thead><tbody>{baris}</tbody></table>")

    jam = list(h.get("temuan_per_jam", {}).items())
    maks = max([n for _, n in jam] or [1])
    lb, tg = 14, 120
    kolom = "".join(
        f'<g><rect class="isi" x="{i * (lb + 2)}" y="{tg - round(tg * n / maks)}" width="{lb}" height="{max(1, round(tg * n / maks))}" rx="3">'
        f'<title>{_e(t)} WIB: {n} kandidat</title></rect></g>' for i, (t, n) in enumerate(jam))
    grafik = (f'<svg class="jam" width="{max(1, len(jam)) * (lb + 2)}" height="{tg + 2}" role="img" '
              f'aria-label="Kandidat ditemukan per jam, puncak {maks}">{kolom}'
              f'<line class="dasar" x1="0" x2="{len(jam) * (lb + 2)}" y1="{tg + 1}" y2="{tg + 1}"/></svg>')
    tjam = "".join(f"<tr><td>{_e(t)}</td><td class='n'>{n}</td></tr>" for t, n in jam)

    s = h.get("sampel_lapor") or {}
    sampel = "<p>Sampel lapor belum dikunci.</p>" if not s else "<ul>" + "".join(
        f"<li>{_e(x)}</li>" for x in blok_angka(h).splitlines() if x.startswith("- ") or x.startswith("Sampel")) + "</ul>"
    j = h["jendela"]
    return f"""<!doctype html><html lang="id"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>PUKAT · Papan Kita</title><style>
:root{{--bg:#f9f9f7;--sf:#fcfcfb;--t1:#0b0b0b;--t2:#52514e;--mu:#898781;--gr:#e1e0d9;--ax:#c3c2b7;--s1:#2a78d6;--rg:rgba(11,11,11,.10)}}
@media (prefers-color-scheme:dark){{:root{{--bg:#0d0d0d;--sf:#1a1a19;--t1:#f0efec;--t2:#c3c2b7;--gr:#2c2c2a;--ax:#383835;--s1:#3987e5;--rg:rgba(255,255,255,.10)}}}}
body{{margin:0;background:var(--bg);color:var(--t1);font:14px/1.5 system-ui,-apple-system,sans-serif}}
main{{max-width:980px;margin:0 auto;padding:24px}} h1{{font-size:20px;margin:0}} h2{{font-size:15px;margin:28px 0 8px}}
.sub{{color:var(--t2);margin:4px 0 20px}} .ubin{{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px}}
.u{{background:var(--sf);border:1px solid var(--rg);border-radius:10px;padding:14px}} .u b{{display:block;font-size:26px;font-variant-numeric:tabular-nums}}
.u span{{color:var(--t2)}} .u small{{color:var(--mu)}} table{{width:100%;border-collapse:collapse;background:var(--sf);border:1px solid var(--rg);border-radius:10px}}
th,td{{padding:7px 10px;border-bottom:1px solid var(--gr);text-align:left;vertical-align:middle}} th{{color:var(--t2);font-weight:500}}
.n{{text-align:right;font-variant-numeric:tabular-nums}} .nN{{color:var(--t2);font-variant-numeric:tabular-nums}}
.b{{vertical-align:middle}} .jalur{{fill:var(--gr)}} .isi{{fill:var(--s1)}} .isi:hover{{opacity:.75}} .dasar{{stroke:var(--ax)}}
.panel{{background:var(--sf);border:1px solid var(--rg);border-radius:10px;padding:14px;overflow-x:auto}}
details{{margin-top:8px;color:var(--t2)}} footer{{color:var(--mu);margin-top:28px;font-size:12px}}
</style></head><body><main>
<h1>PUKAT · Papan Kita</h1>
<p class="sub">Papan internal, baca-saja. Dibangkitkan {_e(h['dibangkitkan_pada'])} dari <code>data/hasil.json</code>.
Jendela temuan {_e(j['temuan_pertama'])} s.d. {_e(j['temuan_terakhir'])}.</p>
<section class="ubin" aria-label="Ringkasan">{"".join(f'<div class="u"><span>{a}</span><b>{b}</b><small>{c}</small></div>' for a, b, c in ubin)}</section>
{tabel("Per lajur", pl, lambda k: f"{k} · {NAMA_LAJUR.get(k, '')}")}
{tabel("Per sumber", h["praloket_per_sumber"])}
<h2>Kandidat ditemukan per jam (WIB)</h2><div class="panel">{grafik}
<details><summary>Tabel</summary><table><thead><tr><th>Jam</th><th class="n">Kandidat</th></tr></thead><tbody>{tjam}</tbody></table></details></div>
<h2>Sampel lapor</h2><div class="panel">{sampel}</div>
<footer>Semua angka berbentuk n dari N dan dibangkitkan dari basis data; tidak ada yang diketik tangan.
Halaman ini sengaja tidak memuat tautan ke situs judi. Ambang: kirim ≥ {h['ambang']['kirim']}, tinjau ≥ {h['ambang']['tinjau']}.</footer>
</main></body></html>"""


def tulis_dokumen(h: dict) -> list[str]:
    diubah = []
    for d in DOKUMEN:
        teks = d.read_text(encoding="utf-8")
        baru = re.sub(re.escape(MULAI) + r".*?" + re.escape(AKHIR), lambda _: blok_angka(h), teks, flags=re.S)
        if baru != teks:
            d.write_text(baru, encoding="utf-8")
            diubah.append(d.name)
    return diubah


HALAMAN_HIDUP = Path(__file__).with_name("papan_hidup.html")
HALAMAN_JARINGAN = Path(__file__).with_name("papan_jaringan.html")


def data_hidup(kon, jam: int = 72) -> dict:
    """laporan() + data untuk papan hidup. Hanya fakta dari basis data; bukti mentah (rekening dsb.) tidak dikirim."""
    h = laporan(kon)
    batas = (datetime.now(WIB) - timedelta(hours=jam)).isoformat(timespec="seconds")
    sepuluh = (datetime.now(WIB) - timedelta(minutes=10)).isoformat(timespec="seconds")
    h["umpan"] = [dict(r) for r in kon.execute(
        f"""SELECT kanonik, lajur, skor, kategori, ditemukan_pada, {_TAK} AS tak_terbaca,
            json_extract(bukti_json, '$.alasan_singkat') AS alasan FROM kandidat ORDER BY id DESC LIMIT 40""")]
    h["antrean_teratas"] = [{"kanonik": r["kanonik"], "lajur": r["lajur"], "skor": r["skor"], "kategori": r["kategori"],
                             "https": json.loads(r["bukti_json"] or "{}").get("https"),
                             "alasan": json.loads(r["bukti_json"] or "{}").get("alasan_singkat")}
                            for r in loket.antrean_kirim(kon, 300)]
    h["sebaran_skor"] = [dict(r) for r in kon.execute(
        f"""SELECT MIN(CAST(skor * 20 AS INTEGER), 19) AS ember, lajur, COUNT(*) AS n FROM kandidat
            WHERE skor IS NOT NULL AND NOT ({_TAK}) GROUP BY 1, 2 ORDER BY 1, 2""")]
    h["temuan_per_jam_lajur"] = [dict(r) for r in kon.execute(
        "SELECT substr(ditemukan_pada, 1, 13) AS jam, lajur, COUNT(*) AS n FROM kandidat "
        "WHERE ditemukan_pada >= ? GROUP BY 1, 2 ORDER BY 1, 2", (batas,))]
    h["kursor"] = [dict(r) for r in kon.execute("SELECT sumber, posisi, diperbarui_pada FROM kursor ORDER BY sumber")]
    h["diambil_10_menit"] = kon.execute("SELECT COUNT(*) FROM kandidat WHERE hidup_terakhir >= ?", (sepuluh,)).fetchone()[0]
    h["bandar"] = {"jaringan": kon.execute("SELECT COUNT(*) FROM bandar").fetchone()[0],
                   "anggota": kon.execute("SELECT COUNT(DISTINCT kandidat_id) FROM sidik WHERE bandar_id IS NOT NULL").fetchone()[0]}
    # jendela kirim opsional (mis. lomba): PUKAT_LOKET_BUKA / PUKAT_LOKET_TUTUP, ISO 8601
    buka, tutup = os.environ.get("PUKAT_LOKET_BUKA"), os.environ.get("PUKAT_LOKET_TUTUP")
    h["loket"] = {"buka": buka, "tutup": tutup} if buka and tutup else None
    return h


def peladen(jalur_db=basis.DB_BAWAAN, porta: int = 8787, segar: float = 5.0) -> ThreadingHTTPServer:
    """Peladen baca-saja yang hanya mendengar 127.0.0.1: daftar domain adalah stok tim, bukan untuk publik."""
    from . import jaringan
    kunci, simpan = threading.Lock(), {}
    sumber = {"/api": (data_hidup, segar), "/api/jaringan": (jaringan.graf, segar * 12)}
    halaman = {"/": HALAMAN_HIDUP, "/jaringan": HALAMAN_JARINGAN}

    def json_segar(rute) -> bytes:
        fungsi, umur = sumber[rute]
        with kunci:
            t, isi = simpan.get(rute, (-1e9, b""))
            if time.monotonic() - t > umur:
                kon = sqlite3.connect(Path(jalur_db).resolve().as_uri() + "?mode=ro", uri=True, timeout=10)
                kon.row_factory = sqlite3.Row
                try:
                    isi = json.dumps(fungsi(kon), ensure_ascii=False).encode()
                finally:
                    kon.close()
                simpan[rute] = (time.monotonic(), isi)
            return isi

    class Penangan(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path in halaman:
                isi, jenis = halaman[self.path].read_bytes(), "text/html; charset=utf-8"
            elif self.path in sumber:
                isi, jenis = json_segar(self.path), "application/json"
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", jenis)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'")
            self.end_headers()
            self.wfile.write(isi)

        def log_message(self, *a):
            pass

    return ThreadingHTTPServer(("127.0.0.1", porta), Penangan)


def _utama(argv=None):
    ap = argparse.ArgumentParser(prog="python -m pukat.papan", description="Papan Kita: angka n dari N dari basis data")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--laporan", action="store_true", help="tulis data/hasil.json dan cetak ringkasan")
    g.add_argument("--tulis-dokumen", action="store_true", help="perbarui blok angka dokumen dari data/hasil.json")
    g.add_argument("--html", action="store_true", help="tulis data/papan.html dari data/hasil.json")
    g.add_argument("--layani", action="store_true", help="Papan Kita hidup di http://127.0.0.1:PORTA")
    ap.add_argument("--porta", type=int, default=8787)
    ap.add_argument("--basis", type=Path, default=basis.DB_BAWAAN, help="berkas SQLite (bawaan data/pukat.db)")
    a = ap.parse_args(argv)
    if a.layani:
        p = peladen(a.basis, porta=a.porta)
        print(f"Papan Kita hidup: http://127.0.0.1:{a.porta}  (Ctrl+C untuk berhenti)")
        p.serve_forever()
        return
    if a.laporan:
        h = laporan(basis.buka(a.basis))
        HASIL.write_text(json.dumps(h, ensure_ascii=False, indent=1), encoding="utf-8")
        print(blok_angka(h).replace(MULAI, "").replace(AKHIR, "").strip())
        print(f"\nditulis: {HASIL.relative_to(AKAR)}")
    elif a.html:
        HTML.write_text(html(json.loads(HASIL.read_text(encoding="utf-8"))), encoding="utf-8")
        print(f"ditulis: {HTML.relative_to(AKAR)}")
    else:
        h = json.loads(HASIL.read_text(encoding="utf-8"))
        print("diperbarui:", tulis_dokumen(h) or "tidak ada perubahan")


if __name__ == "__main__":
    _utama()
