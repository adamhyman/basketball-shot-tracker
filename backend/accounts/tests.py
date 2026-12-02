import base64
import io
import json
import re
import time
import urllib.error
from datetime import timedelta

from unittest.mock import patch

from django.core import mail
from django.core.cache import cache
from django.core.mail import send_mail
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from .models import Link, LoginLink, ParentInvite, SentEmail, User, VerificationCode

PASSWORD = 'free-throw-line-15'


def emailed_code():
    return re.search(r'\b(\d{6})\b', mail.outbox[-1].body).group(1)


class RegisterAndLoginTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def register(self, **data):
        body = {'firstName': 'Sam', 'lastName': 'Lee', 'type': 'player'} | data
        return self.client.post('/api/auth/register/', body, format='json')

    def log_in(self, identifier, code=None):
        """Asks for a code for identifier and logs in with it (or with code, if given)."""
        self.client.post('/api/auth/code/', {'identifier': identifier}, format='json')
        return self.client.post('/api/auth/code/verify/', {'identifier': identifier, 'code': code or emailed_code()}, format='json')

    def test_register_sends_a_login_code_and_the_code_logs_in(self):
        res = self.register(email='Sam@Example.com')
        self.assertEqual(res.status_code, 201)
        self.assertEqual(res.data['identifier'], 'sam@example.com')
        self.assertNotIn('token', res.data)
        self.assertEqual(mail.outbox[-1].subject, 'Your Shot Tracker login code')
        res = self.client.post('/api/auth/code/verify/', {'identifier': 'sam@example.com', 'code': emailed_code()}, format='json')
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.data['token'])
        # The code arrived, so the email is verified.
        self.assertTrue(res.data['user']['emailVerified'])
        self.assertTrue(res.data['user']['claimed'])

    def test_register_needs_email_or_phone_and_a_known_type(self):
        self.assertEqual(self.register().status_code, 400)
        self.assertEqual(self.register(email='a@example.com', type='referee').status_code, 400)

    def test_log_in_with_a_code(self):
        self.register(email='sam@example.com', phone='(555) 123-4567')
        res = self.log_in('SAM@example.com')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data['user']['phone'], '+15551234567')

    @override_settings(DEBUG=True, TWILIO_ACCOUNT_SID='')
    def test_phone_codes_are_texted(self):
        texts = io.StringIO()
        # While developing, texts are printed.
        with patch('sys.stdout', texts):
            self.register(phone='(555) 123-4567')
        code = re.search(r'\b(\d{6})\b', texts.getvalue()).group(1)
        res = self.client.post('/api/auth/code/verify/', {'identifier': '555-123-4567', 'code': code}, format='json')
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.data['user']['phoneVerified'])

    @override_settings(DEBUG=False, TWILIO_ACCOUNT_SID='')
    def test_no_phone_codes_without_texting(self):
        self.assertEqual(self.register(phone='555-123-4567').status_code, 400)
        res = self.client.post('/api/auth/code/', {'identifier': '555-123-4567'}, format='json')
        self.assertEqual(res.status_code, 400)
        self.assertIn('email', res.data['error'])

    def test_wrong_code(self):
        self.register(email='sam@example.com')
        code = emailed_code()
        res = self.client.post('/api/auth/code/verify/', {'identifier': 'sam@example.com', 'code': 'nope'}, format='json')
        self.assertEqual(res.status_code, 401)
        # A code only works for its own account.
        self.register(email='other@example.com')
        res = self.client.post('/api/auth/code/verify/', {'identifier': 'other@example.com', 'code': code}, format='json')
        self.assertEqual(res.status_code, 401)

    def test_a_code_works_once_and_not_after_five_wrong_tries(self):
        self.register(email='sam@example.com')
        code = emailed_code()
        wrong = '111111' if code != '111111' else '222222'
        for _ in range(5):
            self.client.post('/api/auth/code/verify/', {'identifier': 'sam@example.com', 'code': wrong}, format='json')
        res = self.client.post('/api/auth/code/verify/', {'identifier': 'sam@example.com', 'code': code}, format='json')
        self.assertEqual(res.status_code, 401)

    def test_asking_for_a_code_says_the_same_for_unknown_accounts(self):
        self.register(email='sam@example.com')
        mail.outbox.clear()
        VerificationCode.objects.all().delete()
        known = self.client.post('/api/auth/code/', {'identifier': 'sam@example.com'}, format='json')
        unknown = self.client.post('/api/auth/code/', {'identifier': 'nobody@example.com'}, format='json')
        self.assertEqual((known.status_code, unknown.status_code), (200, 200))
        self.assertEqual(known.data['detail'].replace('sam', 'X'), unknown.data['detail'].replace('nobody', 'X'))
        self.assertEqual(len(mail.outbox), 1)

    @override_settings(LOGIN_CODE_RATE='2/hour')
    def test_one_address_cant_ask_for_too_many_codes(self):
        cache.clear()
        statuses = [self.client.post('/api/auth/code/', {'identifier': f'{i}@example.com'}, format='json').status_code for i in range(3)]
        self.assertEqual(statuses, [200, 200, 429])
        cache.clear()

    def test_duplicate_email_is_refused(self):
        self.register(email='sam@example.com')
        self.assertEqual(self.register(email='sam@example.com').status_code, 409)

    def test_edit_own_profile_by_syncing(self):
        self.register(email='sam@example.com')
        res = self.log_in('sam@example.com')
        me = res.data['user']
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {res.data["token"]}')
        record = {'id': me['id'], 'type': 'player', 'firstName': 'Samuel', 'lastName': 'Lee',
                  'email': 'new@example.com', 'phone': '555-765-4321', 'updatedAt': T}
        res = self.client.post('/api/sync/', {'cursor': 0, 'changes': {'users': [record]}}, format='json')
        self.assertEqual(res.data['rejected'], [])
        me = self.client.get('/api/auth/me/').data
        self.assertEqual((me['firstName'], me['email'], me['phone']), ('Samuel', 'new@example.com', '+15557654321'))
        self.assertFalse(me['emailVerified'])

    def test_me_and_logout(self):
        self.register(email='sam@example.com')
        token = self.log_in('sam@example.com').data['token']
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token}')
        self.assertEqual(self.client.get('/api/auth/me/').data['firstName'], 'Sam')
        self.assertEqual(self.client.post('/api/auth/logout/').status_code, 204)
        self.assertEqual(self.client.get('/api/auth/me/').status_code, 401)

    @override_settings(DEBUG=True)
    def test_test_account_logs_in_with_a_fixed_code_while_developing(self):
        User.objects.create(email='q', type='coach')
        res = self.client.post('/api/auth/code/verify/', {'identifier': 'q', 'code': '000000'}, format='json')
        self.assertEqual(res.status_code, 200)
        with override_settings(DEBUG=False):
            res = self.client.post('/api/auth/code/verify/', {'identifier': 'q', 'code': '000000'}, format='json')
            self.assertEqual(res.status_code, 401)


