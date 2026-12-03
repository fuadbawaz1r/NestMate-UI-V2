# NestMate UI

Aplikasi web berbasis **Django 5.x** untuk mahasiswa Asrama Universitas Indonesia guna memilih teman sekamar (*roommate*) berdasarkan kompatibilitas gaya hidup, mutual match, dan reservasi kuota kategori kamar.

## Struktur Proyek

- `nestmate/settings.py`, `nestmate/urls.py` — Konfigurasi Django, SQLite, dan parameter CAS SSO UI.
- `matching/models.py` — Model `RoomType`, `StudentProfile`, `Swipe`, `RoommatePair`.
- `matching/services.py` — Logika matching (hard filter, skor kompatibilitas, mutual match, reservasi kuota atomik, cancel, waitlist FIFO, assign kamar, auto-match `networkx`).
- `matching/cas.py` — Client CAS SSO UI (`login`, `p3/serviceValidate`, XML parser, `logout`, sinkronisasi user/profile tanpa menyimpan password UI).
- `matching/forms.py` — Registrasi `@ui.ac.id`, login fleksibel (demo/lokal), survey 4 langkah, manajemen tipe kamar.
- `matching/views.py`, `matching/urls.py` — Views mahasiswa, HTMX swipe/konfirmasi, SSO callback, dan dashboard admin.
- `matching/management/commands/seed_demo.py` — Seeder idempoten 4 tipe kamar + 16 profil mahasiswa + akun admin.
- `matching/static/matching/rooms/` — Foto visual tiap kategori kamar.
- `templates/` — Template responsif mobile & desktop (Tailwind CSS CDN + HTMX).

## Menjalankan Proyek (Desktop & Mobile)

1. Aktifkan virtual environment dan instal dependensi:
   ```powershell
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   ```
2. Jalankan migrasi dan seed demo (idempoten):
   ```powershell
   .\.venv\Scripts\python.exe manage.py migrate
   .\.venv\Scripts\python.exe manage.py seed_demo
   ```
3. Jalankan server pengembangan (mendukung akses dari HP/mobile di jaringan Wi-Fi yang sama):
   ```powershell
   .\.venv\Scripts\python.exe manage.py runserver 0.0.0.0:8000
   ```
   - **Desktop**: buka `http://127.0.0.1:8000/`
   - **Mobile (Wi-Fi yang sama)**: cek IP lokal PC dengan `ipconfig`, lalu buka `http://<IP_LOKAL>:8000/`

## Akun Demo (hasil `seed_demo`)

Login mode demo dapat memakai **Username**, **Email `@ui.ac.id`**, atau **NPM**:

| Peran | Username / Email | Password | Catatan |
|---|---|---|---|
| Admin Asrama | `admin` / `admin.asrama@ui.ac.id` | `admin12345` | Dashboard `/manage/` & `/admin/` |
| Demo Laki-laki 1 | `demo1` / `rafli.demo@ui.ac.id` | `demo12345` | Feasible: Standar & Superior Non AC |
| Demo Laki-laki 2 | `demo2` / `dimas.demo@ui.ac.id` | `demo12345` | Feasible: Standar & Superior Non AC |
| Demo Standar AC 1 | `ac1` / `bagas.ac@ui.ac.id` | `demo12345` | Demo kuota Standar AC (`4 -> 3`) |
| Demo Standar AC 2 | `ac2` / `farhan.ac@ui.ac.id` | `demo12345` | Demo kuota Standar AC (`4 -> 3`) |
| Demo Perempuan 1 | `demo_f1` / `alya.putri@ui.ac.id` | `demo12345` | Matching khusus Perempuan |

## Konfigurasi SSO UI (CAS) & Verifikasi Atribut

Aplikasi mendukung login CAS UI (`/sso/login/` & `/sso/callback/`) sekaligus fallback Mode Demo melalui environment variables di `nestmate/settings.py`:

- `SSO_ENABLED` (default `True`): set `False` untuk menonaktifkan tombol SSO dan menjalankan mode demo murni.
- `DEMO_MODE` (default `True`): menampilkan form login username/password demo di halaman `/login/`.
- `CAS_SERVER_URL` (default `https://sso.ui.ac.id/cas2`): base URL server CAS UI.
- `CAS_SERVICE_URL` (default `http://127.0.0.1:8000/sso/callback/`): string `service` yang didaftarkan ke service registry CAS UI; dikirim identik byte-per-byte saat `/login` maupun `/p3/serviceValidate`.
- `CAS_LOGOUT_REDIRECT_URL` (default `http://127.0.0.1:8000/login/`): URL tujuan setelah logout CAS.
- `CAS_LOG_RAW_XML` (default `True`): saat development, logger `matching.cas` mencetak raw XML respons pertama dari `p3/serviceValidate` ke console untuk memverifikasi nama tag atribut (`nama`, `npm`, `fakultas`, `peran`, dll.) secara langsung.

## Menjalankan Unit & Integration Test

```powershell
.\.venv\Scripts\python.exe manage.py test matching -v 2
```
