"""Peta Jaringan: kekerabatan antarkandidat, dirakit LURING dari bukti yang sudah tersimpan (tanpa permintaan baru).

Relasi yang dibaca dari basis data:
  cermin     halaman induk (ladang tautan/pintu) -> domain yang ditautkan atau dialihkan (Lajur 3)
  subdomain  domain korban -> subdomainnya (Wayback, Lajur 2; dan CNAME GitHub Pages)
  sertifikat saudara SAN sertifikat (Lajur 2)
  repo       repositori GitHub -> halaman yang ia terbitkan; akun -> repositori
  sidik      sidik jari bersama (favicon, GTM, js, ...) dari tabel sidik

Daun yang tak bernilai poin (arsip, mati, belum diambil) dilipat menjadi satu simpul "+N" per induk,
supaya ribuan subdomain mati tidak menenggelamkan yang penting.
"""
import json
from collections import Counter, defaultdict

from .lajur.pivot import PLATFORM, domain_induk
from .loket import AMBANG_KIRIM, AMBANG_TINJAU

DILIPAT = {"arsip", "mati", "belum"}
PERINGKAT = {"domain": 3, "akun": 2, "repo": 1}
JENIS_INDUK = {"wayback": "subdomain", "san": "sertifikat"}


def _status(skor, kategori, b) -> str:
    if b.get("tak_terbaca"):
        return "mati"
    if skor is None:
        return "belum"
    if skor >= AMBANG_KIRIM and kategori != "bukan" and b.get("alasan_singkat"):
        return "kirim"
    return "tinjau" if skor >= AMBANG_TINJAU else "arsip"


def _rakit(kon):
    simpul, tepi = {}, set()

    def maya(nid, tipe):
        simpul.setdefault(nid, {"id": nid, "tipe": tipe})

    for r in kon.execute("SELECT kanonik, lajur, skor, kategori, bukti_json FROM kandidat"):
        b, k = json.loads(r["bukti_json"] or "{}"), r["kanonik"]
        simpul[k] = {"id": k, "tipe": "kandidat", "lajur": r["lajur"], "skor": r["skor"],
                     "status": _status(r["skor"], r["kategori"], b), "https": b.get("https"),
                     "alasan": b.get("alasan_singkat"), "sumber": b.get("sumber")}
        if b.get("induk") and b["induk"] != k:
            tepi.add((b["induk"], k, JENIS_INDUK.get(b.get("sumber"), "cermin")))
        if b.get("repo"):
            repo = "repo:" + b["repo"]
            tepi.add((repo, k, "repo"))
            tepi.add(("akun:" + b["repo"].split("/")[0], repo, "repo"))
        inang = (b.get("cname") or "").lower().strip(".").removeprefix("www.")
        if inang.count(".") >= 2 and not inang.endswith(PLATFORM) and domain_induk(inang) != k:
            tepi.add((domain_induk(inang), k, "subdomain"))
    for kanonik, jenis, nilai in kon.execute(
            """SELECT k.kanonik, s.jenis, s.nilai FROM sidik s JOIN kandidat k ON k.id = s.kandidat_id
               WHERE (s.jenis, s.nilai) IN (SELECT jenis, nilai FROM sidik GROUP BY 1, 2 HAVING COUNT(DISTINCT kandidat_id) > 1)"""):
        tepi.add((f"{jenis}:{nilai}", kanonik, "sidik"))
    for a, b, _ in tepi:
        for nid in (a, b):
            if nid not in simpul:
                maya(nid, nid.split(":")[0] if nid.split(":")[0] in ("repo", "akun", "favicon", "gtm", "js", "dom", "san", "asn")
                     else "domain")
    return simpul, tepi


def _komponen(simpul, tepi) -> dict:
    induk = {n: n for n in simpul}

    def akar(x):
        while induk[x] != x:
            induk[x] = induk[induk[x]]
            x = induk[x]
        return x
    for a, b, _ in tepi:
        induk[akar(a)] = akar(b)
    grup = defaultdict(list)
    for n in simpul:
        grup[akar(n)].append(n)
    return grup


def graf(kon, maks_klaster: int = 60, min_ukuran: int = 3) -> dict:
    """Ringkasan klaster + graf terlipat untuk klaster teratas (urut: jumlah antrean kirim, lalu ukuran)."""
    simpul, tepi = _rakit(kon)
    derajat = Counter()
    for a, b, _ in tepi:
        derajat[a] += 1
        derajat[b] += 1
    tepi_per = defaultdict(list)
    for t in tepi:
        tepi_per[t[0]].append(t)
        tepi_per[t[1]].append(t)
    klaster = []
    for anggota in _komponen(simpul, tepi).values():
        if len(anggota) < min_ukuran:
            continue
        st = Counter(simpul[n].get("status", simpul[n]["tipe"]) for n in anggota)
        hub = max(anggota, key=lambda n: (derajat[n], PERINGKAT.get(simpul[n]["tipe"], 0), n))   # seri: korban > akun > repo
        relasi = Counter(t[2] for n in anggota for t in tepi_per[n] if t[0] == n)
        klaster.append({"id": hub, "hub": hub, "ukuran": len(anggota), "kirim": st["kirim"], "tinjau": st["tinjau"],
                        "mati": st["mati"], "arsip": st["arsip"], "belum": st["belum"], "relasi": dict(relasi),
                        "_anggota": anggota})
    klaster.sort(key=lambda k: (-k["kirim"], -k["ukuran"], k["id"]))
    hasil = {"klaster": [], "graf": {}, "total": {"simpul": len(simpul), "tepi": len(tepi), "klaster": len(klaster)}}
    for i, k in enumerate(klaster):
        anggota = k.pop("_anggota")
        hasil["klaster"].append(k)
        if i < maks_klaster:
            hasil["graf"][k["id"]] = _lipat(anggota, simpul, tepi_per, derajat)
    return hasil


def _lipat(anggota, simpul, tepi_per, derajat) -> dict:
    """Daun berstatus arsip/mati/belum dilipat per (tetangga, status, jenis relasi) jadi simpul '+N'."""
    ss, tt, ikat = [], [], defaultdict(list)
    for n in anggota:
        s = simpul[n]
        if s["tipe"] == "kandidat" and derajat[n] == 1 and s["status"] in DILIPAT:
            a, b, j = tepi_per[n][0]
            ikat[(a if b == n else b, s["status"], j)].append(n)
        else:
            ss.append({**s, "derajat": derajat[n]})
            tt += [{"a": a, "b": b, "jenis": j} for a, b, j in tepi_per[n] if a == n]
    terlipat = {n for v in ikat.values() for n in v}
    tt = [t for t in tt if t["b"] not in terlipat and t["a"] not in terlipat]
    for (tetangga, status, j), isi in ikat.items():
        nid = f"+{status}:{tetangga}:{j}"
        ss.append({"id": nid, "tipe": "ikat", "status": status, "n": len(isi), "contoh": sorted(isi)[:5]})
        tt.append({"a": tetangga, "b": nid, "jenis": j})
    return {"simpul": ss, "tepi": tt}
