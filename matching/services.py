from contextlib import contextmanager
import threading

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import connection, transaction
from django.db.models import F, Q
import networkx as nx

from .models import RoommatePair, RoomType, StudentProfile, Swipe

_SQLITE_WRITE_LOCK = threading.RLock()


def is_demo_npc(student: StudentProfile | None) -> bool:
    """Kembalikan True jika DEMO_MODE aktif dan mahasiswa merupakan akun NPC (`npc_*`)."""
    if student is None or not getattr(settings, 'DEMO_MODE', False):
        return False
    return bool(student.user_id and student.user.username.startswith('npc_'))


@contextmanager
def _atomic_write():
    """Serialisasi transaksi tulis pada SQLite in-process sekaligus menjaga atomicity."""
    if connection.vendor == 'sqlite':
        with _SQLITE_WRITE_LOCK:
            with transaction.atomic():
                yield
    else:
        with transaction.atomic():
            yield


def get_feasible_room_types(
    student_a: StudentProfile,
    student_b: StudentProfile,
    require_available: bool = True,
) -> list[RoomType]:
    """Kembalikan daftar RoomType yang disetujui kedua mahasiswa & masuk budget keduanya."""
    max_budget = min(student_a.budget_max, student_b.budget_max)
    # `.all()` memanfaatkan prefetch_related bila tersedia (hindari N+1 di feed/auto-match).
    types_a = {rt.id: rt for rt in student_a.acceptable_types.all()}
    types_b = {rt.id for rt in student_b.acceptable_types.all()}
    feasible = [
        rt
        for rt_id, rt in types_a.items()
        if rt_id in types_b
        and rt.price <= max_budget
        and (not require_available or rt.remaining_rooms > 0)
    ]
    feasible.sort(key=lambda rt: (rt.price, rt.id))
    return feasible


def passes_hard_filter(
    student: StudentProfile,
    candidate: StudentProfile,
    ignore_swipes: bool = False,
) -> bool:
    """Cek apakah kandidat lolos seluruh hard filter untuk student."""
    if student.id == candidate.id:
        return False
    if student.gender != candidate.gender:
        return False
    if student.status != 'looking' or candidate.status != 'looking':
        return False
    if not ignore_swipes:
        if Swipe.objects.filter(from_student=student, to_student=candidate).exists():
            return False
    return len(get_feasible_room_types(student, candidate, require_available=True)) > 0


def compute_compatibility(
    student_a: StudentProfile,
    student_b: StudentProfile,
) -> tuple[int, list[str]]:
    """Hitung skor kompatibilitas (0-100) dan daftar alasan dalam bahasa Indonesia."""
    # 1. Sleep schedule (bobot 0.30)
    if student_a.sleep_schedule == student_b.sleep_schedule:
        sleep_val = 1.0
    elif 'flex' in (student_a.sleep_schedule, student_b.sleep_schedule):
        sleep_val = 0.5
    else:
        sleep_val = 0.0

    # 2. Cleanliness (bobot 0.25)
    clean_diff = abs(student_a.cleanliness - student_b.cleanliness)
    clean_val = 1.0 - clean_diff / 4.0

    # 3. Noise tolerance (bobot 0.20)
    noise_diff = abs(student_a.noise_tolerance - student_b.noise_tolerance)
    noise_val = 1.0 - noise_diff / 4.0

    # 4. Guest frequency (bobot 0.15)
    guest_diff = abs(student_a.guest_frequency - student_b.guest_frequency)
    guest_val = 1.0 - guest_diff / 4.0

    # 5. Interests Jaccard (bobot 0.10)
    raw_a = student_a.interests or []
    raw_b = student_b.interests or []
    map_a = {str(item).strip().lower(): str(item).strip() for item in raw_a if str(item).strip()}
    map_b = {str(item).strip().lower(): str(item).strip() for item in raw_b if str(item).strip()}
    set_a = set(map_a.keys())
    set_b = set(map_b.keys())
    union_ab = set_a | set_b
    common_keys = [k for k in map_a.keys() if k in set_b]
    interest_val = (len(set_a & set_b) / len(union_ab)) if union_ab else 0.0

    score = round(
        100
        * (
            0.30 * sleep_val
            + 0.25 * clean_val
            + 0.20 * noise_val
            + 0.15 * guest_val
            + 0.10 * interest_val
        )
    )

    reasons: list[str] = []
    if student_a.sleep_schedule == student_b.sleep_schedule:
        reasons.append("Jam tidur kalian sama")
    elif 'flex' in (student_a.sleep_schedule, student_b.sleep_schedule):
        reasons.append("Jadwal tidur fleksibel saling menyesuaikan")

    if clean_diff <= 1:
        reasons.append("Standar kebersihan mirip")
    if noise_diff <= 1:
        reasons.append("Toleransi kebisingan mirip")
    if guest_diff <= 1:
        reasons.append("Preferensi tamu sejalan")

    if len(common_keys) >= 2:
        first_two = [map_a[k] for k in common_keys[:2]]
        reasons.append(f"Sama-sama suka {first_two[0]} & {first_two[1]}")
    elif len(common_keys) == 1:
        reasons.append(f"Sama-sama suka {map_a[common_keys[0]]}")

    if not reasons:
        reasons.append("Tipe kamar dan budget kalian saling cocok")

    return score, reasons


