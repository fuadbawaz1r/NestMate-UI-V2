import logging
import xml.etree.ElementTree as ET
from urllib.parse import urlencode

import requests
from django.conf import settings
from django.contrib.auth.models import User
from django.db import transaction

from .models import StudentProfile

logger = logging.getLogger('matching.cas')

CAS_NS_URI = 'http://www.yale.edu/tp/cas'
CAS_NS = {'cas': CAS_NS_URI}

_raw_xml_logged_once = False


def get_cas_service_url() -> str:
    """Ambil string service URL identik dari settings (byte-for-byte)."""
    return settings.CAS_SERVICE_URL


def build_cas_login_url(service_url: str | None = None) -> str:
    """Bangun URL redirect login CAS UI."""
    svc = service_url if service_url is not None else get_cas_service_url()
    query = urlencode({'service': svc})
    return f"{settings.CAS_SERVER_URL.rstrip('/')}/login?{query}"


def build_cas_logout_url(service_url: str | None = None) -> str:
    """Bangun URL redirect logout CAS UI."""
    svc = service_url if service_url is not None else settings.CAS_LOGOUT_REDIRECT_URL
    query = urlencode({'service': svc})
    return f"{settings.CAS_SERVER_URL.rstrip('/')}/logout?{query}"


def _strip_ns(tag: str) -> str:
    if '}' in tag:
        return tag.split('}', 1)[1]
    if ':' in tag:
        return tag.split(':', 1)[1]
    return tag


def parse_cas_validation_xml(xml_text: str) -> dict:
    """Parse XML response dari endpoint CAS serviceValidate."""
    global _raw_xml_logged_once
    cleaned_xml = (xml_text or '').strip()
    if not cleaned_xml:
        return {'success': False, 'error': 'Respon dari server SSO UI kosong.'}

    lower_prefix = cleaned_xml[:100].lower()
    if lower_prefix.startswith('<!doctype html') or lower_prefix.startswith('<html'):
        logger.warning('CAS mengembalikan halaman HTML alih-alih XML.')
        return {
            'success': False,
            'error': 'Server SSO UI mengembalikan halaman HTML (bukan XML). Periksa CAS_VALIDATE_PATH / CAS_SERVICE_URL atau masuk menggunakan akun @ui.ac.id.',
        }

    if getattr(settings, 'CAS_LOG_RAW_XML', False) and not _raw_xml_logged_once:
        logger.info('CAS raw XML response:\n%s', cleaned_xml)
        _raw_xml_logged_once = True

    try:
        root = ET.fromstring(cleaned_xml)
    except ET.ParseError as exc:
        return {'success': False, 'error': f'Respon XML CAS tidak valid: {exc}'}

    failure = root.find('cas:authenticationFailure', CAS_NS)
    if failure is not None:
        code = failure.attrib.get('code', 'AUTH_FAILURE')
        msg = (failure.text or '').strip() or 'Tiket SSO tidak valid atau sudah kedaluwarsa.'
        return {'success': False, 'error': msg, 'code': code}

    success_el = root.find('cas:authenticationSuccess', CAS_NS)
    if success_el is None:
        return {'success': False, 'error': 'Autentikasi CAS gagal: elemen authenticationSuccess tidak ditemukan.'}

    user_el = success_el.find('cas:user', CAS_NS)
    username = (user_el.text or '').strip() if user_el is not None else ''
    if not username:
        return {'success': False, 'error': 'Autentikasi CAS gagal: cas:user kosong.'}

    attributes: dict[str, str] = {}
    attrs_el = success_el.find('cas:attributes', CAS_NS)
    if attrs_el is not None:
        for child in attrs_el:
            key = _strip_ns(child.tag).strip()
            val = (child.text or '').strip()
            if key and val:
                attributes[key] = val

    for child in success_el:
        key = _strip_ns(child.tag).strip()
        if key in ('user', 'attributes', 'proxies', 'proxyGrantingTicket'):
            continue
        val = (child.text or '').strip()
        if key and val and key not in attributes:
            attributes[key] = val

    return {
        'success': True,
        'username': username,
        'attributes': attributes,
    }


