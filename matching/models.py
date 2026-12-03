from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q


class RoomType(models.Model):
    """Kategori/tipe kamar asrama dengan kuota (bukan kamar fisik)."""

    name = models.CharField(max_length=100, unique=True)
    price = models.PositiveIntegerField(help_text="Harga per orang per bulan (Rp)")
    has_ac = models.BooleanField(default=False)
    size_note = models.CharField(max_length=150)
    total_rooms = models.PositiveIntegerField(default=0)
    remaining_rooms = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['price', 'id']
        verbose_name = 'Tipe Kamar'
        verbose_name_plural = 'Tipe Kamar'

    def __str__(self):
        return f"{self.name} (Rp {self.price:,}/bln - Sisa {self.remaining_rooms})"

    @property
    def occupied_rooms(self):
        return max(0, self.total_rooms - self.remaining_rooms)

    @property
    def fill_rate(self):
        if self.total_rooms <= 0:
            return 0.0
        return round((self.occupied_rooms / self.total_rooms) * 100, 1)

    @property
    def image_static_path(self):
        mapping = {
            'standar non ac': 'matching/rooms/standar-non-ac.jpg',
            'superior non ac': 'matching/rooms/superior-non-ac.jpg',
            'standar ac': 'matching/rooms/standar-ac.jpg',
            'superior ac': 'matching/rooms/superior-ac.jpg',
        }
        return mapping.get((self.name or '').strip().lower())


class StudentProfile(models.Model):
    """Profil mahasiswa penghuni/calon penghuni asrama UI."""

    GENDER_CHOICES = [
        ('M', 'Laki-laki'),
        ('F', 'Perempuan'),
    ]

    SLEEP_CHOICES = [
        ('early', 'Early Bird (Tidur < 22.30)'),
        ('night', 'Night Owl (Begadang > 23.30)'),
        ('flex', 'Fleksibel'),
    ]

    STATUS_CHOICES = [
        ('survey', 'Isi Survey'),
        ('looking', 'Mencari Roommate'),
        ('matched', 'Mutual Match'),
        ('confirmed', 'Terkonfirmasi'),
        ('waitlisted', 'Waitlist'),
        ('assigned', 'Kamar Ditetapkan'),
    ]

    FACULTY_CHOICES = [
        ('FT', 'Fakultas Teknik (FT)'),
        ('Fasilkom', 'Fakultas Ilmu Komputer (Fasilkom)'),
        ('FMIPA', 'Fakultas Matematika dan IPA (FMIPA)'),
        ('FEB', 'Fakultas Ekonomi dan Bisnis (FEB)'),
        ('FH', 'Fakultas Hukum (FH)'),
        ('FIB', 'Fakultas Ilmu Pengetahuan Budaya (FIB)'),
        ('FISIP', 'Fakultas Ilmu Sosial dan Ilmu Politik (FISIP)'),
        ('FPsi', 'Fakultas Psikologi (FPsi)'),
        ('FK', 'Fakultas Kedokteran (FK)'),
        ('FKG', 'Fakultas Kedokteran Gigi (FKG)'),
        ('FKM', 'Fakultas Kesehatan Masyarakat (FKM)'),
        ('FIK', 'Fakultas Ilmu Keperawatan (FIK)'),
        ('FF', 'Fakultas Farmasi (FF)'),
        ('FIA', 'Fakultas Ilmu Administrasi (FIA)'),
        ('Vokasi', 'Program Pendidikan Vokasi'),
    ]

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='profile',
    )
    npm = models.CharField(max_length=20, unique=True, null=True, blank=True)
    nickname = models.CharField(
        max_length=40,
        blank=True,
        default='',
        help_text='Nama panggilan yang tampil sebelum mutual match',
    )
    gender = models.CharField(max_length=1, choices=GENDER_CHOICES, blank=True, default='')
    faculty = models.CharField(max_length=100, blank=True, default='')
    angkatan = models.PositiveIntegerField(null=True, blank=True)
    budget_max = models.PositiveIntegerField(default=500000)
    acceptable_types = models.ManyToManyField(
        RoomType,
        blank=True,
        related_name='interested_students',
    )
    sleep_schedule = models.CharField(
        max_length=10,
        choices=SLEEP_CHOICES,
        default='flex',
    )
    cleanliness = models.PositiveSmallIntegerField(
        default=3,
        validators=[MinValueValidator(1), MaxValueValidator(5)],
    )
    noise_tolerance = models.PositiveSmallIntegerField(
        default=3,
        validators=[MinValueValidator(1), MaxValueValidator(5)],
    )
    guest_frequency = models.PositiveSmallIntegerField(
        default=3,
        validators=[MinValueValidator(1), MaxValueValidator(5)],
    )
    interests = models.JSONField(default=list, blank=True)
    status = models.CharField(
        max_length=15,
        choices=STATUS_CHOICES,
        default='survey',
    )

    class Meta:
        ordering = ['id']
        verbose_name = 'Profil Mahasiswa'
        verbose_name_plural = 'Profil Mahasiswa'

    def __str__(self):
        return f"{self.full_name} ({self.npm or 'NPM belum diisi'})"

    @property
    def full_name(self):
        name = self.user.get_full_name().strip()
        return name or self.user.username

    @property
    def initials(self):
        parts = [p for p in self.full_name.split() if p]
        if not parts:
            return 'M'
        return ' '.join(f"{p[0].upper()}." for p in parts[:2])

    @property
    def masked_name(self):
        if self.nickname and self.nickname.strip():
            return f"{self.nickname.strip()} ({self.initials})"
        return f"Mahasiswa {self.initials}"

    def get_active_pair(self):
        return RoommatePair.objects.filter(
            Q(student_a=self) | Q(student_b=self),
            status__in=RoommatePair.ACTIVE_STATUSES,
        ).select_related('student_a__user', 'student_b__user', 'room_type').first()


