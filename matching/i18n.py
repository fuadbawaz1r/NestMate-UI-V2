SUPPORTED_LANGUAGES = ('id', 'en')
LANG_SESSION_KEY = 'nestmate_lang'


def normalize_lang(lang: str | None) -> str:
    if lang and lang.lower().startswith('en'):
        return 'en'
    return 'id'


def get_request_lang(request) -> str:
    if request is None:
        return 'id'
    session = getattr(request, 'session', None)
    if session is not None and LANG_SESSION_KEY in session:
        return normalize_lang(session.get(LANG_SESSION_KEY))
    return 'id'


def tr(request_or_lang, id_text: str, en_text: str) -> str:
    if isinstance(request_or_lang, str):
        lang = normalize_lang(request_or_lang)
    else:
        lang = get_request_lang(request_or_lang)
    return en_text if lang == 'en' else id_text


_REASON_MAP_EN = {
    'Jam tidur kalian sama': 'You share the same sleep schedule',
    'Jadwal tidur fleksibel saling menyesuaikan': 'Flexible sleep schedules adapt well',
    'Standar kebersihan mirip': 'Similar cleanliness standards',
    'Toleransi kebisingan mirip': 'Similar noise tolerance',
    'Preferensi tamu sejalan': 'Aligned guest preferences',
    'Tipe kamar dan budget kalian saling cocok': 'Room type and budget match well',
    'Tipe kamar & budget kalian cocok': 'Room type and budget match well',
}


def translate_reason(reason: str, lang: str) -> str:
    if normalize_lang(lang) != 'en':
        return reason
    if reason in _REASON_MAP_EN:
        return _REASON_MAP_EN[reason]
    if reason.startswith('Sama-sama suka '):
        rest = reason[len('Sama-sama suka '):]
        return f'Both like {rest}'
    return reason


# ---------------------------------------------------------------------------
# Terjemahan pesan flash, error validasi, dan error service (ID -> EN).
# Pesan sumber tetap Bahasa Indonesia; diterjemahkan saat render di template.
# ---------------------------------------------------------------------------
import re  # noqa: E402

