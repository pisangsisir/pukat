<p align="center">
  <img src="docs/img/banner.svg" alt="PUKAT — Pemburu Kanal Ilegal" width="100%">
</p>

<p align="center">
  <a href="https://github.com/pisangsisir/pukat/actions/workflows/uji.yml"><img alt="uji" src="https://github.com/pisangsisir/pukat/actions/workflows/uji.yml/badge.svg"></a>
  <img alt="Python 3.11+" src="https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white">
  <img alt="Dependensi: nol" src="https://img.shields.io/badge/dependensi-0-2e9d6e">
  <img alt="OSINT pasif" src="https://img.shields.io/badge/OSINT-pasif%20%C2%B7%20GET%20saja-ef4444">
  <a href="LICENSE"><img alt="Lisensi MIT" src="https://img.shields.io/badge/lisensi-MIT-a1a1aa"></a>
</p>

<p align="center">
  <b>Setiap jam, domain judi daring baru lahir dengan sertifikat segar dan nama acak.</b><br>
  PUKAT menyadap log <i>Certificate Transparency</i>, menilai setiap kandidat dengan aturan yang bisa dibaca manusia,<br>
  lalu dari satu temuan menelusuri seluruh jaringan cermin, subdomain korban, dan akun penerbitnya.
</p>

<p align="center">
  <a href="#-coba-dalam-60-detik">Coba</a> ·
  <a href="#-cara-kerja">Cara kerja</a> ·
  <a href="#%EF%B8%8F-tujuh-lajur">Lajur</a> ·
  <a href="#-hasil-di-lapangan">Hasil</a> ·
  <a href="#%EF%B8%8F-garis-etika">Etika</a> ·
  <a href="#english-summary">English</a>
</p>

---

## 🖥️ Ruang Kendali

<p align="center">
  <img src="docs/img/ikhtisar.png" alt="Dasbor Ikhtisar: antrean, corong per lajur, sensor log CT, temuan per jam, sebaran skor" width="100%">
</p>

<p align="center">
  <img src="docs/img/jaringan.png" alt="Peta Jaringan: akun GitHub, repo, dan domain korban yang saling terhubung" width="100%">
</p>

<sub>Tangkapan layar memakai <b>data sintetis</b> (<code>python -m pukat.demo</code>, semua domain <code>.test</code>). Daftar temuan nyata tidak pernah dipublikasikan.</sub>

| Ikhtisar | Peta Jaringan |
|---|---|
| Antrean kirim, zona tinjau, dan nasib setiap kandidat per lajur | Papan investigasi bergaya OSINT: satu klaster = satu jaringan |
| Sensor log CT: kursor mana yang aktif, lambat, atau diam | Simpul akun → repo → halaman → domain korban, dengan tarik-geser dan zum |
| Grafik per jam dan sebaran skor Juru Nilai dengan garis ambang | Daun tak bernilai dilipat jadi simpul `+N` agar ribuan subdomain mati tidak menenggelamkan yang penting |
| Diperbarui tiap 15 detik dari SQLite, hanya baca, di `127.0.0.1` | Narasi kasus dibangkitkan dari fakta graf, bukan diketik tangan |

## 🚀 Coba dalam 60 detik

Tanpa `pip install`, tanpa memindai apa pun:

```bash
git clone https://github.com/pisangsisir/pukat && cd pukat
python3 -m pukat.demo                                   # basis data sintetis di data/demo.db
python3 -m pukat.papan --layani --basis data/demo.db    # buka http://127.0.0.1:8787
```

Berburu sungguhan:

```bash
cp .env.example .env                       # isi PUKAT_KONTAK: surel/URL yang bisa dihubungi (dipasang di User-Agent)
python3 -m pukat.lajur.arus --putaran 0    # Lajur 1: sadap log CT terus-menerus
python3 -m pukat.nilai --basis --lajur 1   # Juru Nilai untuk kandidat yang belum berskor
python3 -m pukat.lajur.cermin --panen      # Lajur 3: panen domain cermin dari cache
python3 -m pukat.lajur.pivot --perluas-korban
python3 -m pukat.loket --antrean 20        # antrean teratas, siap salin
python3 -m pukat.papan --layani            # Ruang Kendali
python3 -m pukat.papan --laporan           # semua angka "n dari N", dibangkitkan dari basis data
```

