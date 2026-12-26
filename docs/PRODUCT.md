# PUKAT · Produk

## Masalah

Domain judi daring baru terus lahir dengan sertifikat segar dan nama acak. Pelapor perlu menemukannya,
menilainya dengan alasan yang bisa dibaca manusia, lalu mengantrekannya untuk dikirim.

## Pengguna

Pemburu dan pelapor situs ilegal yang bekerja dari satu laptop, tanpa anggaran server.

## Prinsip

1. **Pasif.** Hanya GET halaman publik, dengan batas laju, `robots.txt`, dan User-Agent jujur.
2. **Setiap skor punya alasan.** Aturan berbobot yang bisa dibaca, bukan kotak hitam.
3. **Manusia yang mengirim.** Tidak ada pengiriman otomatis.
4. **Angka bertuan.** Angka hasil dibangkitkan dari basis data ke [`BATASAN.md`](../BATASAN.md), tidak diketik tangan.
5. **Privasi.** Nomor rekening dan telepon disamarkan; daftar temuan nyata tidak dipublikasikan.

## Bukan lingkup

Eksploitasi, pemindaian kerentanan, *brute force*, pendaftaran akun atau transaksi di situs judi,
memalsukan User-Agent, menembus anti-bot, dan mengklaim subdomain yang menggantung.

## Keadaan sekarang

Hasil lapangan dan batasnya ada di [`BATASAN.md`](../BATASAN.md). Lajur 1–4 hidup, lajur 5–7 masih peta jalan.
Presisi antrean kirim belum punya angka dari label manusia yang cukup.

## Target terukur (usulan)

Patokan diukur 26 Desember 2026 di mesin cloud dengan data demo; di laptop lambat angkanya akan lebih besar.

| Ukuran | Patokan | Target | Cara ukur |
|---|---|---|---|
| Uji otomatis | 83 uji, ±6 detik | semua lulus, ≤ 10 detik | `python3 -m unittest discover` |
| Basis demo | 0,3 detik | ≤ 2 detik | `python3 -m pukat.demo` |
| Ikhtisar menampilkan data | 71 ms (median 5×) | < 500 ms | Chromium headless |
| Peta Jaringan menampilkan data | 56 ms (median 5×) | < 500 ms | Chromium headless |
| Presisi antrean kirim | belum diukur | ukur dulu pada ≥ 100 label manusia | `python3 -m pukat.nilai --uji <csv>` |
