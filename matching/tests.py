import csv
import io
import threading
from unittest.mock import MagicMock, patch

import requests
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.db import IntegrityError, connections
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.urls import reverse

from .cas import build_cas_login_url, build_cas_logout_url, validate_cas_ticket
from .models import RoommatePair, RoomType, StudentProfile, Swipe
from .services import (
    assign_room_number,
    auto_match_remaining,
    cancel_pair,
    compute_compatibility,
    get_feasible_room_types,
    get_recommendations,
    process_waitlist,
    propose_or_agree_pair,
    record_swipe,
)


def make_student(
    npm,
    email,
    first_name='Mhs',
    last_name='UI',
    gender='M',
    faculty='Fasilkom',
    angkatan=2024,
    budget_max=1000000,
    sleep='early',
    clean=4,
    noise=3,
    guest=2,
    interests=None,
    status='looking',
    room_types=None,
):
    user = User.objects.create_user(
        username=npm,
        email=email,
        password='password123',
        first_name=first_name,
        last_name=last_name,
    )
    profile = StudentProfile.objects.create(
        user=user,
        npm=npm,
        nickname=first_name,
        gender=gender,
        faculty=faculty,
        angkatan=angkatan,
        budget_max=budget_max,
        sleep_schedule=sleep,
        cleanliness=clean,
        noise_tolerance=noise,
        guest_frequency=guest,
        interests=interests or [],
        status=status,
    )
    if room_types:
        profile.acceptable_types.set(room_types)
    return profile


