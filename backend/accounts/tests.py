import re
import time
from datetime import timedelta

from django.core import mail
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from .models import Link, LoginLink, ParentInvite, User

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

    def test_change_password(self):
        token = self.register(email='sam@example.com').data['token']
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token}')
        new = 'corner-three-22'
        res = self.client.post('/api/auth/password/', {'currentPassword': 'nope', 'newPassword': new}, format='json')
        self.assertEqual(res.status_code, 400)
        res = self.client.post('/api/auth/password/', {'currentPassword': PASSWORD, 'newPassword': '123'}, format='json')
        self.assertEqual(res.status_code, 400)
        res = self.client.post('/api/auth/password/', {'currentPassword': PASSWORD, 'newPassword': new}, format='json')
        self.assertEqual(res.status_code, 204)
        self.assertEqual(self.client.get('/api/auth/me/').status_code, 200)
        login = APIClient().post('/api/auth/login/', {'identifier': 'sam@example.com', 'password': new}, format='json')
        self.assertEqual(login.status_code, 200)

    def test_edit_own_profile_by_syncing(self):
        res = self.register(email='sam@example.com')
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {res.data["token"]}')
        me = res.data['user']
        record = {'id': me['id'], 'type': 'player', 'firstName': 'Samuel', 'lastName': 'Lee',
                  'email': 'new@example.com', 'phone': '555-765-4321', 'updatedAt': T}
        res = self.client.post('/api/sync/', {'cursor': 0, 'changes': {'users': [record]}}, format='json')
        self.assertEqual(res.data['rejected'], [])
        me = self.client.get('/api/auth/me/').data
        self.assertEqual((me['firstName'], me['email'], me['phone']), ('Samuel', 'new@example.com', '+15557654321'))
        self.assertFalse(me['emailVerified'])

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
        res = APIClient().post('/api/auth/register/', {
            'firstName': 'Mom', 'type': 'parent', 'email': 'mom@example.com', 'password': PASSWORD,
        }, format='json')
        mom = User.objects.get(pk=res.data['user']['id'])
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
        # Logged in by a login link, so they set a password while switching.
        self.assertEqual(self.switch(self.kid, type='player').status_code, 400)
        res = self.switch(self.kid, type='player', password=PASSWORD)
        self.assertEqual(res.status_code, 200)
        self.kid.refresh_from_db()
        self.assertEqual(self.kid.type, 'player')
        self.assertTrue(self.kid.check_password(PASSWORD))
        self.assertIsNone(self.kid.parent_email)
        # Their parent is still linked.
        self.assertTrue(Link.objects.filter(manager=self.parent, member=self.kid, deleted=False).exists())
        login = APIClient().post('/api/auth/login/', {'identifier': 'kid@example.com', 'password': PASSWORD}, format='json')
        self.assertEqual(login.status_code, 200)

    def test_youth_needs_a_verified_email_or_phone(self):
        res = self.switch(self.kid, type='player', password=PASSWORD)
        self.assertEqual(res.status_code, 403)
        self.assertIn('Verify', res.data['error'])
        User.objects.filter(pk=self.kid.pk).update(phone='+15551234567', phone_verified=True)
        self.kid.refresh_from_db()
        self.assertEqual(self.switch(self.kid, type='coach', password=PASSWORD).status_code, 200)

    def test_youth_under_14_cant_switch(self):
        User.objects.filter(pk=self.kid.pk).update(email_verified=True, birth_date=years_ago(14, days=-1))
        self.kid.refresh_from_db()
        self.assertEqual(self.kid.age, 13)
        res = self.switch(self.kid, type='player', password=PASSWORD)
        self.assertEqual(res.status_code, 403)
        self.assertEqual(User.objects.get(pk=self.kid.pk).type, 'youth')

    def test_youth_with_a_password_doesnt_need_another(self):
        User.objects.filter(pk=self.kid.pk).update(email_verified=True)
        self.kid.refresh_from_db()
        self.kid.set_password(PASSWORD)
        self.kid.save()
        self.assertEqual(self.switch(self.kid, type='parent').status_code, 200)


class CorsTests(TestCase):
    @override_settings(CORS_ALLOW_ALL_ORIGINS=False, CORS_ALLOWED_ORIGINS=['https://web.example.com'])
    def test_website_can_call_the_api(self):
        res = self.client.options(
            '/api/auth/login/', HTTP_ORIGIN='https://web.example.com', HTTP_ACCESS_CONTROL_REQUEST_METHOD='POST'
        )
        self.assertEqual(res['Access-Control-Allow-Origin'], 'https://web.example.com')
        res = self.client.options(
            '/api/auth/login/', HTTP_ORIGIN='https://evil.example.com', HTTP_ACCESS_CONTROL_REQUEST_METHOD='POST'
        )
        self.assertNotIn('Access-Control-Allow-Origin', res)