def get_recommendations(student: StudentProfile) -> list[dict]:
    """Ambil daftar kandidat yang lolos hard filter, diurutkan dari skor tertinggi."""
    if student.status != 'looking':
        return []

    # Muat tipe kamar milik user sekali saja agar tidak query ulang per kandidat.
    student = (
        StudentProfile.objects.prefetch_related('acceptable_types')
        .select_related('user')
        .get(pk=student.pk)
    )
    swiped_ids = set(
        Swipe.objects.filter(from_student=student).values_list('to_student_id', flat=True)
    )
    candidates = (
        StudentProfile.objects.filter(gender=student.gender, status='looking')
        .exclude(id=student.id)
        .exclude(id__in=swiped_ids)
        .select_related('user')
        .prefetch_related('acceptable_types')
    )

    results = []
    for candidate in candidates:
        feasible = get_feasible_room_types(student, candidate, require_available=True)
        if not feasible:
            continue
        score, reasons = compute_compatibility(student, candidate)
        results.append(
            {
                'candidate': candidate,
                'score': score,
                'reasons': reasons,
                'feasible_types': feasible,
            }
        )

    results.sort(key=lambda item: (-item['score'], item['candidate'].id))
    return results


def _has_active_pair(student: StudentProfile) -> bool:
    return RoommatePair.objects.filter(
        Q(student_a=student) | Q(student_b=student),
        status__in=RoommatePair.ACTIVE_STATUSES,
    ).exists()


@_atomic_write()
def record_swipe(
    from_student: StudentProfile,
    to_student: StudentProfile,
    is_like: bool,
) -> dict:
    """Catat like/pass; jika reciprocal like, buat RoommatePair status=matched."""
    if from_student.id == to_student.id:
        raise ValidationError("Tidak dapat melakukan swipe ke diri sendiri.")

    ids = sorted([from_student.id, to_student.id])
    locked = {
        s.id: s
        for s in StudentProfile.objects.select_for_update()
        .select_related('user')
        .prefetch_related('acceptable_types')
        .filter(id__in=ids)
    }
    actor = locked[from_student.id]
    target = locked[to_student.id]

    if actor.gender != target.gender:
        raise ValidationError("Matching hanya berlaku untuk mahasiswa dengan gender sama.")
    if actor.status != 'looking' or _has_active_pair(actor):
        raise ValidationError("Status kamu saat ini tidak sedang mencari roommate.")
    if target.status != 'looking' or _has_active_pair(target):
        raise ValidationError("Kandidat tersebut sudah tidak tersedia untuk matching.")

    swipe, created = Swipe.objects.get_or_create(
        from_student=actor,
        to_student=target,
        defaults={'is_like': is_like},
    )
    if not created:
        return {'matched': False, 'pair': None, 'already_swiped': True}

    if is_like:
        if is_demo_npc(target) and not is_demo_npc(actor):
            Swipe.objects.get_or_create(
                from_student=target,
                to_student=actor,
                defaults={'is_like': True},
            )
        reciprocal = Swipe.objects.filter(
            from_student=target,
            to_student=actor,
            is_like=True,
        ).exists()
        if reciprocal:
            score, reasons = compute_compatibility(actor, target)
            a_stu, b_stu = (actor, target) if actor.id < target.id else (target, actor)
            pair = RoommatePair.objects.create(
                student_a=a_stu,
                student_b=b_stu,
                score=score,
                reasons=reasons,
                status='matched',
            )
            actor.status = 'matched'
            target.status = 'matched'
            actor.save(update_fields=['status'])
            target.save(update_fields=['status'])
            return {'matched': True, 'pair': pair, 'already_swiped': False}

    return {'matched': False, 'pair': None, 'already_swiped': False}