class VerifyEmailTests(TestCase):
    """For a changed email: logging in with a code verifies the address the code went to."""

    def setUp(self):
        self.user = User.objects.create_user('sam@example.com', type='coach', claimed=True)
        self.client = APIClient()
        self.client.force_authenticate(self.user)
        self.client.post('/api/auth/verify-email/start/')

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


class AddedPlayerTests(TestCase):
    """Someone a coach or parent added logs in with a code to their own email, and runs the account from then on."""

    def setUp(self):
        self.client = APIClient()
        coach = User.objects.create_user('coach@example.com', PASSWORD, type='coach')
        self.player = User.objects.create_user('kid@example.com', None, first_name='Kid', created_by=coach)

    def test_added_player_cant_register_but_logs_in_with_a_code(self):
        res = self.client.post('/api/auth/register/', {'type': 'player', 'email': 'kid@example.com'}, format='json')
        self.assertEqual(res.status_code, 409)
        self.assertIn('Log in with a code', res.data['error'])
        self.assertFalse(self.player.claimed)
        self.client.post('/api/auth/code/', {'identifier': 'kid@example.com'}, format='json')
        res = self.client.post('/api/auth/code/verify/', {'identifier': 'kid@example.com', 'code': emailed_code()}, format='json')
        self.assertEqual(res.data['user']['id'], self.player.id)
        self.assertTrue(res.data['user']['claimed'])
        self.assertTrue(res.data['user']['emailVerified'])


