---
name: verify
description: "Periksa perubahan PUKAT dengan menjalankan uji, basis demo, dan kedua papan, lalu mencoba mematahkannya. Pakai sebelum menyatakan selesai untuk perubahan di pukat/, leksikon/, atau tests/."
user-invocable: true
---

Semua perintah dari akar repo. Tanpa `pip install`: hanya pustaka standar Python 3.11+.
Sebelum mengubah `ambil.py` atau papan, baca `docs/SECURITY.md`.

## 1. Uji otomatis (±5 detik)

```bash
python3 -m unittest discover -v
```

Patokan 26 Des 2026: 83 uji, `OK (skipped=1)` (74 sebelum perbaikan tujuan internal). Traceback `BrokenPipeError` dari `tests/test_ambil.py` memang disengaja (server tiruan membalas "telat"); yang dibaca baris ringkasan.

## 2. Basis demo sintetis

```bash
python3 -m pukat.demo
```

## 3. Kedua papan (bila `papan.py`, `jaringan.py`, atau `papan_*.html` berubah)

```bash
node .claude/skills/verify/cek_papan.js /tmp/pukat-ui
```

Skrip menyuntikkan teks jahat ke data panen demo, membuka Ikhtisar dan Peta Jaringan, dan gagal bila teks itu dieksekusi,
ada galat konsol, atau ada permintaan keluar. **Buka dan lihat** `ikhtisar.png` dan `jaringan.png`.
Butuh Node dan Playwright (sudah ada di sesi cloud Claude Code).

## 4. Coba patahkan perubahanmu

| Bagian | Serangan uji | Hasil yang benar |
|---|---|---|
| `ambil.py` | pengalihan berputar atau rusak, ke alamat internal, badan di atas 5 MB, gzip raksasa, koneksi putus, charset aneh | berhenti rapi, tanpa macet atau crash; alamat internal tidak disentuh |
| `nilai.py` | halaman kosong, HTML rusak, teks sangat panjang | skor atau kosong, tanpa crash; nomor tetap disamarkan |
| `loket.py` | URL dengan unicode, port, `pengguna@inang` | dinormalkan atau ditolak |

**Jangan menguji ke situs sungguhan.** Pakai server tiruan lokal seperti di `tests/test_ambil.py`.

## 5. Laporkan

Tulis apa yang dijalankan dan hasilnya. Bila gagal, tempel galatnya. Langkah yang dilewati ditulis "tidak dijalankan".