class MatchingServiceAndFlowTests(TestCase):
    def setUp(self):
        self.rt_std_non = RoomType.objects.create(
            name='Standar Non AC',
            price=500000,
            has_ac=False,
            size_note='2,5 x 3 m',
            total_rooms=35,
            remaining_rooms=35,
        )
        self.rt_sup_non = RoomType.objects.create(
            name='Superior Non AC',
            price=650000,
            has_ac=False,
            size_note='4,5 x 4,8 m',
            total_rooms=12,
            remaining_rooms=12,
        )
        self.rt_std_ac = RoomType.objects.create(
            name='Standar AC',
            price=1000000,
            has_ac=True,
            size_note='4,5 x 4,8 m (laki-laki), 2,5 x 3 m (perempuan)',
            total_rooms=4,
            remaining_rooms=4,
        )
        self.rt_sup_ac = RoomType.objects.create(
            name='Superior AC',
            price=1500000,
            has_ac=True,
            size_note='4,5 x 4,8 m',
            total_rooms=5,
            remaining_rooms=5,
        )

        self.admin = User.objects.create_superuser(
            username='admin',
            email='admin@ui.ac.id',
            password='adminpassword',
        )

    def test_compatibility_score_and_reasons(self):
        s1 = make_student(
            '2406100001', 'a@ui.ac.id', sleep='early', clean=5, noise=1, guest=1,
            interests=['Ngoding', 'Musik', 'Kopi'], room_types=[self.rt_std_non],
        )
        s2 = make_student(
            '2406100002', 'b@ui.ac.id', sleep='early', clean=5, noise=1, guest=1,
            interests=['Ngoding', 'Musik', 'Kopi'], room_types=[self.rt_std_non],
        )
        score, reasons = compute_compatibility(s1, s2)
        self.assertEqual(score, 100)
        self.assertIn('Jam tidur kalian sama', reasons)
        self.assertIn('Standar kebersihan mirip', reasons)
        self.assertIn('Toleransi kebisingan mirip', reasons)
        self.assertTrue(any('Sama-sama suka' in r for r in reasons))

        # Test flex + opposite traits
        s3 = make_student(
            '2406100003', 'c@ui.ac.id', sleep='flex', clean=1, noise=5, guest=5,
            interests=[], room_types=[self.rt_std_non],
        )
        # sleep: 0.5*0.30 = 0.15; clean/noise/guest diff=4 -> 0; interests empty -> 0
        score_13, _ = compute_compatibility(s1, s3)
        self.assertEqual(score_13, 15)

    def test_hard_filters_gender_budget_pass_and_quota(self):
        m1 = make_student(
            '2406100010', 'm1@ui.ac.id', gender='M', budget_max=700000,
            room_types=[self.rt_std_non, self.rt_sup_non],
        )
        m2 = make_student(
            '2406100011', 'm2@ui.ac.id', gender='M', budget_max=650000,
            room_types=[self.rt_sup_non],
        )
        m_high_only = make_student(
            '2406100012', 'm3@ui.ac.id', gender='M', budget_max=1500000,
            room_types=[self.rt_sup_ac],
        )
        f1 = make_student(
            '2406100013', 'f1@ui.ac.id', gender='F', budget_max=700000,
            room_types=[self.rt_std_non, self.rt_sup_non],
        )

        recs = get_recommendations(m1)
        rec_ids = [r['candidate'].id for r in recs]
        self.assertEqual(rec_ids, [m2.id])
        self.assertNotIn(f1.id, rec_ids)
        self.assertNotIn(m_high_only.id, rec_ids)

        # Pass permanently hides m2 from m1
        record_swipe(m1, m2, is_like=False)
        self.assertEqual(get_recommendations(m1), [])

    def test_pair_always_orders_student_a_lt_student_b(self):
        s1 = make_student('2406100021', 's1@ui.ac.id', room_types=[self.rt_std_non])
        s2 = make_student('2406100022', 's2@ui.ac.id', room_types=[self.rt_std_non])
        pair = RoommatePair.objects.create(
            student_a=s2, student_b=s1, score=80, agree_a=True, agree_b=False
        )
        self.assertEqual(pair.student_a_id, s1.id)
        self.assertEqual(pair.student_b_id, s2.id)
        self.assertFalse(pair.agree_a)
        self.assertTrue(pair.agree_b)

    def test_mutual_like_confirm_quota_decrement_and_cancel_restore(self):
        ac1 = make_student(
            '2406100031', 'ac1@ui.ac.id', budget_max=1100000, room_types=[self.rt_std_ac]
        )
        ac2 = make_student(
            '2406100032', 'ac2@ui.ac.id', budget_max=1200000, room_types=[self.rt_std_ac]
        )
        res1 = record_swipe(ac1, ac2, is_like=True)
        self.assertFalse(res1['matched'])
        res2 = record_swipe(ac2, ac1, is_like=True)
        self.assertTrue(res2['matched'])

        pair = res2['pair']
        self.assertEqual(pair.status, 'matched')

        # Student A proposes Standar AC
        pair = propose_or_agree_pair(pair.id, ac1, room_type=self.rt_std_ac)
        self.assertEqual(pair.status, 'matched')
        self.assertTrue(pair.agree_a)
        self.assertFalse(pair.agree_b)

        # Student B agrees -> quota decrements 4 -> 3
        pair = propose_or_agree_pair(pair.id, ac2)
        self.rt_std_ac.refresh_from_db()
        self.assertEqual(pair.status, 'confirmed')
        self.assertEqual(self.rt_std_ac.remaining_rooms, 3)

        # Cancel confirmed pair -> quota restores 3 -> 4 and both return to looking
        pair = cancel_pair(pair.id, actor_student=ac1)
        self.rt_std_ac.refresh_from_db()
        ac1.refresh_from_db()
        ac2.refresh_from_db()
        self.assertEqual(pair.status, 'cancelled')
        self.assertEqual(self.rt_std_ac.remaining_rooms, 4)
        self.assertEqual(ac1.status, 'looking')
        self.assertEqual(ac2.status, 'looking')

    def test_confirm_when_quota_zero_waitlists_and_admin_processes_fifo(self):
        self.rt_std_ac.remaining_rooms = 0
        self.rt_std_ac.save()

        s1 = make_student('2406100041', 'w1@ui.ac.id', budget_max=1200000, room_types=[self.rt_std_ac])
        s2 = make_student('2406100042', 'w2@ui.ac.id', budget_max=1200000, room_types=[self.rt_std_ac])
        s3 = make_student('2406100043', 'w3@ui.ac.id', budget_max=1200000, room_types=[self.rt_std_ac])
        s4 = make_student('2406100044', 'w4@ui.ac.id', budget_max=1200000, room_types=[self.rt_std_ac])

        record_swipe(s1, s2, True)
        p1 = record_swipe(s2, s1, True)['pair']
        record_swipe(s3, s4, True)
        p2 = record_swipe(s4, s3, True)['pair']

        propose_or_agree_pair(p1.id, s1, self.rt_std_ac)
        p1 = propose_or_agree_pair(p1.id, s2)
        self.assertEqual(p1.status, 'waitlisted')

        propose_or_agree_pair(p2.id, s3, self.rt_std_ac)
        p2 = propose_or_agree_pair(p2.id, s4)
        self.assertEqual(p2.status, 'waitlisted')

        # 1 room opens up -> FIFO should confirm p1 first
        self.rt_std_ac.remaining_rooms = 1
        self.rt_std_ac.save()
        summary = process_waitlist()
        self.assertEqual(summary['confirmed'], 1)
        p1.refresh_from_db()
        p2.refresh_from_db()
        self.rt_std_ac.refresh_from_db()
        self.assertEqual(p1.status, 'confirmed')
        self.assertEqual(p2.status, 'waitlisted')
        self.assertEqual(self.rt_std_ac.remaining_rooms, 0)

    def test_auto_match_ignores_swipe_history_and_picks_cheapest_room_type(self):
        s1 = make_student(
            '2406100051', 'am1@ui.ac.id', budget_max=1000000,
            room_types=[self.rt_std_non, self.rt_sup_non],
        )
        s2 = make_student(
            '2406100052', 'am2@ui.ac.id', budget_max=1000000,
            room_types=[self.rt_std_non, self.rt_sup_non],
        )
        # Even if s1 previously passed s2, auto-match ignores swipe history
        record_swipe(s1, s2, is_like=False)

        created = auto_match_remaining()
        self.assertEqual(len(created), 1)
        pair = created[0]
        self.assertEqual(pair.status, 'matched')
        self.assertEqual(pair.room_type, self.rt_std_non)

    def test_assign_room_number_and_cannot_cancel_assigned(self):
        s1 = make_student('2406100061', 'as1@ui.ac.id', room_types=[self.rt_std_non])
        s2 = make_student('2406100062', 'as2@ui.ac.id', room_types=[self.rt_std_non])
        record_swipe(s1, s2, True)
        pair = record_swipe(s2, s1, True)['pair']
        propose_or_agree_pair(pair.id, s1, self.rt_std_non)
        propose_or_agree_pair(pair.id, s2)

        pair = assign_room_number(pair.id, 'B-305')
        s1.refresh_from_db()
        self.assertEqual(pair.status, 'assigned')
        self.assertEqual(pair.room_number, 'B-305')
        self.assertEqual(s1.status, 'assigned')

        with self.assertRaises(ValidationError):
            cancel_pair(pair.id, actor_student=s1)

    def test_end_to_end_http_sso_survey_feed_privacy_and_csv(self):
        client = Client()
        # Local @ui.ac.id registration route is removed (SSO only)
        self.assertEqual(client.get('/register/').status_code, 404)

        # Authenticate via SSO UI CAS callback -> redirects to survey
        xml_ok = """<cas:serviceResponse xmlns:cas='http://www.yale.edu/tp/cas'>
            <cas:authenticationSuccess>
                <cas:user>edo.wijaya</cas:user>
                <cas:attributes>
                    <cas:nama>Edo Wijaya</cas:nama>
                    <cas:npm>2406999001</cas:npm>
                    <cas:fakultas>Teknik</cas:fakultas>
                </cas:attributes>
            </cas:authenticationSuccess>
        </cas:serviceResponse>"""
        mock_ok = MagicMock()
        mock_ok.text = xml_ok
        mock_ok.raise_for_status.return_value = None
        with patch('matching.cas.requests.get', return_value=mock_ok):
            resp_ok = client.get(reverse('sso_callback') + '?ticket=ST-EDO-001')
        self.assertRedirects(resp_ok, reverse('survey'))

        # Create another looking male student with full identity to verify privacy in feed
        candidate = make_student(
            '2406999002', 'rahasia.kandidat@ui.ac.id',
            first_name='Rahasia', last_name='Lengkap',
            gender='M', budget_max=700000, room_types=[self.rt_std_non],
        )

        # Submit survey -> redirects to feed
        resp_survey = client.post(reverse('survey'), {
            'npm': '2406999001',
            'gender': 'M',
            'faculty': 'FT',
            'angkatan': 2025,
            'nickname': 'Edo',
            'budget_max': 700000,
            'acceptable_types': [self.rt_std_non.id],
            'sleep_schedule': 'early',
            'cleanliness': 4,
            'noise_tolerance': 3,
            'guest_frequency': 2,
            'preset_interests': ['Ngoding'],
            'extra_interests': '',
        })
        self.assertRedirects(resp_survey, reverse('feed'))

        # Feed should NOT expose candidate's NPM, email, or full name before match
        resp_feed = client.get(reverse('feed'))
        html = resp_feed.content.decode('utf-8')
        self.assertIn('Standar Non AC', html)
        self.assertNotIn('2406999002', html)
        self.assertNotIn('rahasia.kandidat@ui.ac.id', html)
        self.assertNotIn('Rahasia Lengkap', html)

        # Mutual match via swipe
        record_swipe(candidate, StudentProfile.objects.get(npm='2406999001'), is_like=True)
        resp_swipe = client.post(reverse('swipe', args=[candidate.id, 'like']))
        pair = RoommatePair.objects.get(status='matched')
        self.assertRedirects(resp_swipe, reverse('pair_detail', args=[pair.id]))

        # Detail page now exposes full identity
        resp_detail = client.get(reverse('pair_detail', args=[pair.id]))
        detail_html = resp_detail.content.decode('utf-8')
        self.assertIn('Rahasia Lengkap', detail_html)
        self.assertIn('2406999002', detail_html)
        self.assertIn('rahasia.kandidat@ui.ac.id', detail_html)

        # Admin assign & CSV export
        propose_or_agree_pair(pair.id, StudentProfile.objects.get(npm='2406999001'), self.rt_std_non)
        propose_or_agree_pair(pair.id, candidate)

        admin_client = Client()
        admin_client.force_login(self.admin)
        admin_client.post(reverse('admin_assign_room', args=[pair.id]), {'room_number': 'C-101'})

        csv_resp = admin_client.get(reverse('admin_export_csv'))
        self.assertEqual(csv_resp.status_code, 200)
        rows = list(csv.reader(io.StringIO(csv_resp.content.decode('utf-8'))))
        self.assertEqual(
            rows[0],
            ['npm_a', 'nama_a', 'npm_b', 'nama_b', 'score', 'room_type', 'room_number', 'status'],
        )
        self.assertEqual(rows[1][5], 'Standar Non AC')
        self.assertEqual(rows[1][6], 'C-101')
        self.assertEqual(rows[1][7], 'assigned')

    def test_room_type_visual_images_exist_and_render(self):
        from django.contrib.staticfiles import finders

        expected_files = {
            self.rt_std_non: 'matching/rooms/standar-non-ac.jpg',
            self.rt_sup_non: 'matching/rooms/superior-non-ac.jpg',
            self.rt_std_ac: 'matching/rooms/standar-ac.jpg',
            self.rt_sup_ac: 'matching/rooms/superior-ac.jpg',
        }
        for rt, rel_path in expected_files.items():
            self.assertEqual(rt.image_static_path, rel_path)
            self.assertIsNotNone(finders.find(rel_path), f"Missing static file {rel_path}")

        client = Client()
        home_html = client.get(reverse('home')).content.decode('utf-8')
        for rel_path in expected_files.values():
            self.assertIn(rel_path, home_html)

    def test_swipe_uniqueness_constraint(self):
        s1 = make_student('2406100071', 'u1@ui.ac.id', room_types=[self.rt_std_non])
        s2 = make_student('2406100072', 'u2@ui.ac.id', room_types=[self.rt_std_non])
        Swipe.objects.create(from_student=s1, to_student=s2, is_like=True)
        with self.assertRaises(IntegrityError):
            Swipe.objects.create(from_student=s1, to_student=s2, is_like=False)

    def test_language_switch_id_and_en(self):
        s1 = make_student(
            '2406100081', 'lang1@ui.ac.id', sleep='early',
            interests=['Ngoding'], room_types=[self.rt_std_non],
        )
        make_student(
            '2406100082', 'lang2@ui.ac.id', sleep='early',
            interests=['Ngoding'], room_types=[self.rt_std_non],
        )

        client = Client()
        # Default ID
        home_id = client.get(reverse('home')).content.decode('utf-8')
        self.assertIn('Temukan teman sekamar yang', home_id)

        # Open redirect guard on next
        resp_evil = client.get(reverse('set_language', args=['en']) + '?next=https://evil.example.com')
        self.assertRedirects(resp_evil, reverse('home'))

        # Now in EN
        home_en = client.get(reverse('home')).content.decode('utf-8')
        self.assertIn('Find a roommate who', home_en)

        # Feed shows translated reasons
        client.force_login(s1.user)
        feed_en = client.get(reverse('feed')).content.decode('utf-8')
        self.assertIn('Roommate Recommendations', feed_en)
        self.assertIn('You share the same sleep schedule', feed_en)
        self.assertIn('Both like Ngoding', feed_en)

        # Switch back to ID
        client.get(reverse('set_language', args=['id']) + '?next=' + reverse('feed'))
        feed_id = client.get(reverse('feed')).content.decode('utf-8')
        self.assertIn('Rekomendasi Roommate', feed_id)
        self.assertIn('Jam tidur kalian sama', feed_id)

    def test_theme_toggle_and_circular_reveal_assets_present(self):
        from django.contrib.staticfiles import finders

        self.assertIsNotNone(finders.find('matching/theme.css'))
        self.assertIsNotNone(finders.find('matching/theme.js'))

        client = Client()
        for url_name in ('home', 'login'):
            html = client.get(reverse(url_name)).content.decode('utf-8')
            self.assertIn('id="theme-toggle-btn"', html)
            self.assertIn('matching/theme.css', html)
            self.assertIn('matching/theme.js', html)
            self.assertIn("localStorage.getItem('nestmate-theme')", html)