class Swipe(models.Model):
    """Interaksi like atau pass dari satu mahasiswa ke kandidat lain."""

    from_student = models.ForeignKey(
        StudentProfile,
        on_delete=models.CASCADE,
        related_name='swipes_made',
    )
    to_student = models.ForeignKey(
        StudentProfile,
        on_delete=models.CASCADE,
        related_name='swipes_received',
    )
    is_like = models.BooleanField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['from_student', 'to_student'],
                name='unique_swipe_pair',
            )
        ]
        ordering = ['-created_at']
        verbose_name = 'Swipe'
        verbose_name_plural = 'Swipe'

    def __str__(self):
        action = 'LIKE' if self.is_like else 'PASS'
        return f"{self.from_student.npm or self.from_student.user.username} -> {self.to_student.npm or self.to_student.user.username} ({action})"


class RoommatePair(models.Model):
    """Pasangan teman sekamar beserta status reservasi kuota & penempatan."""

    STATUS_CHOICES = [
        ('matched', 'Matched'),
        ('confirmed', 'Confirmed'),
        ('waitlisted', 'Waitlisted'),
        ('assigned', 'Assigned'),
        ('cancelled', 'Cancelled'),
    ]
    ACTIVE_STATUSES = ('matched', 'confirmed', 'waitlisted', 'assigned')

    student_a = models.ForeignKey(
        StudentProfile,
        on_delete=models.CASCADE,
        related_name='pairs_as_a',
    )
    student_b = models.ForeignKey(
        StudentProfile,
        on_delete=models.CASCADE,
        related_name='pairs_as_b',
    )
    score = models.FloatField(default=0.0)
    reasons = models.JSONField(default=list, blank=True)
    room_type = models.ForeignKey(
        RoomType,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='pairs',
    )
    status = models.CharField(
        max_length=15,
        choices=STATUS_CHOICES,
        default='matched',
    )
    agree_a = models.BooleanField(default=False)
    agree_b = models.BooleanField(default=False)
    room_number = models.CharField(max_length=30, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at', 'id']
        verbose_name = 'Pasangan Roommate'
        verbose_name_plural = 'Pasangan Roommate'

    def clean(self):
        if self.student_a_id and self.student_b_id:
            if self.student_a_id == self.student_b_id:
                raise ValidationError('Mahasiswa tidak dapat dipasangkan dengan dirinya sendiri.')
            if self.student_a_id > self.student_b_id:
                self.student_a, self.student_b = self.student_b, self.student_a
                self.agree_a, self.agree_b = self.agree_b, self.agree_a

    def save(self, *args, **kwargs):
        if self.student_a_id and self.student_b_id and self.student_a_id > self.student_b_id:
            self.student_a, self.student_b = self.student_b, self.student_a
            self.agree_a, self.agree_b = self.agree_b, self.agree_a
        self.clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"Pair #{self.id}: {self.student_a.npm or self.student_a.user.username} & {self.student_b.npm or self.student_b.user.username} [{self.status}]"

    @property
    def is_active(self):
        return self.status in self.ACTIVE_STATUSES

    def partner_for(self, student):
        if student.id == self.student_a_id:
            return self.student_b
        if student.id == self.student_b_id:
            return self.student_a
        return None

    def has_agreed(self, student):
        if student.id == self.student_a_id:
            return self.agree_a
        if student.id == self.student_b_id:
            return self.agree_b
        return False