def reserve_quota_for_pair(pair_id: int) -> RoommatePair:
    """Reservasi kuota tipe kamar secara atomik untuk pair yang sudah disetujui kedua pihak."""
    with _atomic_write():
        pair = RoommatePair.objects.select_for_update().get(pk=pair_id)
        if pair.status != 'matched':
            raise ValidationError("Pasangan ini sudah diproses atau dibatalkan.")
        if not pair.room_type_id:
            raise ValidationError("Tipe kamar belum dipilih.")

        RoomType.objects.select_for_update().get(pk=pair.room_type_id)
        students = list(
            StudentProfile.objects.select_for_update()
            .filter(id__in=[pair.student_a_id, pair.student_b_id])
            .order_by('id')
        )

        updated_rows = RoomType.objects.filter(
            pk=pair.room_type_id,
            remaining_rooms__gt=0,
        ).update(remaining_rooms=F('remaining_rooms') - 1)
        new_status = 'confirmed' if updated_rows == 1 else 'waitlisted'

        pair.status = new_status
        pair.save(update_fields=['status'])
        for stu in students:
            stu.status = new_status
            stu.save(update_fields=['status'])

        pair.refresh_from_db()
        return pair


def propose_or_agree_pair(
    pair_id: int,
    student: StudentProfile,
    room_type: RoomType | None = None,
) -> RoommatePair:
    """Mahasiswa mengajukan tipe kamar atau menyetujui konfirmasi pasangan."""
    with _atomic_write():
        pair = (
            RoommatePair.objects.select_for_update()
            .select_related('student_a__user', 'student_b__user')
            .get(pk=pair_id)
        )
        if pair.status != 'matched':
            raise ValidationError("Pasangan ini tidak berada pada status matched.")
        if student.id not in (pair.student_a_id, pair.student_b_id):
            raise ValidationError("Kamu bukan bagian dari pasangan ini.")

        if room_type is not None:
            feasible = get_feasible_room_types(
                pair.student_a, pair.student_b, require_available=False
            )
            if room_type.id not in {rt.id for rt in feasible}:
                raise ValidationError("Tipe kamar tersebut tidak masuk daftar feasible bersama.")
            if pair.room_type_id != room_type.id:
                pair.room_type = room_type
                pair.agree_a = False
                pair.agree_b = False

        if pair.room_type_id is None:
            raise ValidationError("Silakan pilih tipe kamar terlebih dahulu.")

        if student.id == pair.student_a_id:
            pair.agree_a = True
            if is_demo_npc(pair.student_b) and not is_demo_npc(pair.student_a):
                pair.agree_b = True
        else:
            pair.agree_b = True
            if is_demo_npc(pair.student_a) and not is_demo_npc(pair.student_b):
                pair.agree_a = True

        pair.save(update_fields=['room_type', 'agree_a', 'agree_b'])

        if pair.agree_a and pair.agree_b:
            return reserve_quota_for_pair(pair.id)
        return pair


@_atomic_write()
def admin_confirm_pair(pair_id: int, room_type: RoomType | None = None) -> RoommatePair:
    """Admin mengonfirmasi pair status matched secara manual."""
    pair = RoommatePair.objects.select_for_update().get(pk=pair_id)
    if pair.status != 'matched':
        raise ValidationError("Hanya pasangan berstatus matched yang dapat dikonfirmasi.")

    if room_type is not None:
        feasible = get_feasible_room_types(
            pair.student_a, pair.student_b, require_available=False
        )
        if room_type.id not in {rt.id for rt in feasible}:
            raise ValidationError("Tipe kamar tidak feasible untuk kedua mahasiswa.")
        pair.room_type = room_type

    if pair.room_type_id is None:
        feasible = get_feasible_room_types(
            pair.student_a, pair.student_b, require_available=False
        )
        if not feasible:
            raise ValidationError("Tidak ada tipe kamar yang feasible untuk pasangan ini.")
        pair.room_type = feasible[0]

    pair.agree_a = True
    pair.agree_b = True
    pair.save(update_fields=['room_type', 'agree_a', 'agree_b'])
    return reserve_quota_for_pair(pair.id)


@_atomic_write()
def cancel_pair(pair_id: int, actor_student: StudentProfile | None = None) -> RoommatePair:
    """Batalkan pasangan selama status belum assigned; kembalikan kuota jika confirmed."""
    pair = RoommatePair.objects.select_for_update().get(pk=pair_id)
    if pair.status == 'assigned':
        raise ValidationError("Pasangan yang sudah mendapatkan nomor kamar tidak dapat dibatalkan.")
    if pair.status == 'cancelled':
        raise ValidationError("Pasangan ini sudah dibatalkan.")
    if actor_student is not None and actor_student.id not in (pair.student_a_id, pair.student_b_id):
        raise ValidationError("Kamu tidak memiliki akses untuk membatalkan pasangan ini.")

    if pair.status == 'confirmed' and pair.room_type_id:
        RoomType.objects.select_for_update().filter(pk=pair.room_type_id).update(
            remaining_rooms=F('remaining_rooms') + 1
        )

    students = list(
        StudentProfile.objects.select_for_update()
        .filter(id__in=[pair.student_a_id, pair.student_b_id])
        .order_by('id')
    )
    pair.status = 'cancelled'
    pair.agree_a = False
    pair.agree_b = False
    pair.save(update_fields=['status', 'agree_a', 'agree_b'])

    for stu in students:
        stu.status = 'looking'
        stu.save(update_fields=['status'])

    return pair


