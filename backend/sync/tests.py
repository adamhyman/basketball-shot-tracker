from django.test import TestCase
from rest_framework.test import APIClient

from accounts.models import User
from tracker.models import Shot

T = 1_780_000_000_000  # a time in milliseconds, as the app sends them


def shot(id, player, updated_at=T, **fields):
    return {'id': id, 'playerId': player, 'x': 25, 'y': 20, 'result': 'made', 'date': T, 'updatedAt': updated_at} | fields


class SyncTests(TestCase):
    def setUp(self):
        self.coach = User.objects.create_user('coach@example.com', 'pw-12345678', type='coach')
        self.other = User.objects.create_user('other@example.com', 'pw-12345678', type='coach')

    def sync(self, user, changes=None, cursor=0):
        client = APIClient()
        client.force_authenticate(user)
        res = client.post('/api/sync/', {'cursor': cursor, 'changes': changes or {}}, format='json')
        self.assertEqual(res.status_code, 200, res.data)
        return res.data

    def add_player(self, user, id='kid1', role='coach'):
        return self.sync(user, {
            'users': [{'id': id, 'firstName': 'Kid', 'lastName': 'One', 'type': 'youth', 'updatedAt': T}],
            'links': [{'id': f'link-{id}', 'managerId': user.pk, 'memberId': id, 'role': role, 'updatedAt': T}],
        })

    def test_coach_adds_player_and_records_shots(self):
        res = self.add_player(self.coach)
        self.assertEqual(res['rejected'], [])
        kid = User.objects.get(pk='kid1')
        self.assertFalse(kid.claimed)
        self.assertEqual(kid.created_by, self.coach)

        res = self.sync(self.coach, {'shots': [shot('s1', 'kid1'), shot('s2', self.coach.pk)]})
        self.assertEqual(res['rejected'], [])
        self.assertEqual({s['id'] for s in res['changes']['shots']}, {'s1', 's2'})
        self.assertEqual(Shot.objects.get(pk='s1').recorded_by, self.coach)

    def test_first_sync_returns_everything_visible(self):
        self.add_player(self.coach)
        self.sync(self.coach, {'shots': [shot('s1', 'kid1')]})
        res = self.sync(self.coach)
        self.assertEqual({u['id'] for u in res['changes']['users']}, {self.coach.pk, 'kid1'})
        self.assertEqual([l['id'] for l in res['changes']['links']], ['link-kid1'])
        self.assertEqual([s['id'] for s in res['changes']['shots']], ['s1'])

    def test_cursor_returns_only_newer_changes(self):
        self.add_player(self.coach)
        cursor = self.sync(self.coach, {'shots': [shot('s1', 'kid1')]})['cursor']
        self.assertEqual(self.sync(self.coach, cursor=cursor)['changes']['shots'], [])
        self.sync(self.coach, {'shots': [shot('s2', 'kid1')]})
        self.assertEqual([s['id'] for s in self.sync(self.coach, cursor=cursor)['changes']['shots']], ['s2'])

    def test_users_cant_see_or_record_for_others(self):
        self.add_player(self.coach)
        self.sync(self.coach, {'shots': [shot('s1', 'kid1')]})
        res = self.sync(self.other, {'shots': [shot('s2', 'kid1')]})
        self.assertEqual(res['rejected'][0]['id'], 's2')
        self.assertEqual(res['changes']['shots'], [])
        self.assertEqual([u['id'] for u in res['changes']['users']], [self.other.pk])

    def test_cant_overwrite_someone_elses_record_by_reusing_its_id(self):
        self.add_player(self.coach)
        self.sync(self.coach, {'shots': [shot('s1', 'kid1')]})
        res = self.sync(self.other, {'shots': [shot('s1', self.other.pk, updated_at=T + 1)]})
        self.assertEqual(res['rejected'][0]['reason'], 'Not allowed.')
        self.assertEqual(Shot.objects.get(pk='s1').player_id, 'kid1')

    def test_cant_link_existing_accounts(self):
        res = self.sync(self.coach, {'links': [
            {'id': 'l1', 'managerId': self.coach.pk, 'memberId': self.other.pk, 'role': 'coach', 'updatedAt': T},
        ]})
        self.assertEqual(res['rejected'][0]['id'], 'l1')

    def test_cant_edit_a_claimed_users_profile(self):
        res = self.sync(self.coach, {'users': [{'id': self.other.pk, 'firstName': 'X', 'type': 'player', 'updatedAt': T}]})
        self.assertEqual(res['rejected'][0]['reason'], 'Not allowed.')

    def test_newer_edit_wins(self):
        self.add_player(self.coach)
        self.sync(self.coach, {'shots': [shot('s1', 'kid1', updated_at=T + 10, result='missed')]})
        res = self.sync(self.coach, {'shots': [shot('s1', 'kid1', updated_at=T + 5, result='made')]})
        self.assertEqual(Shot.objects.get(pk='s1').result, 'missed')
        # The phone with the older edit gets the newer one back.
        self.assertEqual(res['changes']['shots'][0]['result'], 'missed')

    def test_delete_reaches_other_phones(self):
        self.add_player(self.coach)
        cursor = self.sync(self.coach, {'shots': [shot('s1', 'kid1')]})['cursor']
        self.sync(self.coach, {'shots': [{'id': 's1', 'updatedAt': T + 1, 'deleted': True}]})
        res = self.sync(self.coach, cursor=cursor)
        self.assertTrue(res['changes']['shots'][0]['deleted'])
        # A fresh phone doesn't get deleted records at all.
        self.assertEqual(self.sync(self.coach)['changes']['shots'], [])

    def test_removing_a_link_stops_access(self):
        self.add_player(self.coach)
        self.sync(self.coach, {'links': [{'id': 'link-kid1', 'updatedAt': T + 1, 'deleted': True}]})
        res = self.sync(self.coach, {'shots': [shot('s1', 'kid1')]})
        self.assertEqual(res['rejected'][0]['id'], 's1')

    def test_relinking_a_player_sends_their_whole_history(self):
        self.add_player(self.coach)
        self.sync(self.coach, {'shots': [shot('s1', 'kid1')]})
        cursor = self.sync(self.coach, {'links': [{'id': 'link-kid1', 'updatedAt': T + 1, 'deleted': True}]})['cursor']
        self.sync(self.coach, {'links': [
            {'id': 'link-kid1', 'managerId': self.coach.pk, 'memberId': 'kid1', 'role': 'coach', 'updatedAt': T + 2},
        ]})
        res = self.sync(self.coach, cursor=cursor)
        self.assertEqual([s['id'] for s in res['changes']['shots']], ['s1'])

    def test_claimed_player_sees_shots_their_coach_recorded(self):
        self.add_player(self.coach)
        self.sync(self.coach, {'shots': [shot('s1', 'kid1')]})
        kid = User.objects.get(pk='kid1')
        kid.set_password('pw-12345678')
        kid.save()
        res = self.sync(kid)
        self.assertEqual([s['id'] for s in res['changes']['shots']], ['s1'])
        self.assertEqual([m['id'] for m in res['changes']['managers']], [self.coach.pk])

    def test_bad_records_are_rejected_without_blocking_good_ones(self):
        res = self.sync(self.coach, {'shots': [
            shot('bad-x', self.coach.pk, x=80),
            shot('bad-result', self.coach.pk, result='dunk'),
            shot('bad-time', self.coach.pk, updatedAt='yesterday'),
            'not an object',
            shot('good', self.coach.pk),
        ]})
        self.assertEqual(len(res['rejected']), 4)
        self.assertEqual([s['id'] for s in res['changes']['shots']], ['good'])

    def test_practice_locations_and_sessions(self):
        res = self.sync(self.coach, {
            'practiceLocations': [
                {'id': 'gym', 'name': 'Gym', 'customShots': [{'id': 'c1', 'name': 'Floater'}], 'updatedAt': T},
            ],
            'practiceSessions': [
                {'id': 'p1', 'locationId': 'gym', 'shot': 'c1', 'made': 7, 'attempts': 10, 'date': T, 'updatedAt': T},
                {'id': 'p2', 'locationId': 'gym', 'shot': 'corner-left', 'made': 11, 'attempts': 10, 'date': T, 'updatedAt': T},
            ],
        })
        self.assertEqual([r['id'] for r in res['rejected']], ['p2'])
        self.assertEqual(res['changes']['practiceLocations'][0]['customShots'], [{'id': 'c1', 'name': 'Floater'}])
        # Practice data is private to its owner.
        other = self.sync(self.other, {'practiceSessions': [
            {'id': 'p3', 'locationId': 'gym', 'shot': 'c1', 'made': 1, 'attempts': 1, 'date': T, 'updatedAt': T},
        ]})
        self.assertEqual(other['changes']['practiceLocations'], [])
        self.assertEqual([r['id'] for r in other['rejected']], ['p3'])

    def test_needs_login(self):
        self.assertEqual(APIClient().post('/api/sync/', {}, format='json').status_code, 401)