class AdminTests(TestCase):
    def test_admin_user_pages_load(self):
        admin = User.objects.create_superuser('admin@example.com', PASSWORD)
        self.client.force_login(admin)
        self.assertEqual(self.client.get('/admin/accounts/user/').status_code, 200)
        self.assertEqual(self.client.get('/admin/accounts/user/add/').status_code, 200)
        self.assertEqual(self.client.get(f'/admin/accounts/user/{admin.pk}/change/').status_code, 200)


# A time in milliseconds, as the app sends them: a day from now, so edits are newer than what the server made.
T = round(time.time() * 1000) + 86_400_000


def client_for(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


@override_settings(APP_LOGIN_URL='shottracker://login')
class LoginLinkTests(TestCase):
    def setUp(self):
        self.parent = User.objects.create_user('parent@example.com', PASSWORD, type='parent')
        self.parent_client = client_for(self.parent)
        res = self.parent_client.post('/api/auth/youth/', {
            'firstName': 'Kid', 'lastName': 'Lee', 'birthDate': '2015-04-01', 'email': 'kid@example.com',
            'phone': '555-123-4567',
        }, format='json')
        self.assertEqual(res.status_code, 201, res.data)
        self.kid = User.objects.get(pk=res.data['user']['id'])

    def make_link(self, client=None, user_id=None):
        return (client or self.parent_client).post(
            '/api/auth/login-links/', {'userId': user_id or self.kid.pk}, format='json'
        )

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
        self.assertEqual(res.data['user']['id'], self.kid.pk)
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f'Token {res.data["token"]}')
        self.assertEqual(client.get('/api/auth/me/').data['id'], self.kid.pk)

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
        self.assertEqual(self.make_link(client_for(stranger)).status_code, 403)
        self.assertEqual(APIClient().post('/api/auth/login-links/', {'userId': self.kid.pk}).status_code, 401)
        self.assertEqual(self.make_link(user_id='kid').status_code, 403)

    def test_no_link_after_the_parent_link_is_removed(self):
        Link.objects.filter(member=self.kid).update(deleted=True)
        self.assertEqual(self.make_link().status_code, 403)

    def test_coaches_and_non_youth_cant_get_links(self):
        coach = User.objects.create_user('coach@example.com', PASSWORD, type='coach')
        Link.objects.create(manager=coach, member=self.kid, role='coach', updated_at=timezone.now(), version=0)
        self.assertEqual(self.make_link(client_for(coach)).status_code, 403)
        User.objects.filter(pk=self.kid.pk).update(type='player')
        self.assertEqual(self.make_link().status_code, 403)


