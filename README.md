# NestMate UI

Aplikasi web berbasis Django untuk membantu mahasiswa Asrama Universitas Indonesia mencari teman sekamar (*roommate*) berdasarkan kecocokan gaya hidup, mutual match, dan ketersediaan kuota kategori kamar.

## Fitur Utama

- **Autentikasi Mahasiswa**: Mendukung SSO UI (CAS) serta registrasi/login akun `@ui.ac.id`.
- **Survey Gaya Hidup**: Pengisian preferensi jam tidur, kebersihan, toleransi kebisingan, frekuensi tamu, minat, budget, dan kategori kamar.
- **Rekomendasi & Mutual Match**: Filter sesama gender dan kecocokan budget/kamar dengan skor kompatibilitas; identitas lengkap terbuka setelah saling *Like*.
- **Reservasi Kuota & Waitlist**: Konfirmasi kategori kamar oleh kedua belah pihak dengan pembaruan kuota otomatis dan antrean *waitlist* FIFO.
- **Dashboard Admin Asrama**: Pemantauan kuota kamar, *auto-match*, pemrosesan *waitlist*, penetapan nomor kamar fisik, dan ekspor data CSV.
