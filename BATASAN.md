# BATASAN PUKAT

Batasan yang diakui, berangka. Semua angka ada di blok di bawah, dibangkitkan dari basis data lewat
`python -m pukat.papan --laporan` lalu `python -m pukat.papan --tulis-dokumen`. Uji penjaga gagal bila blok ini berbeda dari `data/hasil.json`.

## Angka terkini

<!-- angka:mulai (dibangkitkan papan.py; jangan disunting) -->
Jendela: temuan 2026-11-27T15:22:23+07:00 s.d. 2026-12-03T12:25:08+07:00; ambil terakhir 2026-12-03T12:24:32+07:00.

| Lajur | Kandidat | Antrean kirim | Tinjau | Arsip | Tak terbaca | Belum terambil |
|---|---|---|---|---|---|---|
| 1 | 4297 | 607 dari 4297 | 597 | 1037 | 2049 | 7 |
| 2 | 1820 | 42 dari 1820 | 34 | 67 | 1677 | 0 |
| 3 | 5213 | 189 dari 5213 | 87 | 2154 | 2779 | 4 |
| 4 | 769 | 123 dari 769 | 168 | 235 | 73 | 170 |

Sampel lapor terkunci (utuh): 100 baris, 60 dari antrean kirim; berlabel manusia 0 dari 100.
- Presisi antrean, label manusia: belum ada.
- Presisi antrean, label diperiksa Claude di peramban atas delegasi pengguna: lajur 4: 24 dari 24.
- Presisi antrean, label draf Claude (belum sah): lajur 4: 60 dari 60.
- Antrean di sampel menurut peramban: terlihat judol 24 dari 60; tak terbaca 33; diblokir 3; bukan 0.
- Judol terlihat di luar zona kirim (terlewat): 12 dari 36.
- Entri terkirim ke panitia: 0.
<!-- angka:akhir -->

## Batasan yang diketahui

| Batasan | Dampak | Sumber pengukuran |
|---|---|---|
| *Cloaking* sisi peladen (judol hanya untuk Googlebot) tidak dikejar, karena PUKAT tidak memalsukan UA atau Referer | Halaman suntikan dari hasil mesin pencari sering tampil bersih bagi pengunjung, jadi tidak masuk antrean | Uji manual, 27 Nov 2026 |
| Lajur 1 membaca log CT dari ekornya; putus internet membuat kandidat berstatus **Tak terbaca** sampai diambil ulang (`--coba-ulang`) | 2.050 kandidat Lajur 1 belum dinilai saat lomba usai | Blok di atas |
| Judol tanpa penanda sasaran Indonesia ditahan di zona tinjau | Kasino asing tidak masuk antrean kirim otomatis | `pukat/ambang.json` |
| Presisi antrean belum diukur pada sampel lapor yang diperiksa manusia | Angka presisi di atas yang berlabel "draf Claude" **bukan** angka sah | Blok di atas |
| Kandidat dari arsip (Wayback, hasil mesin pencari) bisa basi | Setiap kandidat diambil ulang lewat `ambil.py` sebelum dinilai; yang gagal berstatus **Tak terbaca** | Blok di atas |
| Satu entri per halaman ilegal nyata; tidak ada pemompaan jalur | Antrean memuat lebih dari satu jalur pada inang yang sama hanya bila halamannya memang berbeda | `pukat/loket.py` |