@override_settings(APP_INVITE_URL='shottracker://invite', WEB_APP_URL='https://web.example.com')
class YouthAndParentInviteTests(TestCase):
    def setUp(self):
        self.coach = User.objects.create_user('coach@example.com', PASSWORD, type='coach', first_name='Pat', last_name='Coach')

    def add_youth(self, user=None, expect=201, **fields):
        """Adds a youth as the app does. Returns the youth's id, or the response if it isn't a 201."""
        with self.captureOnCommitCallbacks(execute=True):
            res = client_for(user or self.coach).post(
                '/api/auth/youth/', {'firstName': 'Kid', 'lastName': 'Lee', 'birthDate': '2015-04-01'} | fields, format='json'
            )
        self.assertEqual(res.status_code, expect, res.data)
        return res.data['user']['id'] if expect == 201 else res

    def edit(self, user, youth_id, updated_at=T, **fields):
        """Edits a youth by syncing, as the app does offline. Returns the sync's answer."""
        record = {'id': youth_id, 'firstName': 'Kid', 'lastName': 'Lee', 'type': 'youth', 'updatedAt': updated_at} | fields
        with self.captureOnCommitCallbacks(execute=True):
            res = client_for(user).post('/api/sync/', {'cursor': 0, 'changes': {'users': [record]}}, format='json')
        self.assertEqual(res.status_code, 200, res.data)
        return res.data

    def invite_token(self):
        return re.search(r'/invite/([^/\s]+)/', mail.outbox[-1].body).group(1)

    def accept(self, user, token):
        return client_for(user).post('/api/auth/parent-invites/accept/', {'token': token}, format='json')

    def test_youth_cant_register_themselves(self):
        res = APIClient().post('/api/auth/register/', {
            'firstName': 'Kid', 'type': 'youth', 'email': 'kid@example.com', 'password': PASSWORD,
        }, format='json')
        self.assertEqual(res.status_code, 400)

    def test_only_coaches_and_parents_can_add_youth(self):
        player = User.objects.create_user('player@example.com', PASSWORD, type='player')
        res = self.add_youth(player, expect=403)
        self.assertEqual(res.data['error'], 'Only coaches and parents can add youth players.')
        self.assertEqual(User.objects.filter(type='youth').count(), 0)

    def test_new_youth_is_linked_to_whoever_added_them(self):
        kid = self.add_youth()
        link = Link.objects.get(member_id=kid)
        self.assertEqual((link.manager, link.role, link.deleted), (self.coach, 'coach', False))
        self.assertEqual(User.objects.get(pk=kid).created_by, self.coach)

        parent = User.objects.create_user('parent@example.com', PASSWORD, type='parent')
        self.assertEqual(Link.objects.get(member_id=self.add_youth(parent)).role, 'parent')

    def test_adding_a_youth_returns_them_and_their_link(self):
        with self.captureOnCommitCallbacks(execute=True):
            res = client_for(self.coach).post('/api/auth/youth/', {'firstName': 'Kid', 'birthDate': '2015-04-01'}, format='json')
        self.assertIsInstance(res.data['user']['id'], int)
        self.assertEqual(res.data['link']['memberId'], res.data['user']['id'])
        self.assertEqual(res.data['link']['managerId'], self.coach.pk)
        self.assertEqual(res.data['user']['birthDate'], '2015-04-01')

    def test_youth_needs_a_name_and_valid_contacts(self):
        self.add_youth(firstName='', expect=400)
        self.add_youth(phone='12', expect=400)
        res = self.add_youth(parentPhone='12', expect=400)
        self.assertTrue(res.data['error'].startswith('Parent: '))
        User.objects.create_user('taken@example.com', PASSWORD)
        self.add_youth(email='taken@example.com', expect=409)
        self.assertEqual(User.objects.filter(type='youth').count(), 0)
        self.assertEqual(Link.objects.count(), 0)

    def test_parent_email_invites_a_new_parent_to_sign_up_and_link(self):
        kid_id = self.add_youth(parentEmail='Mom@Example.com', parentPhone='555-222-3333')
        kid = User.objects.get(pk=kid_id)
        self.assertEqual((kid.parent_email, kid.parent_phone), ('mom@example.com', '+15552223333'))
        self.assertEqual(mail.outbox[-1].to, ['mom@example.com'])
        self.assertIn('Sign up', mail.outbox[-1].body)
        self.assertIn('Pat Coach added Kid', mail.outbox[-1].subject)
        token = self.invite_token()

        info = APIClient().post('/api/auth/parent-invites/info/', {'token': token}, format='json')
        self.assertEqual(info.status_code, 200)
        self.assertEqual(info.data['youth']['firstName'], 'Kid')
        self.assertEqual(info.data['invitedBy']['lastName'], 'Coach')
        self.assertFalse(info.data['hasAccount'])
        self.assertNotIn('email', info.data['youth'])

        # The parent signs up, then accepts.
        res = APIClient().post('/api/auth/register/', {'firstName': 'Mom', 'type': 'parent', 'email': 'mom@example.com'}, format='json')
        self.assertEqual(res.status_code, 201)
        mom = User.objects.get(email='mom@example.com')
        res = self.accept(mom, token)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data['youth']['id'], kid_id)
        self.assertEqual(Link.objects.get(manager=mom, member=kid).role, 'parent')

        # Now the parent sees the youth, and can send them a login link.
        users = client_for(mom).post('/api/sync/', {'cursor': 0}, format='json').data['changes']['users']
        self.assertIn(kid_id, {u['id'] for u in users})
        res = client_for(mom).post('/api/auth/login-links/', {'userId': kid_id}, format='json')
        self.assertEqual(res.status_code, 201)

        # The invite works once.
        self.assertEqual(self.accept(mom, token).status_code, 400)

    def test_existing_parent_account_is_asked_to_connect(self):
        dad = User.objects.create_user('dad@example.com', PASSWORD, type='parent')
        kid = self.add_youth(parentEmail='dad@example.com')
        self.assertIn('connect your Shot Tracker account', mail.outbox[-1].body)
        token = self.invite_token()
        info = APIClient().post('/api/auth/parent-invites/info/', {'token': token}, format='json')
        self.assertTrue(info.data['hasAccount'])
        self.assertEqual(self.accept(dad, token).status_code, 200)
        self.assertTrue(Link.objects.filter(manager=dad, member_id=kid, role='parent', deleted=False).exists())

    def test_inviter_and_youth_cant_accept(self):
        kid = self.add_youth(parentEmail='mom@example.com')
        token = self.invite_token()
        self.assertEqual(self.accept(self.coach, token).status_code, 403)
        self.assertEqual(self.accept(User.objects.get(pk=kid), token).status_code, 403)
        self.assertEqual(APIClient().post('/api/auth/parent-invites/accept/', {'token': token}).status_code, 401)

    def test_changing_the_parent_email_cancels_the_old_invite(self):
        kid = self.add_youth(parentEmail='old@example.com')
        old = self.invite_token()
        res = self.edit(self.coach, kid, parentEmail='new@example.com')
        self.assertEqual(res['rejected'], [])
        self.assertEqual(mail.outbox[-1].to, ['new@example.com'])
        new = self.invite_token()
        parent = User.objects.create_user('p@example.com', PASSWORD, type='parent')
        self.assertEqual(self.accept(parent, old).status_code, 400)
        self.assertEqual(self.accept(parent, new).status_code, 200)

    def test_unchanged_parent_email_doesnt_send_again(self):
        kid = self.add_youth(parentEmail='mom@example.com')
        self.edit(self.coach, kid, parentEmail='mom@example.com', lastName='Li')
        self.assertEqual(User.objects.get(pk=kid).last_name, 'Li')
        self.assertEqual(len(mail.outbox), 1)

    def test_bad_parent_phone_is_rejected_when_syncing(self):
        kid = self.add_youth()
        res = self.edit(self.coach, kid, parentPhone='12')
        self.assertTrue(res['rejected'][0]['reason'].startswith('Parent: '))

    def test_date_of_birth_is_required_and_checked(self):
        for bad in [None, '', 'yesterday', '04/01/2015', '2999-01-01', '1800-01-01', 20150401]:
            self.add_youth(birthDate=bad, expect=400)
        self.assertEqual(User.objects.filter(type='youth').count(), 0)

    def test_coach_changes_date_of_birth_but_youth_cant(self):
        kid = self.add_youth()
        self.assertEqual(self.edit(self.coach, kid, birthDate='2014-02-03')['rejected'], [])
        self.assertEqual(str(User.objects.get(pk=kid).birth_date), '2014-02-03')
        res = self.edit(self.coach, kid, birthDate='', updated_at=T + 1)
        self.assertEqual(res['rejected'][0]['reason'], 'Enter a date of birth.')
        youth = User.objects.get(pk=kid)
        self.edit(youth, kid, birthDate='2000-01-01', updated_at=T + 2)
        self.assertEqual(str(User.objects.get(pk=kid).birth_date), '2014-02-03')

    def test_account_type_cant_change_by_syncing(self):
        kid = self.add_youth()
        res = self.edit(self.coach, kid, type='player')
        self.assertIn('account-type', res['rejected'][0]['reason'])
        self.assertEqual(User.objects.get(pk=kid).type, 'youth')

    def test_youth_cant_change_their_parent_contact(self):
        kid_id = self.add_youth(parentEmail='mom@example.com')
        kid = User.objects.get(pk=kid_id)
        self.edit(kid, kid_id, parentEmail='someone@example.com')
        kid.refresh_from_db()
        self.assertEqual(kid.parent_email, 'mom@example.com')
        self.assertEqual(len(mail.outbox), 1)

    def test_phone_invite_comes_back_as_a_text_to_send(self):
        kid = self.add_youth(parentPhone='555-222-3333')
        self.assertEqual(len(mail.outbox), 0)
        res = client_for(self.coach).post('/api/auth/parent-invites/', {'youthId': kid, 'via': 'phone'}, format='json')
        self.assertEqual(res.status_code, 201)
        self.assertEqual(res.data['phone'], '+15552223333')
        self.assertIn(res.data['url'], res.data['message'])
        token = re.search(r'/invite/([^/]+)/$', res.data['url']).group(1)

        page = self.client.get(f'/invite/{token}/')
        self.assertContains(page, f'shottracker://invite?token={token}')
        self.assertContains(page, f'https://web.example.com/invite?token={token}')

        parent = User.objects.create_user('p@example.com', PASSWORD, type='parent', phone='+15552223333')
        self.assertEqual(self.accept(parent, token).status_code, 200)

    def test_resending_an_email_invite(self):
        kid = self.add_youth(parentEmail='mom@example.com')
        client = client_for(self.coach)
        body = {'youthId': kid, 'via': 'email'}
        self.assertEqual(client.post('/api/auth/parent-invites/', body, format='json').status_code, 429)
        ParentInvite.objects.update(created_at=timezone.now() - timedelta(minutes=2))
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(client.post('/api/auth/parent-invites/', body, format='json').status_code, 201)
        self.assertEqual(len(mail.outbox), 2)
        self.assertEqual(ParentInvite.objects.count(), 1)

    def test_only_the_youths_managers_can_send_invites(self):
        kid = self.add_youth(parentEmail='mom@example.com')
        stranger = User.objects.create_user('s@example.com', PASSWORD, type='coach')
        for youth_id in [kid, str(kid), 'kid']:
            res = client_for(stranger).post('/api/auth/parent-invites/', {'youthId': youth_id, 'via': 'email'}, format='json')
            self.assertEqual(res.status_code, 403)

    def test_expired_or_wrong_invite_fails(self):
        self.add_youth(parentEmail='mom@example.com')
        token = self.invite_token()
        parent = User.objects.create_user('p@example.com', PASSWORD, type='parent')
        for bad in ['nope', '', None, 'x' * 500]:
            self.assertEqual(self.accept(parent, bad).status_code, 400, bad)
        ParentInvite.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.accept(parent, token).status_code, 400)