@_atomic_write()
def process_waitlist() -> dict:
    """Proses pasangan waitlisted berurutan berdasarkan created_at untuk reservasi ulang."""
    waitlisted_pairs = list(
        RoommatePair.objects.select_for_update()
        .filter(status='waitlisted')
        .order_by('created_at', 'id')
    )

    confirmed_count = 0
    for pair in waitlisted_pairs:
        if not pair.room_type_id:
            continue
        room_type = RoomType.objects.select_for_update().get(pk=pair.room_type_id)
        if room_type.remaining_rooms > 0:
            RoomType.objects.filter(pk=room_type.pk).update(
                remaining_rooms=F('remaining_rooms') - 1
            )
            pair.status = 'confirmed'
            pair.save(update_fields=['status'])
            StudentProfile.objects.select_for_update().filter(
                id__in=[pair.student_a_id, pair.student_b_id]
            ).update(status='confirmed')
            confirmed_count += 1

    return {'total_waitlisted': len(waitlisted_pairs), 'confirmed': confirmed_count}


@_atomic_write()
def assign_room_number(pair_id: int, room_number: str) -> RoommatePair:
    """Admin mengisi nomor kamar fisik untuk pasangan confirmed -> ubah ke assigned."""
    cleaned = (room_number or '').strip()
    if not cleaned:
        raise ValidationError("Nomor kamar tidak boleh kosong.")

    pair = RoommatePair.objects.select_for_update().get(pk=pair_id)
    if pair.status not in ('confirmed', 'assigned'):
        raise ValidationError("Nomor kamar hanya dapat diisi untuk pasangan berstatus confirmed.")

    pair.room_number = cleaned
    pair.status = 'assigned'
    pair.save(update_fields=['room_number', 'status'])

    StudentProfile.objects.select_for_update().filter(
        id__in=[pair.student_a_id, pair.student_b_id]
    ).update(status='assigned')

    return pair


@_atomic_write()
def auto_match_remaining() -> list[RoommatePair]:
    """Jalankan maximum-weight matching (NetworkX) pada mahasiswa berstatus looking."""
    looking_students = list(
        StudentProfile.objects.select_for_update()
        .filter(status='looking')
        .prefetch_related('acceptable_types')
        .order_by('id')
    )

    eligible = [stu for stu in looking_students if not _has_active_pair(stu)]
    graph = nx.Graph()
    edge_meta: dict[tuple[int, int], tuple[int, list[str], RoomType]] = {}

    for stu in eligible:
        graph.add_node(stu.id)

    n = len(eligible)
    for i in range(n):
        s1 = eligible[i]
        for j in range(i + 1, n):
            s2 = eligible[j]
            if s1.gender != s2.gender:
                continue
            feasible = get_feasible_room_types(s1, s2, require_available=True)
            if not feasible:
                continue
            score, reasons = compute_compatibility(s1, s2)
            # Gunakan bobot minimal 0.1 agar edge valid dengan skor 0 tetap masuk matching
            weight = max(float(score), 0.1)
            graph.add_edge(s1.id, s2.id, weight=weight)
            edge_meta[(s1.id, s2.id)] = (score, reasons, feasible[0])

    matching = nx.max_weight_matching(graph)
    student_map = {s.id: s for s in eligible}
    created_pairs: list[RoommatePair] = []

    for u, v in matching:
        a_id, b_id = (u, v) if u < v else (v, u)
        score, reasons, suggested_type = edge_meta[(a_id, b_id)]
        stu_a = student_map[a_id]
        stu_b = student_map[b_id]
        pair = RoommatePair.objects.create(
            student_a=stu_a,
            student_b=stu_b,
            score=score,
            reasons=reasons,
            room_type=suggested_type,
            status='matched',
        )
        stu_a.status = 'matched'
        stu_b.status = 'matched'
        stu_a.save(update_fields=['status'])
        stu_b.save(update_fields=['status'])
        created_pairs.append(pair)

    return created_pairs
