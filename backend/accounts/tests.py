import re
from datetime import timedelta

from django.core import mail
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from .models import Link, LoginLink, User

PASSWORD = 'free-throw-line-15'


def emailed_code():
    return re.search(r'\b(\d{6})\b', mail.outbox[-1].body).group(1)


class RegisterAndLoginTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def register(self, **data):
        body = {'firstName': 'Sam', 'lastName': 'Lee', 'type': 'player', 'password': PASSWORD} | data
        return self.client.post('/api/auth/register/', body, format='json')

    def test_register_with_email_sends_a_verification_code(self):
        res = self.register(email='Sam@Example.com')
        self.assertEqual(res.status_code, 201)
        self.assertEqual(res.data['user']['email'], 'sam@example.com')
        self.assertFalse(res.data['user']['emailVerified'])
        self.assertTrue(res.data['token'])
        self.assertEqual(len(mail.outbox), 1)

    def test_register_needs_email_or_phone_and_a_known_type(self):
        self.assertEqual(self.register().status_code, 400)
        self.assertEqual(self.register(email='a@example.com', type='referee').status_code, 400)

    def test_register_rejects_weak_password(self):
        self.assertEqual(self.register(email='a@example.com', password='123').status_code, 400)

    def test_login_with_email_or_any_phone_format(self):
        self.register(email='sam@example.com', phone='(555) 123-4567')
        for identifier in ['SAM@example.com', '555-123-4567', '+1 555 123 4567']:
            res = self.client.post('/api/auth/login/', {'identifier': identifier, 'password': PASSWORD}, format='json')
            self.assertEqual(res.status_code, 200, identifier)
            self.assertEqual(res.data['user']['phone'], '+15551234567')

    def test_login_with_wrong_password(self):
        self.register(email='sam@example.com')
        res = self.client.post('/api/auth/login/', {'identifier': 'sam@example.com', 'password': 'nope'}, format='json')
        self.assertEqual(res.status_code, 401)

    def test_duplicate_email_is_refused(self):
        self.register(email='sam@example.com')
        self.assertEqual(self.register(email='sam@example.com').status_code, 409)

    def test_me_and_logout(self):
        token = self.register(email='sam@example.com').data['token']
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token}')
        self.assertEqual(self.client.get('/api/auth/me/').data['firstName'], 'Sam')
        self.assertEqual(self.client.post('/api/auth/logout/').status_code, 204)
        self.assertEqual(self.client.get('/api/auth/me/').status_code, 401)


class VerifyEmailTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        res = self.client.post(
            '/api/auth/register/',
            {'firstName': 'Sam', 'type': 'coach', 'email': 'sam@example.com', 'password': PASSWORD},
            format='json',
        )
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {res.data["token"]}')

    def test_right_code_verifies_once(self):
        code = emailed_code()
        res = self.client.post('/api/auth/verify-email/confirm/', {'code': code}, format='json')
        self.assertTrue(res.data['emailVerified'])
        self.assertEqual(self.client.post('/api/auth/verify-email/confirm/', {'code': code}).status_code, 400)

    def test_code_stops_working_after_five_wrong_tries(self):
        code = emailed_code()
        wrong = '000000' if code != '000000' else '111111'
        for _ in range(5):
            self.client.post('/api/auth/verify-email/confirm/', {'code': wrong}, format='json')
        res = self.client.post('/api/auth/verify-email/confirm/', {'code': code}, format='json')
        self.assertEqual(res.status_code, 400)

    def test_resend_waits_a_minute(self):
        self.assertEqual(self.client.post('/api/auth/verify-email/start/').status_code, 429)


class ClaimTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        coach = User.objects.create_user('coach@example.com', PASSWORD, type='coach')
        # Added by the coach, with no password yet.
        self.player = User.objects.create_user('kid@example.com', None, first_name='Kid', created_by=coach)

    def test_unclaimed_user_cant_log_in_or_register(self):
        res = self.client.post('/api/auth/login/', {'identifier': 'kid@example.com', 'password': ''}, format='json')
        self.assertEqual(res.status_code, 401)
        res = self.client.post(
            '/api/auth/register/',
            {'type': 'player', 'email': 'kid@example.com', 'password': PASSWORD},
            format='json',
        )
        self.assertEqual(res.status_code, 409)
        self.assertIn('Claim', res.data['error'])

    def test_claim_sets_password_and_verifies_email(self):
        self.client.post('/api/auth/claim/start/', {'email': 'kid@example.com'}, format='json')
        res = self.client.post(
            '/api/auth/claim/finish/',
            {'email': 'kid@example.com', 'code': emailed_code(), 'password': PASSWORD},
            format='json',
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data['user']['id'], self.player.id)
        self.assertTrue(res.data['user']['claimed'])
        self.assertTrue(res.data['user']['emailVerified'])

    def test_claim_start_says_the_same_for_unknown_emails(self):
        known = self.client.post('/api/auth/claim/start/', {'email': 'kid@example.com'}, format='json')
        unknown = self.client.post('/api/auth/claim/start/', {'email': 'nobody@example.com'}, format='json')
        self.assertEqual(known.data, unknown.data)
        self.assertEqual(len(mail.outbox), 1)

    def test_claimed_account_cant_be_claimed_again(self):
        self.client.post('/api/auth/claim/start/', {'email': 'coach@example.com'}, format='json')
        self.assertEqual(len(mail.outbox), 0)