def years_ago(years, days=0):
    today = timezone.localdate()
    return (today.replace(year=today.year - years) - timedelta(days=days)).isoformat()


class AccountTypeTests(TestCase):
    def setUp(self):
        self.parent = User.objects.create_user('parent@example.com', PASSWORD, type='parent')
        res = client_for(self.parent).post('/api/auth/youth/', {
            'firstName': 'Kid', 'birthDate': years_ago(14), 'email': 'kid@example.com', 'parentEmail': 'p@example.com',
        }, format='json')
        self.kid = User.objects.get(pk=res.data['user']['id'])

    def switch(self, user, **body):
        return client_for(user).post('/api/auth/account-type/', body, format='json')

    def test_adults_switch_between_player_coach_and_parent(self):
        for new_type in ['coach', 'player', 'parent']:
            res = self.switch(self.parent, type=new_type)
            self.assertEqual(res.status_code, 200)
            self.assertEqual(res.data['type'], new_type)
        self.assertEqual(self.switch(self.parent, type='youth').status_code, 400)
        self.assertEqual(self.switch(self.parent, type='referee').status_code, 400)

    def test_youth_switches_at_14_with_a_verified_email(self):
        User.objects.filter(pk=self.kid.pk).update(email_verified=True)
        self.kid.refresh_from_db()
        res = self.switch(self.kid, type='player')
        self.assertEqual(res.status_code, 200)
        self.kid.refresh_from_db()
        self.assertEqual(self.kid.type, 'player')
        # They run the account now, and log in with codes to their email.
        self.assertTrue(self.kid.claimed)
        self.assertIsNone(self.kid.parent_email)
        # Their parent is still linked.
        self.assertTrue(Link.objects.filter(manager=self.parent, member=self.kid, deleted=False).exists())

    def test_youth_needs_a_verified_email_or_phone(self):
        res = self.switch(self.kid, type='player')
        self.assertEqual(res.status_code, 403)
        self.assertIn('Verify', res.data['error'])
        User.objects.filter(pk=self.kid.pk).update(phone='+15551234567', phone_verified=True)
        self.kid.refresh_from_db()
        self.assertEqual(self.switch(self.kid, type='coach').status_code, 200)

    def test_youth_under_14_cant_switch(self):
        User.objects.filter(pk=self.kid.pk).update(email_verified=True, birth_date=years_ago(14, days=-1))
        self.kid.refresh_from_db()
        self.assertEqual(self.kid.age, 13)
        res = self.switch(self.kid, type='player')
        self.assertEqual(res.status_code, 403)
        self.assertEqual(User.objects.get(pk=self.kid.pk).type, 'youth')