## 🧭 Cara kerja

```mermaid
flowchart LR
  subgraph Lajur["Lajur penemuan"]
    L1["1 · Arus Sertifikat<br/>log CT"]
    L2["2 · Peta Bandar<br/>favicon, GTM, SAN, Wayback"]
    L3["3 · Daftar Cermin<br/>pengalih & tombol daftar"]
    L4["4 · Parasit<br/>.go.id · .ac.id · GitHub Pages"]
  end
  A["ambil.py<br/>satu-satunya pintu jaringan<br/>1 req/dtk/inang · robots.txt · cache"]
  N["Juru Nilai<br/>aturan berbobot + alasan terbaca"]
  K["Loket<br/>normalisasi · kelayakan · antrean"]
  M(["Manusia menekan Kirim"])
  P["Ruang Kendali<br/>Ikhtisar + Peta Jaringan"]
  Lajur --> A --> N --> K --> M
  K -.-> P
  N -. temuan baru jadi benih .-> L2 & L3
```

**Tiga keputusan desain**

1. **Satu pintu jaringan.** Setiap lajur hanya boleh keluar lewat [`ambil.py`](pukat/ambil.py): GET saja, batas laju 1 permintaan/detik per inang yang dibagi lintas proses, `robots.txt` (RFC 9309), *cache*, dan User-Agent jujur yang wajib berisi kontak. Tautan atau pengalihan yang mengarah ke alamat internal (loopback, privat, link-local) ditolak. Etika ditegakkan di satu tempat, bukan dihafal di tujuh.
2. **Setiap skor punya alasan.** [Juru Nilai](pukat/nilai.py) memakai aturan deterministik berbobot (leksikon judol, tombol daftar, RTP, pola rekening, pengalihan ke WhatsApp/Telegram). Ambang terkunci di [`ambang.json`](pukat/ambang.json): ≥ 0,80 antrean kirim, 0,45–0,79 tinjau manusia, sisanya diarsipkan untuk penyetelan.
3. **Angka bertuan.** Tidak ada angka yang diketik tangan. [`BATASAN.md`](BATASAN.md) dibangkitkan dari basis data, dan uji penjaga gagal bila dokumen dan data berbeda.

## 🛰️ Tujuh lajur

| # | Lajur | Cara kerja | Status |
|---|---|---|---|
| 1 | **Arus Sertifikat** | Sadap log CT (RFC 6962 dan *static-ct tiled*), saring nama dengan leksikon dan akar merek; kursor disimpan, bisa dihentikan dan dilanjut | ✅ hidup |
| 2 | **Peta Bandar** | Dari satu situs terbukti: *hash* favicon (mmh3), ID GTM/GA, SAN sertifikat, *hash* `.js`, blok IP; perluas subdomain korban lewat Wayback | ✅ hidup |
| 3 | **Daftar Cermin** | Situs judol menerbitkan sendiri daftar "link alternatif". Urai pengalih JS/meta dan tombol daftar, ambil domain penggantinya | ✅ hidup |
| 4 | **Parasit** | Halaman suntikan di `.go.id`/`.ac.id`/`.sch.id`, audit *sitemap*, dan GitHub Pages ber-CNAME ke subdomain korban | ✅ hidup |
| 5 | Rantai Pengalihan | Telusuri tautan pendek sampai domain pendarat | 🗺️ peta jalan |
| 6 | Sapuan Pola Nama | Bangkitkan kandidat nama, uji DNS lalu HTTP | 🗺️ peta jalan |
| 7 | Sapuan Balik Peladen | Domain lain di ASN/blok IP yang terbukti menampung judol | 🗺️ peta jalan |

## 📊 Hasil di lapangan

