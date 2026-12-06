from django import forms
from django.contrib.auth import authenticate
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError

from .models import RoomType, StudentProfile

PRESET_INTERESTS = [
    'Ngoding',
    'Gaming',
    'Olahraga',
    'Musik',
    'Film & Anime',
    'Baca Buku',
    'Masak',
    'Fotografi',
    'K-Pop',
    'Diskusi & Organisasi',
]


class StudentRegistrationForm(forms.Form):
    """Form registrasi mahasiswa lokal (demo mode) dengan validasi wajib email @ui.ac.id."""

    full_name = forms.CharField(
        label='Nama Lengkap',
        max_length=150,
        widget=forms.TextInput(attrs={'placeholder': 'Contoh: Budi Santoso'}),
    )
    nickname = forms.CharField(
        label='Nama Panggilan (Opsional)',
        max_length=40,
        required=False,
        widget=forms.TextInput(attrs={'placeholder': 'Tampil di kartu rekomendasi sebelum match'}),
    )
    email = forms.EmailField(
        label='Email UI (@ui.ac.id)',
        widget=forms.EmailInput(attrs={'placeholder': 'nama.anda@ui.ac.id'}),
    )
    npm = forms.CharField(
        label='NPM',
        max_length=20,
        widget=forms.TextInput(attrs={'placeholder': 'Contoh: 2406123456'}),
    )
    gender = forms.ChoiceField(
        label='Jenis Kelamin',
        choices=StudentProfile.GENDER_CHOICES,
    )
    faculty = forms.ChoiceField(
        label='Fakultas',
        choices=StudentProfile.FACULTY_CHOICES,
    )
    angkatan = forms.IntegerField(
        label='Angkatan',
        min_value=2018,
        max_value=2030,
        initial=2025,
    )
    password1 = forms.CharField(
        label='Kata Sandi',
        min_length=6,
        widget=forms.PasswordInput(attrs={'placeholder': 'Minimal 6 karakter'}),
    )
    password2 = forms.CharField(
        label='Konfirmasi Kata Sandi',
        widget=forms.PasswordInput(attrs={'placeholder': 'Ulangi kata sandi'}),
    )

    def clean_email(self):
        email = self.cleaned_data['email'].strip().lower()
        if not email.endswith('@ui.ac.id'):
            raise ValidationError('Registrasi wajib menggunakan email resmi berakhiran @ui.ac.id.')
        if User.objects.filter(email__iexact=email).exists():
            raise ValidationError('Email @ui.ac.id ini sudah terdaftar.')
        return email

    def clean_npm(self):
        npm = self.cleaned_data['npm'].strip()
        if not npm.isdigit() or len(npm) < 8:
            raise ValidationError('NPM harus berupa angka minimal 8 digit.')
        if StudentProfile.objects.filter(npm=npm).exists() or User.objects.filter(username=npm).exists():
            raise ValidationError('NPM ini sudah terdaftar.')
        return npm

    def clean(self):
        cleaned = super().clean()
        p1 = cleaned.get('password1')
        p2 = cleaned.get('password2')
        if p1 and p2 and p1 != p2:
            self.add_error('password2', 'Konfirmasi kata sandi tidak cocok.')
        return cleaned

    def save(self):
        data = self.cleaned_data
        parts = data['full_name'].strip().split(None, 1)
        first_name = parts[0]
        last_name = parts[1] if len(parts) > 1 else ''
        user = User.objects.create_user(
            username=data['npm'],
            email=data['email'],
            password=data['password1'],
            first_name=first_name,
            last_name=last_name,
        )
        profile = StudentProfile.objects.create(
            user=user,
            npm=data['npm'],
            nickname=data.get('nickname', '').strip(),
            gender=data['gender'],
            faculty=data['faculty'],
            angkatan=data['angkatan'],
            status='survey',
        )
        return user, profile