class CorsTests(TestCase):
    @override_settings(CORS_ALLOW_ALL_ORIGINS=False, CORS_ALLOWED_ORIGINS=['https://web.example.com'])
    def test_website_can_call_the_api(self):
        res = self.client.options(
            '/api/auth/code/', HTTP_ORIGIN='https://web.example.com', HTTP_ACCESS_CONTROL_REQUEST_METHOD='POST'
        )
        self.assertEqual(res['Access-Control-Allow-Origin'], 'https://web.example.com')
        res = self.client.options(
            '/api/auth/code/', HTTP_ORIGIN='https://evil.example.com', HTTP_ACCESS_CONTROL_REQUEST_METHOD='POST'
        )
        self.assertNotIn('Access-Control-Allow-Origin', res)


class ProfilePhotoTests(TestCase):
    PNG = base64.b64encode(b'\x89PNG\r\n\x1a\n' + b'\0' * 100).decode()

    def setUp(self):
        self.user = User.objects.create_user('pat@example.com', 'pw-12345678', type='parent')
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def test_set_get_and_remove(self):
        self.assertEqual(self.client.get('/api/auth/photo/').data, {'photo': None})
        res = self.client.put('/api/auth/photo/', {'photo': f'data:image/png;base64,{self.PNG}'}, format='json')
        self.assertEqual(res.data['photo'], f'data:image/png;base64,{self.PNG}')
        self.assertEqual(self.client.get('/api/auth/photo/').data['photo'], res.data['photo'])
        self.assertEqual(self.client.delete('/api/auth/photo/').data, {'photo': None})

    def test_only_your_own(self):
        self.client.put('/api/auth/photo/', {'photo': self.PNG}, format='json')
        other = APIClient()
        other.force_authenticate(User.objects.create_user('x@example.com', 'pw-12345678'))
        self.assertEqual(other.get('/api/auth/photo/').data, {'photo': None})
        self.assertEqual(APIClient().get('/api/auth/photo/').status_code, 401)

    def test_bad_photos_are_refused(self):
        too_big = base64.b64encode(b'\xff\xd8\xff' + b'\0' * 400_000).decode()
        for photo in [None, 'not base64!', base64.b64encode(b'GIF89a').decode(), too_big]:
            res = self.client.put('/api/auth/photo/', {'photo': photo}, format='json')
            self.assertEqual(res.status_code, 400, photo and photo[:20])

    def test_parents_and_coaches_set_their_youth_players_photo(self):
        kid = User.objects.create_user(type='youth', first_name='Kim')
        Link.objects.create(manager=self.user, member=kid, role='parent', updated_at=timezone.now(), version=0)
        url = f'/api/auth/photo/?userId={kid.id}'
        self.assertEqual(self.client.put(url, {'photo': self.PNG}, format='json').status_code, 200)
        self.assertEqual(self.client.get(url).data['photo'], f'data:image/png;base64,{self.PNG}')
        # The kid sees it on their own account; the parent's own photo is separate.
        kid_client = APIClient()
        kid_client.force_authenticate(kid)
        self.assertEqual(kid_client.get('/api/auth/photo/').data['photo'], f'data:image/png;base64,{self.PNG}')
        self.assertEqual(self.client.get('/api/auth/photo/').data['photo'], None)
        self.assertEqual(self.client.delete(url).data, {'photo': None})

    def test_not_other_peoples_players(self):
        kid = User.objects.create_user(type='youth', first_name='Kim')
        adult = User.objects.create_user('a@example.com', 'pw-12345678')
        for target in (kid, adult):
            res = self.client.put(f'/api/auth/photo/?userId={target.id}', {'photo': self.PNG}, format='json')
            self.assertEqual(res.status_code, 404)
        self.assertEqual(self.client.get('/api/auth/photo/?userId=abc').status_code, 404)