def validate_cas_ticket(ticket: str, service_url: str | None = None) -> dict:
    """Validasi ticket CAS sekali pakai secara server-side ke serviceValidate."""
    cleaned_ticket = (ticket or '').strip()
    if not cleaned_ticket:
        return {'success': False, 'error': 'Ticket SSO tidak ditemukan.'}

    svc = service_url if service_url is not None else get_cas_service_url()
    validate_path = getattr(settings, 'CAS_VALIDATE_PATH', '/serviceValidate')
    if not validate_path.startswith('/'):
        validate_path = f'/{validate_path}'
    validate_url = f"{settings.CAS_SERVER_URL.rstrip('/')}{validate_path}"

    try:
        resp = requests.get(
            validate_url,
            params={'service': svc, 'ticket': cleaned_ticket},
            timeout=10,
        )
        resp.raise_for_status()
    except requests.RequestException as exc:
        logger.warning('Gagal menghubungi server CAS UI: %s', exc)
        return {
            'success': False,
            'error': 'Tidak dapat memverifikasi tiket ke server SSO UI saat ini. Silakan coba lagi atau masuk menggunakan akun @ui.ac.id.',
        }

    return parse_cas_validation_xml(resp.text)


def _map_faculty_name(raw_faculty: str) -> str:
    """Normalisasi nama fakultas dari atribut CAS bila tersedia."""
    val = (raw_faculty or '').strip()
    if not val:
        return ''
    lower = val.lower()
    mapping = {
        'ilmu komputer': 'Fasilkom',
        'fasilkom': 'Fasilkom',
        'teknik': 'FT',
        'matematika dan ilmu pengetahuan alam': 'FMIPA',
        'fmipa': 'FMIPA',
        'ekonomi dan bisnis': 'FEB',
        'hukum': 'FH',
        'ilmu pengetahuan budaya': 'FIB',
        'ilmu sosial dan ilmu politik': 'FISIP',
        'psikologi': 'FPsi',
        'kedokteran gigi': 'FKG',
        'kedokteran': 'FK',
        'kesehatan masyarakat': 'FKM',
        'ilmu keperawatan': 'FIK',
        'farmasi': 'FF',
        'ilmu administrasi': 'FIA',
        'vokasi': 'Vokasi',
    }
    for key, code in mapping.items():
        if key in lower:
            return code
    return val[:100]


@transaction.atomic
def get_or_create_cas_user(cas_data: dict) -> tuple[User, StudentProfile]:
    """Buat atau ambil User + StudentProfile dari hasil validasi CAS tanpa menyimpan password UI."""
    username = cas_data['username'].strip()
    attrs = cas_data.get('attributes') or {}

    full_name = (attrs.get('nama') or attrs.get('cn') or username).strip()
    parts = full_name.split(None, 1)
    first_name = parts[0] if parts else username
    last_name = parts[1] if len(parts) > 1 else ''

    email = (attrs.get('email') or f"{username}@ui.ac.id").strip().lower()

    user, u_created = User.objects.get_or_create(
        username=username,
        defaults={
            'email': email,
            'first_name': first_name,
            'last_name': last_name,
        },
    )
    if u_created:
        user.set_unusable_password()
        user.save(update_fields=['password'])
    else:
        changed = False
        if full_name and not user.first_name:
            user.first_name = first_name
            user.last_name = last_name
            changed = True
        if email and not user.email:
            user.email = email
            changed = True
        if changed:
            user.save(update_fields=['first_name', 'last_name', 'email'])

    raw_npm = (attrs.get('npm') or '').strip()
    npm_value = raw_npm if raw_npm else None
    if npm_value and StudentProfile.objects.filter(npm=npm_value).exclude(user=user).exists():
        npm_value = None

    raw_faculty = attrs.get('fakultas') or attrs.get('faculty') or ''
    faculty_val = _map_faculty_name(raw_faculty)

    profile, p_created = StudentProfile.objects.get_or_create(
        user=user,
        defaults={
            'npm': npm_value,
            'nickname': first_name[:40],
            'faculty': faculty_val,
            'status': 'survey',
        },
    )
    if not p_created:
        p_changed = False
        if npm_value and not profile.npm:
            profile.npm = npm_value
            p_changed = True
        if faculty_val and not profile.faculty:
            profile.faculty = faculty_val
            p_changed = True
        if p_changed:
            profile.save(update_fields=['npm', 'faculty'])

    return user, profile