class CasSsoAuthTests(TestCase):
    def setUp(self):
        self.rt_std_non = RoomType.objects.create(
            name='Standar Non AC',
            price=500000,
            has_ac=False,
            size_note='2,5 x 3 m',
            total_rooms=35,
            remaining_rooms=35,
        )

    @override_settings(
        CAS_SERVER_URL='https://sso.ui.ac.id/cas2',
        CAS_SERVICE_URL='http://127.0.0.1:8000/sso/callback/',
        CAS_LOGOUT_REDIRECT_URL='http://127.0.0.1:8000/login/',
        SSO_ENABLED=True,
    )
    def test_cas_login_success_prefill_survey_and_logout(self):
        client = Client()
        # Open redirect attempt on next must be ignored
        resp_login = client.get(reverse('sso_login') + '?next=https://evil.example.com/steal')
        self.assertEqual(resp_login.status_code, 302)
        self.assertEqual(resp_login['Location'], build_cas_login_url())
        self.assertNotIn('sso_next', client.session)

        xml_ok = """<?xml version="1.0" encoding="UTF-8"?>
        <cas:serviceResponse xmlns:cas="http://www.yale.edu/tp/cas">
            <cas:authenticationSuccess>
                <cas:user>budi.santoso</cas:user>
                <cas:attributes>
                    <cas:nama>Budi Santoso</cas:nama>
                    <cas:npm>2406555001</cas:npm>
                    <cas:fakultas>Fakultas Ilmu Komputer</cas:fakultas>
                    <cas:peran>mahasiswa</cas:peran>
                </cas:attributes>
            </cas:authenticationSuccess>
        </cas:serviceResponse>"""

        mock_resp = MagicMock()
        mock_resp.text = xml_ok
        mock_resp.raise_for_status.return_value = None

        with patch('matching.cas.requests.get', return_value=mock_resp) as mock_get:
            resp_cb = client.get(reverse('sso_callback') + '?ticket=ST-12345-ui')
            mock_get.assert_called_once()
            args, kwargs = mock_get.call_args
            self.assertEqual(args[0], 'https://sso.ui.ac.id/cas2/serviceValidate')
            self.assertEqual(kwargs['params']['service'], 'http://127.0.0.1:8000/sso/callback/')
            self.assertEqual(kwargs['params']['ticket'], 'ST-12345-ui')

        self.assertRedirects(resp_cb, reverse('survey'))
        user = User.objects.get(username='budi.santoso')
        self.assertFalse(user.has_usable_password())
        self.assertEqual(user.profile.npm, '2406555001')
        self.assertEqual(user.profile.faculty, 'Fasilkom')
        self.assertEqual(user.profile.status, 'survey')

        # Complete survey -> status changes survey -> looking
        resp_survey = client.post(reverse('survey'), {
            'npm': '2406555001',
            'gender': 'M',
            'faculty': 'Fasilkom',
            'angkatan': 2024,
            'nickname': 'Budi',
            'budget_max': 650000,
            'acceptable_types': [self.rt_std_non.id],
            'sleep_schedule': 'early',
            'cleanliness': 4,
            'noise_tolerance': 3,
            'guest_frequency': 2,
            'preset_interests': ['Ngoding'],
            'extra_interests': '',
        })
        self.assertRedirects(resp_survey, reverse('feed'))
        user.profile.refresh_from_db()
        self.assertEqual(user.profile.status, 'looking')

        # Logout redirects to CAS logout
        resp_logout = client.post(reverse('logout'))
        self.assertEqual(resp_logout.status_code, 302)
        self.assertEqual(resp_logout['Location'], build_cas_logout_url())

    @override_settings(
        CAS_SERVER_URL='https://sso.ui.ac.id/cas2',
        CAS_SERVICE_URL='http://127.0.0.1:8000/sso/callback/',
        SSO_ENABLED=True,
    )
    def test_cas_without_npm_and_failure_cases(self):
        client = Client()
        # Missing ticket
        resp_no_ticket = client.get(reverse('sso_callback'))
        self.assertRedirects(resp_no_ticket, reverse('login'))

        # authenticationFailure XML
        xml_fail = """<cas:serviceResponse xmlns:cas="http://www.yale.edu/tp/cas">
            <cas:authenticationFailure code="INVALID_TICKET">Ticket not recognized</cas:authenticationFailure>
        </cas:serviceResponse>"""
        mock_fail = MagicMock()
        mock_fail.text = xml_fail
        mock_fail.raise_for_status.return_value = None
        with patch('matching.cas.requests.get', return_value=mock_fail):
            res = validate_cas_ticket('ST-BAD')
            self.assertFalse(res['success'])
            resp_bad = client.get(reverse('sso_callback') + '?ticket=ST-BAD')
            self.assertRedirects(resp_bad, reverse('login'))

        # HTML fallback (mis. jika endpoint CAS mengembalikan halaman HTML)
        mock_html = MagicMock()
        mock_html.text = '\r\n<!DOCTYPE html><html><head><title>SSO UI</title></head><body></body></html>'
        mock_html.raise_for_status.return_value = None
        with patch('matching.cas.requests.get', return_value=mock_html):
            res_html = validate_cas_ticket('ST-HTML')
            self.assertFalse(res_html['success'])
            self.assertIn('HTML', res_html['error'])

        # Network exception
        with patch('matching.cas.requests.get', side_effect=requests.RequestException('timeout')):
            res_net = validate_cas_ticket('ST-NET')
            self.assertFalse(res_net['success'])

        # Valid CAS without npm attribute -> npm stays nullable until survey
        xml_no_npm = """<cas:serviceResponse xmlns:cas="http://www.yale.edu/tp/cas">
            <cas:authenticationSuccess>
                <cas:user>siti.sso</cas:user>
                <cas:attributes>
                    <cas:nama>Siti Aisyah</cas:nama>
                </cas:attributes>
            </cas:authenticationSuccess>
        </cas:serviceResponse>"""
        mock_ok = MagicMock()
        mock_ok.text = xml_no_npm
        mock_ok.raise_for_status.return_value = None
        with patch('matching.cas.requests.get', return_value=mock_ok):
            resp_cb = client.get(reverse('sso_callback') + '?ticket=ST-NO-NPM')
            self.assertRedirects(resp_cb, reverse('survey'))
            siti = User.objects.get(username='siti.sso')
            self.assertIsNone(siti.profile.npm)
            # Trying to access feed before completing survey redirects back to survey
            resp_feed = client.get(reverse('feed'))
            self.assertRedirects(resp_feed, reverse('survey'))

    @override_settings(SSO_ENABLED=False, DEMO_MODE=True)
    def test_sso_disabled_demo_mode_still_works(self):
        demo_user = make_student(
            '2406888001', 'demo.off@ui.ac.id',
            first_name='Demo', last_name='User',
            room_types=[self.rt_std_non],
        ).user
        demo_user.username = 'demo_off'
        demo_user.set_password('demo12345')
        demo_user.save()

        client = Client()
        # SSO login redirects safely to login
        resp_sso = client.get(reverse('sso_login'))
        self.assertRedirects(resp_sso, reverse('login'))

        # Login page hides SSO button and allows demo login
        login_html = client.get(reverse('login')).content.decode('utf-8')
        self.assertNotIn('Login dengan SSO UI', login_html)

        resp_login = client.post(reverse('login'), {
            'identifier': 'demo_off',
            'password': 'demo12345',
        }, follow=True)
        self.assertRedirects(resp_login, reverse('feed'))