class SentEmailTests(TestCase):
    def test_emails_are_saved(self):
        stream = io.StringIO()
        with override_settings(MAILERS={'default': {'BACKEND': 'accounts.mail.ConsoleBackend', 'OPTIONS': {'stream': stream}}}):
            send_mail('Verify your email', 'Your code is 123456.', 'from@example.com', ['pat@example.com'])
        email = SentEmail.objects.get()
        self.assertEqual((email.to, email.subject, email.body, email.status), ('pat@example.com', 'Verify your email', 'Your code is 123456.', 'printed'))
        self.assertIn('Verify your email', stream.getvalue())

    RESEND = {'default': {'BACKEND': 'accounts.mail.ResendBackend', 'OPTIONS': {'api_key': 're_test'}}}

    def test_resend_gets_the_email_over_https(self):
        response = io.BytesIO(b'{"id": "49a3999c"}')
        with override_settings(MAILERS=self.RESEND), patch('urllib.request.urlopen', return_value=response) as urlopen:
            send_mail('Hi', 'Body', 'from@example.com', ['pat@example.com'], html_message='<p>Body</p>')
        request = urlopen.call_args.args[0]
        self.assertEqual(request.full_url, 'https://api.resend.com/emails')
        self.assertEqual(request.get_header('Authorization'), 'Bearer re_test')
        payload = json.loads(request.data)
        self.assertEqual(payload, {'from': 'from@example.com', 'to': ['pat@example.com'], 'subject': 'Hi', 'text': 'Body', 'html': '<p>Body</p>'})
        self.assertEqual(SentEmail.objects.get().status, 'sent')

    def test_failures_are_saved_too(self):
        refused = urllib.error.HTTPError('https://api.resend.com/emails', 403, 'Forbidden', {}, io.BytesIO(b'{"message": "Domain not verified"}'))
        with override_settings(MAILERS=self.RESEND), patch('urllib.request.urlopen', side_effect=refused), self.assertRaises(OSError):
            send_mail('Hi', 'Body', 'from@example.com', ['pat@example.com'])
        email = SentEmail.objects.get()
        self.assertEqual(email.status, 'failed')
        self.assertIn('Domain not verified', email.error)

    def test_each_email_says_what_it_is_and_who_caused_it(self):
        recording = {'default': {'BACKEND': 'accounts.mail.ConsoleBackend', 'OPTIONS': {'stream': io.StringIO()}}}
        client = APIClient()
        with override_settings(MAILERS=recording), self.captureOnCommitCallbacks(execute=True):
            body = {'firstName': 'Pat', 'lastName': 'Lee', 'type': 'parent', 'email': 'pat@example.com'}
            client.post('/api/auth/register/', body, format='json')
            parent = User.objects.get(email='pat@example.com')
            client.force_authenticate(parent)
            kid = {'firstName': 'Kim', 'lastName': 'Lee', 'birthDate': '2015-04-01', 'email': 'kim@example.com',
                   'parentEmail': 'other-parent@example.com'}
            self.assertEqual(client.post('/api/auth/youth/', kid, format='json').status_code, 201)
            APIClient().post('/api/auth/code/', {'identifier': 'kim@example.com'}, format='json')
        # The invite goes out once its transaction commits, so order by type rather than time.
        sent = sorted((e.email_type, e.to, e.triggered_by or 0) for e in SentEmail.objects.all())
        self.assertEqual(sent, [
            # Asked for by someone not logged in.
            ('login_code', 'kim@example.com', 0),
            ('login_code', 'pat@example.com', parent),
            ('parent_invite', 'other-parent@example.com', parent),
        ])