class AdminTests(TestCase):
    def test_admin_user_pages_load(self):
        admin = User.objects.create_superuser('admin@example.com', PASSWORD)
        self.client.force_login(admin)
        self.assertEqual(self.client.get('/admin/accounts/user/').status_code, 200)
        self.assertEqual(self.client.get('/admin/accounts/user/add/').status_code, 200)
        self.assertEqual(self.client.get(f'/admin/accounts/user/{admin.pk}/change/').status_code, 200)


T = 1_780_000_000_000


@override_settings(APP_LOGIN_URL='shottracker://login')
class LoginLinkTests(TestCase):
    def setUp(self):
        self.parent = User.objects.create_user('parent@example.com', PASSWORD, type='parent')
        self.parent_client = APIClient()
        self.parent_client.force_authenticate(self.parent)
        # The parent adds their child by syncing, as the app does.
        res = self.parent_client.post('/api/sync/', {'cursor': 0, 'changes': {
            'users': [{'id': 'kid1', 'firstName': 'Kid', 'lastName': 'Lee', 'type': 'youth',
                       'email': 'kid@example.com', 'phone': '555-123-4567', 'updatedAt': T}],
            'links': [{'id': 'link1', 'managerId': self.parent.pk, 'memberId': 'kid1', 'role': 'parent',
                       'updatedAt': T}],
        }}, format='json')
        self.assertEqual(res.data['rejected'], [])
        self.kid = User.objects.get(pk='kid1')

    def make_link(self, client=None, user_id='kid1'):
        return (client or self.parent_client).post('/api/auth/login-links/', {'userId': user_id}, format='json')

    def token_from(self, res):
        return re.search(r'/login/([^/]+)/$', res.data['url']).group(1)

    def use(self, token):
        return APIClient().post('/api/auth/login-links/use/', {'token': token}, format='json')

    def test_parent_adds_youth_with_name_email_and_phone(self):
        self.assertEqual((self.kid.first_name, self.kid.last_name), ('Kid', 'Lee'))
        self.assertEqual((self.kid.email, self.kid.phone), ('kid@example.com', '+15551234567'))
        self.assertFalse(self.kid.claimed)

    def test_link_logs_the_child_in_once(self):
        res = self.make_link()
        self.assertEqual(res.status_code, 201)
        token = self.token_from(res)
        self.assertGreaterEqual(len(token), 40)

        res = self.use(token)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data['user']['id'], 'kid1')
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f'Token {res.data["token"]}')
        self.assertEqual(client.get('/api/auth/me/').data['id'], 'kid1')

        self.assertEqual(self.use(token).status_code, 400)

    def test_opening_the_page_doesnt_use_the_link(self):
        token = self.token_from(self.make_link())
        page = self.client.get(f'/login/{token}/')
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, f'shottracker://login?token={token}')
        self.assertEqual(self.use(token).status_code, 200)

    def test_new_link_replaces_the_old_one(self):
        old = self.token_from(self.make_link())
        new = self.token_from(self.make_link())
        self.assertEqual(self.use(old).status_code, 400)
        self.assertEqual(self.use(new).status_code, 200)

    def test_expired_link_fails(self):
        token = self.token_from(self.make_link())
        LoginLink.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.use(token).status_code, 400)

    def test_wrong_token_fails(self):
        self.make_link()
        for token in ['nope', '', None, 'x' * 500]:
            self.assertEqual(self.use(token).status_code, 400, token)

    def test_only_the_childs_parent_can_make_a_link(self):
        stranger = User.objects.create_user('stranger@example.com', PASSWORD, type='parent')
        client = APIClient()
        client.force_authenticate(stranger)
        self.assertEqual(self.make_link(client).status_code, 403)
        self.assertEqual(APIClient().post('/api/auth/login-links/', {'userId': 'kid1'}).status_code, 401)

    def test_no_link_after_the_parent_link_is_removed(self):
        Link.objects.filter(pk='link1').update(deleted=True)
        self.assertEqual(self.make_link().status_code, 403)

    def test_coaches_and_non_youth_cant_get_links(self):
        coach = User.objects.create_user('coach@example.com', PASSWORD, type='coach')
        Link.objects.create(id='link2', manager=coach, member=self.kid, role='coach', updated_at=timezone.now(), version=0)
        client = APIClient()
        client.force_authenticate(coach)
        self.assertEqual(self.make_link(client).status_code, 403)
        User.objects.filter(pk='kid1').update(type='player')
        self.assertEqual(self.make_link().status_code, 403)