class ConcurrentReservationRaceTest(TransactionTestCase):
    def test_two_concurrent_confirmations_on_quota_one(self):
        rt = RoomType.objects.create(
            name='Standar AC',
            price=1000000,
            has_ac=True,
            size_note='4,5 x 4,8 m',
            total_rooms=4,
            remaining_rooms=1,
        )
        s1 = make_student('2406777001', 'r1@ui.ac.id', budget_max=1200000, room_types=[rt])
        s2 = make_student('2406777002', 'r2@ui.ac.id', budget_max=1200000, room_types=[rt])
        s3 = make_student('2406777003', 'r3@ui.ac.id', budget_max=1200000, room_types=[rt])
        s4 = make_student('2406777004', 'r4@ui.ac.id', budget_max=1200000, room_types=[rt])

        record_swipe(s1, s2, True)
        p1 = record_swipe(s2, s1, True)['pair']
        record_swipe(s3, s4, True)
        p2 = record_swipe(s4, s3, True)['pair']

        propose_or_agree_pair(p1.id, s1, rt)
        propose_or_agree_pair(p2.id, s3, rt)

        barrier = threading.Barrier(2)
        errors = []

        def confirm_second(pair_id, student):
            try:
                barrier.wait(timeout=5)
                propose_or_agree_pair(pair_id, student)
            except Exception as exc:
                errors.append(exc)
            finally:
                connections.close_all()

        t1 = threading.Thread(target=confirm_second, args=(p1.id, s2))
        t2 = threading.Thread(target=confirm_second, args=(p2.id, s4))
        t1.start()
        t2.start()
        t1.join(timeout=15)
        t2.join(timeout=15)

        self.assertEqual(errors, [])
        p1.refresh_from_db()
        p2.refresh_from_db()
        rt.refresh_from_db()

        statuses = sorted([p1.status, p2.status])
        self.assertEqual(statuses, ['confirmed', 'waitlisted'])
        self.assertEqual(rt.remaining_rooms, 0)


