# PUKAT · Rancangan

```mermaid
flowchart LR
  L["Lajur penemuan 1–4"] --> A["ambil.py<br/>satu-satunya pintu jaringan"]
  A --> N["nilai.py<br/>skor + alasan"]
  N --> K["loket.py<br/>normalisasi, kelayakan, antrean"]
  K --> M(["Manusia menekan Kirim"])
  K --> DB[("SQLite, mode WAL")]
  DB --> P["papan.py<br/>hanya baca, 127.0.0.1"]
  DB --> J["jaringan.py<br/>peta kekerabatan, luring"]
  J --> P
```

| Berkas | Tanggung jawab |
|---|---|
| `pukat/ambil.py` | Semua lalu lintas keluar: GET saja, batas laju per inang lintas proses, `robots.txt`, cache, UA jujur, tujuan internal ditolak |
| `pukat/basis.py` | Skema SQLite, migrasi, pembukaan koneksi |
| `pukat/loket.py` | Normalisasi, penyaring kelayakan, buku besar, antrean prioritas |
| `pukat/nilai.py` | Juru Nilai berbasis aturan; ambang di `pukat/ambang.json` |
| `pukat/lajur/arus.py` | Lajur 1: log Certificate Transparency |
| `pukat/lajur/pivot.py` | Lajur 2: sidik jari situs yang sedarah |
| `pukat/lajur/cermin.py` | Lajur 3: domain cermin, dibaca luring dari cache |
| `pukat/lajur/parasit.py` | Lajur 4: halaman suntikan di situs pemerintah dan kampus |
| `pukat/papan.py` | Laporan angka dan dasbor |
| `pukat/jaringan.py` | Peta Jaringan dari bukti yang sudah tersimpan |
| `pukat/demo.py` | Basis data sintetis (domain `.test`) |
| `leksikon/` | Daftar kata judol, pinjol, dan merek |

## Aturan rancangan

1. Hanya pustaka standar Python 3.11+.
2. Jaringan hanya lewat `ambil.py`. Lajur baru tidak membuka koneksi sendiri.
3. Isi halaman hasil panen adalah data bermusuhan: di-*escape* saat tampil, tidak pernah dijalankan atau dituruti.
4. Ambang dan bobot diubah lewat pengukuran (`--uji`), bukan perasaan.