_TEXT_MAP_EN = {
    # views / flash
    'Akun berhasil dibuat! Lengkapi survey gaya hidup untuk mulai mencari teman sekamar.':
        'Account created! Complete the lifestyle survey to start finding a roommate.',
    'SSO UI sedang dinonaktifkan sementara. Silakan masuk menggunakan akun @ui.ac.id.':
        'SSO UI is temporarily unavailable. Please sign in with your @ui.ac.id account.',
    'SSO UI tidak aktif.': 'SSO UI is not active.',
    'Ticket SSO UI tidak ditemukan. Silakan coba login ulang.':
        'SSO UI ticket not found. Please try signing in again.',
    'Autentikasi SSO UI gagal.': 'SSO UI authentication failed.',
    'Kamu telah keluar dari NestMate UI.': 'You have been signed out of NestMate UI.',
    'Profil mahasiswa tidak ditemukan.': 'Student profile not found.',
    'Preferensi tidak dapat diubah saat kamu sedang memiliki pasangan aktif.':
        'Preferences cannot be changed while you have an active pair.',
    'Survey tersimpan! Berikut rekomendasi teman sekamar yang paling cocok untukmu.':
        'Survey saved! Here are the roommate recommendations that fit you best.',
    'Silakan lengkapi profil dan survey gaya hidup terlebih dahulu.':
        'Please complete your profile and lifestyle survey first.',
    'Kandidat dilewati.': 'Candidate skipped.',
    'Persetujuan kamu tercatat! Menunggu persetujuan teman sekamar.':
        'Your approval is recorded! Waiting for your roommate to approve.',
    'Pasangan dibatalkan. Status kalian kembali mencari roommate dan kuota kamar (jika terkonfirmasi) dikembalikan.':
        'Pair cancelled. You are both looking again and any reserved room quota has been restored.',
    'Tidak ada pasangan baru yang dapat dibentuk dari mahasiswa berstatus looking saat ini.':
        'No new pairs can be formed from students currently in looking status.',
    'Gagal menyimpan tipe kamar. Periksa kembali input.':
        'Failed to save room type. Please check your input.',
    # service / validation errors
    'Tidak dapat melakukan swipe ke diri sendiri.': 'You cannot swipe on yourself.',
    'Matching hanya berlaku untuk mahasiswa dengan gender sama.':
        'Matching is only available between students of the same gender.',
    'Status kamu saat ini tidak sedang mencari roommate.':
        'You are not currently looking for a roommate.',
    'Kandidat tersebut sudah tidak tersedia untuk matching.':
        'That candidate is no longer available for matching.',
    'Pasangan ini sudah diproses atau dibatalkan.': 'This pair has already been processed or cancelled.',
    'Tipe kamar belum dipilih.': 'Room type has not been selected.',
    'Pasangan ini tidak berada pada status matched.': 'This pair is not in matched status.',
    'Kamu bukan bagian dari pasangan ini.': 'You are not part of this pair.',
    'Tipe kamar tersebut tidak masuk daftar feasible bersama.':
        'That room type is not in the shared feasible list.',
    'Silakan pilih tipe kamar terlebih dahulu.': 'Please choose a room type first.',
    'Hanya pasangan berstatus matched yang dapat dikonfirmasi.':
        'Only pairs in matched status can be confirmed.',
    'Tipe kamar tidak feasible untuk kedua mahasiswa.': 'Room type is not feasible for both students.',
    'Tidak ada tipe kamar yang feasible untuk pasangan ini.':
        'No feasible room type exists for this pair.',
    'Pasangan yang sudah mendapatkan nomor kamar tidak dapat dibatalkan.':
        'A pair that already has a room number cannot be cancelled.',
    'Pasangan ini sudah dibatalkan.': 'This pair has already been cancelled.',
    'Kamu tidak memiliki akses untuk membatalkan pasangan ini.':
        'You do not have permission to cancel this pair.',
    'Nomor kamar tidak boleh kosong.': 'Room number must not be empty.',
    'Nomor kamar hanya dapat diisi untuk pasangan berstatus confirmed.':
        'Room numbers can only be set for pairs in confirmed status.',
    # forms
    'Registrasi wajib menggunakan email resmi berakhiran @ui.ac.id.':
        'Registration requires an official email ending in @ui.ac.id.',
    'Email @ui.ac.id ini sudah terdaftar.': 'This @ui.ac.id email is already registered.',
    'NPM harus berupa angka minimal 8 digit.': 'NPM must be numeric with at least 8 digits.',
    'NPM ini sudah terdaftar.': 'This NPM is already registered.',
    'NPM ini sudah terdaftar pada akun lain.': 'This NPM is registered to another account.',
    'NPM wajib diisi sebelum mulai mencari roommate.': 'NPM is required before looking for a roommate.',
    'Konfirmasi kata sandi tidak cocok.': 'Password confirmation does not match.',
    'Username/Email/NPM atau kata sandi salah.': 'Incorrect username/email/NPM or password.',
    'Akun ini tidak aktif.': 'This account is inactive.',
    'Pilih minimal 1 kategori kamar yang kamu terima.': 'Select at least 1 room category you accept.',
    'Pilih jenis kelamin.': 'Please select a gender.',
    'Pilih fakultas.': 'Please select a faculty.',
    'Angkatan wajib diisi.': 'Cohort year is required.',
    'Budget kamu lebih rendah dari harga semua kategori kamar yang dipilih. Naikkan budget atau pilih kategori yang lebih murah.':
        'Your budget is lower than every selected room category. Raise your budget or choose a cheaper category.',
    'Sisa kamar tidak boleh melebihi total kamar.': 'Remaining rooms cannot exceed total rooms.',
    # CAS
    'Respon dari server SSO UI kosong.': 'The SSO UI server returned an empty response.',
    'Ticket SSO tidak ditemukan.': 'SSO ticket not found.',
    'Tidak dapat memverifikasi tiket ke server SSO UI saat ini. Silakan coba lagi atau masuk menggunakan akun @ui.ac.id.':
        'Unable to verify the ticket with the SSO UI server right now. Please try again or sign in with your @ui.ac.id account.',
    'Tiket SSO tidak valid atau sudah kedaluwarsa.': 'The SSO ticket is invalid or has expired.',
    # access control
    'Hanya mahasiswa yang dapat melakukan swipe.': 'Only students can swipe.',
    'Aksi swipe tidak valid.': 'Invalid swipe action.',
    'Kamu tidak memiliki akses ke halaman pasangan ini.': 'You do not have access to this pair page.',
}