Dibangun dan dijalankan untuk Hackathon *Berantas Web Ilegal di Indo* (IMPHNEN), 27 Nov – 10 Des 2026, oleh satu orang. Angka diambil dari [`BATASAN.md`](BATASAN.md) (dibangkitkan dari basis data, 3 Des 2026):

| | Lajur 1 | Lajur 2 | Lajur 3 | Lajur 4 | **Total** |
|---|---:|---:|---:|---:|---:|
| Kandidat terkumpul | 4.290 | 1.820 | 5.213 | 769 | **12.092** |
| Lolos ambang kirim (≥ 0,80) | 607 | 42 | 189 | 123 | **961** |
| Zona tinjau manusia | 597 | 34 | 87 | 168 | **886** |

**Yang tidak berjalan, apa adanya.** Tidak ada entri yang sempat dikirim ke panitia. Presisi antrean belum pernah diukur dengan label manusia; pada sampel 60 entri antrean, hanya 24 yang terbukti judol di peramban, 33 tak terbaca, dan 3 diblokir. Putus internet di hari-hari terakhir membuat 2.050 kandidat Lajur 1 tertahan sebagai **Tak terbaca**. Pelajarannya: alat penemu tanpa jalur verifikasi dan pengiriman yang sama matangnya tidak menghasilkan poin. Rincian lengkap ada di [`BATASAN.md`](BATASAN.md).

## 🛡️ Garis etika

PUKAT adalah alat **pemetaan**, bukan alat serang.

- Hanya OSINT pasif dan GET halaman publik. Tidak ada eksploitasi, pemindaian kerentanan, *brute force*, atau tebakan jalur.
- Tidak ada pendaftaran akun dan tidak ada transaksi di situs judi.
- Tidak memalsukan User-Agent atau Referer, dan tidak menembus tantangan anti-bot.
- Subdomain dengan DNS menggantung hanya **dilaporkan**, tidak pernah diklaim.
- Nomor rekening dan telepon disamarkan (4 digit terakhir) di basis data dan layar.
- Tidak ada pengiriman otomatis; manusia yang menekan **Kirim**.
- Dasbor hanya mendengar `127.0.0.1`. Domain ditampilkan sebagai teks, tidak pernah sebagai tautan.

Temuan nyata sebaiknya dilaporkan lewat kanal aduan konten resmi pemerintah.

## 🗂️ Struktur

```
pukat/
  ambil.py            pintu jaringan: batas laju lintas proses, robots.txt, cache, UA jujur
  nilai.py            Juru Nilai
  loket.py            normalisasi URL, penyaring kelayakan, buku besar, antrean
  jaringan.py         Peta Jaringan: klaster kekerabatan dari bukti tersimpan (luring)
  papan.py            laporan, dokumen, dan peladen Ruang Kendali
  papan_*.html        dua dasbor, tanpa aset luar, CSP ketat
  demo.py             basis data sintetis untuk mencoba
  lajur/              arus.py · pivot.py · cermin.py · parasit.py
leksikon/             istilah judol, akar merek, pinjol
tests/                uji unittest, tanpa jaringan
```

Hanya pustaka standar Python 3.11+. Satu berkas SQLite (mode WAL). Jendela kirim lomba bisa diaktifkan lagi lewat `PUKAT_LOKET_BUKA` dan `PUKAT_LOKET_TUTUP` (ISO 8601).

## English summary

**PUKAT** (*Pemburu Kanal Ilegal*, "illegal channel hunter") is a zero-dependency Python tool that finds Indonesian online-gambling domains within hours of their birth by tailing Certificate Transparency logs, scores each candidate with human-readable deterministic rules, and pivots from one confirmed site to its whole mirror network: shared favicons and analytics IDs, certificate SANs, compromised government subdomains, and the GitHub accounts publishing them. It ships a local live dashboard and an OSINT-style network board. Strictly passive: GET-only, rate-limited, honest User-Agent, robots.txt respected, no auto-submission. Try it with synthetic data: `python3 -m pukat.demo && python3 -m pukat.papan --layani --basis data/demo.db`.

<p align="center"><sub>MIT · dibuat dalam dua minggu, untuk internet Indonesia yang lebih bersih.</sub></p>