class QualityRegressionTests(TestCase):
    """Smoke test render halaman, validasi form, terjemahan pesan, dan efisiensi query."""

    def setUp(self):
        self.rt_std_non = RoomType.objects.create(
            name='Standar Non AC', price=500000, has_ac=False,
            size_note='2,5 x 3 m', total_rooms=35, remaining_rooms=35,
        )
        self.rt_sup_non = RoomType.objects.create(
            name='Superior Non AC', price=650000, has_ac=False,
            size_note='4,5 x 4,8 m', total_rooms=12, remaining_rooms=12,
        )
        self.admin = User.objects.create_superuser('admin', 'admin@ui.ac.id', 'adminpassword')

    def _make_pair(self):
        s1 = make_student('2406200001', 'q1@ui.ac.id', budget_max=700000,
                          room_types=[self.rt_std_non, self.rt_sup_non])
        s2 = make_student('2406200002', 'q2@ui.ac.id', budget_max=700000,
                          room_types=[self.rt_std_non, self.rt_sup_non])
        record_swipe(s1, s2, True)
        pair = record_swipe(s2, s1, True)['pair']
        return s1, s2, pair

    def test_all_pages_render_in_both_languages(self):
        s1, s2, pair = self._make_pair()
        outsider = make_student('2406200003', 'q3@ui.ac.id', room_types=[self.rt_std_non])

        for lang in ('id', 'en'):
            anon = Client()
            anon.get(reverse('set_language', args=[lang]))
            for name in ('home', 'login'):
                self.assertEqual(anon.get(reverse(name)).status_code, 200, f'{name}/{lang}')

            student = Client()
            student.get(reverse('set_language', args=[lang]))
            student.force_login(s1.user)
            for name, args in (
                ('survey', []), ('matches_list', []), ('status_page', []),
                ('pair_detail', [pair.id]),
            ):
                self.assertEqual(student.get(reverse(name, args=args)).status_code, 200, f'{name}/{lang}')

            admin = Client()
            admin.get(reverse('set_language', args=[lang]))
            admin.force_login(self.admin)
            for name, args in (
                ('admin_dashboard', []), ('admin_room_types', []),
                ('admin_export_csv', []), ('pair_detail', [pair.id]),
            ):
                self.assertEqual(admin.get(reverse(name, args=args)).status_code, 200, f'{name}/{lang}')

        # Orang luar tidak boleh melihat identitas pair -> halaman 403 yang proper
        stranger = Client()
        stranger.force_login(outsider.user)
        resp = stranger.get(reverse('pair_detail', args=[pair.id]))
        self.assertEqual(resp.status_code, 403)
        self.assertIn('Akses Ditolak', resp.content.decode('utf-8'))
        self.assertNotIn('q1@ui.ac.id', resp.content.decode('utf-8'))

    def test_system_messages_translated_to_english(self):
        from .i18n import translate_text

        self.assertEqual(
            translate_text('Kandidat dilewati.', 'en'), 'Candidate skipped.'
        )
        self.assertEqual(
            translate_text('Pasangan #7 dibatalkan.', 'en'), 'Pair #7 cancelled.'
        )
        self.assertEqual(
            translate_text('Kuota Standar AC sedang penuh. Pasangan kalian masuk Waitlist.', 'en'),
            'Quota for Standar AC is full. Your pair has been added to the Waitlist.',
        )
        # Bahasa Indonesia & teks tak dikenal tidak berubah
        self.assertEqual(translate_text('Kandidat dilewati.', 'id'), 'Kandidat dilewati.')
        self.assertEqual(translate_text('Teks asing', 'en'), 'Teks asing')

        # End-to-end: pesan flash tampil dalam EN setelah pass
        s1 = make_student('2406200011', 'm1@ui.ac.id', room_types=[self.rt_std_non])
        s2 = make_student('2406200012', 'm2@ui.ac.id', room_types=[self.rt_std_non])
        client = Client()
        client.force_login(s1.user)
        client.get(reverse('set_language', args=['en']))
        client.post(reverse('swipe', args=[s2.id, 'pass']))
        html = client.get(reverse('feed')).content.decode('utf-8')
        self.assertIn('Candidate skipped.', html)

    def test_survey_rejects_budget_below_all_selected_types(self):
        s = make_student('2406200021', 'sv@ui.ac.id', status='survey')
        client = Client()
        client.force_login(s.user)
        resp = client.post(reverse('survey'), {
            'npm': '2406200021', 'gender': 'M', 'faculty': 'FT', 'angkatan': 2025,
            'nickname': 'Sv', 'budget_max': 400000,
            'acceptable_types': [self.rt_sup_non.id],
            'sleep_schedule': 'early', 'cleanliness': 3, 'noise_tolerance': 3,
            'guest_frequency': 3, 'preset_interests': [], 'extra_interests': '',
        })
        self.assertEqual(resp.status_code, 200)
        s.refresh_from_db()
        self.assertEqual(s.status, 'survey')
        self.assertIn('Budget kamu lebih rendah', resp.content.decode('utf-8'))

    def test_room_type_form_rejects_remaining_above_total(self):
        from .forms import RoomTypeQuotaForm

        form = RoomTypeQuotaForm({
            'name': 'Standar Non AC', 'price': 500000, 'size_note': '2,5 x 3 m',
            'total_rooms': 10, 'remaining_rooms': 11,
        }, instance=self.rt_std_non)
        self.assertFalse(form.is_valid())
        self.assertIn('remaining_rooms', form.errors)

    def test_recommendation_queries_do_not_grow_per_candidate(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        me = make_student('2406200031', 'me@ui.ac.id', room_types=[self.rt_std_non, self.rt_sup_non])
        for i in range(2):
            make_student(f'24062001{i:02d}', f'c{i}@ui.ac.id', room_types=[self.rt_std_non])
        with CaptureQueriesContext(connection) as small:
            self.assertEqual(len(get_recommendations(me)), 2)
        for i in range(2, 12):
            make_student(f'24062001{i:02d}', f'c{i}@ui.ac.id', room_types=[self.rt_std_non])
        with CaptureQueriesContext(connection) as large:
            self.assertEqual(len(get_recommendations(me)), 12)
        self.assertEqual(len(small), len(large))

    def test_dark_mode_covers_every_color_utility_used_in_templates(self):
        """Cegah bug 'teks gelap di atas latar gelap': semua kelas warna stone/status harus punya padanan dark mode."""
        import re
        from pathlib import Path
        from django.conf import settings
        from django.contrib.staticfiles import finders

        css = Path(finders.find('matching/theme.css')).read_text(encoding='utf-8')
        pattern = re.compile(
            r'(?<![\w-])((?:hover:)?(?:text|bg|border|divide)-(?:stone|slate|emerald|rose|amber|sky|indigo|orange)-\d+(?:/\d+)?)'
        )
        # Warna solid/aksen yang memang aman di kedua tema (titik indikator, tombol solid, teks di atas ink).
        safe = {
            'bg-amber-500', 'bg-emerald-600', 'bg-emerald-700', 'bg-rose-600',
            'text-stone-300',
        }
        used = set()
        for path in Path(settings.BASE_DIR, 'templates').rglob('*.html'):
            used.update(pattern.findall(path.read_text(encoding='utf-8')))

        missing = []
        for cls in sorted(used - safe):
            escaped = cls.replace(':', r'\:').replace('/', r'\/')
            if escaped not in css:
                missing.append(cls)
        self.assertEqual(missing, [], f'Kelas tanpa padanan dark mode: {missing}')

    def test_logout_message_uses_theme_aware_text(self):
        s = make_student('2406200041', 'lo@ui.ac.id', room_types=[self.rt_std_non])
        client = Client()
        client.force_login(s.user)
        resp = client.post(reverse('logout'), follow=True)
        html = resp.content.decode('utf-8')
        self.assertIn('Kamu telah keluar dari NestMate UI.', html)
        css = open(__import__('django.contrib.staticfiles.finders', fromlist=['find']).find('matching/theme.css'), encoding='utf-8').read()
        self.assertIn('html.dark .text-stone-800', css)

    def test_room_size_note_translated_in_english_mode(self):
        RoomType.objects.create(
            name='Standar AC',
            price=1000000,
            has_ac=True,
            size_note='4,5 x 4,8 m (laki-laki), 2,5 x 3 m (perempuan)',
            total_rooms=4,
            remaining_rooms=4,
        )
        client = Client()
        html_id = client.get(reverse('home')).content.decode('utf-8')
        self.assertIn('4,5 x 4,8 m (laki-laki), 2,5 x 3 m (perempuan)', html_id)

        client.get(reverse('set_language', args=['en']))
        html_en = client.get(reverse('home')).content.decode('utf-8')
        self.assertIn('4,5 x 4,8 m (male), 2,5 x 3 m (female)', html_en)
        self.assertNotIn('(laki-laki)', html_en)
        self.assertNotIn('(perempuan)', html_en)


class DemoNpcBehaviorTests(TestCase):
    def setUp(self):
        self.rt = RoomType.objects.create(
            name='Standar AC',
            price=1000000,
            has_ac=True,
            size_note='4,5 x 4,8 m',
            total_rooms=4,
            remaining_rooms=4,
        )
        self.student = make_student(
            '2406900001',
            'real.student@ui.ac.id',
            first_name='Budi',
            room_types=[self.rt],
        )
        npc_user = User.objects.create_user(
            username='npc_m99',
            email='npc99@ui.ac.id',
            password='password123',
            first_name='Reza',
            last_name='NPC',
        )
        self.npc = StudentProfile.objects.create(
            user=npc_user,
            npm='2506999099',
            nickname='Reza',
            gender='M',
            faculty='Fasilkom',
            angkatan=2025,
            budget_max=1000000,
            status='looking',
        )
        self.npc.acceptable_types.set([self.rt])

    @override_settings(DEMO_MODE=True)
    def test_npc_auto_likes_back_and_auto_confirms_in_demo_mode(self):
        res = record_swipe(self.student, self.npc, is_like=True)
        self.assertTrue(res['matched'])
        pair = res['pair']
        self.assertIsNotNone(pair)
        self.assertEqual(pair.status, 'matched')

        confirmed_pair = propose_or_agree_pair(pair.id, self.student, room_type=self.rt)
        self.assertEqual(confirmed_pair.status, 'confirmed')
        self.assertTrue(confirmed_pair.agree_a)
        self.assertTrue(confirmed_pair.agree_b)
        self.rt.refresh_from_db()
        self.assertEqual(self.rt.remaining_rooms, 3)

    @override_settings(DEMO_MODE=True)
    def test_npc_pass_does_not_match(self):
        res = record_swipe(self.student, self.npc, is_like=False)
        self.assertFalse(res['matched'])
        self.assertIsNone(res['pair'])

    @override_settings(DEMO_MODE=False)
    def test_npc_does_not_auto_match_when_demo_mode_disabled(self):
        res = record_swipe(self.student, self.npc, is_like=True)
        self.assertFalse(res['matched'])
        self.assertIsNone(res['pair'])