_TEXT_PATTERNS_EN = [
    (re.compile(r'^Berhasil masuk via SSO UI sebagai (.+)\. Lengkapi survey terlebih dahulu\.$'),
     r'Signed in via SSO UI as \1. Please complete the survey first.'),
    (re.compile(r'^Mutual Match! Kamu cocok dengan (.+) \((.+)%\)\.$'),
     r'Mutual Match! You matched with \1 (\2%).'),
    (re.compile(r'^Like terkirim ke (.+)\. Menunggu respons balik\.$'),
     r'Like sent to \1. Waiting for a response.'),
    (re.compile(r'^Konfirmasi berhasil! Kuota (.+) telah direservasi untuk kalian\.$'),
     r'Confirmed! Quota for \1 has been reserved for you both.'),
    (re.compile(r'^Kuota (.+) sedang penuh\. Pasangan kalian masuk Waitlist\.$'),
     r'Quota for \1 is full. Your pair has been added to the Waitlist.'),
    (re.compile(r'^Auto-match selesai: (\d+) pasangan baru berhasil dibuat dengan status matched\.$'),
     r'Auto-match complete: \1 new pair(s) created with matched status.'),
    (re.compile(r'^Waitlist diproses: (\d+) dari (\d+) pasangan waitlist berhasil dikonfirmasi\.$'),
     r'Waitlist processed: \1 of \2 waitlisted pair(s) confirmed.'),
    (re.compile(r"^Nomor kamar '(.+)' ditetapkan untuk pasangan #(\d+)\.$"),
     r"Room number '\1' assigned to pair #\2."),
    (re.compile(r'^Pasangan #(\d+) dikonfirmasi pada tipe (.+)\.$'),
     r'Pair #\1 confirmed on room type \2.'),
    (re.compile(r'^Kuota (.+) penuh; pasangan #(\d+) masuk Waitlist\.$'),
     r'Quota for \1 is full; pair #\2 added to the Waitlist.'),
    (re.compile(r'^Pasangan #(\d+) dibatalkan\.$'), r'Pair #\1 cancelled.'),
    (re.compile(r"^Tipe kamar '(.+)' berhasil disimpan\.$"), r"Room type '\1' saved successfully."),
    (re.compile(r'^Respon XML CAS tidak valid: (.+)$'), r'Invalid CAS XML response: \1'),
]


def translate_text(text, lang: str) -> str:
    """Terjemahkan pesan sistem (ID -> EN). Teks tak dikenal dikembalikan apa adanya."""
    text = str(text)
    if normalize_lang(lang) != 'en':
        return text
    if text in _TEXT_MAP_EN:
        return _TEXT_MAP_EN[text]
    for pattern, repl in _TEXT_PATTERNS_EN:
        if pattern.match(text):
            return pattern.sub(repl, text)
    return text


def translate_size_note(size_note: str, lang: str) -> str:
    """Terjemahkan keterangan ukuran kamar dari DB (mis. laki-laki/perempuan) saat mode EN."""
    text = str(size_note or '')
    if normalize_lang(lang) != 'en':
        return text
    text = re.sub(r'\blaki-laki\b', 'male', text, flags=re.IGNORECASE)
    text = re.sub(r'\bperempuan\b', 'female', text, flags=re.IGNORECASE)
    return text
