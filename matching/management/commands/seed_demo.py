from django.contrib.auth.models import User
from django.core.management.base import BaseCommand
from django.db import transaction

from matching.models import RoommatePair, RoomType, StudentProfile, Swipe


class Command(BaseCommand):
    help = 'Seed data awal 4 RoomType asrama UI, akun admin, dan 16 mahasiswa dummy (idempoten).'

    def add_arguments(self, parser):
        parser.add_argument(
            '--reset',
            action='store_true',
            help='Hapus seluruh data Swipe, RoommatePair, StudentProfile, dan RoomType sebelum seed ulang.',
        )

    @transaction.atomic
    def handle(self, *args, **options):
        if options.get('reset'):
            Swipe.objects.all().delete()
            RoommatePair.objects.all().delete()
            StudentProfile.objects.all().delete()
            RoomType.objects.all().delete()
            User.objects.filter(is_superuser=False).delete()
            self.stdout.write(self.style.WARNING('Data lama berhasil dibersihkan.'))

        room_specs = [
            {
                'name': 'Standar Non AC',
                'price': 500000,
                'has_ac': False,
                'size_note': '2,5 x 3 m',
                'remaining_rooms': 35,
            },
            {
                'name': 'Superior Non AC',
                'price': 650000,
                'has_ac': False,
                'size_note': '4,5 x 4,8 m',
                'remaining_rooms': 12,
            },
            {
                'name': 'Standar AC',
                'price': 1000000,
                'has_ac': True,
                'size_note': '4,5 x 4,8 m (laki-laki), 2,5 x 3 m (perempuan)',
                'remaining_rooms': 4,
            },
            {
                'name': 'Superior AC',
                'price': 1500000,
                'has_ac': True,
                'size_note': '4,5 x 4,8 m',
                'remaining_rooms': 5,
            },
        ]

        rt_map = {}
        for spec in room_specs:
            rt, created = RoomType.objects.get_or_create(
                name=spec['name'],
                defaults={
                    'price': spec['price'],
                    'has_ac': spec['has_ac'],
                    'size_note': spec['size_note'],
                    'total_rooms': spec['remaining_rooms'],
                    'remaining_rooms': spec['remaining_rooms'],
                },
            )
            if not created and options.get('reset'):
                rt.price = spec['price']
                rt.has_ac = spec['has_ac']
                rt.size_note = spec['size_note']
                rt.total_rooms = spec['remaining_rooms']
                rt.remaining_rooms = spec['remaining_rooms']
                rt.save()
            rt_map[spec['name']] = rt

        # Admin akun
        admin_user, _ = User.objects.get_or_create(
            username='admin',
            defaults={
                'email': 'admin.asrama@ui.ac.id',
                'first_name': 'Admin',
                'last_name': 'Asrama UI',
                'is_staff': True,
                'is_superuser': True,
            },
        )
        admin_user.is_staff = True
        admin_user.is_superuser = True
        admin_user.set_password('admin12345')
        admin_user.save()

        students_data = [
            # 2 Demo Laki-laki kompatibel tinggi di Standar Non AC & Superior Non AC
            {
                'username': 'demo1',
                'npm': '2406000001',
                'email': 'rafli.demo@ui.ac.id',
                'first_name': 'Rafli',
                'last_name': 'Pratama',
                'nickname': 'Rafli',
                'gender': 'M',
                'faculty': 'Fasilkom',
                'angkatan': 2024,
                'budget_max': 700000,
                'types': ['Standar Non AC', 'Superior Non AC'],
                'sleep': 'early',
                'clean': 4,
                'noise': 2,
                'guest': 2,
                'interests': ['Ngoding', 'Baca Buku', 'Olahraga', 'Kopi'],
            },
            {
                'username': 'demo2',
                'npm': '2406000002',
                'email': 'dimas.demo@ui.ac.id',
                'first_name': 'Dimas',
                'last_name': 'Nugroho',
                'nickname': 'Dimas',
                'gender': 'M',
                'faculty': 'FT',
                'angkatan': 2024,
                'budget_max': 750000,
                'types': ['Standar Non AC', 'Superior Non AC'],
                'sleep': 'early',
                'clean': 4,
                'noise': 2,
                'guest': 2,
                'interests': ['Ngoding', 'Baca Buku', 'Musik', 'Kopi'],
            },
            # 1 Pasangan Demo Laki-laki feasible di Standar AC (untuk demo kuota 4 -> 3)
            {
                'username': 'ac1',
                'npm': '2406000003',
                'email': 'bagas.ac@ui.ac.id',
                'first_name': 'Bagas',
                'last_name': 'Wijaya',
                'nickname': 'Bagas',
                'gender': 'M',
                'faculty': 'FEB',
                'angkatan': 2024,
                'budget_max': 1100000,
                'types': ['Standar AC'],
                'sleep': 'night',
                'clean': 4,
                'noise': 3,
                'guest': 2,
                'interests': ['Gaming', 'Film & Anime', 'Musik'],
            },
            {
                'username': 'ac2',
                'npm': '2406000004',
                'email': 'farhan.ac@ui.ac.id',
                'first_name': 'Farhan',
                'last_name': 'Rizky',
                'nickname': 'Farhan',
                'gender': 'M',
                'faculty': 'Fasilkom',
                'angkatan': 2024,
                'budget_max': 1200000,
                'types': ['Standar AC', 'Superior AC'],
                'sleep': 'night',
                'clean': 4,
                'noise': 3,
                'guest': 2,
                'interests': ['Gaming', 'Film & Anime', 'Ngoding'],
            },
            # 6 Mahasiswa Laki-laki tambahan (total 10 Laki-laki)
            {
                'username': '2406000005',
                'npm': '2406000005',
                'email': 'arya.putra@ui.ac.id',
                'first_name': 'Arya',
                'last_name': 'Putra',
                'nickname': 'Arya',
                'gender': 'M',
                'faculty': 'FMIPA',
                'angkatan': 2025,
                'budget_max': 650000,
                'types': ['Standar Non AC', 'Superior Non AC'],
                'sleep': 'flex',
                'clean': 3,
                'noise': 3,
                'guest': 3,
                'interests': ['Olahraga', 'Musik', 'Gaming'],
            },
            {
                'username': '2406000006',
                'npm': '2406000006',
                'email': 'bima.sakha@ui.ac.id',
                'first_name': 'Bima',
                'last_name': 'Sakha',
                'nickname': 'Bima',
                'gender': 'M',
                'faculty': 'FH',
                'angkatan': 2023,
                'budget_max': 1500000,
                'types': ['Superior Non AC', 'Standar AC', 'Superior AC'],
                'sleep': 'early',
                'clean': 5,
                'noise': 1,
                'guest': 1,
                'interests': ['Baca Buku', 'Diskusi & Organisasi'],
            },
            {
                'username': '2406000007',
                'npm': '2406000007',
                'email': 'ilham.fajar@ui.ac.id',
                'first_name': 'Ilham',
                'last_name': 'Fajar',
                'nickname': 'Ilham',
                'gender': 'M',
                'faculty': 'FT',
                'angkatan': 2025,
                'budget_max': 500000,
                'types': ['Standar Non AC'],
                'sleep': 'night',
                'clean': 2,
                'noise': 4,
                'guest': 4,
                'interests': ['Gaming', 'Olahraga', 'Film & Anime'],
            },
            {
                'username': '2406000008',
                'npm': '2406000008',
                'email': 'kevin.tan@ui.ac.id',
                'first_name': 'Kevin',
                'last_name': 'Tanjung',
                'nickname': 'Kevin',
                'gender': 'M',
                'faculty': 'FEB',
                'angkatan': 2024,
                'budget_max': 1600000,
                'types': ['Standar AC', 'Superior AC'],
                'sleep': 'flex',
                'clean': 5,
                'noise': 2,
                'guest': 2,
                'interests': ['Fotografi', 'Musik', 'Kopi'],
            },
            {
                'username': '2406000009',
                'npm': '2406000009',
                'email': 'naufal.hakim@ui.ac.id',
                'first_name': 'Naufal',
                'last_name': 'Hakim',
                'nickname': 'Naufal',
                'gender': 'M',
                'faculty': 'FISIP',
                'angkatan': 2025,
                'budget_max': 700000,
                'types': ['Standar Non AC', 'Superior Non AC'],
                'sleep': 'night',
                'clean': 3,
                'noise': 4,
                'guest': 3,
                'interests': ['Diskusi & Organisasi', 'Musik', 'Masak'],
            },
            {
                'username': '2406000010',
                'npm': '2406000010',
                'email': 'yoga.mahendra@ui.ac.id',
                'first_name': 'Yoga',
                'last_name': 'Mahendra',
                'nickname': 'Yoga',
                'gender': 'M',
                'faculty': 'Vokasi',
                'angkatan': 2025,
                'budget_max': 550000,
                'types': ['Standar Non AC'],
                'sleep': 'flex',
                'clean': 4,
                'noise': 2,
                'guest': 1,
                'interests': ['Olahraga', 'Masak', 'Baca Buku'],
            },
            # 6 Mahasiswa Perempuan
            {
                'username': 'demo_f1',
                'npm': '2406000011',
                'email': 'alya.putri@ui.ac.id',
                'first_name': 'Alya',
                'last_name': 'Putri',
                'nickname': 'Alya',
                'gender': 'F',
                'faculty': 'FK',
                'angkatan': 2024,
                'budget_max': 1000000,
                'types': ['Superior Non AC', 'Standar AC'],
                'sleep': 'early',
                'clean': 5,
                'noise': 1,
                'guest': 1,
                'interests': ['Baca Buku', 'Musik', 'Masak'],
            },
            {
                'username': '2406000012',
                'npm': '2406000012',
                'email': 'nadia.sari@ui.ac.id',
                'first_name': 'Nadia',
                'last_name': 'Sari',
                'nickname': 'Nadia',
                'gender': 'F',
                'faculty': 'FF',
                'angkatan': 2024,
                'budget_max': 1100000,
                'types': ['Superior Non AC', 'Standar AC'],
                'sleep': 'early',
                'clean': 5,
                'noise': 2,
                'guest': 1,
                'interests': ['Baca Buku', 'K-Pop', 'Masak'],
            },
            {
                'username': '2406000013',
                'npm': '2406000013',
                'email': 'citra.ayu@ui.ac.id',
                'first_name': 'Citra',
                'last_name': 'Ayu',
                'nickname': 'Citra',
                'gender': 'F',
                'faculty': 'FPsi',
                'angkatan': 2025,
                'budget_max': 700000,
                'types': ['Standar Non AC', 'Superior Non AC'],
                'sleep': 'flex',
                'clean': 4,
                'noise': 3,
                'guest': 2,
                'interests': ['K-Pop', 'Fotografi', 'Film & Anime'],
            },
            {
                'username': '2406000014',
                'npm': '2406000014',
                'email': 'zahra.amalia@ui.ac.id',
                'first_name': 'Zahra',
                'last_name': 'Amalia',
                'nickname': 'Zahra',
                'gender': 'F',
                'faculty': 'FIB',
                'angkatan': 2025,
                'budget_max': 650000,
                'types': ['Standar Non AC', 'Superior Non AC'],
                'sleep': 'night',
                'clean': 3,
                'noise': 3,
                'guest': 3,
                'interests': ['Film & Anime', 'K-Pop', 'Baca Buku'],
            },
            {
                'username': '2406000015',
                'npm': '2406000015',
                'email': 'maya.lestari@ui.ac.id',
                'first_name': 'Maya',
                'last_name': 'Lestari',
                'nickname': 'Maya',
                'gender': 'F',
                'faculty': 'FIK',
                'angkatan': 2024,
                'budget_max': 500000,
                'types': ['Standar Non AC'],
                'sleep': 'early',
                'clean': 4,
                'noise': 2,
                'guest': 2,
                'interests': ['Masak', 'Olahraga', 'Musik'],
            },
            {
                'username': '2406000016',
                'npm': '2406000016',
                'email': 'salsa.billa@ui.ac.id',
                'first_name': 'Salsa',
                'last_name': 'Billa',
                'nickname': 'Salsa',
                'gender': 'F',
                'faculty': 'FIA',
                'angkatan': 2023,
                'budget_max': 1500000,
                'types': ['Standar AC', 'Superior AC'],
                'sleep': 'flex',
                'clean': 4,
                'noise': 2,
                'guest': 2,
                'interests': ['Fotografi', 'K-Pop', 'Diskusi & Organisasi'],
            },
        ]

        created_count = 0
        for item in students_data:
            existing_profile = StudentProfile.objects.select_related('user').filter(npm=item['npm']).first()
            if existing_profile:
                user = existing_profile.user
                if user.username != item['username']:
                    user.username = item['username']
                    user.set_password('demo12345')
                    user.save()
                continue

            user, u_created = User.objects.get_or_create(
                username=item['username'],
                defaults={
                    'email': item['email'],
                    'first_name': item['first_name'],
                    'last_name': item['last_name'],
                },
            )
            if u_created:
                user.set_password('demo12345')
                user.save()

            profile, p_created = StudentProfile.objects.get_or_create(
                user=user,
                defaults={
                    'npm': item['npm'],
                    'nickname': item['nickname'],
                    'gender': item['gender'],
                    'faculty': item['faculty'],
                    'angkatan': item['angkatan'],
                    'budget_max': item['budget_max'],
                    'sleep_schedule': item['sleep'],
                    'cleanliness': item['clean'],
                    'noise_tolerance': item['noise'],
                    'guest_frequency': item['guest'],
                    'interests': item['interests'],
                    'status': 'looking',
                },
            )
            if p_created:
                profile.acceptable_types.set([rt_map[name] for name in item['types']])
                created_count += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"Seed selesai: {len(rt_map)} RoomType, {created_count} profil baru (total {StudentProfile.objects.count()} mahasiswa)."
            )
        )
        self.stdout.write('--- Akun Demo ---')
        self.stdout.write('Admin   : admin / admin12345')
        self.stdout.write('Demo M1 : demo1 (atau rafli.demo@ui.ac.id) / demo12345 [Standar & Superior Non AC]')
        self.stdout.write('Demo M2 : demo2 (atau dimas.demo@ui.ac.id) / demo12345 [Standar & Superior Non AC]')
        self.stdout.write('Demo AC1: ac1 (atau bagas.ac@ui.ac.id) / demo12345 [Standar AC]')
        self.stdout.write('Demo AC2: ac2 (atau farhan.ac@ui.ac.id) / demo12345 [Standar AC]')
        self.stdout.write('Demo F1 : demo_f1 (atau alya.putri@ui.ac.id) / demo12345 [Perempuan]')
