import csv

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required, user_passes_test
from django.core.exceptions import ValidationError
from django.db.models import Count, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .cas import (
    build_cas_login_url,
    build_cas_logout_url,
    get_or_create_cas_user,
    validate_cas_ticket,
)
from .forms import (
    FlexibleLoginForm,
    RoomTypeQuotaForm,
    StudentRegistrationForm,
    SurveyForm,
)
from .i18n import LANG_SESSION_KEY, SUPPORTED_LANGUAGES, normalize_lang
from .models import RoommatePair, RoomType, StudentProfile
from .services import (
    admin_confirm_pair,
    assign_room_number,
    auto_match_remaining,
    cancel_pair,
    get_feasible_room_types,
    get_recommendations,
    process_waitlist,
    propose_or_agree_pair,
    record_swipe,
)


def staff_required(view_func):
    return user_passes_test(
        lambda u: u.is_authenticated and u.is_staff,
        login_url='login',
    )(view_func)


def _forbidden(request, detail):
    return render(request, 'error.html', {'status_code': 403, 'detail': detail}, status=403)


def _get_student_profile(user):
    return getattr(user, 'profile', None)


def set_language_view(request, lang):
    normalized = normalize_lang(lang)
    if normalized in SUPPORTED_LANGUAGES:
        request.session[LANG_SESSION_KEY] = normalized
    target = (
        request.POST.get('next')
        or request.GET.get('next')
        or request.META.get('HTTP_REFERER')
    )
    safe_target = _safe_next_url(request, target)
    return redirect(safe_target or 'home')


def home_view(request):
    room_types = RoomType.objects.all()
    if request.user.is_authenticated:
        profile = _get_student_profile(request.user)
        if request.user.is_staff and profile is None:
            return redirect('admin_dashboard')
        if profile:
            if profile.status == 'survey':
                return redirect('survey')
            if profile.status == 'looking':
                return redirect('feed')
            return redirect('status_page')
    return render(request, 'matching/home.html', {'room_types': room_types})


def register_view(request):
    if request.user.is_authenticated:
        return redirect('home')
    if request.method == 'POST':
        form = StudentRegistrationForm(request.POST)
        if form.is_valid():
            user, _profile = form.save()
            login(request, user)
            messages.success(
                request,
                'Akun berhasil dibuat! Lengkapi survey gaya hidup untuk mulai mencari teman sekamar.',
            )
            return redirect('survey')
    else:
        form = StudentRegistrationForm()
    return render(request, 'registration/register.html', {'form': form})