class FlexibleLoginForm(forms.Form):
    """Login menggunakan Username, Email @ui.ac.id, atau NPM."""

    identifier = forms.CharField(
        label='Username / Email @ui.ac.id / NPM',
        widget=forms.TextInput(attrs={'placeholder': 'nama@ui.ac.id, username, atau NPM'}),
    )
    password = forms.CharField(
        label='Kata Sandi',
        widget=forms.PasswordInput(attrs={'placeholder': 'Masukkan kata sandi'}),
    )

    def __init__(self, request=None, *args, **kwargs):
        self.request = request
        self.user_cache = None
        super().__init__(*args, **kwargs)

    def clean(self):
        cleaned = super().clean()
        identifier = (cleaned.get('identifier') or '').strip()
        password = cleaned.get('password') or ''
        if not identifier or not password:
            return cleaned

        username = identifier
        if '@' in identifier:
            matched_user = User.objects.filter(email__iexact=identifier).first()
            if matched_user:
                username = matched_user.username
        elif not User.objects.filter(username=identifier).exists():
            profile = StudentProfile.objects.select_related('user').filter(npm=identifier).first()
            if profile:
                username = profile.user.username

        self.user_cache = authenticate(self.request, username=username, password=password)
        if self.user_cache is None:
            raise ValidationError('Username/Email/NPM atau kata sandi salah.')
        if not self.user_cache.is_active:
            raise ValidationError('Akun ini tidak aktif.')
        return cleaned

    def get_user(self):
        return self.user_cache