def _safe_next_url(request, candidate_url):
    if candidate_url and url_has_allowed_host_and_scheme(
        candidate_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return candidate_url
    return None


def login_view(request):
    if request.user.is_authenticated:
        return redirect('home')
    next_url = _safe_next_url(request, request.POST.get('next') or request.GET.get('next'))
    if request.method == 'POST':
        form = FlexibleLoginForm(request=request, data=request.POST)
        if form.is_valid():
            login(request, form.get_user())
            request.session['auth_via_sso'] = False
            if next_url:
                return redirect(next_url)
            return redirect('home')
    else:
        form = FlexibleLoginForm(request=request)
    return render(
        request,
        'registration/login.html',
        {
            'form': form,
            'next': next_url or '',
            'sso_enabled': getattr(settings, 'SSO_ENABLED', True),
            'demo_mode': getattr(settings, 'DEMO_MODE', True),
        },
    )


def sso_login_view(request):
    if not getattr(settings, 'SSO_ENABLED', True):
        messages.info(
            request,
            'SSO UI sedang dinonaktifkan sementara. Silakan masuk menggunakan akun @ui.ac.id.',
        )
        return redirect('login')

    safe_next = _safe_next_url(request, request.GET.get('next'))
    if safe_next:
        request.session['sso_next'] = safe_next
    else:
        request.session.pop('sso_next', None)

    return redirect(build_cas_login_url())


def sso_callback_view(request):
    if not getattr(settings, 'SSO_ENABLED', True):
        messages.info(request, 'SSO UI tidak aktif.')
        return redirect('login')

    ticket = (request.GET.get('ticket') or '').strip()
    if not ticket:
        messages.error(request, 'Ticket SSO UI tidak ditemukan. Silakan coba login ulang.')
        return redirect('login')

    result = validate_cas_ticket(ticket)
    if not result.get('success'):
        messages.error(request, result.get('error') or 'Autentikasi SSO UI gagal.')
        return redirect('login')

    user, profile = get_or_create_cas_user(result)
    login(request, user)
    request.session['auth_via_sso'] = True

    safe_next = _safe_next_url(request, request.session.pop('sso_next', None))
    if profile.status == 'survey' or not profile.gender or not profile.npm:
        messages.success(
            request,
            f"Berhasil masuk via SSO UI sebagai {user.get_full_name() or user.username}. Lengkapi survey terlebih dahulu.",
        )
        return redirect('survey')

    if safe_next:
        return redirect(safe_next)
    return redirect('home')


@require_POST
def logout_view(request):
    was_sso = request.session.pop('auth_via_sso', False)
    logout(request)
    if was_sso and getattr(settings, 'SSO_ENABLED', True):
        return redirect(build_cas_logout_url())
    messages.info(request, 'Kamu telah keluar dari NestMate UI.')
    return redirect('login')


@login_required
def survey_view(request):
    profile = _get_student_profile(request.user)
    if profile is None:
        if request.user.is_staff:
            return redirect('admin_dashboard')
        messages.error(request, 'Profil mahasiswa tidak ditemukan.')
        return redirect('home')

    active_pair = profile.get_active_pair()
    can_edit = profile.status in ('survey', 'looking') and active_pair is None

    if request.method == 'POST':
        if not can_edit:
            messages.warning(
                request,
                'Preferensi tidak dapat diubah saat kamu sedang memiliki pasangan aktif.',
            )
            return redirect('pair_detail', pair_id=active_pair.id)
        form = SurveyForm(request.POST, profile=profile)
        if form.is_valid():
            form.save(profile)
            messages.success(
                request,
                'Survey tersimpan! Berikut rekomendasi teman sekamar yang paling cocok untukmu.',
            )
            return redirect('feed')
    else:
        form = SurveyForm(profile=profile)

    return render(
        request,
        'matching/survey.html',
        {
            'form': form,
            'profile': profile,
            'can_edit': can_edit,
            'active_pair': active_pair,
            'room_types': RoomType.objects.all(),
        },
    )


@login_required
def feed_view(request):
    profile = _get_student_profile(request.user)
    if profile is None:
        if request.user.is_staff:
            return redirect('admin_dashboard')
        return redirect('home')

    if profile.status == 'survey' or not profile.gender or not profile.npm:
        messages.info(request, 'Silakan lengkapi profil dan survey gaya hidup terlebih dahulu.')
        return redirect('survey')

    active_pair = profile.get_active_pair()
    recommendations = get_recommendations(profile) if profile.status == 'looking' else []

    return render(
        request,
        'matching/feed.html',
        {
            'profile': profile,
            'active_pair': active_pair,
            'recommendations': recommendations,
        },
    )


@login_required
@require_POST
def swipe_view(request, candidate_id, action):
    profile = _get_student_profile(request.user)
    if profile is None:
        return _forbidden(request, 'Hanya mahasiswa yang dapat melakukan swipe.')
    if action not in ('like', 'pass'):
        return _forbidden(request, 'Aksi swipe tidak valid.')

    candidate = get_object_or_404(StudentProfile, pk=candidate_id)
    is_like = action == 'like'
    is_htmx = request.headers.get('HX-Request') == 'true'

    try:
        result = record_swipe(profile, candidate, is_like=is_like)
    except ValidationError as exc:
        if is_htmx:
            return render(
                request,
                'matching/partials/swipe_feedback.html',
                {'error': exc.message},
            )
        messages.error(request, exc.message)
        return redirect('feed')

    if result.get('matched'):
        pair = result['pair']
        partner = pair.partner_for(profile)
        if is_htmx:
            response = render(
                request,
                'matching/partials/match_celebration.html',
                {'pair': pair, 'partner': partner, 'profile': profile},
            )
            response['HX-Retarget'] = '#feed-container'
            response['HX-Reswap'] = 'innerHTML'
            return response
        messages.success(
            request,
            f"Mutual Match! Kamu cocok dengan {partner.full_name} ({pair.score}%).",
        )
        return redirect('pair_detail', pair_id=pair.id)

    if is_htmx:
        remaining_count = len(get_recommendations(profile))
        return render(
            request,
            'matching/partials/swipe_feedback.html',
            {
                'is_like': is_like,
                'candidate': candidate,
                'remaining_count': remaining_count,
            },
        )

    if is_like:
        messages.success(
            request,
            f"Like terkirim ke {candidate.masked_name}. Menunggu respons balik.",
        )
    else:
        messages.info(request, 'Kandidat dilewati.')
    return redirect('feed')


@login_required
def matches_list_view(request):
    profile = _get_student_profile(request.user)
    if profile is None:
        if request.user.is_staff:
            return redirect('admin_dashboard')
        return redirect('home')

    all_pairs = list(
        RoommatePair.objects.filter(Q(student_a=profile) | Q(student_b=profile))
        .select_related('student_a__user', 'student_b__user', 'room_type')
        .order_by('-created_at', '-id')
    )
    active_pair = next((p for p in all_pairs if p.is_active), None)
    past_pairs = [p for p in all_pairs if not p.is_active]

    active_partner = active_pair.partner_for(profile) if active_pair else None
    past_items = [{'pair': p, 'partner': p.partner_for(profile)} for p in past_pairs]

    return render(
        request,
        'matching/matches.html',
        {
            'profile': profile,
            'active_pair': active_pair,
            'active_partner': active_partner,
            'past_items': past_items,
        },
    )


def _pair_detail_context(pair: RoommatePair, viewer_profile: StudentProfile | None):
    feasible_types = get_feasible_room_types(
        pair.student_a, pair.student_b, require_available=False
    )
    if viewer_profile and viewer_profile.id in (pair.student_a_id, pair.student_b_id):
        partner = pair.partner_for(viewer_profile)
        my_agreed = pair.has_agreed(viewer_profile)
        partner_agreed = pair.agree_b if viewer_profile.id == pair.student_a_id else pair.agree_a
    else:
        partner = pair.student_b
        my_agreed = False
        partner_agreed = False

    return {
        'pair': pair,
        'profile': viewer_profile,
        'partner': partner,
        'feasible_types': feasible_types,
        'my_agreed': my_agreed,
        'partner_agreed': partner_agreed,
    }


@login_required
def pair_detail_view(request, pair_id):
    pair = get_object_or_404(
        RoommatePair.objects.select_related(
            'student_a__user', 'student_b__user', 'room_type'
        ),
        pk=pair_id,
    )
    profile = _get_student_profile(request.user)
    is_participant = profile is not None and profile.id in (pair.student_a_id, pair.student_b_id)
    if not is_participant and not request.user.is_staff:
        return _forbidden(request, 'Kamu tidak memiliki akses ke halaman pasangan ini.')

    context = _pair_detail_context(pair, profile)
    context['is_participant'] = is_participant
    return render(request, 'matching/pair_detail.html', context)


@login_required
@require_POST
def pair_confirm_view(request, pair_id):
    profile = _get_student_profile(request.user)
    pair = get_object_or_404(RoommatePair, pk=pair_id)
    if profile is None or profile.id not in (pair.student_a_id, pair.student_b_id):
        return _forbidden(request, 'Kamu bukan bagian dari pasangan ini.')

    room_type_id = request.POST.get('room_type_id')
    selected_room_type = None
    if room_type_id:
        selected_room_type = get_object_or_404(RoomType, pk=room_type_id)

    error_msg = None
    try:
        updated_pair = propose_or_agree_pair(
            pair.id, profile, room_type=selected_room_type
        )
    except ValidationError as exc:
        updated_pair = RoommatePair.objects.select_related(
            'student_a__user', 'student_b__user', 'room_type'
        ).get(pk=pair.id)
        error_msg = exc.message

    if request.headers.get('HX-Request') == 'true':
        updated_pair = RoommatePair.objects.select_related(
            'student_a__user', 'student_b__user', 'room_type'
        ).get(pk=pair.id)
        context = _pair_detail_context(updated_pair, profile)
        context['is_participant'] = True
        context['error_msg'] = error_msg
        return render(request, 'matching/partials/pair_action_card.html', context)

    if error_msg:
        messages.error(request, error_msg)
    elif updated_pair.status == 'confirmed':
        messages.success(
            request,
            f"Konfirmasi berhasil! Kuota {updated_pair.room_type.name} telah direservasi untuk kalian.",
        )
    elif updated_pair.status == 'waitlisted':
        messages.warning(
            request,
            f"Kuota {updated_pair.room_type.name} sedang penuh. Pasangan kalian masuk Waitlist.",
        )
    else:
        messages.success(
            request,
            'Persetujuan kamu tercatat! Menunggu persetujuan teman sekamar.',
        )
    return redirect('pair_detail', pair_id=pair.id)


@login_required
@require_POST
def pair_cancel_view(request, pair_id):
    profile = _get_student_profile(request.user)
    pair = get_object_or_404(RoommatePair, pk=pair_id)
    if profile is None or profile.id not in (pair.student_a_id, pair.student_b_id):
        return _forbidden(request, 'Kamu tidak memiliki akses untuk membatalkan pasangan ini.')

    try:
        cancel_pair(pair.id, actor_student=profile)
        messages.info(
            request,
            'Pasangan dibatalkan. Status kalian kembali mencari roommate dan kuota kamar (jika terkonfirmasi) dikembalikan.',
        )
        return redirect('feed')
    except ValidationError as exc:
        messages.error(request, exc.message)
        return redirect('pair_detail', pair_id=pair.id)


@login_required
def status_page_view(request):
    profile = _get_student_profile(request.user)
    if profile is None:
        if request.user.is_staff:
            return redirect('admin_dashboard')
        return redirect('home')

    active_pair = profile.get_active_pair()
    partner = active_pair.partner_for(profile) if active_pair else None

    return render(
        request,
        'matching/status.html',
        {
            'profile': profile,
            'active_pair': active_pair,
            'partner': partner,
        },
    )


# ==================== ADMIN VIEWS ====================


@staff_required
def admin_dashboard_view(request):
    room_types = RoomType.objects.all()
    status_counts_raw = dict(
        RoommatePair.objects.values_list('status').annotate(total=Count('id'))
    )
    pair_counts = {
        'matched': status_counts_raw.get('matched', 0),
        'confirmed': status_counts_raw.get('confirmed', 0),
        'waitlisted': status_counts_raw.get('waitlisted', 0),
        'assigned': status_counts_raw.get('assigned', 0),
        'cancelled': status_counts_raw.get('cancelled', 0),
    }
    student_counts_raw = dict(
        StudentProfile.objects.values_list('status').annotate(total=Count('id'))
    )
    unmatched_looking = student_counts_raw.get('looking', 0)
    unmatched_survey = student_counts_raw.get('survey', 0)

    confirmed_pairs = (
        RoommatePair.objects.filter(status='confirmed')
        .select_related('student_a__user', 'student_b__user', 'room_type')
        .order_by('created_at', 'id')
    )
    matched_pairs = (
        RoommatePair.objects.filter(status='matched')
        .select_related('student_a__user', 'student_b__user', 'room_type')
        .order_by('-created_at', '-id')
    )
    matched_items = [
        {
            'pair': p,
            'feasible_types': get_feasible_room_types(
                p.student_a, p.student_b, require_available=False
            ),
        }
        for p in matched_pairs
    ]
    waitlisted_pairs = (
        RoommatePair.objects.filter(status='waitlisted')
        .select_related('student_a__user', 'student_b__user', 'room_type')
        .order_by('created_at', 'id')
    )
    assigned_pairs = (
        RoommatePair.objects.filter(status='assigned')
        .select_related('student_a__user', 'student_b__user', 'room_type')
        .order_by('-created_at', '-id')
    )

    return render(
        request,
        'matching/admin_dashboard.html',
        {
            'room_types': room_types,
            'pair_counts': pair_counts,
            'unmatched_looking': unmatched_looking,
            'unmatched_survey': unmatched_survey,
            'total_unmatched': unmatched_looking + unmatched_survey,
            'confirmed_pairs': confirmed_pairs,
            'matched_items': matched_items,
            'waitlisted_pairs': waitlisted_pairs,
            'assigned_pairs': assigned_pairs,
        },
    )


@staff_required
@require_POST
def admin_auto_match_view(request):
    created = auto_match_remaining()
    if created:
        messages.success(
            request,
            f"Auto-match selesai: {len(created)} pasangan baru berhasil dibuat dengan status matched.",
        )
    else:
        messages.info(
            request,
            'Tidak ada pasangan baru yang dapat dibentuk dari mahasiswa berstatus looking saat ini.',
        )
    return redirect('admin_dashboard')


@staff_required
@require_POST
def admin_process_waitlist_view(request):
    result = process_waitlist()
    messages.success(
        request,
        f"Waitlist diproses: {result['confirmed']} dari {result['total_waitlisted']} pasangan waitlist berhasil dikonfirmasi.",
    )
    return redirect('admin_dashboard')


@staff_required
@require_POST
def admin_assign_room_view(request, pair_id):
    room_number = request.POST.get('room_number', '')
    try:
        pair = assign_room_number(pair_id, room_number)
        messages.success(
            request,
            f"Nomor kamar '{pair.room_number}' ditetapkan untuk pasangan #{pair.id}.",
        )
    except ValidationError as exc:
        messages.error(request, exc.message)
    return redirect('admin_dashboard')


@staff_required
@require_POST
def admin_confirm_pair_view(request, pair_id):
    rt_id = request.POST.get('room_type_id')
    rt = get_object_or_404(RoomType, pk=rt_id) if rt_id else None
    try:
        pair = admin_confirm_pair(pair_id, room_type=rt)
        if pair.status == 'confirmed':
            messages.success(
                request,
                f"Pasangan #{pair.id} dikonfirmasi pada tipe {pair.room_type.name}.",
            )
        else:
            messages.warning(
                request,
                f"Kuota {pair.room_type.name} penuh; pasangan #{pair.id} masuk Waitlist.",
            )
    except ValidationError as exc:
        messages.error(request, exc.message)
    return redirect('admin_dashboard')


@staff_required
@require_POST
def admin_cancel_pair_view(request, pair_id):
    try:
        pair = cancel_pair(pair_id)
        messages.info(request, f"Pasangan #{pair.id} dibatalkan.")
    except ValidationError as exc:
        messages.error(request, exc.message)
    return redirect('admin_dashboard')


@staff_required
def admin_room_types_view(request):
    room_types = RoomType.objects.all()
    if request.method == 'POST':
        rt_id = request.POST.get('room_type_id')
        instance = get_object_or_404(RoomType, pk=rt_id) if rt_id else None
        form = RoomTypeQuotaForm(request.POST, instance=instance)
        if form.is_valid():
            rt = form.save()
            messages.success(request, f"Tipe kamar '{rt.name}' berhasil disimpan.")
            return redirect('admin_room_types')
        messages.error(request, 'Gagal menyimpan tipe kamar. Periksa kembali input.')
        for field_errors in form.errors.values():
            for err in field_errors:
                messages.error(request, err)
    else:
        form = RoomTypeQuotaForm()

    return render(
        request,
        'matching/admin_room_types.html',
        {'room_types': room_types, 'form': form},
    )


@staff_required
def admin_export_csv_view(request):
    response = HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = 'attachment; filename="nestmate_ui_manifest.csv"'
    writer = csv.writer(response)
    writer.writerow(
        ['npm_a', 'nama_a', 'npm_b', 'nama_b', 'score', 'room_type', 'room_number', 'status']
    )

    pairs = RoommatePair.objects.select_related(
        'student_a__user', 'student_b__user', 'room_type'
    ).order_by('id')

    for pair in pairs:
        writer.writerow(
            [
                pair.student_a.npm,
                pair.student_a.full_name,
                pair.student_b.npm,
                pair.student_b.full_name,
                pair.score,
                pair.room_type.name if pair.room_type else '',
                pair.room_number,
                pair.status,
            ]
        )
    return response