class SurveyForm(forms.Form):
    """Form survey gaya hidup, identitas wajib (gender, npm), budget, dan kategori kamar."""

    SCALE_CHOICES = [
        (1, '1 - Sangat Santai / Rendah'),
        (2, '2 - Cukup Santai'),
        (3, '3 - Sedang / Seimbang'),
        (4, '4 - Cukup Ketat / Tinggi'),
        (5, '5 - Sangat Ketat / Tinggi'),
    ]

    npm = forms.CharField(
        label='NPM',
        max_length=20,
        required=False,
        widget=forms.TextInput(attrs={'placeholder': 'Contoh: 2406123456'}),
    )
    gender = forms.ChoiceField(
        label='Jenis Kelamin',
        choices=StudentProfile.GENDER_CHOICES,
        required=False,
    )
    faculty = forms.ChoiceField(
        label='Fakultas',
        choices=StudentProfile.FACULTY_CHOICES,
        required=False,
    )
    angkatan = forms.IntegerField(
        label='Angkatan',
        min_value=2018,
        max_value=2030,
        required=False,
    )
    nickname = forms.CharField(
        label='Nama Panggilan',
        max_length=40,
        required=False,
        help_text='Ditampilkan di kartu rekomendasi sebelum mutual match (identitas lengkap tetap rahasia).',
    )
    budget_max = forms.IntegerField(
        label='Budget Maksimal per Bulan (Rp)',
        min_value=300000,
        max_value=5000000,
        widget=forms.NumberInput(attrs={'step': 50000, 'placeholder': 'Contoh: 750000'}),
    )
    acceptable_types = forms.ModelMultipleChoiceField(
        label='Kategori Kamar yang Diterima',
        queryset=RoomType.objects.all(),
        widget=forms.CheckboxSelectMultiple,
        error_messages={'required': 'Pilih minimal 1 kategori kamar yang kamu terima.'},
    )
    sleep_schedule = forms.ChoiceField(
        label='Kebiasaan Jam Tidur',
        choices=StudentProfile.SLEEP_CHOICES,
    )
    cleanliness = forms.TypedChoiceField(
        label='Standar Kebersihan Kamar (1 = Santai, 5 = Sangat Rapi)',
        choices=SCALE_CHOICES,
        coerce=int,
    )
    noise_tolerance = forms.TypedChoiceField(
        label='Toleransi Kebisingan (1 = Butuh Tenang Total, 5 = Bebas Ramai)',
        choices=SCALE_CHOICES,
        coerce=int,
    )
    guest_frequency = forms.TypedChoiceField(
        label='Frekuensi Menerima Tamu (1 = Jarang/Tidak Pernah, 5 = Sering)',
        choices=SCALE_CHOICES,
        coerce=int,
    )
    preset_interests = forms.MultipleChoiceField(
        label='Minat & Hobi',
        choices=[(item, item) for item in PRESET_INTERESTS],
        widget=forms.CheckboxSelectMultiple,
        required=False,
    )
    extra_interests = forms.CharField(
        label='Minat Tambahan (pisahkan dengan koma)',
        required=False,
        widget=forms.TextInput(attrs={'placeholder': 'Contoh: Basket, Kopi, Podcast'}),
    )

    def __init__(self, *args, profile: StudentProfile | None = None, **kwargs):
        super().__init__(*args, **kwargs)
        self.profile = profile
        if profile and not self.is_bound:
            existing_interests = profile.interests or []
            preset_set = set(PRESET_INTERESTS)
            preset_selected = [i for i in existing_interests if i in preset_set]
            extra = [i for i in existing_interests if i not in preset_set]
            self.initial.update(
                {
                    'npm': profile.npm or '',
                    'gender': profile.gender or 'M',
                    'faculty': profile.faculty or 'Fasilkom',
                    'angkatan': profile.angkatan or 2025,
                    'nickname': profile.nickname,
                    'budget_max': profile.budget_max or 650000,
                    'acceptable_types': profile.acceptable_types.all(),
                    'sleep_schedule': profile.sleep_schedule,
                    'cleanliness': profile.cleanliness,
                    'noise_tolerance': profile.noise_tolerance,
                    'guest_frequency': profile.guest_frequency,
                    'preset_interests': preset_selected,
                    'extra_interests': ', '.join(extra),
                }
            )

    def clean_npm(self):
        raw = (self.cleaned_data.get('npm') or '').strip()
        if not raw and self.profile and self.profile.npm:
            return self.profile.npm
        if not raw:
            raise ValidationError('NPM wajib diisi sebelum mulai mencari roommate.')
        if not raw.isdigit() or len(raw) < 8:
            raise ValidationError('NPM harus berupa angka minimal 8 digit.')
        qs = StudentProfile.objects.filter(npm=raw)
        if self.profile:
            qs = qs.exclude(pk=self.profile.pk)
        if qs.exists():
            raise ValidationError('NPM ini sudah terdaftar pada akun lain.')
        return raw

    def clean_gender(self):
        val = (self.cleaned_data.get('gender') or '').strip()
        if not val and self.profile and self.profile.gender:
            return self.profile.gender
        if val not in ('M', 'F'):
            raise ValidationError('Pilih jenis kelamin.')
        return val

    def clean_faculty(self):
        val = (self.cleaned_data.get('faculty') or '').strip()
        if not val and self.profile and self.profile.faculty:
            return self.profile.faculty
        if not val:
            raise ValidationError('Pilih fakultas.')
        return val

    def clean_angkatan(self):
        val = self.cleaned_data.get('angkatan')
        if not val and self.profile and self.profile.angkatan:
            return self.profile.angkatan
        if not val:
            raise ValidationError('Angkatan wajib diisi.')
        return val

    def clean(self):
        cleaned = super().clean()
        budget = cleaned.get('budget_max')
        types = cleaned.get('acceptable_types')
        if budget and types and not any(rt.price <= budget for rt in types):
            self.add_error(
                'budget_max',
                'Budget kamu lebih rendah dari harga semua kategori kamar yang dipilih. '
                'Naikkan budget atau pilih kategori yang lebih murah.',
            )
        return cleaned

    def save(self, profile: StudentProfile) -> StudentProfile:
        data = self.cleaned_data
        interests = list(data.get('preset_interests') or [])
        extra_raw = data.get('extra_interests') or ''
        for token in extra_raw.split(','):
            cleaned = token.strip()
            if cleaned and cleaned.lower() not in {i.lower() for i in interests}:
                interests.append(cleaned)

        profile.npm = data['npm']
        profile.gender = data['gender']
        profile.faculty = data['faculty']
        profile.angkatan = data['angkatan']
        profile.nickname = (data.get('nickname') or '').strip()
        profile.budget_max = data['budget_max']
        profile.sleep_schedule = data['sleep_schedule']
        profile.cleanliness = data['cleanliness']
        profile.noise_tolerance = data['noise_tolerance']
        profile.guest_frequency = data['guest_frequency']
        profile.interests = interests
        if profile.status == 'survey':
            profile.status = 'looking'
        profile.save()
        profile.acceptable_types.set(data['acceptable_types'])
        return profile


class RoomTypeQuotaForm(forms.ModelForm):
    """Form admin untuk memperbarui informasi dan kuota kategori kamar."""

    class Meta:
        model = RoomType
        fields = ['name', 'price', 'has_ac', 'size_note', 'total_rooms', 'remaining_rooms']

    def clean(self):
        cleaned = super().clean()
        total = cleaned.get('total_rooms')
        remaining = cleaned.get('remaining_rooms')
        if total is not None and remaining is not None and remaining > total:
            self.add_error('remaining_rooms', 'Sisa kamar tidak boleh melebihi total kamar.')
        return cleaned
